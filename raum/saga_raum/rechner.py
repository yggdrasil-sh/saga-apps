"""Sprach-Rechner des Raumdisplays (Dienst saga-raum-rechner): Wake Word, Ende der Aeusserung, Spracherkennung (Whisper)
und Sprachausgabe (Piper). Eigener Benutzer, KEIN Netz (PrivateNetwork, nur AF_UNIX), kein Token, schreibt nichts.

Zwei Sockets (Socket-Aktivierung durch systemd, Namen "audio" und "steuer"):
  audio   Audio-Helfer in der Kiosk-Sitzung (Gruppe saga-raum-audio): A-Rahmen vom Mikrofon, J-Ereignisse der
          Wiedergabe; zurueck J mikro/spielen/ende/stopp und P-Rahmen zum Abspielen.
  steuer  saga-raum (Gruppe saga-raum): Befehle einstellen, sagen, zuhoeren, abbrechen, stt_lokal, verwerfen,
          stimme_ende (+S-Rahmen davor, 3172); Ereignisse status, wach, pegel, erkenne, text, leer, aufnahme (+W),
          spricht, gesprochen, stimme_hol, stimme_stopp.
Rohes Audio verlaesst den Rechner nur in zwei Richtungen: zum Helfer (Wiedergabe) und - nur wenn saga-raum den
Rueckfall "Spracherkennung ueber Saga" einschaltet (Besitzer, je Display, Standard aus) - als WAV an saga-raum.
Audio und erkannter Text liegen nur im Arbeitsspeicher; das Journal bekommt Zustaende, Zahlen und Fehlertypen.

Ablauf: lauschen (Wake Word) -> ton (kurzer Piep) -> aufnahme (Stille-Erkennung) -> erkennen -> warten (auf saga-raum)
-> spricht (Piper ueber den Helfer) -> lauschen bzw. bei weiter_zuhoeren gleich wieder aufnahme (ohne Wake Word).
Die Antwort wird satzweise ausgegeben (Ticket 3050, saetze.py): ein Faden synthetisiert den ersten Satz und schickt ihn
sofort an den Helfer, die weiteren entstehen waehrend der Wiedergabe (Puffer hoechstens 1-2 Saetze). Es bleibt EINE
Wiedergabe (ein aplay): keine Luecke und kein Knacken zwischen den Saetzen, "gespielt" ist erst das Ende des letzten Satzes
(damit startet auch der Folgemodus erst dann). Ein Abbruch setzt eine Marke, nach der der Faden nichts mehr sendet.
Waehrend Piep und Antwort laeuft (und 0,3 s danach) wird das Mikrofon verworfen und das Wake Word danach
zurueckgesetzt - das Display hoert sich so nicht selbst.

Cloud-Stimme (Ticket 3172, Standard aus): Bringt "sagen" {"stimme": "cloud", "raten": [...]}, holt der Rechner jeden
Satz ueber saga-raum (er selbst hat kein Netz): Ereignis {"ev": "stimme_hol", "id", "n", "text", "rate"} auf dem
Steuer-Socket, zurueck S-Rahmen (rahmen.py) mit dem PCM und {"cmd": "stimme_ende", "id", "n", "ok", "grund"}. Der Satz
wird erst angefordert, wenn der Vorlauf es erlaubt (wie bei Piper hoechstens 1-2 Saetze voraus). Rueckfall auf Piper fuer
diesen und alle weiteren Saetze der Antwort, nie zurueck zur Cloud: kein Ton innerhalb von cloud_frist_s (1,5 s) ab
Anforderung bzw. ebenso langes Stocken ("zeit"), stimme_ende mit ok=false (Grund von saga-raum/Saga, sofort), Rate der
lokalen Stimme nicht unter "raten" ("rate", dann gar keine Anfrage). Bricht ein Satz mit Fehler ab, spricht Piper ihn ganz
neu (lieber ein Stueck doppelt als fehlende Woerter); ein sauber, aber kuerzer beendeter Strom gilt als fertig. Das PCM
wird auf ganze Samples gekuerzt, auch ueber Stueckgrenzen. Bei Rueckfall und Abbruch geht {"ev": "stimme_stopp", "id"}
an saga-raum (laufenden Abruf beenden); spaete Daten werden verworfen. Es bleibt EINE Wiedergabe in der Rate der lokalen
Stimme. "spricht" meldet synth_quelle ("cloud"|"lokal") des ersten Tons und ggf. rueckfall (Grund).

Aktivierungswort (Ticket 3188): Verfuegbar sind die openWakeWord-Modelle im Ordner des Standard-Wake-Words ("wachwort",
z. B. wach/), die eine Pruefsumme haben und auf der Platte liegen (ohne melspectrogram/embedding_model). Kennung = Dateiname
ohne .onnx und Versionsangabe ("wach/hey_jarvis_v0.1.onnx" -> "hey_jarvis"). Der Status meldet sie ("wachwoerter", Kennungen)
und das aktive ("wachwort"). "einstellen" {"wachwort": Wunsch} (Text aus Saga, z. B. "Hey Jarvis" oder "hey_jarvis"; leer =
Standard): passt der Wunsch (klein, Woerter mit "_" verbunden) zu einem Modell, laedt der Rechner es im Hintergrund und
wechselt; sonst bleibt bzw. gilt wieder das Standard-Modell, mit einer Warnung je Wunsch im Journal.

Messung der Ausloesungen (Ticket 3473, aendert kein Verhalten): Je Wake Word eine Journal-Zeile mit Merkmalen (Score-
Verlauf, Pegel, Silero VAD im Schatten ueber die letzten 1,5 s, wach_zeile), danach das Ergebnis der Aufnahme: "nach Wake
Word nichts gehoert" oder "Text nach Wake Word: woerter=N ..." (text_zeile). Nie Ton, nie Text. Beim Rueckfall ueber Saga
kennt der Rechner den Text nicht; die Aufnahme traegt dann wach=true, und saga-raum loggt die Wortzahl.

Lautstaerke-Grenze (3473, Standard aus): Der Score misst die Aehnlichkeit, nicht die Lautstaerke; ein Ruf aus einem anderen
Raum loest mit hohem Score aus. Mit [sprache] min_pegel_db (dBFS) bzw. min_abstand_db (dB ueber dem Ruhepegel) verwirft der
Rechner eine Ausloesung, deren pegel_db (wie in der Messzeile) darunter liegt: kein Piep, keine Aufnahme, nichts an
saga-raum, weiter lauschen. Die Messzeile kommt trotzdem, mit "verworfen=leise" bzw. "verworfen=abstand". Antippen und
Folgemodus laufen nicht ueber das Wake Word und sind nicht betroffen.

Stille-Erkennung (Werte aus der Demo hoerprobe.py, Nachtrag 02.12.): Grundpegel aus 0,3 s Ruhe nach dem Piep (nie
hoeher als der Ruhepegel vor dem Wake Word, mindestens 150), Sprache = Energie > 2,5 x Grundpegel, Ende nach 1,4 s
Stille, hoechstens 8 s; ohne Sprache Ende nach 4 s (Folgemodus ohne Wake Word 5 s, Ticket 3045)."""
import argparse
import io
import os
import queue
import re
import socket
import sys
import threading
import time
import wave
from collections import deque

import numpy as np

from saga_raum import rahmen
from saga_raum.saetze import teilen as saetze_teilen

