"""Helligkeit des Raumdisplays automatisch anpassen (Ticket 3054): Zielwert ausrechnen.

Aufteilung:
  - saga-raum (dieser Dienst) rechnet den Zielwert aus: Umgebungslicht aus dem iio-Sensor "als" (sysfs, nur lesen),
    ohne brauchbaren Sensor nach der Uhrzeit; dazu Nachtzeit und Min/Max aus /zustand ("helligkeit", je Display in
    Saga einstellbar). Kurz heller bei Aktivierung (Sprachkette nicht in Ruhe, neuer Hinweis wie ein abgelaufener Timer)
    und bei Beruehrung (POST /api/beruehrt von der Oberflaeche).
  - saga-raum-licht (User-Dienst des Kiosk-Benutzers, saga_raum.licht) holt den Zielwert mit GET /api/helligkeit
    (lange Anfrage) und blendet ihn sanft ueber logind ein (Session.SetBrightness darf der Besitzer der Sitzung ohne
    root). saga-raum selbst braucht so keine Schreibrechte auf /sys (ProtectKernelTunables bleibt), es gibt keine
    udev-Regel und keine neue Gruppe.

Werte in Prozent "wie gesehen" (0-100); saga-raum-licht rechnet sie quadratisch in Rohwerte um.

Glaettung: Median der letzten FENSTER Messungen (alle TAKT_S Sekunden, also 30 s) - eine vorbeilaufende Person oder ein
kurzer Schatten aendert nichts. Dazu Hysterese: der Grundwert folgt erst bei HYSTERESE Prozentpunkten Abstand (oder am
Anschlag Min/Max), damit die Helligkeit nicht hin- und herpendelt.

Sensor-Pruefung: Der Sensor zaehlt erst, wenn er in den letzten SENSOR_VERTRAUEN_S einmal Licht gemessen hat (> LUX_LEBT).
Ein Sensor, der immer 0 liefert (Treiber ohne Messwerte), dunkelt das Display so nicht tagsueber ab; dann gilt die Uhrzeit.
Das Vertrauen uebersteht einen Neustart von saga-raum (Ticket 3078): sein Ende (Unix-Zeit) steht in einstellungen.json
("helligkeit_sensor_bis", hoechstens einmal je MERKEN_S geschrieben) - sonst gaelte nach einem Neustart im dunklen Raum
abends die Uhrzeit-Kurve statt Min.

Nachtzeit (nacht_von bis nacht_bis, Uhrzeit der Zeitzone aus /zustand): immer Min - "nachts fast aus", auch bei Licht.
Uhrzeit ohne Sensor: tagsueber Max, in den ABEND_MIN Minuten vor der Nacht von Max auf DAEMMER_ANTEIL abfallend, in den
MORGEN_MIN Minuten nach der Nacht wieder ansteigend.

Aktivierung: BOOST_S Sekunden mindestens BOOST_ANTEIL zwischen Min und Max (hoeher bleibt hoeher). Uebergaenge kommen
mit einer Dauer (DAUER, bei "Bewegung reduzieren" laenger und sanfter: DAUER_RUHIG); saga-raum-licht blendet weich."""
import asyncio
import math
import os
import re
import secrets
import statistics
import time
from collections import deque
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SENSOR_WURZEL = "/sys/bus/iio/devices"
SENSOR_NAME = "als"
TAKT_S = 2.0
FENSTER = 15                     # Median ueber 15 Messungen = 30 s
HYSTERESE = 8.0                  # Prozentpunkte
LUX_DUNKEL, LUX_HELL = 1.0, 400.0
LUX_LEBT = 0.5
SENSOR_VERTRAUEN_S = 36 * 3600
MERKEN_S = 3600.0                # Vertrauen hoechstens so oft dauerhaft merken (einstellungen.json, fsync)
SENSOR_ALT_S = 60.0              # letzte gueltige Messung aelter: Uhrzeit
SUCHEN_S = 60.0                  # fehlenden Sensor so oft neu suchen
BOOST_S = 30.0
BOOST_ANTEIL = 0.6
ABEND_MIN, MORGEN_MIN = 180, 60
DAEMMER_ANTEIL = 0.3
DAUER = {"normal": 4.0, "hoch": 0.4, "runter": 3.0}
DAUER_RUHIG = {"normal": 8.0, "hoch": 1.5, "runter": 6.0}
STANDARD = {"an": False, "min": 10, "max": 100, "nacht_von": "22:00", "nacht_bis": "06:30"}
_UHRZEIT = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])")      # nur mit fullmatch (wie sprache._minuten): kein "22:00\n"


