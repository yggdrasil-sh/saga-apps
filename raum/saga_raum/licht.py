"""Bildschirmhelligkeit setzen (User-Dienst saga-raum-licht, Ticket 3054).

Laeuft als Kiosk-Benutzer (wie saga-raum-audio). Holt den Zielwert von saga-raum (GET /api/helligkeit auf 127.0.0.1,
lange Anfrage; Rechnung in saga_raum.helligkeit) und blendet ihn weich ein. Geschrieben wird ueber logind:
org.freedesktop.login1.Session.SetBrightness darf der Besitzer einer Sitzung mit Sitz (seat0) ohne root aufrufen - so
braucht es weder eine udev-Regel noch Schreibrechte auf /sys. Ist brightness fuer diesen Benutzer schon beschreibbar
(eigene udev-Regel des Admins), schreibt saga-raum-licht direkt.

Kennt kein Token. "ziel": null (Automatik aus): einmal zur Helligkeit zurueck, die beim Start eingestellt war, danach
nichts mehr. Beim Beenden ebenso. Ohne Hintergrundbeleuchtung (/sys/class/backlight leer) endet der Dienst mit 0."""
import argparse
import http.client
import json
import math
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

from saga_raum.kiosk import port_lesen
from saga_raum.konfig import STANDARD_KONFIG

BACKLIGHT = "/sys/class/backlight"
HOST = "127.0.0.1"
SCHRITTE_S = 1 / 15               # Takt beim Einblenden
FEHLER_PAUSE_S = 5.0
ANFRAGE_S = 40.0                  # saga-raum antwortet spaetestens nach 25 s
ZURUECK_S = 2.0                   # Dauer zurueck zur Ausgangshelligkeit
LOGIND = "org.freedesktop.login1"
_TYP_RANG = {"firmware": 0, "platform": 1, "raw": 2}


def log(msg):
    print("saga-raum-licht: " + msg, file=sys.stderr, flush=True)


def _lesen(pfad):
    with open(pfad) as f:
        return f.read().strip()


def geraet_finden(wurzel=BACKLIGHT):
    """-> (name, pfad) der Hintergrundbeleuchtung oder None. Wie GNOME: firmware vor platform vor raw."""
    try:
        namen = sorted(os.listdir(wurzel))
    except OSError:
        return None
    kandidaten = []
    for n in namen:
        p = os.path.join(wurzel, n)
        try:
            typ = _lesen(os.path.join(p, "type"))
            if int(_lesen(os.path.join(p, "max_brightness"))) <= 0:
                continue
        except (OSError, ValueError):
            continue
        kandidaten.append((_TYP_RANG.get(typ, 3), n, p))
    if not kandidaten:
        return None
    _, n, p = min(kandidaten)
    return n, p


def roh(prozent, max_roh):
    """Prozent "wie gesehen" -> Rohwert (quadratisch; > 0 % bleibt mindestens 1, damit das Bild nie ganz verschwindet)."""
    p = max(0.0, min(100.0, float(prozent)))
    if p <= 0:
        return 0
    return max(1, min(max_roh, round(max_roh * (p / 100.0) ** 2)))


def prozent(wert, max_roh):
    return 100.0 * math.sqrt(max(0, min(wert, max_roh)) / max_roh) if max_roh > 0 else 0.0


class Datei:
    """Schreibt direkt in brightness (nur, wenn der Benutzer das darf; Tests)."""

    def __init__(self, pfad):
        self.pfad = os.path.join(pfad, "brightness")

    def setzen(self, wert):
        with open(self.pfad, "w") as f:
            f.write(str(int(wert)))