STANDARD_KONFIG = "/etc/saga-raum/raum.toml"
BLOCK_S = rahmen.BLOCK / rahmen.PCM_RATE
SPRACHEN = ("de", "en", "es", "ru", "th")
STANDARD = {
    "sprache": "de",
    "modelle": "/var/lib/saga-raum-modelle",
    "whisper": "whisper/base",
    "stimme_de": "piper/de_DE-thorsten-medium.onnx",   # mitgeliefert (modelle-laden.sh)
    "stimme_en": "",                                    # leer: Stimmen-Slot stimmen/<sprache>/ (Bugs-DB 3022)
    "stimme_es": "",
    "stimme_ru": "",
    "stimme_th": "",
    "stimmen": "stimmen",                               # Ordner der Slots, relativ zu modelle
    "wachwort": "wach/hey_jarvis_v0.1.onnx",
    "schwelle": 0.5,
    "stille_s": 1.4,
    "faktor": 2.5,
    "ruhe_s": 0.3,
    "max_s": 8.0,
    "start_s": 4.0,
    "folge_start_s": 5.0,
    "nachlauf_s": 0.3,
    "steuer_benutzer": "saga-raum",
    "audio_gruppe": "saga-raum-audio",
    "min_pegel_db": None,                               # 3473: Lautstaerke-Grenze beim Wake Word (dBFS), None = aus
    "min_abstand_db": None,                             # 3473: Mindestabstand zum Ruhepegel (dB), None = aus
}
# 3473: zulaessige Bereiche der Lautstaerke-Grenzen; ausserhalb (oder kein Zahlwert) bleibt die Grenze aus
WACH_GRENZEN = {"min_pegel_db": (-90.0, 0.0), "min_abstand_db": (0.0, 60.0)}
TEXT_MAX = 1000                      # Zeichen, die gesprochen werden
WARTEN_S = 70.0                      # so lange auf saga-raum warten (Antwort), dann wieder lauschen
MAX_S_GRENZE = 30.0                 # Obergrenze fuer max_s: laenger wird die Rueckfall-WAV zu gross (rahmen.packen wirft)
MAX_S_MIN = 1.0
AUFNAHME_BEHALTEN_S = 30.0           # Aufnahme fuer stt_lokal nach einem fehlgeschlagenen Rueckfall
P_TEIL = 32 * 1024                   # ca. 0,7 s je P-Rahmen: ein Abbruch greift schnell
VORLAUF_MIN_S = 1.5                  # Satzweise Ausgabe (3050): naechsten Satz erst vorbereiten, wenn hoechstens so viel
                                     # (oder die Laenge des letzten Satzes) noch im Puffer ist = hoechstens 1-2 Saetze voraus
CLOUD_FRIST_S = 1.5                  # 3172: erster Ton der Cloud-Stimme je Satz spaetestens so lange nach der Anforderung
CLOUD_SATZ_MAX = 8 * 1024 * 1024     # Bytes je Satz aus der Cloud (Schutz des Speichers; 220 Zeichen sind ca. 1 MB)
CLOUD_TEXT_MAX = 600                 # Server: hoechstens 600 Zeichen je Anfrage


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def konfig_laden(pfad, log=log):
    k = dict(STANDARD)
    try:
        import tomllib
        with open(pfad, "rb") as f:
            d = tomllib.load(f).get("sprache", {})
    except (OSError, ValueError):
        d = {}
    for key, std in STANDARD.items():
        v = d.get(key)
        if v is None:
            continue
        if isinstance(std, float) and isinstance(v, (int, float)) and not isinstance(v, bool):
            k[key] = float(v)
        elif isinstance(std, str) and isinstance(v, str):
            k[key] = v
    if k["sprache"] not in SPRACHEN:
        k["sprache"] = "de"
    k["schwelle"] = min(0.99, max(0.05, k["schwelle"]))
    for key, (lo, hi) in WACH_GRENZEN.items():           # 3473: Standard aus; nur eine Zahl im Bereich schaltet ein
        v = d.get(key)
        if v is None:
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:   # auch nan faellt heraus
            log(f"saga-raum-rechner: {key} {v!r} ungueltig (Zahl von {lo:g} bis {hi:g}) - Grenze aus")
            continue
        k[key] = float(v)
        log(f"saga-raum-rechner: Wake Word nur ab {key} {k[key]:g}")
    if not MAX_S_MIN <= k["max_s"] <= MAX_S_GRENZE:       # auch nan faellt hier heraus
        neu = MAX_S_GRENZE if k["max_s"] > MAX_S_GRENZE else MAX_S_MIN if k["max_s"] < MAX_S_MIN else STANDARD["max_s"]
        log(f"saga-raum-rechner: max_s {k['max_s']:g} s ausserhalb von {MAX_S_MIN:g} bis {MAX_S_GRENZE:g} s - verwende {neu:g} s")
        k["max_s"] = neu
    return k


def ton(rate, freq=880.0, dauer=0.15, lautst=0.3, pause=0.0):
    """Sinuston (mit kurzer Rampe gegen Knacken) als PCM-Bytes."""
    n = int(rate * dauer)
    t = np.arange(n) / rate
    rampe = np.minimum(1.0, np.minimum(np.arange(n), np.arange(n)[::-1]) / max(1, int(rate * 0.01)))
    x = (lautst * np.sin(2 * np.pi * freq * t) * rampe * 32767).astype(np.int16)
    return x.tobytes() + np.zeros(int(rate * pause), dtype=np.int16).tobytes()


def wav(audio_int16):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rahmen.PCM_RATE)
        w.writeframes(audio_int16.tobytes())
    return b.getvalue()


class Modelle:
    """Geladene Modelle (oder None je Teil) und kurze Fehlercodes fuer den Status. 3188: wachwoerter = {Kennung: relativer
    Pfad} der verfuegbaren Wake-Word-Modelle, wachwort = Kennung des geladenen."""

    def __init__(self, wach=None, stt=None, stimmen=None, fehler=None, wachwoerter=None, wachwort="", vad=None):
        self.wach, self.stt, self.stimmen, self.fehler = wach, stt, dict(stimmen or {}), list(fehler or [])
        self.wachwoerter, self.wachwort = dict(wachwoerter or {}), wachwort
        self.vad = vad                 # 3473: Silero VAD nur fuer die Messung beim Wake Word (fehlt -> "vad=-")


WACH_HILFSMODELLE = ("melspectrogram.onnx", "embedding_model.onnx")
WACHWORT_KENNUNG = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*")
WACHWORT_MAX = 40


def wachwort_kennung(rel):
    """3188: Pfad eines Wake-Word-Modells -> Kennung ("wach/hey_jarvis_v0.1.onnx" -> "hey_jarvis")."""
    n = os.path.basename(rel)
    if n.endswith(".onnx"):
        n = n[:-5]
    return re.sub(r"_v[0-9]+(?:\.[0-9]+)*$", "", n.lower())


def wachwort_wunsch(text):
    """3188: Aktivierungswort aus Saga ("Hey Jarvis", "hey_jarvis", " HEY-jarvis ") -> Kennung zum Vergleich ("hey_jarvis");
    nur Kleinbuchstaben und Ziffern, Woerter mit "_" verbunden. Leer = Standard."""
    return "_".join(re.findall(r"[a-z0-9]+", str(text).lower()))[:WACHWORT_MAX]


def wachwoerter_finden(wurzel, standard_rel, summen):
    """3188: verfuegbare Wake-Word-Modelle {Kennung: relativer Pfad} - im Ordner des Standard-Modells, mit Pruefsumme und
    als Datei vorhanden (die Summe selbst prueft erst das Laden). Bei zwei Versionen derselben Kennung gewinnt das Standard-
    Modell, sonst die hoechste (sortiert)."""
    ordner = os.path.dirname(standard_rel)
    out = {}
    for rel in sorted(summen):
        if os.path.dirname(rel) != ordner or not rel.endswith(".onnx") or os.path.basename(rel) in WACH_HILFSMODELLE:
            continue
        kenn = wachwort_kennung(rel)
        if not WACHWORT_KENNUNG.fullmatch(kenn) or len(kenn) > WACHWORT_MAX or not os.path.isfile(os.path.join(wurzel, rel)):
            continue
        if out.get(kenn) != standard_rel:
            out[kenn] = rel
    return out


