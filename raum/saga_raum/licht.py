"""Bildschirmhelligkeit setzen (User-Dienst saga-raum-licht, Ticket 3054).

Laeuft als Kiosk-Benutzer (wie saga-raum-audio). Holt den Zielwert von saga-raum (GET /api/helligkeit auf 127.0.0.1,
lange Anfrage; Rechnung in saga_raum.helligkeit) und blendet ihn weich ein. Geschrieben wird ueber logind:
org.freedesktop.login1.Session.SetBrightness darf der Besitzer einer Sitzung mit Sitz (seat0) ohne root aufrufen - so
braucht es weder eine udev-Regel noch Schreibrechte auf /sys. Ist brightness fuer diesen Benutzer schon beschreibbar
(eigene udev-Regel des Admins), schreibt saga-raum-licht direkt.

Kennt kein Token. Die Ausgangshelligkeit (vor dem ersten eigenen Schreiben) wird dauerhaft gemerkt (helligkeit-ausgang im
Zustandsordner: $STATE_DIRECTORY der Unit = ~/.local/state/saga-raum, atomar, ohne Symlinks), damit ein Neustart oder
Absturz in gedimmtem Zustand sie nicht verliert. "ziel": null (Automatik aus): einmal zu dieser Helligkeit zurueck
(mindestens "gut lesbar"); die Datei wird erst entfernt, wenn die Rueckkehr wirklich geschrieben ist. Beim Beenden ebenso
(eine laufende Rueckkehr wird sofort abgeschlossen). Fehlt die Datei: max(aktueller Wert, 50 % des Maximums); ist sie
nicht speicherbar: max(Startwert, 50 % des Maximums) - nach einem Absturz waere der Startwert schon gedimmt. Ein
ungueltiger oder fehlender "ziel"-Wert aendert nichts. Schlaegt das Schreiben fehl (z. B. Kiosk-Sitzung noch nicht da),
wird das letzte Ziel alle FEHLER_PAUSE_S erneut gesetzt. Ohne Hintergrundbeleuchtung (/sys/class/backlight leer) endet
der Dienst mit 0."""
import argparse
import http.client
import json
import math
import os
import signal
import stat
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
LESBAR_PROZENT = 30.0             # "aus" stellt nie weniger als das (wie gesehen) her
NOTFALL_ANTEIL = 0.5              # ohne gemerkten Ausgangswert: mindestens die Haelfte des Maximums
STATE_DATEI = "helligkeit-ausgang"
SUCHE_PAUSE_S = 3.0               # logind: nach erfolgloser Sitzungssuche so lange nicht erneut suchen
WEG_S = 120.0                     # saga-raum so lange am Stueck nicht erreichbar: zurueck zur Ausgangshelligkeit
STAND_MAX = 1 << 62               # "stand" aus /api/helligkeit: saga-raum zaehlt bis 2^31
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
    """Prozent "wie gesehen" -> Rohwert (quadratisch). Nie 0 (Bild nie ganz dunkel): Untergrenze max(1, round(1 % von max))."""
    p = max(0.0, min(100.0, float(prozent)))
    untergrenze = max(1, round(max_roh * 0.01))
    return max(untergrenze, min(max_roh, round(max_roh * (p / 100.0) ** 2)))


def state_pfad(umgebung=None):
    """Zustandsdatei: $STATE_DIRECTORY (systemd StateDirectory=saga-raum, in der Sandbox beschreibbar), sonst
    $XDG_STATE_HOME/saga-raum (nur absolut), sonst ~/.local/state/saga-raum."""
    env = os.environ if umgebung is None else umgebung
    sd = (env.get("STATE_DIRECTORY") or "").split(":")[0]
    if os.path.isabs(sd):
        return os.path.join(sd, STATE_DATEI)
    basis = env.get("XDG_STATE_HOME") or ""
    if not os.path.isabs(basis):                        # relativ: laut XDG ungueltig, ignorieren
        basis = os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(basis, "saga-raum", STATE_DATEI)


_O_NF = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)