class Logind:
    """Schreibt ueber logind (Session.SetBrightness) - nur der Besitzer der Sitzung, die Sitzung braucht einen Sitz."""

    def __init__(self, name, busctl="busctl", lauf=subprocess.run, uid=None):
        self.name = name
        self.busctl = busctl
        self.lauf = lauf
        self.uid = os.getuid() if uid is None else uid
        self.sitzung = None

    def _rufen(self, *args):
        try:
            r = self.lauf([self.busctl, *args], capture_output=True, text=True, timeout=10)
        except subprocess.TimeoutExpired:                 # sonst endete der Blende-Thread still
            raise OSError("busctl: Zeitueberschreitung") from None
        if r.returncode != 0:
            raise OSError((r.stderr or "").strip()[:200] or f"busctl Exit {r.returncode}")
        return r.stdout

    def sitzung_finden(self):
        """Eigene Sitzung mit Sitz (seat0 bevorzugt) -> Objektpfad oder None."""
        out = self._rufen("--json=short", "call", LOGIND, "/org/freedesktop/login1", LOGIND + ".Manager", "ListSessions")
        try:
            liste = json.loads(out)["data"][0]
        except (ValueError, KeyError, IndexError, TypeError):
            raise OSError("ListSessions: unerwartete Antwort") from None
        eigene = [s for s in liste if isinstance(s, list) and len(s) >= 5 and s[1] == self.uid and s[3]]
        eigene.sort(key=lambda s: (s[3] != "seat0", str(s[0])))
        return eigene[0][4] if eigene else None

    def setzen(self, wert):
        for versuch in (0, 1):
            if self.sitzung is None:
                self.sitzung = self.sitzung_finden()
                if self.sitzung is None:
                    raise OSError("keine eigene Sitzung mit Sitz (Kiosk nicht angemeldet?)")
            try:
                self._rufen("call", LOGIND, self.sitzung, LOGIND + ".Session", "SetBrightness", "ssu", "backlight",
                            self.name, str(int(wert)))
                return
            except OSError:
                self.sitzung = None             # Sitzung neu (Kiosk neu gestartet): einmal neu suchen
                if versuch:
                    raise


class Blende:
    """Blendet weich (Smoothstep, in Prozent "wie gesehen") zum Ziel; ein neues Ziel unterbricht und startet vom
    aktuellen Wert aus - kein Sprung, kein Flackern."""

    def __init__(self, setzer, max_roh, ist_roh, takt_s=SCHRITTE_S, mono=time.monotonic, log=log):
        self.setzer = setzer
        self.max_roh = max_roh
        self.roh = ist_roh
        self.ist = prozent(ist_roh, max_roh)
        self.takt_s = takt_s
        self.mono = mono
        self.log = log
        self._cv = threading.Condition()
        self._auftrag = None                    # (ziel, dauer)
        self._ende = False
        self._fehler_gemeldet = False
        self.ruhig = threading.Event()          # gesetzt, wenn keine Blende laeuft (Tests)
        self.ruhig.set()

    def ziel(self, p, dauer):
        with self._cv:
            self._auftrag = (max(0.0, min(100.0, float(p))), max(0.0, float(dauer)))
            self.ruhig.clear()
            self._cv.notify_all()

    def beenden(self):
        with self._cv:
            self._ende = True
            self._cv.notify_all()

    def _schreiben(self, r):
        if r == self.roh:
            return
        try:
            self.setzer.setzen(r)
            self.roh = r
            self._fehler_gemeldet = False
        except OSError as ex:
            if not self._fehler_gemeldet:
                self.log(f"Helligkeit nicht setzbar ({ex})")
                self._fehler_gemeldet = True

    def lauf(self):
        while True:
            with self._cv:
                while self._auftrag is None and not self._ende:
                    self.ruhig.set()
                    self._cv.wait()
                if self._ende:
                    self.ruhig.set()
                    return
                ziel, dauer = self._auftrag
                self._auftrag = None
            start, t0 = self.ist, self.mono()
            while True:
                f = 1.0 if dauer <= 0 else min(1.0, (self.mono() - t0) / dauer)
                s = f * f * (3 - 2 * f)
                self.ist = start + (ziel - start) * s
                self._schreiben(roh(self.ist, self.max_roh))
                if f >= 1.0:
                    break
                with self._cv:
                    if self._auftrag is not None or self._ende:
                        break
                    self._cv.wait(self.takt_s)
                    if self._auftrag is not None or self._ende:
                        break