def wachwort_laden(k, rel, summen=None):
    """Ein Wake-Word-Modell (relativer Pfad) samt Vorverarbeitung aus demselben Ordner geprueft laden."""
    from saga_raum import rechner_modelle as rm
    summen = rm.pruefsummen() if summen is None else summen
    w, ww = k["modelle"], os.path.dirname(rel)
    return rm.WachWort(rm.geprueft(w, rel, summen), rm.geprueft(w, os.path.join(ww, "melspectrogram.onnx"), summen),
                       rm.geprueft(w, os.path.join(ww, "embedding_model.onnx"), summen))


def modelle_laden(k, log=log):
    from saga_raum import rechner_modelle as rm
    summen = rm.pruefsummen()
    w = k["modelle"]
    m = Modelle()

    def teil(name, fn):
        t0 = time.monotonic()
        try:
            r = fn()
        except rm.ModellFehler as ex:
            log(f"saga-raum-rechner: {name} nicht geladen ({ex})")
            m.fehler.append(name)
            return None
        except Exception as ex:  # noqa: BLE001 - z. B. RuntimeError aus CTranslate2
            log(f"saga-raum-rechner: {name} nicht geladen ({type(ex).__name__})")
            m.fehler.append(name)
            return None
        if r is None:                  # nichts abgelegt (leerer Stimmen-Slot) - kein Fehler
            return None
        log(f"saga-raum-rechner: {name} geladen ({time.monotonic() - t0:.1f} s)")
        return r
    m.wach = teil("wachwort", lambda: wachwort_laden(k, k["wachwort"], summen))
    m.wachwoerter = wachwoerter_finden(w, k["wachwort"], summen)          # 3188
    m.wachwort = wachwort_kennung(k["wachwort"]) if m.wach is not None else ""
    log("saga-raum-rechner: Aktivierungswoerter " + (", ".join(sorted(m.wachwoerter)) or "keine"))

    def whisper():
        ordner = os.path.join(w, k["whisper"])
        for f in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
            rm.geprueft(w, os.path.join(k["whisper"], f), summen)
        return rm.Erkennung(ordner)
    m.stt = teil("whisper", whisper)
    for sp in SPRACHEN:
        # je Sprache eine Stimme: fester Pfad aus [sprache] stimme_<sp> oder die eine .onnx im Slot stimmen/<sp>/.
        # Keine Stimme -> keine Ausgabe in dieser Sprache (nie eine andere Stimme, Bugs-DB 3022)
        s = teil("stimme_" + sp, lambda sp=sp: rm.stimme_laden(w, k.get("stimme_" + sp), k["stimmen"], sp, summen))
        if s is not None:
            m.stimmen[sp] = s
    log("saga-raum-rechner: Stimmen " + (", ".join(sorted(m.stimmen)) or "keine"))
    m.vad = vad_laden(log)
    return m


def vad_laden(log=log):
    """3473: Silero VAD fuer die Messung beim Wake Word. Fehlt es oder scheitert das Laden, misst der Rechner ohne
    ("vad=-"); das ist kein Fehler im Status und aendert nichts am Ablauf."""
    from saga_raum import rechner_modelle as rm
    t0 = time.monotonic()
    try:
        v = rm.SprachTor(rm.vad_pfad())
    except Exception as ex:  # noqa: BLE001 - ModellFehler, onnxruntime: nur ohne Messung weiter
        log(f"saga-raum-rechner: VAD fuer die Messung nicht geladen ({type(ex).__name__})")
        return None
    log(f"saga-raum-rechner: VAD fuer die Messung geladen ({time.monotonic() - t0:.1f} s)")
    return v


# --- Messung der Ausloesungen (3473, aendert kein Verhalten) ---------------------------------------------------------
WACH_VERLAUF = 12        # Bloecke (12 x 80 ms, knapp 1 s): Scores und Pegel vor der Ausloesung
WACH_VERLAUF_LOG = 6     # so viele Scores (480 ms) stehen einzeln in der Zeile ("verlauf")
WACH_TON = 19            # Bloecke (19 x 80 ms, gut 1,5 s): Audio fuer das Sprach-Tor im Schatten
WACH_ANSTIEG = 0.3       # Marke fuer "ueber03" und "anstieg"
VAD_SPRACHE = 0.5        # ab hier zaehlt ein 32-ms-Fenster als Sprache (Standard von faster-whisper)


def _db(rms):
    """RMS (int16-Skala) -> dBFS, ganzzahlig, unten bei -90 begrenzt (Stille)."""
    rms = float(rms)
    if not np.isfinite(rms):
        return -90
    return max(-90, int(round(20.0 * np.log10(max(rms, 1.0) / 32768.0))))


def wach_pegel(pegel_1s, pegel_ruhe):
    """3473: (pegel_db, grund_db) wie in der Messzeile: RMS der letzten ~1 s und 20. Perzentil des Ruhepegels, je als
    ganze dBFS; None, wenn der Puffer leer ist. Die Lautstaerke-Grenze vergleicht genau diese Zahlen."""
    p1 = np.array(pegel_1s, dtype=np.float64)
    pegel = _db(np.sqrt(np.mean(p1 ** 2))) if p1.size else None
    grund = _db(np.percentile(np.array(pegel_ruhe, dtype=np.float64), 20)) if len(pegel_ruhe) else None
    return pegel, grund


def wach_grenze(k, pegel_db, grund_db):
    """3473: Grund, eine Ausloesung zu verwerfen, oder None. "leise": pegel_db unter min_pegel_db (Ruf aus einem anderen
    Raum, Fluestern). "abstand": pegel_db - grund_db unter min_abstand_db (Fernseher, Dunstabzug heben den Ruhepegel). Ohne
    Schluessel oder ohne Messwert wird nie verworfen. Beide Werte sind ganzzahlig gerundet wie in der Zeile; gleich der Grenze
    zaehlt als laut genug."""
    if pegel_db is None:
        return None
    mp = k.get("min_pegel_db")
    if mp is not None and pegel_db < mp:
        return "leise"
    ma = k.get("min_abstand_db")
    if ma is not None and grund_db is not None and pegel_db - grund_db < ma:
        return "abstand"
    return None


def wach_zeile(s, scores, pegel_1s, pegel_ruhe, ton, vad, uhr=time.perf_counter, verworfen=None):
    """3473: eine Journal-Zeile je Ausloesung mit Merkmalen, nie Ton, nie Text. Beginnt wie bisher mit
    "Wake Word (0.92)" (vorhandene Auswertung greift per regulaerem Ausdruck darauf), danach schluessel=wert:

      anstieg   aufeinanderfolgende Bloecke direkt bis zur Ausloesung (diese eingeschlossen) mit Score >= 0,3. Die
                Ausloesung ist immer der erste Block ueber der Schwelle, eine "patience" ueber der Schwelle selbst laesst
                sich vorher also nicht sehen. Ein echtes Wake Word baut den Score ueber mehrere Bloecke auf (das Modell
                schiebt ein Fenster ueber den Satz), ein Ausreisser springt aus dem Nichts: anstieg=1. 0,3 liegt sicher
                unter jeder sinnvollen Schwelle, aber ueber dem Grundrauschen der Scores.
      max1s     hoechster Score der letzten ~1 s (12 Bloecke)
      ueber03   Bloecke der letzten ~1 s mit Score >= 0,3 (auch nicht zusammenhaengende)
      verlauf   die letzten 6 Scores (480 ms) bis zur Ausloesung, damit sich jede Schwelle/patience nachrechnen laesst
      pegel_db  RMS der letzten ~1 s in dBFS
      grund_db  20. Perzentil des Ruhepegels (3,2 s, wie die Stille-Erkennung) in dBFS
      vad_max, vad_mittel, vad_s, vad_ms
                Silero VAD ueber die letzten ~1,5 s Audio: hoechste und mittlere Sprachwahrscheinlichkeit, Sekunden mit
                Wahrscheinlichkeit >= 0,5 und Rechenzeit in ms. Ohne Modell oder bei einem Fehler: vad=-
      verworfen leise | abstand: die Lautstaerke-Grenze hat die Ausloesung verworfen (nur dann; wach_grenze)"""
    teile = [f"Wake Word ({s:.2f})"]
    sc = [float(v) for v in scores]
    n = 0
    for v in reversed(sc):
        if v < WACH_ANSTIEG:
            break
        n += 1
    teile.append(f"anstieg={n}")
    teile.append(f"max1s={max(sc):.2f}" if sc else "max1s=-")
    teile.append(f"ueber03={sum(1 for v in sc if v >= WACH_ANSTIEG)}")
    teile.append("verlauf=" + (",".join(f"{v:.2f}" for v in sc[-WACH_VERLAUF_LOG:]) or "-"))
    pegel, grund = wach_pegel(pegel_1s, pegel_ruhe)
    teile.append(f"pegel_db={pegel}" if pegel is not None else "pegel_db=-")
    teile.append(f"grund_db={grund}" if grund is not None else "grund_db=-")
    teile.append(vad_merkmale(vad, ton, uhr))
    if verworfen:
        teile.append(f"verworfen={verworfen}")
    return "saga-raum-rechner: " + " ".join(teile)