def ausgang_lesen(pfad, max_roh):
    """Gemerkte Ausgangshelligkeit (Rohwert) oder None (fehlt, unlesbar, Symlink, keine normale Datei, unsinnig)."""
    try:
        fd = os.open(pfad, os.O_RDONLY | os.O_NONBLOCK | _O_NF)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return None
            w = int(os.read(fd, 32).decode("ascii").strip())
        finally:
            os.close(fd)
    except (OSError, ValueError):
        return None
    return min(w, max_roh) if w > 0 else None


def ausgang_schreiben(pfad, wert):
    """Atomar (Temp-Datei O_EXCL|O_NOFOLLOW 0600 + rename im selben, nicht per Symlink erreichten Ordner). -> True bei Erfolg."""
    ordner, name = os.path.split(pfad)
    tmp = f".{name}.{os.getpid()}.{os.urandom(4).hex()}.tmp"
    dfd = None
    try:
        os.makedirs(ordner, mode=0o700, exist_ok=True)
        dfd = os.open(ordner, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | _O_NF)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NF, 0o600, dir_fd=dfd)
        try:
            os.write(fd, str(int(wert)).encode("ascii"))
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, name, src_dir_fd=dfd, dst_dir_fd=dfd)
        return True
    except OSError:
        if dfd is not None:
            try:
                os.unlink(tmp, dir_fd=dfd)
            except OSError:
                pass
        return False
    finally:
        if dfd is not None:
            os.close(dfd)


