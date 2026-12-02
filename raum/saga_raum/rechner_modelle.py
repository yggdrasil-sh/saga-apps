"""Modelle des Sprach-Rechners: Wake Word (openWakeWord-Modelle ueber onnxruntime), Spracherkennung (faster-whisper)
und Sprachausgabe (Piper). Laeuft nur im Rechner (python3.13 mit den Bibliotheken aus saga-raum-rechner).

Jede Modelldatei wird vor dem Laden gegen die Pruefsummenliste geprueft (SHA-256; /usr/share/saga-raum/modelle.sha256
und optional /etc/saga-raum/modelle.sha256 fuer eigene Ergaenzungen). Eine Datei ohne Eintrag oder mit falscher Summe
wird nicht geladen.

Wake Word: Nachbau der Streaming-Vorverarbeitung von openWakeWord 0.6 (Apache-2.0, utils.AudioFeatures und
model.Model.predict fuer 80-ms-Bloecke), damit das Paket selbst (mit scipy, scikit-learn, requests) nicht noetig ist.
Abgeglichen mit openwakeword.Model auf denselben Daten (tests/test_sprache.py, Abschnitt Wake Word, nur mit Modellen)."""
import hashlib
import importlib.util
import json
import logging
import os
import sys
import types

import numpy as np

STANDARD_LISTEN = ("/usr/share/saga-raum/modelle.sha256", "/etc/saga-raum/modelle.sha256")


class ModellFehler(Exception):
    pass


def pruefsummen(pfade=STANDARD_LISTEN):
    """Pruefsummenlisten ('<sha256>  <relativer pfad>' je Zeile) -> {pfad: sha256}."""
    out = {}
    for p in pfade:
        try:
            with open(p, encoding="utf-8") as f:
                zeilen = f.read().splitlines()
        except OSError:
            continue
        for z in zeilen:
            z = z.strip()
            if not z or z.startswith("#"):
                continue
            teile = z.split(None, 1)
            if len(teile) == 2 and len(teile[0]) == 64 and all(c in "0123456789abcdef" for c in teile[0]):
                out[teile[1].strip().lstrip("*")] = teile[0]
    return out


def geprueft(wurzel, rel, summen):
    """Absoluter Pfad einer geprueften Modelldatei oder ModellFehler."""
    if not rel or rel.startswith("/") or ".." in rel.split("/"):
        raise ModellFehler(f"Pfad ungueltig: {rel}")
    soll = summen.get(rel)
    if soll is None:
        raise ModellFehler(f"keine Pruefsumme fuer {rel}")
    p = os.path.join(wurzel, rel)
    h = hashlib.sha256()
    try:
        with open(p, "rb") as f:
            for teil in iter(lambda: f.read(1 << 20), b""):
                h.update(teil)
    except OSError as ex:
        raise ModellFehler(f"{rel} nicht lesbar ({type(ex).__name__})") from None
    if h.hexdigest() != soll:
        raise ModellFehler(f"Pruefsumme falsch: {rel}")
    return p


def _ort():
    import onnxruntime as ort
    try:
        ort.set_default_logger_severity(3)
    except Exception:  # noqa: BLE001
        pass
    try:
        ort.disable_telemetry_events()
    except Exception:  # noqa: BLE001
        pass
    return ort