def minuten(hhmm):
    """"HH:MM" -> Minute des Tages, sonst None."""
    m = _UHRZEIT.fullmatch(hhmm) if isinstance(hhmm, str) else None
    return int(m[1]) * 60 + int(m[2]) if m else None


def bereinigen(roh):
    """"helligkeit" aus /zustand (oder einstellungen.json) -> gueltige Werte; fehlt/ungueltig -> Standard (aus)."""
    e = dict(STANDARD)
    if not isinstance(roh, dict):
        return e
    if isinstance(roh.get("an"), bool):
        e["an"] = roh["an"]
    for k in ("min", "max"):
        v = roh.get(k)
        if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 100:
            e[k] = v
    e["min"] = min(e["min"], e["max"])
    for k in ("nacht_von", "nacht_bis"):
        m = minuten(roh.get(k))
        if m is not None:
            e[k] = f"{m // 60:02d}:{m % 60:02d}"          # nur ein sauberer String landet in einstellungen.json
    return e


def in_nacht(m, von, bis):
    """Minute m in der Nachtzeit [von, bis)? Ueber Mitternacht erlaubt; von == bis: keine Nacht."""
    if von == bis:
        return False
    return von <= m < bis if von < bis else (m >= von or m < bis)


def tagesanteil(m, e):
    """Ohne Sensor: Anteil zwischen Min (0) und Max (1) nach der Uhrzeit."""
    von, bis = minuten(e["nacht_von"]), minuten(e["nacht_bis"])
    if in_nacht(m, von, bis):
        return 0.0
    f = 1.0
    if von != bis:
        seit_ende = (m - bis) % 1440
        if seit_ende < MORGEN_MIN:
            f = min(f, DAEMMER_ANTEIL + (1 - DAEMMER_ANTEIL) * seit_ende / MORGEN_MIN)
        bis_nacht = (von - m) % 1440
        if bis_nacht <= ABEND_MIN:
            f = min(f, DAEMMER_ANTEIL + (1 - DAEMMER_ANTEIL) * bis_nacht / ABEND_MIN)
    return f


def lichtanteil(lux):
    """Umgebungslicht -> Anteil 0..1, logarithmisch (1 lx dunkel, 400 lx helle Kueche)."""
    lux = max(float(lux), LUX_DUNKEL)
    return max(0.0, min(1.0, math.log10(lux / LUX_DUNKEL) / math.log10(LUX_HELL / LUX_DUNKEL)))