def _zahl(v):
    """Endliche Zahl als float oder None (bool, Text, NaN, Unendlich, zu gross fuer float wie 10**400)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        f = float(v)
    except (OverflowError, ValueError, TypeError):
        return None
    return f if math.isfinite(f) else None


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

    def __init__(self, name, busctl="busctl", lauf=subprocess.run, uid=None, mono=time.monotonic):
        self.name = name
        self.busctl = busctl
        self.lauf = lauf
        self.uid = os.getuid() if uid is None else uid
        self.mono = mono
        self.sitzung = None                     # zwischengespeichert; neu gesucht nur nach einem Fehler
        self._suche_ab = 0.0                    # nach erfolgloser Suche: vorher nicht erneut (kein ListSessions je Schritt)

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

    def _suchen(self):
        if self.mono() < self._suche_ab:
            raise OSError("keine eigene Sitzung mit Sitz (Kiosk nicht angemeldet?)")
        try:
            self.sitzung = self.sitzung_finden()
        except OSError:
            self._suche_ab = self.mono() + SUCHE_PAUSE_S
            raise
        if self.sitzung is None:
            self._suche_ab = self.mono() + SUCHE_PAUSE_S
            raise OSError("keine eigene Sitzung mit Sitz (Kiosk nicht angemeldet?)")

    def setzen(self, wert):
        for versuch in (0, 1):
            if self.sitzung is None:
                self._suchen()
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
    aktuellen Wert aus - kein Sprung, kein Flackern. Schlaegt ein Schreibschritt fehl (z. B. wegen Linger vor der
    Kiosk-Sitzung gestartet), bricht die Blende ab und setzt das letzte Ziel nach pause_s erneut - bis es klappt oder ein
    neues Ziel kommt (kein busctl-Aufruf je Schritt, kein Warten auf die naechste Stand-Aenderung)."""

    def __init__(self, setzer, max_roh, ist_roh, takt_s=SCHRITTE_S, mono=time.monotonic, log=log, pause_s=FEHLER_PAUSE_S):
        self.setzer = setzer
        self.max_roh = max_roh
        self.roh = ist_roh
        self.ist = prozent(ist_roh, max_roh)
        self.takt_s = takt_s
        self.pause_s = pause_s
        self.mono = mono
        self.log = log
        self._cv = threading.Condition()
        self._auftrag = None                    # (ziel, dauer)
        self._ende = False
        self._fehler_gemeldet = False
        self.fehler = False                     # letzter Schreibversuch gescheitert -> nach pause_s erneut
        self.letztes = None                     # (ziel, dauer) des letzten Auftrags
        self._schloss = threading.Lock()        # ein Schreiber zur Zeit; nach beenden() schreibt die Blende nicht mehr
        self._thread = None
        self.ruhig = threading.Event()          # gesetzt, wenn keine Blende laeuft (Tests)
        self.ruhig.set()

    def ziel(self, p, dauer):
        with self._cv:
            self._auftrag = self.letztes = (max(0.0, min(100.0, float(p))), max(0.0, float(dauer)))
            self.ruhig.clear()
            self._cv.notify_all()

    def starten(self):
        self._thread = threading.Thread(target=self.lauf, name="blende", daemon=True)
        self._thread.start()

    def beenden(self, warten_s=0.0):
        """Blende stoppen (Event) und, wenn ein Thread laeuft, auf sein Ende warten (join mit Timeout)."""
        with self._cv:
            self._ende = True
            self._cv.notify_all()
        t = self._thread
        if warten_s > 0 and t is not None and t is not threading.current_thread():
            t.join(warten_s)

    def sofort(self, r):
        """Rohwert ohne Blende setzen (nach beenden(); sperrt gegen einen noch laufenden Schreibschritt)."""
        with self._schloss:
            if r != self.roh:
                self.setzer.setzen(r)
                self.roh = r
                self.ist = prozent(r, self.max_roh)

    def _schreiben(self, r):
        """-> False bei Schreibfehler (die Blende bricht dann ab und versucht es nach pause_s erneut)."""
        if r == self.roh:
            return True
        with self._schloss:
            if self._ende:
                return True
            try:
                self.setzer.setzen(r)
                self.roh = r
                self.fehler = self._fehler_gemeldet = False
                return True
            except OSError as ex:
                self.fehler = True
                if not self._fehler_gemeldet:
                    self.log(f"Helligkeit nicht setzbar ({ex}) - neuer Versuch alle {self.pause_s:g} s")
                    self._fehler_gemeldet = True
                return False

    def lauf(self):
        while True:
            with self._cv:
                while self._auftrag is None and not self._ende:
                    self.ruhig.set()
                    if self.fehler and self.letztes is not None:
                        if not self._cv.wait(self.pause_s) and self._auftrag is None and not self._ende:
                            self._auftrag = self.letztes            # Schreibfehler: letztes Ziel erneut
                    else:
                        self._cv.wait()
                if self._ende:
                    self.ruhig.set()
                    return
                ziel, dauer = self._auftrag
                self._auftrag = None
                self.ruhig.clear()
            start, t0 = self.ist, self.mono()
            while True:
                f = 1.0 if dauer <= 0 else min(1.0, (self.mono() - t0) / dauer)
                s = f * f * (3 - 2 * f)
                self.ist = start + (ziel - start) * s
                if not self._schreiben(roh(self.ist, self.max_roh)):
                    self.ist = prozent(self.roh, self.max_roh)   # Rest der Blende nicht weiter versuchen (busctl je Schritt)
                    break
                if f >= 1.0:
                    self.fehler = False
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
    if not isinstance(d, dict) or type(d.get("stand")) is not int or not 0 <= d["stand"] < STAND_MAX:
        raise ValueError("unerwartete Antwort")
    return d