# --- Wake Word ---------------------------------------------------------------------------------------------------------
class WachWort:
    """score(block) fuer 80-ms-Bloecke (1280 Samples int16) -> 0..1, wie openwakeword.Model.predict (onnx)."""
    BLOCK = 1280

    def __init__(self, wort_pfad, mel_pfad, emb_pfad, rng=None):
        ort = _ort()
        so = ort.SessionOptions()
        so.inter_op_num_threads = 1
        so.intra_op_num_threads = 1
        so.log_severity_level = 3                                    # nur Fehler (Warnungen waren Laerm im Journal)
        cpu = ["CPUExecutionProvider"]
        self._mel = ort.InferenceSession(mel_pfad, sess_options=so, providers=cpu)
        self._emb = ort.InferenceSession(emb_pfad, sess_options=so, providers=cpu)
        self._wort = ort.InferenceSession(wort_pfad, sess_options=so, providers=cpu)
        self._wort_in = self._wort.get_inputs()[0].name
        self._n = int(self._wort.get_inputs()[0].shape[1])          # 16 Merkmalsbloecke
        self._rng = rng or np.random.default_rng()
        self.reset()

    def _melspec(self, x):
        out = self._mel.run(None, {"input": x.astype(np.float32)[None, :]})
        return np.squeeze(out[0]) / 10 + 2

    def _embeddings(self, x):
        spec = self._melspec(x)
        fenster = [spec[i:i + 76] for i in range(0, spec.shape[0], 8) if spec[i:i + 76].shape[0] == 76]
        batch = np.expand_dims(np.array(fenster), axis=-1).astype(np.float32)
        return self._emb.run(None, {"input_1": batch})[0].squeeze()

    def reset(self):
        self._roh = np.zeros(0, dtype=np.int16)
        self._mel_puffer = np.ones((76, 32))
        zufall = self._rng.randint if hasattr(self._rng, "randint") else self._rng.integers   # RandomState wie openWakeWord
        self._merkmale = self._embeddings(zufall(-1000, 1000, 16000 * 4).astype(np.int16))
        self._n_vorhersagen = 0

    def score(self, block):
        if block.dtype != np.int16 or block.shape[0] != self.BLOCK:
            raise ValueError("Block: 1280 Samples int16")
        self._roh = np.concatenate((self._roh, block))[-(self.BLOCK + 160 * 3):]
        self._mel_puffer = np.vstack((self._mel_puffer, self._melspec(self._roh)))[-970:]
        x = self._mel_puffer[-76:].astype(np.float32)[None, :, :, None]
        self._merkmale = np.vstack((self._merkmale, self._emb.run(None, {"input_1": x})[0].squeeze()))[-120:]
        p = float(self._wort.run(None, {self._wort_in: self._merkmale[-self._n:][None, :].astype(np.float32)})[0][0][0])
        self._n_vorhersagen += 1
        return 0.0 if self._n_vorhersagen <= 5 else p                  # wie openWakeWord: die ersten 5 zaehlen nicht


# --- Spracherkennung ---------------------------------------------------------------------------------------------------
def _platzhalter():
    """faster-whisper importiert av (Dateien dekodieren) und huggingface_hub (Download) beim Laden - beides braucht der
    Rechner nicht (Audio kommt als Array, Modelle liegen lokal). Fehlen die Pakete, stehen leere Platzhalter da."""
    for name in ("av", "huggingface_hub"):
        if name not in sys.modules and importlib.util.find_spec(name) is None:
            m = types.ModuleType(name)
            m.__saga_platzhalter__ = True
            sys.modules[name] = m


class Erkennung:
    """text(audio_float32, sprache) -> str (Whisper int8, Beam 1, feste Sprache, VAD-Filter wie hoerprobe)."""

    def __init__(self, ordner, threads=0):
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        _platzhalter()
        for lg in ("faster_whisper", "ctranslate2"):
            logging.getLogger(lg).setLevel(logging.ERROR)
        from faster_whisper import WhisperModel
        self._m = WhisperModel(ordner, device="cpu", compute_type="int8", cpu_threads=threads, local_files_only=True)
        list(self._m.transcribe(np.zeros(16000, dtype=np.float32), language="de", beam_size=1)[0])   # aufwaermen

    def text(self, audio, sprache):
        segs, _ = self._m.transcribe(audio, language=sprache, beam_size=1, vad_filter=True,
                                     condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segs).strip()


# --- Sprachausgabe -----------------------------------------------------------------------------------------------------
STIMME_JSON_MAX = 1 << 20              # .onnx.json einer Piper-Stimme (Phoneme, Sprecher) - deutlich kleiner