def holen(port, stand, timeout=ANFRAGE_S):
    """GET /api/helligkeit (ohne Proxy aus der Umgebung). Origin wie die Oberflaeche - die lokale Schnittstelle verlangt ihn."""
    url = f"http://{HOST}:{port}/api/helligkeit" + ("" if stand is None else f"?stand={int(stand)}")
    req = urllib.request.Request(url, headers={"Origin": f"http://{HOST}:{port}", "Cache-Control": "no-store"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as r:
        d = json.loads(r.read(65536).decode("utf-8"))
    if not isinstance(d, dict) or not isinstance(d.get("stand"), int):
        raise ValueError("unerwartete Antwort")
    return d


class Licht:
    """Verbindet saga-raum (Zielwert) und Blende. folgen() verarbeitet eine Antwort von /api/helligkeit."""

    def __init__(self, blende, ursprung_roh):
        self.blende = blende
        self.ursprung = ursprung_roh
        self.steuert = False

    def folgen(self, d):
        z = d.get("ziel")
        dauer = d.get("dauer") if isinstance(d.get("dauer"), (int, float)) and not isinstance(d.get("dauer"), bool) else 2.0
        if isinstance(z, (int, float)) and not isinstance(z, bool):
            self.steuert = True
            self.blende.ziel(z, min(max(dauer, 0.0), 30.0))
        elif self.steuert:                      # Automatik aus: zurueck zur Ausgangshelligkeit, dann Ruhe
            self.steuert = False
            self.blende.ziel(prozent(self.ursprung, self.blende.max_roh), ZURUECK_S)

    def zuruecksetzen(self):
        if self.steuert:
            self.steuert = False
            self.blende.beenden()
            try:
                self.blende.setzer.setzen(self.ursprung)
            except OSError:
                pass


def main(argv=None):
    ap = argparse.ArgumentParser(prog="saga-raum-licht")
    ap.add_argument("--konfig", default=STANDARD_KONFIG)
    ap.add_argument("--backlight", default=BACKLIGHT)
    a = ap.parse_args(argv)
    g = geraet_finden(a.backlight)
    if g is None:
        log(f"keine Hintergrundbeleuchtung unter {a.backlight} - nichts zu tun")
        return 0
    name, pfad = g
    try:
        max_roh = int(_lesen(os.path.join(pfad, "max_brightness")))
        ursprung = int(_lesen(os.path.join(pfad, "brightness")))
    except (OSError, ValueError) as ex:
        log(f"{pfad} nicht lesbar ({type(ex).__name__})")
        return 1
    setzer = Datei(pfad) if os.access(os.path.join(pfad, "brightness"), os.W_OK) else Logind(name)
    log(f"{name} (max {max_roh}, jetzt {ursprung}) ueber {'sysfs' if isinstance(setzer, Datei) else 'logind'}")
    blende = Blende(setzer, max_roh, ursprung)
    licht = Licht(blende, ursprung)
    threading.Thread(target=blende.lauf, name="blende", daemon=True).start()

    def ende(*_):
        licht.zuruecksetzen()
        sys.exit(0)
    signal.signal(signal.SIGTERM, ende)
    signal.signal(signal.SIGINT, ende)
    port = port_lesen(a.konfig, log=log)
    stand, fehler = None, None
    while True:
        try:
            d = holen(port, stand)
        except (OSError, ValueError, urllib.error.URLError, http.client.HTTPException) as ex:   # saga-raum neu gestartet
            if fehler != type(ex).__name__:
                fehler = type(ex).__name__
                log(f"saga-raum nicht erreichbar ({fehler}) - neuer Versuch alle {FEHLER_PAUSE_S:.0f} s")
            time.sleep(FEHLER_PAUSE_S)
            continue
        if fehler is not None:
            log("saga-raum wieder erreichbar")
            fehler = None
        stand = d["stand"]
        licht.folgen(d)


if __name__ == "__main__":
    sys.exit(main())
