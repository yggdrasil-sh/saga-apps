"""Audio-Helfer des Raumdisplays: laeuft in der Sitzung des Kiosk-Benutzers (systemd-User-Dienst saga-raum-audio) und
ist die einzige Stelle mit Zugriff auf PipeWire. Er kennt kein Token, hat kein Netz (Unit: PrivateNetwork,
RestrictAddressFamilies=AF_UNIX) und speichert nichts.

- verbindet sich mit dem Audio-Socket des Sprach-Rechners (/run/saga-raum-rechner/audio.sock; Rechte: Gruppe
  saga-raum-audio, 0660) und wartet auf Befehle;
- Mikrofon nur auf Befehl {"cmd": "mikro", "an": true}: arecord (16 kHz, mono, S16LE, roh) -> A-Rahmen (80 ms);
  ohne Verbindung ist das Mikrofon zu;
- Wiedergabe: {"cmd": "spielen", "id", "rate"} + P-Rahmen + {"cmd": "ende", "id"} -> aplay; meldet
  {"ev": "start", "id"} beim ersten geschriebenen Block und {"ev": "fertig", "id"} nach dem Abspielen;
  {"cmd": "stopp"} bricht ab (auch nach "ende", solange noch gespielt wird).
Logs nur mit Zustaenden und Fehlertypen, nie mit Audio."""
import argparse
import os
import queue
import socket
import subprocess
import sys
import threading
import time

from saga_raum import rahmen

SOCKET = "/run/saga-raum-rechner/audio.sock"
GERAET = "pipewire"
WIEDERGABE_MAX = 64 * 1024 * 1024       # Bytes je Wiedergabe (Schutz gegen Endlosstrom)


def log(msg):
    print(msg, file=sys.stderr, flush=True)