def _endlich(v):
    """Endliche Zahl als float oder None (bool, Text, NaN, Unendlich, zu gross fuer float wie 10**400 aus
    einstellungen.json) - ein kaputter Wert darf den Start von saga-raum nie verhindern."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        f = float(v)
    except (OverflowError, TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _zahl(pfad, standard=None):
    try:
        with open(pfad) as f:
            return float(f.read().strip())
    except FileNotFoundError:
        if standard is None:
            raise
        return standard


class Sensor:
    """iio-Lichtsensor (name "als") ueber sysfs, nur lesen. Ohne Sensor: lesen() -> None."""

    def __init__(self, wurzel=SENSOR_WURZEL):
        self.wurzel = wurzel
        self.pfad = None
        self._gesucht = None

    def _finden(self):
        try:
            namen = sorted(os.listdir(self.wurzel))
        except OSError:
            return None
        for n in namen:
            p = os.path.join(self.wurzel, n)
            try:
                with open(os.path.join(p, "name")) as f:
                    if f.read().strip() != SENSOR_NAME:
                        continue
            except OSError:
                continue
            if os.path.exists(os.path.join(p, "in_illuminance_input")) or os.path.exists(os.path.join(p, "in_illuminance_raw")):
                return p
        return None

    def lesen(self, mono=None):
        """-> Lux oder None (kein Sensor, Lesefehler). Blockiert kurz (HID-Sensor: ~0,2 s) - im Thread aufrufen."""
        mono = time.monotonic() if mono is None else mono
        if self.pfad is None:
            if self._gesucht is not None and mono - self._gesucht < SUCHEN_S:
                return None
            self._gesucht = mono
            self.pfad = self._finden()
            if self.pfad is None:
                return None
        p = self.pfad
        try:
            if os.path.exists(os.path.join(p, "in_illuminance_input")):
                v = _zahl(os.path.join(p, "in_illuminance_input"))
            else:
                v = (_zahl(os.path.join(p, "in_illuminance_raw")) + _zahl(os.path.join(p, "in_illuminance_offset"), 0.0)) \
                    * _zahl(os.path.join(p, "in_illuminance_scale"), 1.0)
        except (OSError, ValueError):
            self.pfad = None                    # Geraet weg oder kaputt: spaeter neu suchen
            self._gesucht = mono
            return None
        return max(0.0, v) if math.isfinite(v) else None


class Regler:
    """Zielwert der Helligkeit. stand: {stand, ziel (Prozent oder None = nicht steuern), dauer, quelle, lux}."""

    def __init__(self, sensor=None, log=print, uhr=time.time, mono=time.monotonic, vertrauen_bis=None, merken=None):
        self.sensor = sensor if sensor is not None else Sensor()
        self.log = log
        self.uhr = uhr
        self.mono = mono
        self.merken = merken                # merken(unix_zeit): Ende des Sensor-Vertrauens dauerhaft ablegen (3078)
        self.e = dict(STANDARD)
        self.ruhig = False
        self.zeitzone = ""
        self._werte = deque(maxlen=FENSTER)
        self._letzte = None                 # mono der letzten gueltigen Messung
        self._lebt_bis = None               # mono: bis dahin gilt der Sensor als lebendig
        self._gemerkt_bis = None            # zuletzt dauerhaft gemerktes Ende (Unix-Zeit)
        v = _endlich(vertrauen_bis)
        if v is not None:
            rest = v - uhr()
            # weiter in der Zukunft, als je geschrieben wird (Uhr sprang zurueck, von Hand geaendert): verwerfen - dann
            # gilt die Uhrzeit-Kurve, die sichere Seite
            if 0 < rest <= SENSOR_VERTRAUEN_S + MERKEN_S:
                self._lebt_bis = mono() + min(rest, SENSOR_VERTRAUEN_S)
                self._gemerkt_bis = v
        self._boost_bis = 0.0
        self._basis = None                  # Grundwert ohne Aktivierung (mit Hysterese)
        self._quelle = None
        self._ev = None
        self._task = None
        self._ende = False                  # beenden(): wartende lange Anfragen sofort mit None zurueck (kein 25-s-Haenger)
        # zufaelliger Start: ein neu gestarteter Dienst hat nie denselben Stand wie der alte (lange Anfrage kehrt sofort zurueck)
        self.stand = {"stand": secrets.randbelow(1 << 30), "ziel": None, "dauer": 0.0, "quelle": "aus", "lux": None,
                      "boost": False}

    # --- Eingaben ------------------------------------------------------------------------------------------------------
    def einstellen(self, roh, ruhig=False, zeitzone=""):
        e = bereinigen(roh)
        neu = (e, ruhig is True, zeitzone or "")
        if neu == (self.e, self.ruhig, self.zeitzone):
            return
        self.e, self.ruhig, self.zeitzone = neu
        if not e["an"]:
            self._werte.clear()
        self.berechnen(erzwingen=True)

    def messen(self, lux):
        if lux is None:
            return
        m = self.mono()
        self._werte.append(lux)
        self._letzte = m
        if lux > LUX_LEBT:
            if self._lebt_bis is None:
                self.log("saga-raum: Lichtsensor liefert Werte - Helligkeit nach Umgebungslicht")
            self._lebt_bis = m + SENSOR_VERTRAUEN_S
            bis = self.uhr() + SENSOR_VERTRAUEN_S
            if self.merken is not None and (self._gemerkt_bis is None or abs(bis - self._gemerkt_bis) >= MERKEN_S):
                self._gemerkt_bis = bis         # auch bei Fehler: nicht bei jeder Messung erneut versuchen
                try:
                    self.merken(round(bis))
                except OSError as ex:
                    self.log(f"saga-raum: Lichtsensor-Vertrauen nicht gemerkt ({type(ex).__name__})")

    def aktivitaet(self):
        """Aktivierung oder Beruehrung: kurz heller. Billig (wird bei jeder Meldung der Sprachkette gerufen)."""
        m = self.mono()
        war = m < self._boost_bis
        self._boost_bis = m + BOOST_S
        if not war and self.e["an"]:
            self.berechnen()

    # --- Rechnen -------------------------------------------------------------------------------------------------------
    def _minute(self):
        tz = None
        if self.zeitzone:
            try:
                tz = ZoneInfo(self.zeitzone)
            except (ZoneInfoNotFoundError, ValueError, OSError):
                tz = None
        d = datetime.fromtimestamp(self.uhr(), tz)
        return d.hour * 60 + d.minute

    def sensor_gilt(self):
        m = self.mono()
        return (self._lebt_bis is not None and m < self._lebt_bis and self._letzte is not None
                and m - self._letzte <= SENSOR_ALT_S and len(self._werte) > 0)

    def berechnen(self, erzwingen=False):
        """Zielwert neu bestimmen; bei Aenderung neuen Stand melden. -> True, wenn sich der Stand geaendert hat."""
        e = self.e
        alt = self.stand
        lux = None
        if not e["an"]:
            ziel, quelle, dauer = None, "aus", 0.0
            self._basis = None
        else:
            lo, hi = e["min"], e["max"]
            mi = self._minute()
            if in_nacht(mi, minuten(e["nacht_von"]), minuten(e["nacht_bis"])):
                anteil, quelle = 0.0, "nacht"
            elif self.sensor_gilt():
                lux = statistics.median(self._werte)
                anteil, quelle = lichtanteil(lux), "sensor"
            else:
                anteil, quelle = tagesanteil(mi, e), "uhr"
            grund = lo + (hi - lo) * anteil
            if (erzwingen or self._basis is None or quelle != self._quelle or abs(grund - self._basis) >= HYSTERESE
                    or (grund in (lo, hi) and grund != self._basis)):
                self._basis = grund
            self._basis = max(lo, min(hi, self._basis))
            boost = self.mono() < self._boost_bis
            ziel = max(self._basis, lo + (hi - lo) * BOOST_ANTEIL) if boost else self._basis
            ziel = round(ziel, 1)
            d = DAUER_RUHIG if self.ruhig else DAUER
            if alt["ziel"] is not None and boost and ziel > alt["ziel"]:
                dauer = d["hoch"]
            elif alt["ziel"] is not None and alt.get("boost") and not boost:
                dauer = d["runter"]
            else:
                dauer = d["normal"]
            quelle = quelle + ("+aktiv" if boost else "")
        self._quelle = quelle.split("+")[0]
        if not erzwingen and ziel == alt["ziel"] and quelle == alt["quelle"]:
            return False
        self.stand = {"stand": (alt["stand"] + 1) % (1 << 31), "ziel": ziel, "dauer": dauer, "quelle": quelle,
                      "lux": None if lux is None else round(lux, 1), "boost": quelle.endswith("+aktiv")}
        if self._ev is not None:
            self._ev.set()
            self._ev = None
        return True

    async def warten(self, stand, timeout):
        """Lange Anfrage von saga-raum-licht: kehrt zurueck, sobald sich der Stand von `stand` unterscheidet (oder nach timeout).
        None, wenn der Dienst endet (beenden): die Oberflaeche antwortet dann mit 503, saga-raum-licht wertet das als
        Fehler und nicht als "Automatik aus" - ein normaler Neustart von saga-raum blendet nicht zurueck."""
        if self._ende:
            return None
        if self.stand["stand"] != stand:
            return self.stand
        if self._ev is None:
            self._ev = asyncio.Event()
        ev = self._ev
        try:
            await asyncio.wait_for(ev.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass
        return None if self._ende else self.stand

    # --- Lauf ----------------------------------------------------------------------------------------------------------
    def starten(self):
        self._ende = False
        if self._task is None or self._task.done():
            self._task = asyncio.ensure_future(self._lauf())
        return self._task

    async def beenden(self):
        self._ende = True
        if self._ev is not None:                # wartende lange Anfragen sofort beenden (runner.cleanup wartet sonst 25 s)
            self._ev.set()
            self._ev = None
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._task = None

    async def takt(self):
        if self.e["an"]:
            self.messen(await asyncio.to_thread(self.sensor.lesen, self.mono()))
        self.berechnen()

    async def _lauf(self):
        while True:
            try:
                await self.takt()
            except Exception as ex:  # noqa: BLE001 - die Helligkeit darf den Dienst nicht stoppen
                self.log(f"saga-raum: Helligkeit {type(ex).__name__}")
            await asyncio.sleep(TAKT_S)