def _stimme_sprache(cfg):
    """Sprache einer Piper-Konfiguration (language.family, language.code, espeak.voice) -> 'th' o. ae. oder ''."""
    lang = cfg.get("language") if isinstance(cfg.get("language"), dict) else {}
    esp = cfg.get("espeak") if isinstance(cfg.get("espeak"), dict) else {}
    for v in (lang.get("family"), lang.get("code"), esp.get("voice")):
        if isinstance(v, str) and v.strip():
            return v.strip().lower().replace("-", "_").split("_")[0]
    return ""


def stimme_pruefen(json_pfad, sprache):
    """Format der Piper-Konfiguration pruefen -> dict oder ModellFehler: JSON-Objekt mit audio.sample_rate (8-48 kHz)
    und - wenn sie eine Sprache angibt - genau der Sprache des Slots."""
    try:
        if os.path.getsize(json_pfad) > STIMME_JSON_MAX:
            raise ModellFehler("Stimme: Konfiguration zu gross")
        with open(json_pfad, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError) as ex:
        raise ModellFehler(f"Stimme: Konfiguration unlesbar ({type(ex).__name__})") from None
    if not isinstance(cfg, dict):
        raise ModellFehler("Stimme: Konfiguration kein Objekt")
    audio = cfg.get("audio") if isinstance(cfg.get("audio"), dict) else {}
    rate = audio.get("sample_rate")
    if not isinstance(rate, int) or isinstance(rate, bool) or not 8000 <= rate <= 48000:
        raise ModellFehler("Stimme: audio.sample_rate fehlt")
    eigen = _stimme_sprache(cfg)
    if eigen and eigen != sprache:
        raise ModellFehler(f"Stimme ist fuer '{eigen[:8]}', nicht fuer '{sprache}'")
    return cfg


def stimme_slot(wurzel, ordner, sprache):
    """Relativer Pfad der einen .onnx im Slot <ordner>/<sprache>/ -> str, None (leer/fehlt) oder ModellFehler."""
    if not ordner or ordner.startswith("/") or ".." in ordner.split("/"):
        raise ModellFehler(f"Stimmen-Ordner ungueltig: {ordner}")
    rel_dir = f"{ordner.rstrip('/')}/{sprache}"
    try:
        namen = sorted(n for n in os.listdir(os.path.join(wurzel, rel_dir)) if n.endswith(".onnx") and not n.startswith("."))
    except OSError:
        return None
    if len(namen) > 1:
        raise ModellFehler(f"{rel_dir}: mehrere Stimmen ({len(namen)}), genau eine .onnx ablegen")
    return f"{rel_dir}/{namen[0]}" if namen else None


def stimme_laden(wurzel, rel, ordner, sprache, summen, klasse=None):
    """Stimme fuer sprache: fester Pfad rel (raum.toml) oder der Slot. -> Stimme, None (keine abgelegt) oder ModellFehler.
    Beide Dateien (.onnx, .onnx.json) brauchen eine Pruefsumme; die Konfiguration wird vor dem Laden geprueft."""
    rel = rel or stimme_slot(wurzel, ordner, sprache)
    if not rel:
        return None
    onnx = geprueft(wurzel, rel, summen)
    cfg = geprueft(wurzel, rel + ".json", summen)
    stimme_pruefen(cfg, sprache)
    return (klasse or Stimme)(onnx, cfg)


class Stimme:
    """bloecke(text) -> Iterator ueber PCM-Bytes (S16LE mono) je Satz; rate = Abtastrate der Stimme."""

    def __init__(self, onnx, json_pfad):
        _ort()
        from piper import PiperVoice
        self._v = PiperVoice.load(onnx, config_path=json_pfad)
        self.rate = int(self._v.config.sample_rate)

    def bloecke(self, text):
        for ch in self._v.synthesize(text):
            yield ch.audio_int16_bytes
