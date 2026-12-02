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