class Licht:
    """Verbindet saga-raum (Zielwert) und Blende. folgen() verarbeitet eine Antwort von /api/helligkeit.

    Die Ausgangshelligkeit wird vor dem ersten eigenen Schreiben dauerhaft gemerkt (state_datei). Liegt beim Start schon
    eine Datei, stammt sie von einem Lauf, der nicht aufgeraeumt hat (Absturz, kill -9, Neustart): sie gilt, der aktuelle
    Wert ist dann ein von uns geschriebener. Die Datei verschwindet erst, wenn die Ausgangshelligkeit wieder geschrieben ist
    (Rueckkehr fertig oder sofort() beim Beenden) - ein Ende mitten in der Rueckkehr verliert sie nicht."""

    def __init__(self, blende, start_roh, state_datei=None, log=log):
        self.blende = blende
        self.state = state_datei
        self.log = log
        self.steuert = False
        self.alt = ausgang_lesen(state_datei, blende.max_roh) if state_datei else None   # Rest eines frueheren Laufs
        self.ausgang = self.alt if self.alt is not None else start_roh
        self.gemerkt = self.alt is not None
        self.zurueck = None                     # Rohwert einer laufenden Rueckkehr (Automatik aus), bis sie geschrieben ist

    def _merken(self):
        """Vor dem ersten eigenen Schreiben: Ausgangswert sichern (nie einen selbst geschriebenen)."""
        if self.gemerkt or not self.state:
            return
        self.gemerkt = ausgang_schreiben(self.state, self.ausgang)
        if not self.gemerkt:
            self.log("Ausgangshelligkeit nicht dauerhaft speicherbar - nur im Speicher")

    def wiederherstellen_roh(self):
        """Rohwert fuer "aus"/Ende: gemerkter Wert (mindestens gut lesbar); ohne Datei max(aktuell, 50 % Maximum), war sie
        nicht speicherbar, max(Startwert, 50 % Maximum)."""
        m = self.blende.max_roh
        w = ausgang_lesen(self.state, m) if self.state else None
        if w is None:
            if self.state and self.gemerkt:     # Datei sollte da sein, ist aber weg/unlesbar
                w = max(self.blende.roh, round(m * NOTFALL_ANTEIL))
            elif self.state:                    # 3078: nicht speicherbar - nach einem Absturz waere der Startwert schon
                w = max(self.ausgang, round(m * NOTFALL_ANTEIL))   # gedimmt; ohne Nachweis mindestens die Haelfte
            else:                               # ohne Zustandsdatei (nur Tests): Wert aus dem Start
                w = self.ausgang
        w = max(min(w, m), roh(LESBAR_PROZENT, m))
        return roh(prozent(w, m), m)            # genau der Wert, den die Blende am Ende schreibt

    def _vergessen(self):
        self.gemerkt = False
        self.alt = None
        self.zurueck = None
        self.ausgang = self.blende.roh          # naechster Ausgangswert: die wiederhergestellte Helligkeit
        if self.state:
            try:
                os.unlink(self.state)
            except OSError:
                pass

    def _rueckkehr_pruefen(self):
        """Rueckkehr fertig (Blende ruht, Wert geschrieben)? Dann erst die Datei entfernen."""
        b = self.blende
        if self.zurueck is not None and b.ruhig.is_set() and not b.fehler and b.roh == self.zurueck:
            self._vergessen()

    def aufraeumen(self):
        """Ohne Antwort von saga-raum (Hauptschleife im Fehlerfall): fertige Rueckkehr erkennen, Datei entfernen."""
        self._rueckkehr_pruefen()

    def folgen(self, d):
        self._rueckkehr_pruefen()
        z = d.get("ziel", "fehlt")
        zahl = _zahl(z)
        dauer = _zahl(d.get("dauer"))
        dauer = 2.0 if dauer is None else min(max(dauer, 0.0), 30.0)
        if zahl is not None:
            if not self.steuert:
                self._merken()                  # bei abgebrochener Rueckkehr: Datei noch da, nichts neu schreiben
            self.steuert = True
            self.zurueck = None
            self.blende.ziel(zahl, dauer)
        elif z is None and (self.steuert or (self.alt is not None and self.zurueck is None)):
            self.steuert = False                # Automatik aus: zurueck zur Ausgangshelligkeit, dann Ruhe
            self.zurueck = self.wiederherstellen_roh()
            self.blende.ziel(prozent(self.zurueck, self.blende.max_roh), ZURUECK_S)
        # sonst (fehlender oder ungueltiger Wert): nichts aendern

    def zuruecksetzen(self):
        if self.steuert or self.alt is not None or self.zurueck is not None:
            w = self.zurueck if self.zurueck is not None else self.wiederherstellen_roh()
            self.steuert = False
            self.zurueck = w
            self.blende.beenden(2.0)             # erst die Blende stoppen, dann zuruecksetzen (auch eine laufende Rueckkehr)
            try:
                self.blende.sofort(w)
            except OSError:
                return                           # Datei bleibt: der naechste Start stellt wieder her
            self._vergessen()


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
    licht = Licht(blende, ursprung, state_pfad())
    blende.starten()

    def ende(*_):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)     # kein zweites zuruecksetzen() mitten im ersten (Sperre)
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        licht.zuruecksetzen()
        sys.exit(0)
    signal.signal(signal.SIGTERM, ende)
    signal.signal(signal.SIGINT, ende)
    gemeldet = []

    def einmal(m):                                    # kaputte raum.toml nicht alle 5 s ins Journal
        if m not in gemeldet:
            gemeldet[:] = [m]
            log(m)
    schleife(licht, port_lesen(a.konfig, log=einmal), port_neu=lambda: port_lesen(a.konfig, log=einmal))