class Helfer:
    def __init__(self, pfad=SOCKET, aufnahme=None, wiedergabe=None, log=log):
        self.pfad = pfad
        self.aufnahme_cmd = aufnahme or ["arecord", "-q", "-D", GERAET, "-f", "S16_LE", "-r", str(rahmen.PCM_RATE),
                                         "-c", "1", "-t", "raw"]
        self.wiedergabe_cmd = wiedergabe or (lambda rate: ["aplay", "-q", "-D", GERAET, "-f", "S16_LE", "-r", str(rate),
                                                           "-c", "1", "-t", "raw"])
        self.log = log
        self.sock = None
        self._senden = threading.Lock()
        self._mikro = None            # Popen arecord
        self._mikro_an = False
        self._mikro_faden = None
        self._spiel = None            # {id, p (Popen), q (Warteschlange), n (Bytes), tot, faden}
        self._spiel_lock = threading.Lock()
        self._halt = threading.Event()

    # --- Senden ---------------------------------------------------------------------------------------------------
    def senden(self, roh):
        s = self.sock
        if s is None:
            return False
        try:
            with self._senden:
                s.sendall(roh)
            return True
        except OSError:
            return False

    # --- Mikrofon ---------------------------------------------------------------------------------------------------
    def mikro(self, an):
        self._mikro_an = bool(an)
        if an and (self._mikro_faden is None or not self._mikro_faden.is_alive()):
            self._mikro_faden = threading.Thread(target=self._aufnahme, daemon=True)
            self._mikro_faden.start()
        elif not an:
            self._mikro_stoppen()

    def _mikro_stoppen(self):
        p, self._mikro = self._mikro, None
        if p is not None:
            try:
                p.kill()
                p.wait(timeout=5)
            except (OSError, subprocess.SubprocessError):
                pass

    def _aufnahme(self):
        pause = 1.0
        while self._mikro_an and self.sock is not None and not self._halt.is_set():
            try:
                p = subprocess.Popen(self.aufnahme_cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
            except OSError as ex:
                self.log(f"saga-raum-audio: Aufnahme nicht startbar ({type(ex).__name__})")
                self.senden(rahmen.json_packen({"ev": "mikro_fehler"}))
                time.sleep(pause)
                pause = min(30.0, pause * 2)
                continue
            self._mikro = p
            if not self._mikro_an:                    # waehrend des Starts ausgeschaltet: _mikro_stoppen sah p nicht
                self._mikro_stoppen()
                continue
            n = rahmen.BLOCK * 2
            ok = False
            while self._mikro is p:
                b = p.stdout.read(n)
                if not b:
                    break
                ok = True
                if not self.senden(rahmen.packen(b"A", b)):
                    break
            if self._mikro is p:                      # unerwartet beendet: kurz warten, neu starten
                self._mikro = None
                try:
                    p.kill()
                    p.wait(timeout=5)
                except (OSError, subprocess.SubprocessError):
                    pass
                if self._mikro_an and self.sock is not None:
                    self.log("saga-raum-audio: Aufnahme beendet - neuer Versuch")
                    self.senden(rahmen.json_packen({"ev": "mikro_fehler"}))
                    time.sleep(pause)
                    pause = 1.0 if ok else min(30.0, pause * 2)
            # sonst: gestoppt (mikro aus) - die Schleife prueft, ob inzwischen wieder "an" gilt

    # --- Wiedergabe -------------------------------------------------------------------------------------------------
    # Ein eigener Schreib-Faden fuettert aplay: der Lese-Faden (Socket) blockiert nie an der vollen Pipe und nimmt
    # "stopp" sofort an, auch mitten in einer langen Antwort (3050). "ende" haengt nur eine Marke an die Warteschlange;
    # die Wiedergabe gilt bis "fertig" als laufend - ein "stopp" nach "ende" bricht den Rest also noch ab.
    def _spielen(self, sid, rate):
        self._stopp()
        if rate not in rahmen.RATEN:
            self.senden(rahmen.json_packen({"ev": "fertig", "id": sid, "fehler": "rate"}))
            return
        try:
            p = subprocess.Popen(self.wiedergabe_cmd(rate), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
        except OSError as ex:
            self.log(f"saga-raum-audio: Wiedergabe nicht startbar ({type(ex).__name__})")
            self.senden(rahmen.json_packen({"ev": "fertig", "id": sid, "fehler": "start"}))
            return
        sp = {"id": sid, "p": p, "q": queue.Queue(), "n": 0, "tot": False}
        sp["faden"] = threading.Thread(target=self._schreiben, args=(sp,), daemon=True)
        with self._spiel_lock:
            self._spiel = sp
        sp["faden"].start()

    def _pcm(self, b):
        sp = self._spiel
        if sp is None or len(b) % 2:
            return
        sp["n"] += len(b)
        if sp["n"] > WIEDERGABE_MAX:
            self._stopp()
            return
        sp["q"].put(b)

    def _ende(self, sid):
        sp = self._spiel
        if sp is None or sp["id"] != sid:
            self.senden(rahmen.json_packen({"ev": "fertig", "id": sid}))
            return
        sp["q"].put(None)

    def _schreiben(self, sp):
        p, gestartet = sp["p"], False
        while True:
            b = sp["q"].get()
            if b is None or sp["tot"]:
                break
            try:
                p.stdin.write(b)
                p.stdin.flush()
            except (OSError, ValueError):
                break
            if not gestartet:
                gestartet = True
                self.senden(rahmen.json_packen({"ev": "start", "id": sp["id"], "t": time.monotonic()}))
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(timeout=120)
        except subprocess.TimeoutExpired:
            p.kill()
        with self._spiel_lock:
            if sp["tot"]:
                return                                 # _stopp hat schon "fertig" gemeldet
            if self._spiel is sp:
                self._spiel = None
        self.senden(rahmen.json_packen({"ev": "fertig", "id": sp["id"]}))

    def _stopp(self):
        with self._spiel_lock:
            sp, self._spiel = self._spiel, None
            if sp is not None:
                sp["tot"] = True
        if sp is not None:
            sp["q"].put(None)
            try:
                sp["p"].kill()
                sp["p"].wait(timeout=5)
            except (OSError, subprocess.SubprocessError):
                pass
            self.senden(rahmen.json_packen({"ev": "fertig", "id": sp["id"], "abgebrochen": True}))

    # --- Verbindung -------------------------------------------------------------------------------------------------
    def verbinden(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.connect(self.pfad)
        except OSError:
            s.close()
            raise
        return s

    def sitzung(self, s):
        self.sock = s
        self.senden(rahmen.json_packen({"ev": "hallo", "v": 1, "rate": rahmen.PCM_RATE}))
        try:
            while not self._halt.is_set():
                art, b = rahmen.lesen(s)
                if art == b"P":
                    self._pcm(b)
                    continue
                if art != b"J":
                    raise rahmen.ProtokollFehler("Art")
                d = rahmen.json_lesen(b)
                cmd = d.get("cmd")
                if cmd == "mikro":
                    self.mikro(d.get("an") is True)
                elif cmd == "spielen" and isinstance(d.get("rate"), int):
                    self._spielen(d.get("id"), d["rate"])
                elif cmd == "ende":
                    self._ende(d.get("id"))
                elif cmd == "stopp":
                    self._stopp()
        except (EOFError, OSError, rahmen.ProtokollFehler) as ex:
            if not isinstance(ex, EOFError):
                self.log(f"saga-raum-audio: Verbindung beendet ({type(ex).__name__})")
        finally:
            self.sock = None
            self._mikro_an = False
            self._mikro_stoppen()
            self._stopp()
            try:
                s.close()
            except OSError:
                pass

    def lauf(self):
        pause = 1.0
        gemeldet = False
        while not self._halt.is_set():
            try:
                s = self.verbinden()
            except OSError as ex:
                if not gemeldet:
                    self.log(f"saga-raum-audio: Rechner nicht erreichbar ({type(ex).__name__}) - warte")
                    gemeldet = True
                self._halt.wait(pause)
                pause = min(30.0, pause * 2)
                continue
            self.log("saga-raum-audio: verbunden")
            gemeldet, pause = False, 1.0
            self.sitzung(s)
            self._halt.wait(1.0)

    def anhalten(self):
        self._halt.set()
        s = self.sock
        if s is not None:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def main(argv=None):
    ap = argparse.ArgumentParser(prog="saga-raum-audio")
    ap.add_argument("--socket", default=os.environ.get("SAGA_RAUM_AUDIO_SOCKET", SOCKET))
    a = ap.parse_args(argv)
    h = Helfer(a.socket)
    try:
        h.lauf()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
