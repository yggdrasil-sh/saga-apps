"""Sprachkette in saga-raum (Ticket 2966): Steuerung des Sprach-Rechners, Anfragen an Saga, Timer, Rueckgaengig.

saga-raum haelt das Token und spricht mit Saga; rohes Audio sieht es nicht (Ausnahme: Rueckfall "Spracherkennung ueber
Saga", wenn GET /api/raum/v1/hoeren ihn fuer dieses Display freigibt - dann kommt die Aufnahme als WAV vom Rechner und
geht nur an POST /api/raum/v1/hoeren). Der Rechner (saga_raum.rechner, eigener Dienst ohne Netz) meldet Wake Word,
Pegel und den erkannten Text ueber /run/saga-raum-rechner/steuer.sock.

Ablauf je Aeusserung: text -> POST /sprache {text, sprache, gespraech} -> Karten und Timer uebernehmen, "sagen" an den
Rechner (Piper) -> im Folgemodus (3045, je Display abschaltbar, Standard an) hoert der Rechner nach jeder KI-Antwort
("ki": true in der Antwort; nicht nach Schnellweg und Fehlern) ca. 5 s ohne Wake Word weiter, erst wenn Piper fertig ist;
die naechste Aeusserung geht mit derselben gespraech-ID (gilt beim Server 90 s). Hoechstens FOLGE_MAX Aeusserungen
hintereinander ohne Wake Word. Aelterer Server ohne "ki": wie frueher nur bei weiter_zuhoeren (Frage mit "?").
Wird nach dem Wake Word nichts verstanden, sagt das Display das (3047); im Folgemodus bleibt Stille still.
Fehler von Saga werden ausgesprochen (Feld "sagen" der Antwort oder ein eigener kurzer Satz); die Oberflaeche bleibt bedienbar.

Karte zum Nachlesen (3053): Jede Anfrage an /sprache sagt "kann": ["nachlesen"] (saga_api). Ein Server mit diesem Stand
legt bei Rezepten und Anleitungen eine Karte {art: "nachlesen", ...} in "karten"; sie steht als eigene Ansicht ueber dem
Ruhezustand (auch offline), bis jemand "Schliessen" tippt, spaetestens bis zum Beginn der Nacht (nacht_von aus /zustand
"helligkeit", sonst NACHT_STANDARD; kommt sie nachts, bis zum Morgen) und hoechstens NACHLESEN_MAX_S. Eine neue Karte
ersetzt die alte. Zuhoeren, Denken und andere Antworten liegen darueber, die Karte bleibt dahinter. Gesperrt, entkoppelt
oder Sprache aus: Karte weg. Aeltere Server kennen "kann" nicht und antworten wie bisher.

Ducking (3051): Beim Wake Word und beim Antippen des Mikros (Ereignis "wach"/"zuhoeren") meldet saga-raum POST /ducking {an: true}
an Saga, waehrend Zuhoeren, Denken und Antwort alle DUCK_ERNEUERN_S erneut, und nach dem Ende der Antwort bzw. beim Wechsel in den
Ruhezustand {an: false} (DUCK_AUS_S verzoegert, damit das Folge-Zuhoeren nicht hin und her schaltet). Saga stellt den spielenden
Player im Raum leiser und danach zurueck (nur, wenn niemand selbst gedreht hat) und bricht nach 45 s ohne Erneuerung von selbst
ab. Gemeldet wird nur, wenn /zustand Player fuer dieses Display liefert und "ducking" nicht aus ist; die Meldung blockiert den
Wake-Word-Weg nie (eigene Aufgabe, 3 s Frist, Fehler nur als Typ ins Journal).

Cloud-Stimme (3172, je Display in Saga, Standard lokal): Meldet /zustand (nur mit ?kann=stimme) anbieter "elevenlabs",
bekommt "sagen" fuer eine echte Antwort von Saga {"stimme": "cloud", "raten": [...]} - nicht fuer eigene Saetze
(Fehler, "nicht verstanden", Timer): die kommen ohne Netz und ohne Wartezeit lokal. Der Rechner fordert dann je Satz
{"ev": "stimme_hol", "id", "n", "text", "rate"} an; die Kette ruft POST /api/raum/v1/stimme und reicht das PCM als
S-Rahmen weiter, zuletzt {"cmd": "stimme_ende", "id", "n", "ok", "grund"}. {"ev": "stimme_stopp", "id"} (Rueckfall,
Abbruch) und eine neue Antwort brechen laufende Abrufe ab (Verbindung zu, Saga stoppt den Anbieter). Ob und wann auf
die lokale Stimme gewechselt wird, entscheidet der Rechner (1,5 s bis zum ersten Ton). Im Journal nur Gruende.

Mikrofon aus (3193): Haelt man den Mikrofon-Knopf 3 s (oder schaltet es im Menue aus), ist die Sprachkette "stumm": aktiv()
ist False, der Rechner bekommt {"cmd": "einstellen", "aktiv": false} und schliesst die Aufnahme des Helfers (arecord endet,
kein Audio, keine Wake-Word-Auswertung, kein Pegel). Zuhoeren per Tipp antwortet 409. Der Zustand liegt in einstellungen.json
des Dienstes (mikro_aus) und gilt nach einem Neustart sofort, bevor der Rechner verbunden ist. Timer klingeln weiter (der
Rechner spricht auch inaktiv), die Karte zum Nachlesen bleibt. Wieder ein: aktiv wie vorher, das Wake Word laeuft wieder.

Datenschutz: Text und Audio nur im Arbeitsspeicher, im Journal nur Zahlen (Antwortzeit) und Fehlertypen. Der erkannte
Text steht kurz in der Oberflaeche (WebSocket auf 127.0.0.1) und wird beim Schliessen der Antwort verworfen. Die Karte zum
Nachlesen liegt nur im Arbeitsspeicher (nach einem Neustart ist sie weg)."""
import asyncio
import re
import secrets
import time
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from saga_raum import rahmen
from saga_raum.saga_api import Entkoppelt, Gesperrt, NichtAngemeldet, Offline, SagaFehler, StimmeFehler