def schleife(licht, port, holen=holen, schlafen=time.sleep, runden=None, port_neu=None, mono=time.monotonic):
    """Hauptschleife: lange Anfrage, Antwort an Licht. Kein Fehler beendet sie (sonst Neustart ohne Zuruecksetzen);
    runden nur fuer Tests. Schreibfehler wiederholt die Blende selbst.

    Ist saga-raum WEG_S am Stueck nicht erreichbar (gestoppt, Neustart-Schleife, aeltere Version ohne /api/helligkeit
    = 404, Port geaendert), geht es einmal zurueck zur Ausgangshelligkeit - sonst bliebe das Display z. B. auf dem
    Nachtwert bis in den Tag. Kommt saga-raum zurueck, wird normal weitergesteuert. Bei jedem Fehler wird der Port neu
    gelesen (port_neu), damit eine Aenderung in raum.toml ohne Neustart wirkt."""
    stand, fehler, seit = None, None, None
    while runden is None or runden > 0:
        if runden is not None:
            runden -= 1
        try:
            d = holen(port, stand)
        except (OSError, ValueError, RecursionError, urllib.error.URLError, http.client.HTTPException) as ex:
            jetzt = mono()                            # 404/503 (HTTPError) zaehlen mit
            seit = jetzt if seit is None else seit
            if fehler != type(ex).__name__:           # saga-raum neu gestartet o. ae.
                fehler = type(ex).__name__
                log(f"saga-raum nicht erreichbar ({fehler}) - neuer Versuch alle {FEHLER_PAUSE_S:.0f} s")
            try:
                # 3078: auch nach einem Neustart von saga-raum-licht im gedimmten Zustand (Datei eines frueheren Laufs da,
                # steuert noch False) - sonst bliebe das Display dunkel, solange saga-raum weg ist. folgen() laeuft so nur
                # einmal (danach ist zurueck gesetzt).
                if (licht.steuert or (licht.alt is not None and licht.zurueck is None)) and jetzt - seit >= WEG_S:
                    log(f"saga-raum seit {jetzt - seit:.0f} s nicht erreichbar - zurueck zur Ausgangshelligkeit")
                    licht.folgen({"ziel": None})      # vorhandener Rueckweg (Datei bleibt bis zur Bestaetigung)
                licht.aufraeumen()
            except Exception as ex2:                  # darf nie vorkommen
                log(f"Rueckweg nicht moeglich ({type(ex2).__name__}: {ex2})")
            if port_neu is not None:
                p = port_neu()
                if p != port:
                    log(f"Port {port} -> {p} (raum.toml)")
                    port, stand = p, None
            schlafen(FEHLER_PAUSE_S)
            continue
        seit = None
        if fehler is not None:
            log("saga-raum wieder erreichbar")
            fehler = None
        stand = d["stand"]
        try:
            licht.folgen(d)
        except Exception as ex:                       # darf nie vorkommen; nicht in eine Neustart-Schleife laufen
            log(f"Antwort nicht verarbeitet ({type(ex).__name__}: {ex})")
            schlafen(FEHLER_PAUSE_S)


if __name__ == "__main__":
    sys.exit(main())