def vad_merkmale(vad, ton, uhr=time.perf_counter):
    """Silero VAD im Schatten ueber die gepufferten Bloecke -> "vad_max=.. vad_mittel=.. vad_s=.. vad_ms=.." oder "vad=-"."""
    if vad is None or not ton:
        return "vad=-"
    try:
        t0 = uhr()
        p = np.asarray(vad.wahrscheinlichkeiten(np.concatenate(list(ton)).astype(np.float32) / 32768.0), dtype=np.float64)
        ms = (uhr() - t0) * 1000.0
        if p.size == 0 or not np.all(np.isfinite(p)):
            return "vad=-"
        return (f"vad_max={float(p.max()):.2f} vad_mittel={float(p.mean()):.2f} "
                f"vad_s={int(np.count_nonzero(p >= VAD_SPRACHE)) * 512 / rahmen.PCM_RATE:.2f} vad_ms={ms:.0f}")
    except Exception:  # noqa: BLE001 - die Messung darf den Rechner nie stoeren
        return "vad=-"


def text_zeile(text, merkmale=None, dauer=None):
    """3473: Ergebnis einer Wake-Word-Aufnahme ohne Inhalt: Wortzahl, Dauer der Aufnahme und - wenn faster-whisper sie
    hergibt - Segmente, Sprachdauer nach dessen VAD, no_speech_prob und avg_logprob (erkennung_merkmale)."""
    teile = [f"woerter={len(text.split()) if isinstance(text, str) else 0}"]
    if isinstance(dauer, (int, float)) and not isinstance(dauer, bool):
        teile.append(f"dauer={float(dauer):.2f}")
    for k in ("segmente", "sprache_s", "no_speech", "logprob"):
        v = (merkmale or {}).get(k) if isinstance(merkmale, dict) else None
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            teile.append(f"{k}={v:.2f}" if isinstance(v, float) else f"{k}={v}")
    return "saga-raum-rechner: Text nach Wake Word: " + " ".join(teile)


class Sprechen:
    """Eine laufende satzweise Ausgabe: Abbruch-Marke und Pufferbuchfuehrung (Echtzeit, unabhaengig von der Test-Uhr)."""

    def __init__(self):
        self.abbruch = threading.Event()
        self.t0 = time.monotonic()
        self.ende_t = 0.0              # Zeitpunkt, an dem der Puffer des Helfers leer ist (geschaetzt)
        self.erster_s = None           # Zeit vom Befehl bis zum ersten Audio an den Helfer
        self.gesamt_s = 0.0            # Dauer des bisher gesendeten Audios
        self.saetze = 0
        self.cloud = False             # 3172: Saetze (noch) aus der Cloud holen
        self.cloud_gewollt = False     # ... war fuer diese Antwort eingestellt
        self.quelle = None             # Quelle des ersten Tons: "cloud" | "lokal"
        self.rueckfall = None          # Grund, wenn die Cloud gewollt war, der erste Ton aber lokal kam

    def puffer_s(self):
        return max(0.0, self.ende_t - time.monotonic())

    def gesendet(self, sek):
        self.ende_t = max(self.ende_t, time.monotonic()) + sek
        self.gesamt_s += sek


class CloudSatz:
    """Ein Satz, den saga-raum fuer den Rechner aus der Cloud holt (3172). Der Lese-Faden des Steuer-Sockets legt
    ("pcm", bytes) und zuletzt ("ende", ok, grund) ab, der Sprech-Faden nimmt sie heraus."""

    def __init__(self):
        self.q = queue.Queue()
        self.bytes = 0