STEUER = "/run/saga-raum-rechner/steuer.sock"
SPRACHEN = ("de", "en", "es", "ru", "th")
TEXT_MAX = 500                    # Server: hoechstens 500 Zeichen
SAGEN_MAX = 600
STIMME_TEXT_MAX = 600             # 3172: Server nimmt hoechstens 600 Zeichen je Satzstueck
STIMME_LOG = {"cloud": "ElevenLabs"}   # Quelle des ersten Tons in der Logzeile (3172)
GESPRAECH_S = 85.0                # Server haelt den Verlauf 90 s ab letzter Nutzung
HOEREN_PRUEFEN_S = 600.0          # Freigabe des Rueckfalls so oft neu fragen
TIMER_MAX = 10
TIMER_MAX_S = 24 * 3600
ANTWORT_ZEIGEN_S = 8.0            # Antwort nach dem Sprechen noch so lange zeigen
ANTWORT_UNDO_S = 20.0             # ... mit Rueckgaengig-Knopf laenger
ANTWORT_TEXT_S = 30.0             # ... nur als Text (keine Stimme fuer die Sprache, 3022) - zum Lesen
KARTEN_MAX = 6
FOLGE_MAX = 5                     # so viele Aeusserungen hintereinander ohne Wake Word, dann wieder Wake Word (3045)
NICHT_ZEIGEN_S = 5.0              # "nicht verstanden" nur anzeigen (keine Stimme)
DUCK_ERNEUERN_S = 15.0            # Ducking (3051): Saga stellt nach 45 s ohne Meldung selbst zurueck - waehrend es laeuft erneuern wir alle 15 s
DUCKING_ENDE_S = 4.0              # beim Beenden des Dienstes: so lange auf die Ende-Meldung warten
DUCK_AUS_S = 1.5                  # ... und melden das Ende leicht verzoegert: im Folgemodus kommt gleich das naechste Zuhoeren
ANTWORT_KARTE_S = 1.0             # Antwort mit Karte zum Nachlesen: die Karte ist die Anzeige (3053)
# Karte zum Nachlesen (3053): Grenzen wie der Server (saga/raum_ki.py NACHLESEN_*), Ablauf spaetestens zur Nacht
NL_TITEL_MAX, NL_ZEILE_MAX, NL_ZUTATEN_MAX = 120, 300, 40
NL_SCHRITTE_MAX, NL_SCHRITT_MAX, NL_HINWEIS_MAX = 30, 600, 400
WACHWORT_KENNUNG = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*")   # 3188: Kennungen der Wake-Word-Modelle des Rechners
WACHWOERTER_MAX = 20
NL_TEXTE = {"zutaten": "Zutaten", "schritte": "Zubereitung", "schliessen": "Schließen"}
NL_TEXTE_ANLEITUNG = {"zutaten": "Material", "schritte": "Schritte"}
NACHT_STANDARD = ("22:00", "06:30")   # wie die Standard-Nachtzeit der Helligkeit (3054)
NACHLESEN_MAX_S = 16 * 3600
_UHRZEIT = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])")

TEXTE = {
    "offline": "Ich erreiche Saga gerade nicht. Bitte versuch es gleich noch einmal.",
    "gesperrt": "Dieses Display ist gerade gesperrt.",
    "fehler": "Das hat gerade nicht geklappt. Bitte versuch es gleich noch einmal.",
    "stt": "Ich kann gerade keine Sprache erkennen.",
    "leer": "Das habe ich leider nicht verstanden.",
    "zu_viele": "Zu viele Anfragen – bitte kurz warten.",
}
# 3047: nach dem Wake Word nichts erkannt - kurz in der Sprache des Displays (Stimme nur, wenn es eine fuer die Sprache gibt)
NICHT_VERSTANDEN = {
    "de": "Ich hab dich nicht verstanden.",
    "en": "Sorry, I didn't catch that.",
    "es": "No te he entendido.",
    "ru": "Не удалось тебя понять.",
    "th": "ฟังไม่เข้าใจ",
}
# Fehlt die Stimme fuer die Sprache der Antwort (Bugs-DB 3022): diese Ansage spricht die deutsche Stimme, die Antwort
# steht nur als Text auf dem Display. Die deutsche Stimme liest nie Text einer anderen Sprache.
SPRACH_NAMEN = {"de": "Deutsch", "en": "Englisch", "es": "Spanisch", "ru": "Russisch", "th": "Thai"}
OHNE_STIMME = "Für {name} habe ich noch keine Stimme – die Antwort steht auf dem Display."
MIKRO_GRUENDE = {
    "aus": "Sprachsteuerung ausgeschaltet",
    "kein_rechner": "Sprachdienst nicht verbunden",
    "laden": "Sprachmodelle werden geladen",
    "kein_helfer": "Kein Audio-Helfer",
    "inaktiv": "Mikrofon aus",
    "stumm": "am Display ausgeschaltet",
}
TEXT_STUMM = "Mikrofon ist aus – zum Einschalten 3 Sekunden halten."


def _s(v, n):
    return " ".join(v.split())[:n] if isinstance(v, str) else ""


def _name_passt_zur_stimme(name):
    """Timer-Name darf die deutsche Stimme nur lesen, wenn er in lateinischer Schrift steht (kein Thai, Kyrillisch, ...):
    sonst liest sie Zeichen, die sie nicht kennt (3029). Der Name steht immer auch als Text auf dem Display."""
    for ch in name:
        if ch.isalpha() and not unicodedata.name(ch, "").startswith("LATIN"):
            return False
    return True


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 63 else None


def _minuten(v):
    m = _UHRZEIT.fullmatch(v) if isinstance(v, str) else None
    return int(m[1]) * 60 + int(m[2]) if m else None