class Rechner:
    def __init__(self, k, log=log, uhr=time.monotonic, peer_pruefen=True, cloud_frist_s=CLOUD_FRIST_S):
        self.k = k
        self.log = log
        self.uhr = uhr
        self.peer_pruefen = peer_pruefen
        self.q = queue.Queue(maxsize=400)
        self.m = None                   # Modelle (nach dem Laden)
        self.helfer = None
        self.steuer = None
        self._lock = {"helfer": threading.Lock(), "steuer": threading.Lock()}
        self.aktiv = False
        self.sprache = k["sprache"]
        self.rueckfall = False
        self.zustand = "aus"
        self._mikro_gesendet = None
        self._status_gesendet = None
        self._spiel = None             # {"id", "nach", "bis", "sagen"}
        self._spiel_n = 0
        self._sende_lock = threading.Lock()   # Abbruch-Marke und Senden an den Helfer nie verschraenkt
        self._synth_lock = threading.Lock()   # Piper (espeak) nie aus zwei Faeden gleichzeitig
        self._sprech_faden = None
        self._ruhe_bis = 0.0
        self._warten_bis = 0.0
        self._auf = None               # laufende Aufnahme
        self._letzte = None            # (audio_int16, bis) fuer stt_lokal
        self._pegel = deque(maxlen=40)  # Ruhepegel vor dem Wake Word (3,2 s)
        # 3473: Messung je Ausloesung (nur Journal): Scores, Pegel und Audio der letzten Bloecke im Zustand lauschen;
        # _wach_offen = die naechste Aufnahme folgt auf ein Wake Word (nicht Antippen, nicht Folgemodus)
        self._scores = deque(maxlen=WACH_VERLAUF)
        self._pegel_1s = deque(maxlen=WACH_VERLAUF)
        self._ton = deque(maxlen=WACH_TON)
        self._wach_offen = False
        self._rest = b""
        self.halt = threading.Event()
        self.zaehler = {"wach": 0, "aufnahmen": 0, "verworfen": 0, "wach_verworfen": 0}
        self.cloud_frist_s = cloud_frist_s  # 3172 (Tests: kurz)
        self._cloud = {}               # (sid, n) -> CloudSatz, nur waehrend der Satz geholt wird
        self._cloud_lock = threading.Lock()
        # 3188: Aktivierungswort aus Saga (None = nichts gemeldet, es gilt das Standard-Modell); Laden im Hintergrund
        self.wachwort_laden = None     # (rel) -> Wake-Word-Modell; main setzt es, Tests eine Attrappe
        self._ww_wunsch = None
        self._ww_laedt = None
        self._ww_gewarnt = None
        self._ww_fehl = set()          # Kennungen, deren Laden gescheitert ist (nicht erneut versuchen)

    # --- Verbindungen ----------------------------------------------------------------------------------------------
    def _erlaubt(self, art, uid):
        if not self.peer_pruefen:
            return True
        import pwd
        if art == "steuer":
            try:
                return uid == pwd.getpwnam(self.k["steuer_benutzer"]).pw_uid
            except KeyError:
                return False
        return uid in rahmen.gruppen_uids(self.k["audio_gruppe"])

    def annehmen(self, srv, art):
        """Annahme-Schleife (eigener Faden) fuer art = "helfer" | "steuer"."""
        while not self.halt.is_set():
            try:
                c, _ = srv.accept()
            except OSError:
                if self.halt.is_set():
                    return
                time.sleep(0.5)
                continue
            try:
                _, uid, _ = rahmen.peer(c)
            except OSError:
                c.close()
                continue
            if not self._erlaubt(art, uid):
                self.log(f"saga-raum-rechner: {art}-Verbindung von uid {uid} abgelehnt")
                c.close()
                continue
            self.q.put(("da", art, c))
            threading.Thread(target=self._lesen, args=(c, art), daemon=True).start()

    def _lesen(self, c, art):
        try:
            while not self.halt.is_set():
                a, b = rahmen.lesen(c)
                if art == "helfer" and a == b"A":
                    self._pcm(c, b)
                elif art == "steuer" and a == b"S":
                    self._cloud_pcm(c, *rahmen.stimme_lesen(b))
                elif a == b"J":
                    d = rahmen.json_lesen(b)
                    if art == "steuer" and d.get("cmd") == "stimme_ende":
                        self._cloud_ende(c, d)           # direkt: in Reihenfolge nach den S-Rahmen, ohne Umweg ueber q
                    else:
                        self.q.put(("helfer" if art == "helfer" else "cmd", c, d))
                else:
                    raise rahmen.ProtokollFehler("Art")
        except (EOFError, OSError, rahmen.ProtokollFehler) as ex:
            if not isinstance(ex, (EOFError, OSError)):
                self.log(f"saga-raum-rechner: {art}: {type(ex).__name__}")
        finally:
            self.q.put(("weg", art, c))

    def _pcm(self, c, b):
        if c is not self.helfer:
            return
        try:
            self.q.put_nowait(("pcm", c, b, self.uhr()))
        except queue.Full:
            self.zaehler["verworfen"] += 1

    def _senden(self, art, roh):
        c = self.helfer if art == "helfer" else self.steuer
        if c is None:
            return False
        try:
            with self._lock[art]:
                c.sendall(roh)
            return True
        except OSError:
            return False

    def melden(self, d, wav_bytes=None):
        ok = self._senden("steuer", rahmen.json_packen(d))
        if ok and wav_bytes is not None:
            self._senden("steuer", rahmen.packen(b"W", wav_bytes))
        return ok

    # --- Cloud-Stimme (3172): Daten von saga-raum ----------------------------------------------------------------------
    def _cloud_pcm(self, c, sid, n, pcm):
        if c is not self.steuer:
            return
        with self._cloud_lock:
            cs = self._cloud.get((sid, n))
            if cs is None:
                return                                   # verspaetet (Rueckfall, Abbruch) oder unbekannt: verwerfen
            cs.bytes += len(pcm)
            if cs.bytes > CLOUD_SATZ_MAX:
                del self._cloud[(sid, n)]
                cs.q.put(("ende", False, "zu_gross"))
                return
            cs.q.put(("pcm", pcm))

    def _cloud_ende(self, c, d):
        sid, n = d.get("id"), d.get("n")
        if c is not self.steuer or not all(isinstance(v, int) and not isinstance(v, bool) for v in (sid, n)):
            return
        ok = d.get("ok") is True
        g = d.get("grund")
        grund = g if isinstance(g, str) and 0 < len(g) <= 20 and g.replace("_", "").isalpha() and g.isascii() else "fehler"
        with self._cloud_lock:
            cs = self._cloud.pop((sid, n), None)
        if cs is not None:
            cs.q.put(("ende", ok, "" if ok else grund.lower()))

    # --- Status ------------------------------------------------------------------------------------------------------
    def status(self):
        m = self.m
        return {"ev": "status", "helfer": self.helfer is not None, "mikro": bool(self._mikro_gesendet),
                "laden": m is None, "wach": bool(m and m.wach), "stt": bool(m and m.stt),
                "stimmen": sorted(m.stimmen) if m else [], "fehler": list(m.fehler) if m else [], "zustand": self.zustand,
                "wachwoerter": sorted(getattr(m, "wachwoerter", None) or {}) if m else [],
                "wachwort": (getattr(m, "wachwort", "") or "") if m and m.wach else ""}

    # --- Aktivierungswort (3188) ------------------------------------------------------------------------------------
    def _wachwort_anwenden(self):
        """Wunsch aus Saga -> passendes Modell laden (Hintergrund), sonst Standard-Modell; Warnung einmal je Wunsch."""
        m = self.m
        if m is None or self._ww_wunsch is None:
            return
        verf = getattr(m, "wachwoerter", None) or {}
        standard = wachwort_kennung(self.k["wachwort"])
        wunsch = wachwort_wunsch(self._ww_wunsch)
        ziel = standard
        if wunsch and wunsch in verf:
            ziel = wunsch
        elif wunsch and wunsch != self._ww_gewarnt:
            self._ww_gewarnt = wunsch
            self.log(f"saga-raum-rechner: Aktivierungswort {wunsch} ohne Modell - es gilt {standard} "
                     f"(vorhanden: {', '.join(sorted(verf)) or 'keine'})")
        if ziel == getattr(m, "wachwort", "") or ziel == self._ww_laedt or ziel not in verf or ziel in self._ww_fehl:
            return
        if self.wachwort_laden is None:
            return
        self._ww_laedt = ziel
        rel, lade = verf[ziel], self.wachwort_laden

        def laden():
            try:
                obj = lade(rel)
            except Exception as ex:  # noqa: BLE001 - ModellFehler, onnxruntime
                self.log(f"saga-raum-rechner: Aktivierungswort {ziel} nicht geladen ({type(ex).__name__})")
                obj = None
            self.q.put(("wachwort", ziel, obj))
        threading.Thread(target=laden, daemon=True).start()

    def _wachwort_geladen(self, ziel, obj):
        self._ww_laedt = None
        if obj is None:
            self._ww_fehl.add(ziel)
        elif self.m is not None:
            self.m.wach, self.m.wachwort = obj, ziel
            if self.zustand == "lauschen":
                obj.reset()
            self.log(f"saga-raum-rechner: Aktivierungswort jetzt {ziel}")
        self._wachwort_anwenden()                 # der Wunsch kann sich waehrend des Ladens geaendert haben

    def _status_senden(self, immer=False):
        s = self.status()
        if immer or s != self._status_gesendet:
            self._status_gesendet = s
            self.melden(s)

    def _mikro_setzen(self):
        an = self.aktiv and self.steuer is not None and self.helfer is not None
        if self.helfer is not None and an != self._mikro_gesendet:
            if self._senden("helfer", rahmen.json_packen({"cmd": "mikro", "an": an})):
                self._mikro_gesendet = an
        if self.helfer is None:
            self._mikro_gesendet = None

    # --- Zustaende ---------------------------------------------------------------------------------------------------
    def _setze(self, z):
        if z != self.zustand:
            self.zustand = z
        if z == "lauschen":
            self._scores.clear()                         # 3473: Messung beginnt mit dem Modell neu
            self._pegel_1s.clear()
            self._ton.clear()
        if z == "lauschen" and self.m is not None and self.m.wach is not None:
            self.m.wach.reset()

    def _ruhe(self):
        """Zurueck zum Lauschen (oder aus)."""
        self._auf = None
        self._wach_offen = False
        self._setze("lauschen" if self.aktiv else "aus")

    def _abspielen(self, bloecke, rate, nach, sagen=False):
        """bloecke: Iterator ueber PCM-Bytes. nach: "aufnahme" | "folge" | "lauschen"."""
        self._spiel_n += 1
        sid = self._spiel_n
        self._spiel = {"id": sid, "nach": nach, "bis": self.uhr() + 15.0, "sagen": sagen}
        self._setze("spricht" if sagen else "ton")
        if self.helfer is None:
            self._gespielt(sid)
            return
        self._senden("helfer", rahmen.json_packen({"cmd": "spielen", "id": sid, "rate": rate}))
        samples = 0
        for b in bloecke:
            if self._spiel is None or self._spiel["id"] != sid:
                return                                   # abgebrochen (z. B. Helfer weg)
            for i in range(0, len(b), P_TEIL):
                self._senden("helfer", rahmen.packen(b"P", b[i:i + P_TEIL]))
            samples += len(b) // 2
            self._spiel["bis"] = self.uhr() + samples / rate + 10.0
        self._senden("helfer", rahmen.json_packen({"cmd": "ende", "id": sid}))

    def _gespielt(self, sid, abgebrochen=False):
        sp = self._spiel
        if sp is None or sp["id"] != sid:
            return
        self._spiel = None
        if sp.get("job") is not None:
            sp["job"].abbruch.set()
        self._ruhe_bis = self.uhr() + (self.k["nachlauf_s"] if sp["sagen"] else 0.1)
        if sp["sagen"]:
            self.melden({"ev": "gesprochen"})
        if abgebrochen or not self.aktiv:
            self._ruhe()
        elif sp["nach"] in ("aufnahme", "folge"):
            self._aufnahme_start(folge=sp["nach"] == "folge")
        else:
            self._ruhe()

    def _stopp(self):
        sp = self._spiel
        if sp is not None:
            self._spiel = None
            job = sp.get("job")
            if job is not None:
                job.abbruch.set()                        # der Sprech-Faden sendet ab jetzt nichts mehr
            with self._sende_lock:                       # ein halb gesendeter Rahmen ist vor "stopp" fertig
                self._senden("helfer", rahmen.json_packen({"cmd": "stopp"}))

    def _piep(self, nach="aufnahme"):
        self._abspielen(iter([ton(rahmen.PCM_RATE)]), rahmen.PCM_RATE, nach)

    def _aufnahme_start(self, folge=False):
        wach, self._wach_offen = self._wach_offen and not folge, False
        self._auf = {"start": None, "bloecke": [], "ruhe": [], "schwelle": None, "gesprochen": False, "leise": 0.0,
                     "stimme_t": None, "folge": folge, "n": 0, "frist": self.uhr() + self.k["max_s"] + 3.0,
                     "wach": wach}
        self._setze("aufnahme")
        self.melden({"ev": "zuhoeren", "folge": folge, **({"frist_s": self.k["folge_start_s"]} if folge else {})})

    # --- Audio -------------------------------------------------------------------------------------------------------
    def audio(self, b, t):
        b = self._rest + b
        n = rahmen.BLOCK * 2
        while len(b) >= n:
            self._block(np.frombuffer(b[:n], dtype=np.int16), t)
            b = b[n:]
        self._rest = b

    def _block(self, x, t):
        if t < self._ruhe_bis or self.zustand in ("aus", "ton", "spricht", "warten"):
            return
        rms = float(np.sqrt(np.mean(x.astype(np.float32) ** 2)))
        if self.zustand == "lauschen":
            self._pegel.append(rms)
            w = self.m.wach if self.m is not None else None
            if w is None:
                return
            s = w.score(x)
            self._scores.append(float(s))
            self._pegel_1s.append(rms)
            self._ton.append(x)
            if s >= self.k["schwelle"]:
                messung = (list(self._scores), list(self._pegel_1s), list(self._pegel), list(self._ton))
                grund = self._wach_grenze(messung[1], messung[2])
                if grund is not None:                    # 3473: zu leise - kein Piep, keine Aufnahme, nichts an Saga
                    self.zaehler["wach_verworfen"] += 1
                    self._wach_loggen(s, *messung, verworfen=grund)
                    self._setze("lauschen")              # Modell und Messpuffer neu, sonst loest derselbe Ruf gleich wieder aus
                    return
                self.zaehler["wach"] += 1
                self.melden({"ev": "wach", "score": round(s, 3)})
                self._wach_offen = True
                self._piep("aufnahme")
                self._wach_loggen(s, *messung)           # 3473: erst nach dem Piep (die Messung verzoegert ihn nie)
            return
        if self.zustand == "aufnahme":
            self._aufnahme_block(x, rms, t)

    def _aufnahme_block(self, x, rms, t):
        a = self._auf
        k = self.k
        if a["start"] is None:
            a["start"] = t - BLOCK_S
        a["bloecke"].append(x)
        a["n"] += 1
        a["t"] = t
        seit = t - a["start"]
        if a["schwelle"] is None:
            a["ruhe"].append(rms)
            if len(a["ruhe"]) * BLOCK_S + 1e-9 < k["ruhe_s"]:
                return
            grund = float(np.mean(a["ruhe"]))
            if self._pegel:
                grund = min(grund, float(np.percentile(np.array(self._pegel), 20)))
            a["schwelle"] = k["faktor"] * max(150.0, grund)
            return
        if rms > a["schwelle"]:
            a["gesprochen"], a["leise"], a["stimme_t"] = True, 0.0, t
        else:
            a["leise"] += BLOCK_S
        if a["n"] % 2 == 0:
            self.melden({"ev": "pegel", "v": round(min(1.0, rms / (a["schwelle"] * 4)), 2), "stimme": a["gesprochen"]})
        start_s = k["folge_start_s"] if a["folge"] else k["start_s"]
        if a["gesprochen"] and (a["leise"] + 1e-9 >= k["stille_s"] or seit >= k["max_s"]):
            self._aufnahme_fertig()
        elif not a["gesprochen"] and (seit > start_s or seit >= k["max_s"]):
            self._leer(a)

    def _wach_grenze(self, pegel_1s, pegel_ruhe):
        """3473: "leise"/"abstand", wenn die Lautstaerke-Grenze die Ausloesung verwirft, sonst None. Ein Fehler in der
        Rechnung verwirft nie (lieber einmal zu oft antworten als das Display taub machen)."""
        if self.k.get("min_pegel_db") is None and self.k.get("min_abstand_db") is None:
            return None
        try:
            return wach_grenze(self.k, *wach_pegel(pegel_1s, pegel_ruhe))
        except Exception:  # noqa: BLE001
            return None

    def _wach_loggen(self, s, scores, pegel_1s, pegel_ruhe, ton, verworfen=None):
        """3473: Merkmale der Ausloesung ins Journal; scheitert die Messung, bleibt die alte Zeile."""
        try:
            zeile = wach_zeile(s, scores, pegel_1s, pegel_ruhe, ton, getattr(self.m, "vad", None), verworfen=verworfen)
        except Exception:  # noqa: BLE001 - die Messung darf den Rechner nie stoeren
            zeile = f"saga-raum-rechner: Wake Word ({s:.2f}) merkmale=-" + (f" verworfen={verworfen}" if verworfen else "")
        self.log(zeile)

    def _leer(self, a):
        """Aufnahme ohne Stimme: leer melden und zurueck; 3473: nach einem Wake Word auch ins Journal."""
        self._auf = None
        if a is not None and a.get("wach"):
            self.log("saga-raum-rechner: nach Wake Word nichts gehoert")
        self.melden({"ev": "leer"})
        self._ruhe()

    def _aufnahme_fertig(self):
        a, self._auf = self._auf, None
        audio = np.concatenate(a["bloecke"])
        self.zaehler["aufnahmen"] += 1
        info = {"t_satzende": a["stimme_t"], "dauer": round(len(audio) / rahmen.PCM_RATE, 2),
                "stille_s": round(a["t"] - a["stimme_t"], 3)}
        self._setze("warten")
        self._warten_bis = self.uhr() + WARTEN_S
        wach = bool(a.get("wach"))
        if self.rueckfall:
            self._letzte = (audio, self.uhr() + AUFNAHME_BEHALTEN_S, wach)
            # 3473: wach=true sagt saga-raum, dass die Aufnahme auf ein Wake Word folgt (es loggt dann die Wortzahl)
            self.melden(dict(info, ev="aufnahme", sprache=self.sprache, **({"wach": True} if wach else {})), wav(audio))
            return
        self._erkennen(audio, info, wach)

    def _erkennen(self, audio, info, wach=False):
        self.melden({"ev": "erkenne"})
        stt = self.m.stt if self.m is not None else None
        if stt is None:
            self.melden(dict(info, ev="text", text="", fehler="stt"))
            return
        t0 = self.uhr()
        try:
            text = stt.text(audio.astype(np.float32) / 32768.0, self.sprache)
        except Exception as ex:  # noqa: BLE001 - nie den Text loggen
            self.log(f"saga-raum-rechner: Erkennung fehlgeschlagen ({type(ex).__name__})")
            self.melden(dict(info, ev="text", text="", fehler="stt"))
            return
        self.melden(dict(info, ev="text", text=text[:2000], stt_s=round(self.uhr() - t0, 3)))
        if wach:                                          # 3473: Wortzahl und Kennzahlen, nie der Text
            try:
                self.log(text_zeile(text, getattr(stt, "merkmale", None), info.get("dauer")))
            except Exception:  # noqa: BLE001
                pass

    # --- Befehle von saga-raum -----------------------------------------------------------------------------------------
    def befehl(self, d):
        cmd = d.get("cmd")
        if cmd == "einstellen":
            if isinstance(d.get("aktiv"), bool):
                self.aktiv = d["aktiv"]
            if d.get("sprache") in SPRACHEN:
                if d["sprache"] != self.sprache and self._spiel is not None and self._spiel["sagen"]:
                    self._stopp()                        # Sprachwechsel: die Antwort in der alten Sprache nicht weitersprechen
                    self._ruhe()
                self.sprache = d["sprache"]
            if isinstance(d.get("rueckfall"), bool):
                self.rueckfall = d["rueckfall"]
            if isinstance(d.get("wachwort"), str):              # 3188 (aeltere saga-raum schicken es nicht: Standard)
                self._ww_wunsch = d["wachwort"][:200]
                self._wachwort_anwenden()
            if not self.aktiv:
                self._stopp()
                self._spiel = None
                self._ruhe()
            elif self.zustand == "aus":
                self._ruhe()
            self._mikro_setzen()
        elif cmd == "sagen":
            self._sagen(d)
        elif cmd == "zuhoeren":
            if self.aktiv and self.helfer is not None and self.zustand in ("lauschen", "warten", "spricht"):
                self._stopp()
                self._letzte = None
                self._wach_offen = False                 # 3473: Antippen, kein Wake Word
                self._piep("aufnahme")
        elif cmd == "abbrechen":
            self._stopp()
            self._letzte = None
            self._ruhe()
        elif cmd == "stt_lokal":
            if self._letzte is not None and self.zustand == "warten":
                audio, wach, self._letzte = self._letzte[0], self._letzte[2], None
                self._erkennen(audio, {"t_satzende": None, "dauer": round(len(audio) / rahmen.PCM_RATE, 2)}, wach)
        elif cmd == "verwerfen":
            self._letzte = None
        self._status_senden()

    def _sagen(self, d):
        text = d.get("text") if isinstance(d.get("text"), str) else ""
        text = " ".join(text.split())[:TEXT_MAX]
        nach = "folge" if d.get("danach") == "zuhoeren" else "lauschen"
        if not self.aktiv:
            nach = "lauschen"
        stimmen = self.m.stimmen if self.m is not None else {}
        sp = d.get("sprache") or "de"
        st = stimmen.get(sp)           # nur die Stimme dieser Sprache - die deutsche liest nie anderen Text (3022)
        self._stopp()
        self._letzte = None
        self._auf = None
        if st is None:
            self.melden({"ev": "gesprochen", "fehler": "tts" if sp == "de" or sp not in SPRACHEN else "keine_stimme"})
            if nach == "folge" and self.helfer is not None:
                self._aufnahme_start(folge=True)
            else:
                self._ruhe()
            return

        # 3172: Cloud-Stimme nur fuer Sprachen mit lokaler Stimme (Rueckfall) und nur in deren Rate (eine Wiedergabe)
        cloud, rueckfall = d.get("stimme") == "cloud", None
        raten = d.get("raten") if isinstance(d.get("raten"), list) else []
        if cloud and not any(r == st.rate and isinstance(r, int) and not isinstance(r, bool) for r in raten):
            cloud, rueckfall = False, "rate"
            self.log(f"saga-raum-rechner: Cloud-Stimme nicht fuer Rate {st.rate} - lokal")
        self._sprechen(st, saetze_teilen(text, sp), d.get("ton") == "wecker", nach, cloud=cloud, rueckfall=rueckfall)

    def _sprechen(self, st, saetze, wecker, nach, cloud=False, rueckfall=None):
        """Satzweise Ausgabe (3050): Der Faden synthetisiert Satz fuer Satz; der Helfer spielt alles als eine Wiedergabe."""
        self._spiel_n += 1
        sid = self._spiel_n
        job = Sprechen()
        job.cloud = cloud
        job.cloud_gewollt = cloud or rueckfall is not None
        job.rueckfall = rueckfall
        self._spiel = {"id": sid, "nach": nach, "bis": self.uhr() + 15.0, "sagen": True, "job": job}
        self._setze("spricht")
        if self.helfer is None:
            self._gespielt(sid)
            return
        self._senden("helfer", rahmen.json_packen({"cmd": "spielen", "id": sid, "rate": st.rate}))
        self._sprech_faden = threading.Thread(target=self._sprech_lauf, args=(sid, job, st, saetze, wecker), daemon=True)
        self._sprech_faden.start()

    def sprechen_warten(self, timeout=10.0):
        """Wartet, bis der Sprech-Faden fertig ist (Tests)."""
        f = self._sprech_faden
        if f is not None:
            f.join(timeout)

    def _sprech_senden(self, sid, job, pcm, rate, quelle="lokal"):
        """PCM an den Helfer; False nach einem Abbruch (dann wurde nichts gesendet)."""
        with self._sende_lock:
            if job.abbruch.is_set():
                return False
            if job.erster_s is None:
                job.erster_s = time.monotonic() - job.t0
                job.quelle = quelle
            for i in range(0, len(pcm), P_TEIL):
                self._senden("helfer", rahmen.packen(b"P", pcm[i:i + P_TEIL]))
            job.gesendet(len(pcm) // 2 / rate)
            sp = self._spiel
            if sp is not None and sp["id"] == sid:
                sp["bis"] = self.uhr() + job.puffer_s() + 10.0
        return True

    def _sprech_lauf(self, sid, job, st, saetze, wecker):
        try:
            if wecker:
                for _ in range(3):
                    if not self._sprech_senden(sid, job, ton(st.rate, 1200.0, 0.25, 0.35, pause=0.15), st.rate):
                        return
            letzte = 0.0
            for n, satz in enumerate(saetze):
                # Vorlauf begrenzen: erst weiter, wenn der Puffer auf hoechstens einen Satz geschrumpft ist
                while not job.abbruch.is_set() and job.puffer_s() > max(letzte, VORLAUF_MIN_S):
                    job.abbruch.wait(0.05)
                if job.abbruch.is_set():
                    return
                vor = job.gesamt_s
                if job.cloud:
                    was, grund = self._cloud_satz(sid, job, n, satz, st.rate)
                    if was == "abbruch":
                        self.melden({"ev": "stimme_stopp", "id": sid})
                        return
                    if was == "ok":
                        job.saetze += 1
                        letzte = job.gesamt_s - vor
                        continue
                    # Rueckfall: dieser Satz (ganz) und alle weiteren lokal, nie zurueck zur Cloud
                    job.cloud = False
                    if job.erster_s is None:
                        job.rueckfall = grund
                    self.melden({"ev": "stimme_stopp", "id": sid})
                    self.log(f"saga-raum-rechner: Cloud-Stimme ab Satz {n + 1} lokal (Rueckfall: {grund})")
                it = iter(st.bloecke(satz))
                while True:
                    with self._synth_lock:
                        b = next(it, None)
                    if b is None:
                        break
                    if not self._sprech_senden(sid, job, b, st.rate):
                        return
                job.saetze += 1
                letzte = job.gesamt_s - vor
        except Exception as ex:  # noqa: BLE001
            self.log(f"saga-raum-rechner: Sprachausgabe fehlgeschlagen ({type(ex).__name__})")
        with self._sende_lock:
            if not job.abbruch.is_set():
                self._senden("helfer", rahmen.json_packen({"cmd": "ende", "id": sid}))

    def _cloud_satz(self, sid, job, n, satz, rate):
        """Einen Satz ueber saga-raum aus der Cloud holen und an den Helfer senden (3172).
        -> ("ok", "") | ("lokal", grund) | ("abbruch", "")."""
        if len(satz) > CLOUD_TEXT_MAX:
            return "lokal", "laenge"
        cs, key = CloudSatz(), (sid, n)
        with self._cloud_lock:
            self._cloud[key] = cs
        try:
            if not self.melden({"ev": "stimme_hol", "id": sid, "n": n, "text": satz, "rate": rate}):
                return "lokal", "getrennt"
            frist = self.cloud_frist_s
            bis = time.monotonic() + frist                # erster Ton ab Anforderung, danach je Stueck (Stocken)
            rest, gesendet = b"", 0
            while True:
                if job.abbruch.is_set():
                    return "abbruch", ""
                warte = bis - time.monotonic()
                if warte <= 0:
                    return "lokal", "zeit"
                try:
                    e = cs.q.get(timeout=min(warte, 0.05))
                except queue.Empty:
                    continue
                if e[0] == "ende":
                    if not e[1]:
                        return "lokal", e[2] or "fehler"
                    return ("ok", "") if gesendet else ("lokal", "leer")   # ein ungerades Restbyte faellt weg
                b = rest + e[1]
                ganz = len(b) - len(b) % 2                # nur ganze Samples (S16LE) an den Helfer, auch ueber Stueckgrenzen
                rest = b[ganz:]
                if ganz:
                    if not self._sprech_senden(sid, job, b[:ganz], rate, quelle="cloud"):
                        return "abbruch", ""
                    gesendet += ganz
                bis = time.monotonic() + frist
        finally:
            with self._cloud_lock:
                self._cloud.pop(key, None)

    # --- Ereignisse vom Helfer ------------------------------------------------------------------------------------------
    def helfer_ereignis(self, d):
        ev = d.get("ev")
        sp = self._spiel
        if ev == "start" and sp is not None and d.get("id") == sp["id"] and sp["sagen"]:
            t = d.get("t") if isinstance(d.get("t"), (int, float)) else self.uhr()
            job = sp.get("job")
            extra = {}
            if job is not None and job.erster_s is not None:
                extra = {"synth_s": round(job.erster_s, 3), "synth_quelle": job.quelle or "lokal"}
                if job.cloud_gewollt and job.quelle != "cloud" and job.rueckfall:
                    extra["rueckfall"] = job.rueckfall             # 3172: Cloud gewollt, erster Ton lokal
            self.melden({"ev": "spricht", "t_start": t, **extra})
        elif ev == "fertig" and sp is not None and d.get("id") == sp["id"]:
            self._gespielt(sp["id"], abgebrochen=d.get("abgebrochen") is True)

    # --- Hauptschleife ---------------------------------------------------------------------------------------------------
    def schritt(self, timeout=0.1):
        try:
            e = self.q.get(timeout=timeout)
        except queue.Empty:
            e = None
        if e is not None:
            art = e[0]
            if art == "pcm":
                if e[1] is self.helfer:
                    self.audio(e[2], e[3])
            elif art == "da":
                alt = self.helfer if e[1] == "helfer" else self.steuer
                if e[1] == "helfer":
                    self.helfer, self._mikro_gesendet, self._rest = e[2], None, b""
                else:
                    self.steuer = e[2]
                if alt is not None:
                    try:
                        alt.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                self.log(f"saga-raum-rechner: {e[1]} verbunden")
                if e[1] == "steuer":
                    self._status_senden(immer=True)
                self._mikro_setzen()
            elif art == "weg":
                c = e[2]
                try:
                    c.close()
                except OSError:
                    pass
                if e[1] == "helfer" and c is self.helfer:
                    self.helfer = None
                    self._mikro_gesendet = None
                    if self._spiel is not None:
                        self._gespielt(self._spiel["id"], abgebrochen=True)
                    if self.zustand in ("aufnahme", "ton"):
                        self._ruhe()
                    self.log("saga-raum-rechner: Helfer getrennt")
                elif e[1] == "steuer" and c is self.steuer:
                    self.steuer = None
                    self.aktiv = False
                    self._stopp()
                    self._ruhe()
                    self._mikro_setzen()
                    self.log("saga-raum-rechner: saga-raum getrennt")
            elif art == "cmd":
                if e[1] is self.steuer:
                    self.befehl(e[2])
            elif art == "helfer":
                if e[1] is self.helfer:
                    self.helfer_ereignis(e[2])
            elif art == "geladen":
                self.m = e[1]
                if self.zustand == "lauschen" and self.m.wach is not None:
                    self.m.wach.reset()
                self._wachwort_anwenden()
            elif art == "wachwort":
                self._wachwort_geladen(e[1], e[2])
        # Fristen
        jetzt = self.uhr()
        if self._spiel is not None and jetzt > self._spiel["bis"]:
            self.log("saga-raum-rechner: Wiedergabe ohne Rueckmeldung - weiter")
            self._gespielt(self._spiel["id"])
        if self.zustand == "warten" and jetzt > self._warten_bis:
            self._ruhe()
        if self.zustand == "aufnahme" and self._auf is not None and jetzt > self._auf["frist"]:
            if self._auf["gesprochen"]:                  # kein Audio mehr (Helfer haengt): mit dem Vorhandenen weiter
                self._aufnahme_fertig()
            else:
                self._leer(self._auf)
        if self._letzte is not None and jetzt > self._letzte[1]:
            self._letzte = None
        self._status_senden()

    def lauf(self):
        while not self.halt.is_set():
            self.schritt()


def _binden(pfad, modus=0o660):
    try:
        os.unlink(pfad)
    except FileNotFoundError:
        pass
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(pfad)
    os.chmod(pfad, modus)
    s.listen(4)
    return s


def main(argv=None):
    ap = argparse.ArgumentParser(prog="saga-raum-rechner")
    ap.add_argument("--konfig", default=STANDARD_KONFIG)
    ap.add_argument("--audio-socket", help="ohne Socket-Aktivierung: Pfad selbst anlegen (Entwicklung)")
    ap.add_argument("--steuer-socket")
    a = ap.parse_args(argv)
    k = konfig_laden(a.konfig)
    fds = rahmen.listen_fds()
    audio = fds.get("audio") or (_binden(a.audio_socket) if a.audio_socket else None)
    steuer = fds.get("steuer") or (_binden(a.steuer_socket) if a.steuer_socket else None)
    if audio is None or steuer is None:
        log("saga-raum-rechner: Sockets fehlen (Socket-Aktivierung oder --audio-socket/--steuer-socket)")
        return 2
    r = Rechner(k)
    r.wachwort_laden = lambda rel: wachwort_laden(k, rel)

    def laden():
        r.q.put(("geladen", modelle_laden(k)))
    threading.Thread(target=laden, daemon=True).start()
    threading.Thread(target=r.annehmen, args=(audio, "helfer"), daemon=True).start()
    threading.Thread(target=r.annehmen, args=(steuer, "steuer"), daemon=True).start()
    import signal
    signal.signal(signal.SIGTERM, lambda *_: r.halt.set())
    log("saga-raum-rechner: bereit")
    try:
        r.lauf()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