def nachlesen_bis(jetzt, zustand):
    """3053: Bis wann eine jetzt gezeigte Karte zum Nachlesen hoechstens stehen bleibt: Beginn der naechsten Nacht (Uhrzeit
    der Zeitzone aus /zustand); kommt sie in der Nacht, deren Ende am Morgen. Nachtzeit aus /zustand "helligkeit" (3054),
    sonst NACHT_STANDARD; von == bis (keine Nacht): NACHLESEN_MAX_S. Nie laenger als NACHLESEN_MAX_S."""
    z = zustand if isinstance(zustand, dict) else {}
    h = z.get("helligkeit") if isinstance(z.get("helligkeit"), dict) else {}
    von, bis = _minuten(h.get("nacht_von")), _minuten(h.get("nacht_bis"))
    if von is None or bis is None:
        von, bis = _minuten(NACHT_STANDARD[0]), _minuten(NACHT_STANDARD[1])
    grenze = jetzt + NACHLESEN_MAX_S
    if von == bis:
        return grenze
    tz = None
    if z.get("zeitzone"):
        try:
            tz = ZoneInfo(z["zeitzone"])
        except (ZoneInfoNotFoundError, ValueError, OSError):
            tz = None
    d = datetime.fromtimestamp(jetzt, tz) if tz else datetime.fromtimestamp(jetzt).astimezone()
    m = d.hour * 60 + d.minute
    nacht = von <= m < bis if von < bis else (m >= von or m < bis)
    ziel_min = bis if nacht else von
    ziel = d.replace(hour=ziel_min // 60, minute=ziel_min % 60, second=0, microsecond=0)
    if ziel <= d:
        ziel += timedelta(days=1)            # Wanduhr-Rechnung in der Zeitzone (Sommerzeit stimmt)
    return min(ziel.timestamp(), grenze)


def _zeilen(v, n, laenge):
    return [x for x in (_s(e, laenge) for e in (v if isinstance(v, list) else [])[:n * 2]) if x][:n]


def nachlesen_karte(roh, sprache, jetzt, zustand):
    """Letzte gueltige Karte {art: "nachlesen"} aus "karten" -> Karte fuer die Oberflaeche (Laengen begrenzt, Beschriftungen
    mit deutschem Rueckfall, id, lang, bis) oder None."""
    k = next((x for x in reversed(roh if isinstance(roh, list) else [])
              if isinstance(x, dict) and x.get("art") == "nachlesen"), None)
    if k is None:
        return None
    rezept = k.get("rezept") is not False
    zutaten = _zeilen(k.get("zutaten"), NL_ZUTATEN_MAX, NL_ZEILE_MAX)
    schritte = _zeilen(k.get("schritte"), NL_SCHRITTE_MAX, NL_SCHRITT_MAX)
    hinweis = _s(k.get("hinweis"), NL_HINWEIS_MAX)
    titel = _s(k.get("titel"), NL_TITEL_MAX)
    if not (zutaten or schritte or hinweis):
        return None
    roh_t = k.get("texte") if isinstance(k.get("texte"), dict) else {}
    std = dict(NL_TEXTE, **({} if rezept else NL_TEXTE_ANLEITUNG))
    texte = {n: _s(roh_t.get(n), 40) or v for n, v in std.items()}
    return {"id": secrets.token_urlsafe(6), "titel": titel, "zutaten": zutaten, "schritte": schritte, "hinweis": hinweis,
            "texte": texte, "lang": sprache if sprache in SPRACHEN else "de", "bis": round(nachlesen_bis(jetzt, zustand), 1)}


class Sprachkette:
    def __init__(self, dienst, pfad=STEUER, sprache="de", an=True, log=print, stumm=False):
        self.d = dienst
        self.pfad = pfad
        self.sprache = sprache if sprache in SPRACHEN else "de"
        self.sprache_konfig = self.sprache   # [sprache] sprache aus raum.toml: Rueckfall, solange Saga keine liefert
        self.an = an
        self.stumm = stumm is True       # 3193: Mikrofon am Display ausgeschaltet (einstellungen.json "mikro_aus")
        self.log = log
        self.rechner = None              # letzter Status des Rechners
        self.phase = "ruhe"              # ruhe | hoert | denkt | antwort
        self.folge = False
        self.folge_s = 0.0               # Dauer des Zuhoerens ohne Wake Word (Ring), 0 = nicht im Folgemodus
        self.folge_seit = 0.0            # Beginn dieses Zuhoerens (Unix-Zeit, fuer den Ring)
        self.stimme = False              # im Folgemodus: es wird schon gesprochen (Ring ausblenden)
        self.folgemodus = True           # aus /zustand (je Display); fehlt es (aelterer Server): an
        self._ww_gemeldet = ""           # 3188: zuletzt an Saga gemeldetes aktives Modell
        self.wachwort_wunsch = None      # 3188: wake_word aus /zustand; None = fehlt (aelterer Server), Rechner bleibt beim Standard
        self._aufn_folge = False         # laeuft/lief die Aufnahme ohne Wake Word?
        self._kette = 0                  # Aeusserungen hintereinander ohne Wake Word
        self.pegel = 0.0
        self.erkannt = ""
        self.sagen = ""
        self.sagen_sprache = "de"        # Sprache von sagen (Oberflaeche: lang-Attribut)
        self.nur_text = False            # Antwort nur als Text (keine Stimme fuer ihre Sprache)
        self.karten = []
        self.nachlesen = None            # Karte zum Nachlesen (3053), bleibt ueber alle Phasen stehen
        self.karte_antwort = False       # die aktuelle Antwort hat diese Karte gebracht (Oberflaeche zeigt dann die Karte)
        self.bis = 0.0                   # Antwort zeigen bis
        self.gespraech = None
        self.gespraech_bis = 0.0
        self.rueckfall = False
        self._hoeren_naechste = 0.0
        self._hoeren_gesehen = None      # Freigabe laut /zustand (3046): None = Server liefert sie nicht, sonst bool
        self._w = None                   # StreamWriter zum Rechner
        self._gesendet = None            # zuletzt gesendete Einstellung
        self._task = None
        self._arbeit = None              # laufende Anfrage an Saga
        self._mess = {}
        self._duck_wunsch = False        # Ducking (3051): soll Saga den Player gerade leiser halten?
        self._duck_task = None
        self._duck_ev = None
        self._duck_aus = None            # geplantes Ende (call_later)
        self.duck_erneuern_s = DUCK_ERNEUERN_S
        self.duck_aus_s = DUCK_AUS_S
        self.duck_meldungen = []         # Tests: gesendete an/aus-Werte
        self.lokales_ducking = None      # Schritt 3 (Wiedergabe auf dem Display selbst): fn(an: bool), gerufen wenn das Ducking beginnt/endet
        self.messungen = []              # letzte Zeiten Satzende -> erster Ton (Zahlen, fuer Tests und Journal)
        self.synth_messungen = []        # davon die Synthese des ersten Satzes (3050)
        self._stimme_tasks = {}          # 3172: (id, n) -> laufender Abruf der Cloud-Stimme
        self.stimme_gruende = []         # Tests: Rueckfall-Gruende der Abrufe

    # --- Oberflaeche ---------------------------------------------------------------------------------------------------
    def mikro(self):
        if not self.an:
            return "aus", "aus"
        if self.stumm:
            return "aus", "stumm"
        r = self.rechner
        if self._w is None or r is None:
            return "aus", "kein_rechner"
        if not r.get("helfer"):
            return "aus", "kein_helfer"
        if r.get("laden"):
            return "aus", "laden"
        if not r.get("mikro"):
            return "aus", "inaktiv"
        return ("hoert" if self.phase == "hoert" else "bereit"), ""

    def schnappschuss(self):
        m, grund = self.mikro()
        r = self.rechner or {}
        return {"mikro": m, "grund": grund, "grund_text": MIKRO_GRUENDE.get(grund, ""), "wachwort": bool(r.get("wach")),
                "phase": self.phase, "folge": self.folge, "folge_s": self.folge_s, "folge_seit": self.folge_seit,
                "stimme": self.stimme, "pegel": self.pegel, "erkannt": self.erkannt, "sagen": self.sagen,
                "sagen_sprache": self.sagen_sprache, "nur_text": self.nur_text, "karten": self.karten, "bis": self.bis,
                "nachlesen": self.nachlesen, "karte_antwort": self.karte_antwort, "stumm": self.stumm}

    def _phase(self, p, **kw):
        self.phase = p
        if p == "ruhe":
            self._duck_soll(False)
        self.karte_antwort = kw.pop("karte_antwort", False)
        if not (p == "hoert" and kw.get("folge")):
            self.folge_s, self.stimme = 0.0, False
        for k, v in kw.items():
            setattr(self, k, v)
        self.d.melden()

    # --- Rechner ---------------------------------------------------------------------------------------------------------
    def starten(self):
        if self.an and (self._task is None or self._task.done()):
            self._task = asyncio.ensure_future(self._lauf())
        return self._task

    async def beenden(self):
        if self._duck_wunsch:
            self._lokal_duck(False)
        self._duck_wunsch = False
        if self._duck_aus is not None:
            self._duck_aus.cancel()
        if self._duck_task is not None and not self._duck_task.done():     # Ende melden, damit der Player nicht leise bleibt
            if self._duck_ev is not None:
                self._duck_ev.set()
            try:
                await asyncio.wait_for(self._duck_task, DUCKING_ENDE_S)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):  # noqa: BLE001 - Saga stellt nach 45 s ohnehin selbst zurueck
                pass
        self._stimme_abbrechen()
        for t in (self._task, self._arbeit):
            if t is not None:
                t.cancel()
                try:
                    await t
                except (asyncio.CancelledError, Exception):  # noqa: BLE001
                    pass
        self._task = self._arbeit = None
        if self._w is not None:
            self._w.close()
            self._w = None

    def senden(self, d):
        w = self._w
        if w is None:
            return False
        try:
            w.write(rahmen.json_packen(d))
            return True
        except (OSError, RuntimeError):
            return False

    def _bereit(self):
        """Sprache an, gekoppelt, nicht gesperrt - unabhaengig vom Mikrofon-Schalter am Display."""
        d = self.d
        return bool(self.an and d.phase == "betrieb" and d.sperre is None and d._tok)

    def aktiv(self):
        """Darf der Rechner zuhoeren (Mikrofon offen, Wake Word)? Nie, wenn das Mikrofon am Display aus ist (3193)."""
        return self._bereit() and not self.stumm

    def stumm_setzen(self, aus):
        """3193: Mikrofon am Display aus/an. Aus beendet ein laufendes Zuhoeren/Gespraech sofort; lage() (ueber melden)
        schickt dem Rechner aktiv=false, der die Aufnahme des Helfers schliesst."""
        aus = aus is True
        if aus != self.stumm:
            self.stumm = aus
            self.log("saga-raum: Mikrofon am Display " + ("ausgeschaltet" if aus else "eingeschaltet"))
            if aus:
                if self._arbeit is not None and not self._arbeit.done():
                    self._arbeit.cancel()
                self._stimme_abbrechen()
                if self.phase != "ruhe":
                    self.senden({"cmd": "abbrechen"})
                    self._phase("ruhe", folge=False, erkannt="", sagen="", karten=[], bis=0.0)
        self.d.melden()

    def stimme_da(self, sprache):
        return sprache in ((self.rechner or {}).get("stimmen") or [])

    def server_sprache(self, v):
        """Wirksame Sprache aus /zustand (Bugs-DB 3018). Fehlt sie (aelterer Server) oder ist sie unbekannt, gilt die
        raum.toml; ohne Antwort (offline, gesperrt) bleibt die zuletzt gemeldete. Wechsel -> Rechner (einstellen),
        laufendes Gespraech beenden (Verlauf in der alten Sprache)."""
        neu = v if v in SPRACHEN else self.sprache_konfig
        if neu == self.sprache:
            return
        self.log(f"saga-raum: Sprache {self.sprache} -> {neu}" + ("" if v in SPRACHEN else " (raum.toml)"))
        self.sprache = neu
        self.gespraech = None
        if self.phase == "antwort":
            # 3050: eine laufende Sprachausgabe in der alten Sprache sofort beenden. Eine Anfrage, die noch laeuft ("denkt"),
            # bleibt (3018: ihre Antwort kommt in ihrer eigenen Sprache)
            self.senden({"cmd": "abbrechen"})
            self._phase("ruhe", folge=False, erkannt="", sagen="", karten=[], bis=0.0)
        self.lage()

    def server_folgemodus(self, v):
        """Folgemodus aus /zustand (3045): bool; fehlt er (aelterer Server) oder ist er unbrauchbar, gilt "an"."""
        self.folgemodus = v if isinstance(v, bool) else True

    def server_wachwort(self, v):
        """3188: Aktivierungswort aus /zustand (wake_word, Text; "" = Standard). Der Rechner sucht dazu ein Modell und bleibt
        sonst beim Standard (Warnung in seinem Journal). Fehlt das Feld (aelterer Server): nichts an den Rechner."""
        neu = v if isinstance(v, str) else None
        if neu != self.wachwort_wunsch:
            self.wachwort_wunsch = neu
            self.lage()

    def wachwoerter(self):
        """3188: vom Rechner gemeldete Modelle -> [{id, name}] fuer Saga (hallo), dazu die Kennung des aktiven; None, solange
        der Rechner nichts gemeldet hat (aelterer Rechner oder noch nicht verbunden)."""
        r = self.rechner or {}
        ids = r.get("wachwoerter")
        if not ids:
            return None
        return {"wachwoerter": [{"id": i, "name": " ".join(w.capitalize() for w in i.split("_"))} for i in ids],
                "wachwort": r.get("wachwort") or ""}

    def server_hoeren(self, v):
        """Freigabe der Spracherkennung ueber Saga aus /zustand (3046). False: sofort aus, kein Upload mehr (Nutzer hat die
        Freigabe zurueckgenommen). True: erst beim Wechsel einmal GET /hoeren (Formate, Gegenprobe), danach keine
        Anfrage mehr. Fehlt das Feld (aelterer Server): altes Verhalten, GET /hoeren alle HOEREN_PRUEFEN_S."""
        if not isinstance(v, bool):
            self._hoeren_gesehen = None
            return
        if v is False:
            self._hoeren_gesehen = False
            self._rueckfall_setzen(False)
        elif self._hoeren_gesehen is not True and self.aktiv():
            self._hoeren_gesehen = True
            self._hoeren_naechste = time.monotonic() + HOEREN_PRUEFEN_S
            asyncio.ensure_future(self._hoeren_pruefen())

    def lage(self):
        """Nach jeder Aenderung im Dienst: Einstellung an den Rechner, wenn sie sich geaendert hat."""
        e = {"cmd": "einstellen", "aktiv": self.aktiv(), "sprache": self.sprache, "rueckfall": self.rueckfall}
        if self.wachwort_wunsch is not None:
            e["wachwort"] = self.wachwort_wunsch          # 3188
        if not self._bereit() and self.nachlesen is not None:
            self.nachlesen = None            # 3053: gesperrt, entkoppelt, Sprache aus - die Karte verschwindet
        if self._w is not None and e != self._gesendet and self.senden(e):
            self._gesendet = e
            if not e["aktiv"] and self.phase != "ruhe":
                self.phase, self.folge, self.folge_s = "ruhe", False, 0.0
                self._duck_soll(False)

    async def _lauf(self):
        pause = 1.0
        gemeldet = False
        uhr = asyncio.ensure_future(self._uhr())
        try:
            while True:
                try:
                    reader, self._w = await asyncio.open_unix_connection(self.pfad)
                except OSError as ex:
                    if not gemeldet:
                        self.log(f"saga-raum: Sprachdienst nicht erreichbar ({type(ex).__name__}) - Mikrofon aus")
                        gemeldet = True
                    await asyncio.sleep(pause)
                    pause = min(30.0, pause * 2)
                    continue
                self.log("saga-raum: Sprachdienst verbunden")
                gemeldet, pause = False, 1.0
                self._gesendet = None
                self.lage()
                try:
                    await self._lesen(reader)
                except (EOFError, OSError, rahmen.ProtokollFehler) as ex:
                    if not isinstance(ex, EOFError):
                        self.log(f"saga-raum: Sprachdienst getrennt ({type(ex).__name__})")
                finally:
                    w, self._w = self._w, None
                    if w is not None:
                        w.close()
                    self._stimme_abbrechen()
                    self.rechner = None
                    self._phase("ruhe", folge=False)
                await asyncio.sleep(1.0)
        finally:
            uhr.cancel()

    async def _lesen(self, reader):
        while True:
            art, b = await rahmen.lesen_async(reader)
            if art != b"J":
                raise rahmen.ProtokollFehler("Art")
            d = rahmen.json_lesen(b)
            if d.get("ev") == "aufnahme":                  # Rueckfall: als naechstes kommt die WAV
                art2, wav = await rahmen.lesen_async(reader)
                if art2 != b"W":
                    raise rahmen.ProtokollFehler("Art")
                if self.phase == "ruhe":                   # "Schliessen" waehrend der Erkennung: nichts mehr daraus machen
                    self.senden({"cmd": "verwerfen"})
                    continue
                self._starte(self._rueckfall(wav, d))
                continue
            try:
                self.ereignis(d)
            except Exception as ex:  # noqa: BLE001 - unsinnige Werte vom Rechner duerfen die Kette nicht beenden
                self.log(f"saga-raum: Ereignis des Sprachdienstes verworfen ({type(ex).__name__})")

    def _starte(self, coro):
        if self._arbeit is not None and not self._arbeit.done():
            self._arbeit.cancel()
        self._arbeit = asyncio.ensure_future(coro)

    def ereignis(self, d):
        ev = d.get("ev")
        if ev == "status":
            vorher = (self.rechner or {}).get("wachwoerter")
            self.rechner = {k: d.get(k) for k in ("helfer", "mikro", "laden", "wach", "stt", "stimmen", "zustand")}
            if not isinstance(self.rechner.get("stimmen"), list):
                self.rechner["stimmen"] = []
            # 3188: Wake-Word-Modelle des Rechners (nur saubere Kennungen); aendert sich die Liste, meldet saga-raum sie Saga
            ww = d.get("wachwoerter") if isinstance(d.get("wachwoerter"), list) else []
            self.rechner["wachwoerter"] = sorted({w for w in ww if isinstance(w, str) and len(w) <= 40
                                                  and WACHWORT_KENNUNG.fullmatch(w)})[:WACHWOERTER_MAX]
            a = d.get("wachwort")
            self.rechner["wachwort"] = a if isinstance(a, str) and a in self.rechner["wachwoerter"] else ""
            if self.rechner["wachwoerter"] != (vorher or []) or (self.rechner["wachwort"] != self._ww_gemeldet and self.rechner["wachwoerter"]):
                self._ww_gemeldet = self.rechner["wachwort"]
                neu_melden = getattr(self.d, "wachwoerter_geaendert", None)
                if neu_melden is not None:
                    neu_melden()
            self.d.melden()
        elif ev in ("wach", "zuhoeren"):
            if self.stumm:                     # 3193: Nachzuegler des Rechners nach dem Ausschalten - kein Zuhoeren, kein Text
                return
            self._duck_soll(True)
            folge = ev == "zuhoeren" and d.get("folge") is True
            self._aufn_folge = folge
            if not folge:
                self._kette = 0
                self._phase("hoert", folge=False, pegel=0.0, erkannt="", sagen="", karten=[], bis=0.0, nur_text=False)
            else:
                fs = d.get("frist_s")
                fs = float(fs) if isinstance(fs, (int, float)) and not isinstance(fs, bool) and 0 < fs <= 30 else 0.0
                self._phase("hoert", folge=True, pegel=0.0, erkannt="", bis=0.0, folge_s=fs, folge_seit=time.time())
        elif ev == "pegel":
            v = d.get("v")
            if self.phase == "hoert" and isinstance(v, (int, float)):
                self.pegel = max(0.0, min(1.0, float(v)))
                if self.folge and d.get("stimme") is True:
                    self.stimme = True
                self.d.melden()
        elif ev == "erkenne":
            if self.phase == "hoert":
                self._phase("denkt")
        elif ev == "leer":
            # 3047: nach Wake Word (oder Antippen) nichts gehoert -> kurz sagen; nicht im Folgemodus (Stille ist dort normal)
            # und nicht, wenn die Aufnahme schon beendet/abgebrochen ist (phase ist dann nicht mehr "hoert")
            sagen = self.phase == "hoert" and not self._aufn_folge
            self._phase("ruhe", folge=False, erkannt="", sagen="", karten=[])
            if sagen:
                self._starte(self._nicht_verstanden())
        elif ev == "text" and self.phase == "ruhe":
            pass                                           # "Schliessen" waehrend der Erkennung: Text verwerfen, nichts senden
        elif ev == "text":
            text = _s(d.get("text"), TEXT_MAX)
            alt = self._mess
            self._mess = {k: d.get(k) if d.get(k) is not None else alt.get(k) for k in ("t_satzende", "stt_s", "stille_s")}
            if not text and self._aufn_folge:                  # Folgemodus: nichts erkannt (Rauschen) -> still zurueck (3045)
                self.senden({"cmd": "abbrechen"})
                self._phase("ruhe", folge=False, erkannt="", sagen="", karten=[])
            elif not text and d.get("fehler") == "stt":
                self._starte(self._lokal_sagen(TEXTE["stt"]))
            elif not text:
                self._starte(self._nicht_verstanden())
            else:
                self._starte(self._antworten(text))
        elif ev == "spricht":
            self._messen(d.get("t_start"), d.get("synth_s"), d.get("synth_quelle"), d.get("rueckfall"))
        elif ev == "stimme_hol":
            self._stimme_hol(d)
        elif ev == "stimme_stopp":
            self._stimme_abbrechen(d.get("id"))
        elif ev == "gesprochen":
            if self.phase == "antwort":
                self._duck_soll(False)
                undo = any(k.get("undo") for k in self.karten)
                self.bis = time.time() + (ANTWORT_KARTE_S if self.karte_antwort and not undo else
                                          max(ANTWORT_TEXT_S if self.nur_text else 0.0, ANTWORT_UNDO_S if undo else ANTWORT_ZEIGEN_S))
                self.d.melden()

    def _messen(self, t_start, synth_s=None, quelle=None, rueckfall=None):
        """Zeit vom Satzende bis zum ersten Ton (3050: Wiedergabe satzweise, der erste Satz kommt sofort); synth_s = davon
        die Synthese des ersten Satzes im Rechner, quelle/rueckfall (3172) woher dieser kam: "(ElevenLabs)",
        "(lokal, Rueckfall: zeit)" oder - rein lokal - ohne Zusatz."""
        m, self._mess = self._mess, {}
        t0, ts = m.get("t_satzende"), t_start
        if not isinstance(t0, (int, float)) or not isinstance(ts, (int, float)) or ts < t0:
            return
        gesamt = ts - t0
        teile = [("Stille", m.get("stille_s")), ("Erkennung", m.get("stt_s")), ("Saga", m.get("saga_s"))]
        rest = gesamt - sum(v for _, v in teile if isinstance(v, (int, float)))
        self.messungen = (self.messungen + [round(gesamt, 3)])[-20:]
        txt = ", ".join(f"{n} {v:.2f} s" for n, v in teile if isinstance(v, (int, float)))
        if isinstance(synth_s, (int, float)) and not isinstance(synth_s, bool) and 0 <= synth_s < 600:
            self.synth_messungen = (self.synth_messungen + [round(float(synth_s), 3)])[-20:]
            ausgabe = f"Ausgabe {rest:.2f} s, davon Synthese des ersten Satzes {synth_s:.2f} s"
            if quelle in STIMME_LOG:
                ausgabe += f" ({STIMME_LOG[quelle]})"
            elif isinstance(rueckfall, str) and re.fullmatch(r"[a-z_]{1,20}", rueckfall):
                ausgabe += f" (lokal, Rueckfall: {rueckfall})"
        else:
            ausgabe = f"Ausgabe {rest:.2f} s"
        self.log(f"saga-raum: Sprachantwort {gesamt:.2f} s nach Satzende bis zum ersten Ton ({txt}, {ausgabe})")

    # --- Antworten ----------------------------------------------------------------------------------------------------
    async def _lokal_sagen(self, text, danach="ruhe"):
        self._phase("antwort", sagen=text, karten=[], bis=0.0, nur_text=False, sagen_sprache="de")
        self.senden({"cmd": "sagen", "text": text, "sprache": "de", "danach": danach})

    async def _nicht_verstanden(self):
        """3047: "Ich hab dich nicht verstanden" in der Sprache des Displays. Gesprochen nur mit einer Stimme fuer diese
        Sprache (nie die deutsche Stimme mit fremdem Text, 3022); sonst nur angezeigt. Danach Ruhezustand."""
        sp = self.sprache
        text = NICHT_VERSTANDEN[sp]
        if sp == "de" or self.stimme_da(sp):
            self._phase("antwort", sagen=text, karten=[], bis=0.0, nur_text=False, sagen_sprache=sp, folge=False)
            self.senden({"cmd": "sagen", "text": text, "sprache": sp, "danach": "ruhe"})
        else:
            self.senden({"cmd": "abbrechen"})              # Rechner wartet sonst auf eine Antwort (Zustand "warten")
            self._phase("antwort", sagen=text, karten=[], bis=time.time() + NICHT_ZEIGEN_S, nur_text=True,
                        sagen_sprache=sp, folge=False)

    async def _rueckfall(self, wav, info):
        """Spracherkennung ueber Saga (freigegeben); bei einem Fehler erkennt der Rechner selbst."""
        self._mess = {"t_satzende": info.get("t_satzende"), "stille_s": info.get("stille_s")}
        self._phase("denkt")
        if not self.rueckfall:                  # lokal gerade aus (Freigabe zurueckgenommen): kein Upload, Rechner erkennt selbst
            self.senden({"cmd": "stt_lokal"})
            return
        token = await asyncio.to_thread(self.d._token)
        t0 = time.monotonic()
        try:
            r = await self.d._client().hoeren(token, wav, info.get("sprache") or self.sprache)
        except SagaFehler as ex:
            self.log(f"saga-raum: Spracherkennung ueber Saga nicht moeglich ({type(ex).__name__} {ex.status}) - lokal")
            if ex.status == 403 or ex.code.startswith("raum_hoeren"):
                self.rueckfall = False
                self._hoeren_gesehen = None      # /zustand-Wert gilt nicht mehr als Wahrheit: neu pruefen
                self._hoeren_naechste = time.monotonic() + HOEREN_PRUEFEN_S
                self.lage()
            self.senden({"cmd": "stt_lokal"})
            return
        self.senden({"cmd": "verwerfen"})
        self._mess["stt_s"] = round(time.monotonic() - t0, 3)
        text = _s(r.get("text"), TEXT_MAX)
        if info.get("wach") is True:            # 3473: Ergebnis der Wake-Word-Aufnahme, nur die Wortzahl, nie der Text
            self.log(f"saga-raum: Text nach Wake Word (Saga): woerter={len(text.split())}")
        if not text:
            if self._aufn_folge:
                self.senden({"cmd": "abbrechen"})
                self._phase("ruhe", folge=False, erkannt="", sagen="", karten=[])
            else:
                await self._nicht_verstanden()
            return
        await self._antworten(text)

    async def _antworten(self, text):
        self._phase("denkt", erkannt=text)
        self._kette = self._kette + 1 if self._aufn_folge else 0
        d = self.d
        token = await asyncio.to_thread(d._token)
        gid = self.gespraech if self.gespraech and time.monotonic() < self.gespraech_bis else None
        sprache = self.sprache           # Saga antwortet in der Sprache des Displays, auch ohne Stimme dafuer (3022)
        t0 = time.monotonic()
        ki, alt_frage = None, False
        echt = False                     # 3172: echte Antwort von Saga (nur die darf die Cloud-Stimme bekommen)
        try:
            if token is None:
                raise Gesperrt(0, "nicht_gekoppelt")
            r = await d._client().sprache(token, text, sprache, gid)
            ki, alt_frage = r.get("ki"), r.get("weiter_zuhoeren") is True
            echt = True
        except (Entkoppelt, Gesperrt, NichtAngemeldet) as ex:
            self._fehler_melden(ex)
            d.jetzt_abfragen()
            r = {"sagen": TEXTE["gesperrt"], "sprache": "de"}       # eigene Texte sind Deutsch
        except Offline as ex:
            self._fehler_melden(ex)
            # 502 raum_ki_fehler bringt Karten und Timer der Werkzeuge mit, die vor dem Fehler schon gelaufen sind
            r = {"sagen": _s(ex.daten.get("sagen"), SAGEN_MAX), "sprache": ex.daten.get("sprache"),
                 "karten": ex.daten.get("karten"), "client_actions": ex.daten.get("client_actions")}
            if not r["sagen"]:
                r.update(sagen=TEXTE["offline"], sprache="de")
            if ex.status == 0:
                d.jetzt_abfragen()
        except SagaFehler as ex:                            # 409 beschaeftigt, 429 Kontingent/zu viele, 400
            self._fehler_melden(ex)
            r = {"sagen": _s(ex.daten.get("sagen"), SAGEN_MAX), "sprache": ex.daten.get("sprache")}
            if not r["sagen"]:
                # "error" ohne "sagen" (aelterer Server, z. B. 429 raum_zu_viele): der Text steht in der Sprache des Kontos,
                # nicht des Displays - nie vorlesen (3029), sondern einen eigenen deutschen Satz nehmen
                r = {"sagen": TEXTE["zu_viele"] if ex.code == "raum_zu_viele" else TEXTE["fehler"], "sprache": "de"}
        self._mess["saga_s"] = round(time.monotonic() - t0, 3)
        g = r.get("gespraech")
        if self.sprache != sprache:      # Sprache waehrend der Anfrage gewechselt (3018): das Gespraech bleibt beendet
            self.gespraech = None
        elif isinstance(g, str) and 0 < len(g) <= 100:
            self.gespraech, self.gespraech_bis = g, time.monotonic() + GESPRAECH_S
        elif "gespraech" in r:
            self.gespraech = None
        karten = self._karten(r.get("karten"))
        self._timer_aus(r.get("client_actions"))
        sagen = _s(r.get("sagen"), SAGEN_MAX)
        antwort_sprache = r.get("sprache") if r.get("sprache") in SPRACHEN else sprache
        nl = nachlesen_karte(r.get("karten"), antwort_sprache, time.time(), getattr(self.d, "zustand", None))
        if nl is not None:
            self.nachlesen = nl          # 3053: eine neue Karte ersetzt die alte
        if not sagen:
            sagen, antwort_sprache, echt = TEXTE["fehler"], "de", False
        # 3045: Folgemodus nur nach einer echten KI-Antwort ("ki": true; nicht Schnellweg, nicht Fehler) und mit Grenze;
        # aelterer Server ohne "ki": wie bisher nur bei einer Frage ("?"), und nur, wenn der Folgemodus nicht aus ist
        if isinstance(ki, bool):
            weiter = ki and self.folgemodus and self._kette < FOLGE_MAX
        else:
            weiter = alt_frage and self.folgemodus and self._kette < FOLGE_MAX
        danach = "zuhoeren" if weiter else "ruhe"
        nur_text = not self.stimme_da(antwort_sprache) and antwort_sprache != "de"
        self._phase("antwort", sagen=sagen, karten=karten, folge=False, bis=0.0, nur_text=nur_text,
                    sagen_sprache=antwort_sprache, karte_antwort=nl is not None)
        if karten or r.get("zustand_neu") is True:
            d.jetzt_abfragen()          # Karten (Server-Daten) bzw. Theme per Sprache (3049): /zustand sofort, nicht erst nach 30 s
        if nur_text:
            # Keine Stimme fuer diese Sprache: deutsche Ansage, die Antwort bleibt als Text stehen (nie die deutsche
            # Stimme mit fremdem Text - auch nicht bei einem aelteren Rechner, der sonst auf Deutsch zurueckfiele)
            self.senden({"cmd": "sagen", "text": OHNE_STIMME.format(name=SPRACH_NAMEN[antwort_sprache]), "sprache": "de",
                         "danach": danach})
        else:
            self.senden({"cmd": "sagen", "text": sagen, "sprache": antwort_sprache, "danach": danach,
                         **(self._stimme_wahl() if echt else {})})

    # --- Cloud-Stimme (3172) ----------------------------------------------------------------------------------------------
    def _stimme_wahl(self):
        """Zusatz fuer "sagen": Cloud-Stimme, wenn /zustand sie fuer dieses Display meldet (sonst nichts = lokal)."""
        st = (getattr(self.d, "zustand", None) or {}).get("stimme") or {}
        if st.get("anbieter") != "elevenlabs":
            return {}
        return {"stimme": "cloud", "raten": [r for r in st.get("raten") or [] if isinstance(r, int)]}

    def _stimme_abbrechen(self, sid=None):
        """Laufende Abrufe beenden: alle (sid None) oder die einer Antwort (stimme_stopp vom Rechner)."""
        for (i, _), t in list(self._stimme_tasks.items()):
            if sid is None or i == sid:
                t.cancel()

    def _stimme_hol(self, d):
        sid, n, text, rate = d.get("id"), d.get("n"), d.get("text"), d.get("rate")
        if not all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 2 ** 32 for v in (sid, n)):
            return
        for (i, _), t in list(self._stimme_tasks.items()):
            if i != sid:
                t.cancel()                                 # Reste einer frueheren Antwort
        if not isinstance(text, str) or not 0 < len(text) <= STIMME_TEXT_MAX or not isinstance(rate, int) \
                or isinstance(rate, bool) or rate not in rahmen.RATEN:
            self.senden({"cmd": "stimme_ende", "id": sid, "n": n, "ok": False, "grund": "anfrage"})
            return
        key = (sid, n)
        alt = self._stimme_tasks.pop(key, None)
        if alt is not None:
            alt.cancel()
        t = asyncio.ensure_future(self._stimme_holen(self._w, sid, n, text, rate))
        self._stimme_tasks[key] = t

        def fertig(f, key=key):
            if self._stimme_tasks.get(key) is f:
                del self._stimme_tasks[key]
            if not f.cancelled():
                f.exception()                              # nie als "nicht abgeholt" melden
        t.add_done_callback(fertig)

    async def _stimme_holen(self, w, sid, n, text, rate):
        """Einen Satz ueber Saga holen und als S-Rahmen an den Rechner geben; zuletzt stimme_ende."""
        grund, status = "", 0
        try:
            st = (getattr(self.d, "zustand", None) or {}).get("stimme") or {}
            if st.get("anbieter") != "elevenlabs":
                grund = "aus"                              # inzwischen umgestellt: kein Text an die Cloud
            else:
                token = await asyncio.to_thread(self.d._token)
                if token is None:
                    grund = "anmeldung"
                else:
                    strom = self.d._client().stimme(token, text, rate)
                    try:
                        async for teil in strom:
                            if self._w is not w:
                                return                     # Rechner neu verbunden: dieser Auftrag gilt nicht mehr
                            for i in range(0, len(teil), rahmen.STIMME_TEIL):
                                w.write(rahmen.stimme_packen(sid, n, teil[i:i + rahmen.STIMME_TEIL]))
                            await w.drain()
                    finally:
                        await strom.aclose()
        except StimmeFehler as ex:
            grund, status = ex.grund, ex.status
        except (OSError, RuntimeError):                    # Verbindung zum Rechner weg
            return
        if self._w is not w:
            return
        if grund:
            self.stimme_gruende = (self.stimme_gruende + [grund])[-20:]
            self.log(f"saga-raum: Stimme ueber Saga nicht moeglich ({grund}" + (f", {status}" if status else "") + ") - lokal")
            if status in (409, 429) and hasattr(self.d, "jetzt_abfragen"):
                self.d.jetzt_abfragen()                    # Einstellung/Kontingent geaendert: /zustand gleich neu
        self.senden({"cmd": "stimme_ende", "id": sid, "n": n, "ok": not grund, **({"grund": grund} if grund else {})})

    def _fehler_melden(self, ex):
        """Fehler einer Sprachanfrage ins Journal: nur Typ, Status und Code (nie Text oder Antwort)."""
        def kurz(v):
            return v if isinstance(v, str) and v.replace("_", "").isalnum() and len(v) <= 40 else ""
        code = kurz(getattr(ex, "code", "")) or "-"
        grund = kurz((getattr(ex, "daten", None) or {}).get("grund"))
        self.log(f"saga-raum: Sprachanfrage nicht beantwortet ({type(ex).__name__} {getattr(ex, 'status', 0)} {code}"
                 + (f", grund {grund}" if grund else "") + ")")

    def _karten(self, roh):
        out = []
        for k in roh if isinstance(roh, list) else []:
            if not isinstance(k, dict) or len(out) >= KARTEN_MAX:
                continue
            art = k.get("art")
            li = k.get("liste") if isinstance(k.get("liste"), dict) else {}
            titel = _s(li.get("titel"), 80)
            if art in ("eintrag", "abgehakt"):
                e = k.get("eintrag") if isinstance(k.get("eintrag"), dict) else {}
                lid = self.d._undo_merken({"rueckgaengig": k.get("rueckgaengig"), "gueltig": k.get("gueltig")})
                out.append({"art": art, "liste": titel, "text": _s(e.get("text"), 200), "undo": lid})
            elif art == "liste":
                ein = [_s(e.get("text"), 200) for e in (k.get("eintraege") if isinstance(k.get("eintraege"), list) else [])
                       if isinstance(e, dict)][:12]
                out.append({"art": "liste", "liste": titel, "eintraege": ein, "mehr": k.get("mehr") is True})
            elif art == "termine":
                ts = [{"titel": _s(t.get("titel"), 120), "start": _s(t.get("start"), 40), "ganztag": t.get("ganztag") is True}
                      for t in (k.get("termine") if isinstance(k.get("termine"), list) else []) if isinstance(t, dict)][:8]
                out.append({"art": "termine", "termine": ts})
            elif art == "aktion":
                out.append({"art": "aktion", "name": _s(k.get("name"), 60)})
        return out

    # --- Timer (client_actions) -----------------------------------------------------------------------------------------
    def _timer_aus(self, aktionen):
        neu = False
        for a in aktionen if isinstance(aktionen, list) else []:
            if isinstance(a, dict) and a.get("art") == "player" and a.get("aktion") in ("zeigen", "schliessen", "festhalten"):
                # 3128: "Zeig den Player" & Co.: die Oberflaeche setzt es um (n zaehlt hoch, damit jeder Befehl genau einmal gilt)
                self.d.player_befehl = {"n": self.d.player_befehl["n"] + 1, "aktion": a["aktion"]}
                neu = True
                continue
            if not isinstance(a, dict) or a.get("art") != "timer":
                continue
            sek = _int(a.get("sekunden"))
            if sek is None or sek > TIMER_MAX_S or len(self.d.timer) >= TIMER_MAX:
                continue
            self.d.timer.append({"id": secrets.token_urlsafe(6), "name": _s(a.get("name"), 40), "ende": time.time() + sek,
                                 "dauer": sek})
            neu = True
        if neu:
            self.d.timer.sort(key=lambda x: x["ende"])
            self.d.melden()

    def timer_stoppen(self, tid):
        n = len(self.d.timer)
        self.d.timer[:] = [x for x in self.d.timer if x["id"] != tid]
        if len(self.d.timer) != n:
            self.d.melden()
            return True
        return False

    async def _uhr(self):
        """Timer ablaufen lassen, Antwort ausblenden, Freigabe des Rueckfalls pruefen."""
        while True:
            await asyncio.sleep(0.5)
            jetzt = time.time()
            ab = [x for x in self.d.timer if x["ende"] <= jetzt]
            if ab:
                self.d.timer[:] = [x for x in self.d.timer if x["ende"] > jetzt]
                for x in ab:
                    name = x.get("name") or ""
                    self.d.hinweis = f"Timer „{name}“ ist abgelaufen." if name else "Der Timer ist abgelaufen."
                    # 3029: ein Name in fremder Schrift wird nicht vorgelesen (deutsche Stimme), er steht im Hinweis als Text
                    vorlesen = bool(name) and _name_passt_zur_stimme(name)
                    self.senden({"cmd": "sagen", "ton": "wecker", "sprache": "de", "danach": "ruhe",
                                 "text": f"Der Timer {name} ist abgelaufen." if vorlesen else "Dein Timer ist abgelaufen."})
                self.d.melden()
            if self.phase == "hoert" and ab:                # Wecker bricht die Aufnahme im Rechner ab (auch das Folge-Zuhoeren)
                self._phase("ruhe", folge=False, erkannt="", sagen="", karten=[], bis=0.0)
            if self.phase == "antwort" and self.bis and jetzt > self.bis:
                self._phase("ruhe", erkannt="", sagen="", karten=[], bis=0.0)
            if self.nachlesen is not None and jetzt >= self.nachlesen["bis"]:
                self.nachlesen = None            # 3053: spaetestens zur Nacht
                self.d.melden()
            # Uhr wie bisher: Server ohne Feld - oder /zustand sagt "frei", die Gegenprobe aber nicht (Dienst gesperrt,
            # kein wav, 403): dann alle HOEREN_PRUEFEN_S erneut, sonst bliebe der Rueckfall bis zum Neustart aus
            nachfragen = self._hoeren_gesehen is None or (self._hoeren_gesehen is True and not self.rueckfall)
            if nachfragen and self.aktiv() and time.monotonic() >= self._hoeren_naechste:
                self._hoeren_naechste = time.monotonic() + HOEREN_PRUEFEN_S
                asyncio.ensure_future(self._hoeren_pruefen())

    async def _hoeren_pruefen(self):
        token = await asyncio.to_thread(self.d._token)
        if token is None:
            return
        try:
            r = await self.d._client().hoeren_status(token)
        except SagaFehler as ex:
            if isinstance(ex, Offline) and ex.status == 0:
                if self._hoeren_gesehen is True:
                    self._hoeren_gesehen = None          # Gegenprobe gescheitert: spaeter erneut (Uhr oder naechster /zustand)
                self._hoeren_naechste = time.monotonic() + 60.0          # spaeter noch einmal
            elif ex.status in (403, 404):
                self._rueckfall_setzen(False)
            return
        if self._hoeren_gesehen is False:                # /zustand hat inzwischen "aus" gemeldet: nicht wieder einschalten
            return
        formate = r.get("formate") if isinstance(r.get("formate"), list) else []
        self._rueckfall_setzen(r.get("an") is True and r.get("verfuegbar") is True and r.get("ziel_neu") is not True
                               and "wav" in formate)

    def _rueckfall_setzen(self, an):
        if an != self.rueckfall:
            self.rueckfall = an
            self.log(f"saga-raum: Spracherkennung ueber Saga {'freigegeben' if an else 'aus'}")
            self.lage()

    # --- Ducking (3051) ---------------------------------------------------------------------------------------------------
    def _duck_moeglich(self):
        """Nur, wenn Saga Player fuer dieses Display liefert und "Musik beim Sprechen leiser" nicht aus ist."""
        z = getattr(self.d, "zustand", None) or {}
        an = z.get("ducking") is not False or z.get("ducking_pause") is not False       # Saga entscheidet je Schalter selbst
        return bool(z.get("medien")) and an and self.aktiv()

    def _duck_soll(self, an):
        """an: sofort melden (und erneuern); aus: verzoegert (DUCK_AUS_S) - ein Zuhoeren dazwischen holt es zurueck."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if an:
            if self._duck_aus is not None:
                self._duck_aus.cancel()
                self._duck_aus = None
            if not self._duck_moeglich():
                return
            if not self._duck_wunsch:
                self._lokal_duck(True)
            self._duck_wunsch = True
            if self._duck_task is None or self._duck_task.done():
                self._duck_ev = asyncio.Event()
                self._duck_task = loop.create_task(self._duck_lauf())
            else:
                self._duck_ev.set()
        elif self._duck_wunsch and self._duck_aus is None:
            self._duck_aus = loop.call_later(self.duck_aus_s, self._duck_ende)

    def _lokal_duck(self, an):
        """Haken fuer die lokale Wiedergabe (Schritt 3): ohne Haken nichts. Fehler stoeren den Sprachweg nie."""
        if self.lokales_ducking is not None:
            try:
                self.lokales_ducking(an)
            except Exception as ex:  # noqa: BLE001
                self.log(f"saga-raum: lokales Ducking ({type(ex).__name__})")

    def _duck_ende(self):
        self._duck_aus = None
        if self._duck_wunsch:
            self._lokal_duck(False)
        self._duck_wunsch = False
        if self._duck_ev is not None:
            self._duck_ev.set()

    async def _duck_lauf(self):
        while True:
            gesendet = False
            while self._duck_wunsch:
                await self._duck_senden(True)
                gesendet = True
                try:
                    await asyncio.wait_for(self._duck_ev.wait(), self.duck_erneuern_s)
                except asyncio.TimeoutError:
                    pass
                self._duck_ev.clear()
            if gesendet:
                await self._duck_senden(False)
            if not self._duck_wunsch:              # kam waehrend des Endes wieder ein Zuhoeren, geht es von vorn los
                return

    async def _duck_senden(self, an):
        self.duck_meldungen.append(an)
        del self.duck_meldungen[:-50]
        try:
            token = await asyncio.to_thread(self.d._token)
            if token is not None:
                await self.d._client().ducking(token, an)
        except SagaFehler as ex:
            self.log(f"saga-raum: Ducking nicht gemeldet ({type(ex).__name__} {ex.status})")
        except Exception as ex:  # noqa: BLE001 - nie den Sprachweg stoeren; nur der Typ ins Journal
            self.log(f"saga-raum: Ducking nicht gemeldet ({type(ex).__name__})")

    # --- Aktionen der Oberflaeche -------------------------------------------------------------------------------------
    async def zuhoeren(self):
        if self.stumm:
            return 409, {"fehler": TEXT_STUMM, "grund": "stumm"}
        if self.mikro()[0] == "aus":
            return 409, {"fehler": MIKRO_GRUENDE.get(self.mikro()[1], "Mikrofon aus")}
        self.senden({"cmd": "zuhoeren"})
        return 200, {"ok": True}

    async def nachlesen_schliessen(self, kid=None):
        """3053: Karte zum Nachlesen schliessen. kid = id der Karte, die die Oberflaeche zeigt: eine inzwischen neue Karte
        bleibt stehen. Laeuft gerade die Antwort, die diese Karte gebracht hat, endet auch sie (Stimme aus)."""
        k = self.nachlesen
        if k is None or (kid is not None and kid != k["id"]):
            return 200, {"ok": True, "offen": k is not None}
        self.nachlesen = None
        if self.phase == "antwort" and self.karte_antwort:
            self.senden({"cmd": "abbrechen"})
            self._phase("ruhe", folge=False, erkannt="", sagen="", karten=[], bis=0.0)
        else:
            self.d.melden()
        return 200, {"ok": True, "offen": False}

    async def schliessen(self):
        if self._arbeit is not None and not self._arbeit.done():
            self._arbeit.cancel()
        self.senden({"cmd": "abbrechen"})
        self._phase("ruhe", folge=False, erkannt="", sagen="", karten=[], bis=0.0)
        return 200, {"ok": True}
