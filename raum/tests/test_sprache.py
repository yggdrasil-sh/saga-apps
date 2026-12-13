"""Tests der Sprachkette (Ticket 2966): Rahmen-Protokoll, Sprach-Rechner mit Attrappen-Modellen, Audio-Helfer mit
Attrappen fuer arecord/aplay, Sprachkette in saga-raum gegen die Server-Attrappe. Ports _P+6/_P+7 (RAUM_TEST_PORT, Standard 9027-9028) auf 127.0.0.1,
Sockets in einem eigenen Temp-Ordner. Echte Modelle: nur der Abgleich des Wake Words (RAUM_MODELLE=<ordner>)."""
import asyncio
import contextlib
import json
import os
import random
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time

import aiohttp
import pytest
from aiohttp import web

from attrappe import Attrappe
from saga_raum import geheim, rahmen
from saga_raum.dienst import Dienst
from saga_raum.konfig import Einstellungen, Konfig, KonfigFehler, laden
from saga_raum.web import app_bauen

np = pytest.importorskip("numpy")
from saga_raum import rechner as rmod  # noqa: E402

_P = int(os.environ.get("RAUM_TEST_PORT", "9021"))       # 3501: wie test_raum, Standard 9027-9028
P_ATT, P_UI = _P + 6, _P + 7
UI = f"http://127.0.0.1:{P_UI}"
WACH = 1234                      # Attrappe: Block voller 1234 = Wake Word


def run(coro, t=60):
    return asyncio.run(asyncio.wait_for(coro, t))


# --- Rahmen --------------------------------------------------------------------------------------------------------
def test_rahmen_rundreise_und_grenzen():
    a, b = socket.socketpair()
    a.sendall(rahmen.json_packen({"ev": "x", "t": "ä"}) + rahmen.packen(b"A", b"\x01\x02" * 1280))
    assert rahmen.lesen(b) == (b"J", json.dumps({"ev": "x", "t": "ä"}, ensure_ascii=False, separators=(",", ":")).encode())
    art, n = rahmen.lesen(b)
    assert art == b"A" and len(n) == 2560
    with pytest.raises(rahmen.ProtokollFehler):
        rahmen.packen(b"A", b"x" * (rahmen.MAX[b"A"] + 1))
    with pytest.raises(rahmen.ProtokollFehler):
        rahmen.packen(b"Z", b"")
    a.sendall(struct.pack(">cI", b"J", 10 ** 8))                 # zu gross angekuendigt -> Fehler, kein Speicher
    with pytest.raises(rahmen.ProtokollFehler):
        rahmen.lesen(b)
    a.sendall(rahmen.packen(b"J", b"[1]"))
    with pytest.raises(rahmen.ProtokollFehler):
        rahmen.json_lesen(rahmen.lesen(b)[1])
    a.close()
    with pytest.raises(EOFError):
        rahmen.lesen(b)


def test_gruppe_unbekannt_niemand():
    assert rahmen.gruppen_uids("saga-raum-gibt-es-nicht") == set()


# --- Rechner mit Attrappen-Modellen ---------------------------------------------------------------------------------
class Wach:
    def __init__(self):
        self.resets = 0

    def score(self, x):
        return 0.9 if int(x[0]) == WACH else 0.0

    def reset(self):
        self.resets += 1


class Stt:
    def __init__(self, text="wie spät ist es"):
        self.text_, self.aufrufe = text, []

    def text(self, audio, sprache):
        self.aufrufe.append((len(audio), sprache))
        return self.text_


class Stimme:
    rate = 22050

    def __init__(self):
        self.texte = []

    def bloecke(self, text):
        self.texte.append(text)
        yield b"\x00\x01" * 2205


class Uhr:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def block(wert=0, laut=0):
    x = np.full(rahmen.BLOCK, wert, dtype=np.int16)
    if laut:
        x = (np.sin(np.arange(rahmen.BLOCK) / 3.0) * laut).astype(np.int16)
    return x.tobytes()


class Gegenueber:
    """Testseite eines socketpair (Helfer oder saga-raum)."""

    def __init__(self, s):
        self.s = s
        s.settimeout(2)
        self.j, self.p, self.w = [], [], []

    def holen(self, bis=0.05):
        self.s.settimeout(bis)
        try:
            while True:
                art, b = rahmen.lesen(self.s)
                if art == b"J":
                    self.j.append(rahmen.json_lesen(b))
                elif art == b"P":
                    self.p.append(b)
                elif art == b"W":
                    self.w.append(b)
        except (socket.timeout, BlockingIOError):
            pass
        return self.j

    def evs(self, name, schluessel="ev"):
        self.holen()
        return [d for d in self.j if d.get(schluessel) == name]

    def senden(self, d):
        self.s.sendall(rahmen.json_packen(d))


@contextlib.contextmanager
def rechner(stt=None, stimmen=None, wach=True):
    uhr = Uhr()
    k = dict(rmod.STANDARD)
    r = rmod.Rechner(k, log=lambda m: None, uhr=uhr, peer_pruefen=False)
    r.m = rmod.Modelle(wach=Wach() if wach else None, stt=stt if stt is not None else Stt(),
                       stimmen=stimmen if stimmen is not None else {"de": Stimme()})
    h1, h2 = socket.socketpair()
    s1, s2 = socket.socketpair()
    helfer, steuer = Gegenueber(h2), Gegenueber(s2)
    r.q.put(("da", "helfer", h1))
    r.q.put(("da", "steuer", s1))
    while not r.q.empty():
        r.schritt(0)
    steuer.senden({"cmd": "einstellen", "aktiv": True, "sprache": "de", "rueckfall": False})
    r.befehl(rahmen.json_lesen(rahmen.lesen(s1)[1]))
    try:
        yield r, helfer, steuer, uhr
    finally:
        for s in (h1, h2, s1, s2):
            s.close()


def speisen(r, uhr, bloecke):
    for b in bloecke:
        uhr.t += rmod.BLOCK_S
        r.audio(b, uhr.t)


def fertig_melden(r, helfer):
    """Wie der Helfer: auf spielen/ende mit start und fertig antworten (direkt an den Rechner)."""
    helfer.holen()
    for d in list(helfer.j):
        if d.get("cmd") == "ende" and not d.get("_beantwortet"):
            d["_beantwortet"] = True
            r.helfer_ereignis({"ev": "start", "id": d["id"], "t": r.uhr()})
            r.helfer_ereignis({"ev": "fertig", "id": d["id"]})


def aeusserung(r, uhr, sek=1.0, stille=1.6):
    speisen(r, uhr, [block()] * 4)                                    # 0,3 s Ruhe fuer den Grundpegel
    speisen(r, uhr, [block(laut=3000)] * int(sek / rmod.BLOCK_S))
    speisen(r, uhr, [block()] * int(stille / rmod.BLOCK_S))


def test_rechner_mikro_nur_mit_saga_raum_und_aktiv():
    with rechner() as (r, helfer, steuer, uhr):
        assert helfer.evs("mikro", "cmd")[-1] == {"cmd": "mikro", "an": True}
        r.befehl({"cmd": "einstellen", "aktiv": False})
        assert helfer.evs("mikro", "cmd")[-1] == {"cmd": "mikro", "an": False}
        r.befehl({"cmd": "einstellen", "aktiv": True})
        assert helfer.evs("mikro", "cmd")[-1]["an"] is True
        r.q.put(("weg", "steuer", r.steuer))                         # saga-raum weg -> Mikrofon zu
        r.schritt(0)
        assert helfer.evs("mikro", "cmd")[-1]["an"] is False
        assert r.zustand == "aus"


def test_rechner_wake_aufnahme_text_und_zeitmessung():
    with rechner() as (r, helfer, steuer, uhr):
        speisen(r, uhr, [block()] * 10 + [block(WACH)])
        assert steuer.evs("wach") and r.zustand == "ton"
        assert helfer.evs("spielen", "cmd")[-1]["rate"] == 16000      # Piep
        fertig_melden(r, helfer)
        assert r.zustand == "aufnahme" and steuer.evs("zuhoeren")[-1]["folge"] is False
        uhr.t += 0.2
        aeusserung(r, uhr, sek=1.0, stille=1.6)
        t = steuer.evs("text")
        assert t and t[-1]["text"] == "wie spät ist es"
        assert r.m.stt.aufrufe[-1][1] == "de"
        assert abs(t[-1]["stille_s"] - 1.44) < 0.1                    # Ende 1,4 s nach der letzten Stimme
        assert t[-1]["t_satzende"] < uhr.t
        assert steuer.evs("pegel")
        assert r.zustand == "warten" and not steuer.w                 # ohne Rueckfall geht kein Audio an saga-raum


def test_rechner_hoert_sich_nicht_selbst():
    """Waehrend der eigenen Ausgabe (und 0,3 s danach) zaehlt kein Wake Word; danach wird es zurueckgesetzt."""
    with rechner() as (r, helfer, steuer, uhr):
        r.befehl({"cmd": "sagen", "text": "Hey Jarvis, hallo", "sprache": "de", "danach": "ruhe"})
        r.sprechen_warten()
        assert r.zustand == "spricht"
        resets = r.m.wach.resets
        speisen(r, uhr, [block(WACH)] * 5)                            # die Ausgabe enthaelt das Wake Word
        assert not steuer.evs("wach")
        fertig_melden(r, helfer)
        assert steuer.evs("gesprochen") and r.zustand == "lauschen" and r.m.wach.resets > resets
        r.audio(block(WACH), uhr.t + 0.1)                             # Nachlauf 0,3 s: Echo zaehlt nicht
        assert not steuer.evs("wach")
        speisen(r, uhr, [block()] * 5 + [block(WACH)])
        assert steuer.evs("wach")                                     # danach wieder ansprechbar


def test_rechner_weiter_zuhoeren_ohne_wake_word():
    with rechner() as (r, helfer, steuer, uhr):
        r.befehl({"cmd": "sagen", "text": "Auf welche Liste?", "sprache": "de", "danach": "zuhoeren"})
        fertig_melden(r, helfer)
        assert r.zustand == "aufnahme" and steuer.evs("zuhoeren")[-1]["folge"] is True
        assert steuer.evs("zuhoeren")[-1]["frist_s"] == 5.0           # 3045: Ring im Display
        uhr.t += 0.5
        speisen(r, uhr, [block()] * int(4.0 / rmod.BLOCK_S))
        assert not steuer.evs("leer") and r.zustand == "aufnahme"     # noch innerhalb der 5 s
        speisen(r, uhr, [block()] * int(1.5 / rmod.BLOCK_S))          # keine Antwort -> nach 5 s leer
        assert steuer.evs("leer") and r.zustand == "lauschen"
        assert not steuer.evs("text") and not steuer.evs("aufnahme")  # nichts erkannt, nichts verschickt


def test_rechner_ohne_stimme_und_ohne_erkennung():
    stt = Stt()
    with rechner(stimmen={}) as (r, helfer, steuer, uhr):
        r.befehl({"cmd": "sagen", "text": "x", "sprache": "th"})
        assert steuer.evs("gesprochen")[-1]["fehler"] == "keine_stimme" and r.zustand == "lauschen"
        r.befehl({"cmd": "sagen", "text": "x", "sprache": "de"})
        assert steuer.evs("gesprochen")[-1]["fehler"] == "tts" and r.zustand == "lauschen"
        r.m.stt = None
        r.befehl({"cmd": "zuhoeren"})
        fertig_melden(r, helfer)
        aeusserung(r, uhr)
        assert steuer.evs("text")[-1] == {**steuer.evs("text")[-1], "text": "", "fehler": "stt"}
    assert not stt.aufrufe


def test_rechner_deutsche_stimme_liest_nie_thai():
    """3022: ohne Thai-Stimme keine Ausgabe (frueher las die deutsche Stimme den Thai-Text); ohne Angabe Deutsch."""
    de, th = Stimme(), Stimme()
    with rechner(stimmen={"de": de}) as (r, helfer, steuer, uhr):
        r.befehl({"cmd": "sagen", "text": "สวัสดี", "sprache": "th"})
        assert de.texte == [] and steuer.evs("gesprochen")[-1] == {"ev": "gesprochen", "fehler": "keine_stimme"}
        assert steuer.evs("status")[-1]["stimmen"] == ["de"]
        r.befehl({"cmd": "sagen", "text": "Hallo"})
        r.sprechen_warten()
        assert de.texte == ["Hallo"]
    with rechner(stimmen={"de": de, "th": th}) as (r, helfer, steuer, uhr):
        r.befehl({"cmd": "sagen", "text": "สวัสดี", "sprache": "th"})
        r.sprechen_warten()
        assert th.texte == ["สวัสดี"] and de.texte == ["Hallo"]
        assert steuer.evs("status")[-1]["stimmen"] == ["de", "th"]


def _slot(tmp_path, sprache="th", name="th_TH-test-medium", cfg=None, summe=True):
    """Stimme im Slot stimmen/<sprache>/ ablegen -> (wurzel, summen)."""
    from saga_raum import rechner_modelle as rm
    import hashlib
    w = tmp_path / "modelle"
    d = w / "stimmen" / sprache
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.onnx").write_bytes(b"onnx-" + name.encode())
    c = {"audio": {"sample_rate": 22050}, "language": {"code": "th_TH", "family": "th"}} if cfg is None else cfg
    (d / f"{name}.onnx.json").write_text(json.dumps(c))
    zeilen = []
    for f in (f"{name}.onnx", f"{name}.onnx.json"):
        zeilen.append(f"{hashlib.sha256((d / f).read_bytes()).hexdigest()}  stimmen/{sprache}/{f}")
    liste = tmp_path / "eigen.sha256"
    liste.write_text("\n".join(zeilen if summe else zeilen[:1]) + "\n")
    return str(w), rm.pruefsummen([str(liste)])


class StimmeAusDatei:
    def __init__(self, onnx, cfg):
        self.onnx, self.cfg, self.rate = onnx, cfg, 22050


def test_stimmen_slot_laden(tmp_path):
    from saga_raum import rechner_modelle as rm
    w, summen = _slot(tmp_path)
    st = rm.stimme_laden(w, "", "stimmen", "th", summen, klasse=StimmeAusDatei)
    assert st.onnx.endswith("stimmen/th/th_TH-test-medium.onnx") and st.cfg.endswith(".onnx.json")
    assert rm.stimme_laden(w, "", "stimmen", "en", summen, klasse=StimmeAusDatei) is None       # leerer Slot
    # fester Pfad aus raum.toml geht vor dem Slot
    with pytest.raises(rm.ModellFehler, match="keine Pruefsumme"):
        rm.stimme_laden(w, "piper/anders.onnx", "stimmen", "th", summen, klasse=StimmeAusDatei)
    for ordner in ("../x", "/etc", ""):
        with pytest.raises(rm.ModellFehler, match="Stimmen-Ordner"):
            rm.stimme_laden(w, "", ordner, "th", summen, klasse=StimmeAusDatei)


@pytest.mark.parametrize("fall,muster", [
    ("ohne_summe", "keine Pruefsumme"),
    ("deutsche_im_thai_slot", "nicht fuer 'th'"),
    ("espeak_de", "nicht fuer 'th'"),
    ("ohne_rate", "sample_rate"),
    ("kein_json", "unlesbar"),
    ("zwei", "mehrere Stimmen"),
])
def test_stimmen_slot_abgelehnt(tmp_path, fall, muster):
    from saga_raum import rechner_modelle as rm
    if fall == "ohne_summe":
        w, summen = _slot(tmp_path, summe=False)
    elif fall == "deutsche_im_thai_slot":
        w, summen = _slot(tmp_path, cfg={"audio": {"sample_rate": 22050}, "language": {"code": "de_DE", "family": "de"}})
    elif fall == "espeak_de":
        w, summen = _slot(tmp_path, cfg={"audio": {"sample_rate": 22050}, "espeak": {"voice": "de"}})
    elif fall == "ohne_rate":
        w, summen = _slot(tmp_path, cfg={"audio": {}, "language": {"family": "th"}})
    elif fall == "kein_json":
        w, summen = _slot(tmp_path)
        p = os.path.join(w, "stimmen", "th", "th_TH-test-medium.onnx.json")
        with open(p, "w") as f:
            f.write("{kaputt")
        import hashlib
        summen["stimmen/th/th_TH-test-medium.onnx.json"] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    else:
        w, summen = _slot(tmp_path)
        _slot(tmp_path, name="th_TH-zweite")
    with pytest.raises(rm.ModellFehler, match=muster):
        rm.stimme_laden(w, "", "stimmen", "th", summen, klasse=StimmeAusDatei)


def test_stimmen_slot_ohne_sprachangabe_erlaubt(tmp_path):
    from saga_raum import rechner_modelle as rm
    w, summen = _slot(tmp_path, cfg={"audio": {"sample_rate": 16000}})
    assert rm.stimme_laden(w, "", "stimmen", "th", summen, klasse=StimmeAusDatei) is not None


def test_modelle_laden_stimmen_je_sprache(tmp_path, monkeypatch):
    """modelle_laden: Thai aus dem Slot, fehlende deutsche Datei -> Fehler stimme_de, leere Slots ohne Fehler."""
    from saga_raum import rechner_modelle as rm
    w, summen = _slot(tmp_path)
    monkeypatch.setattr(rm, "pruefsummen", lambda *a: summen)
    monkeypatch.setattr(rm, "Stimme", StimmeAusDatei)
    logs = []
    k = dict(rmod.STANDARD, modelle=w)
    m = rmod.modelle_laden(k, log=logs.append)
    assert sorted(m.stimmen) == ["th"]
    assert "stimme_de" in m.fehler and not {"stimme_en", "stimme_es", "stimme_ru", "stimme_th"} & set(m.fehler)
    assert "saga-raum-rechner: Stimmen th" in logs


def test_rechner_rueckfall_wav_und_lokal():
    with rechner() as (r, helfer, steuer, uhr):
        r.befehl({"cmd": "einstellen", "rueckfall": True})
        r.befehl({"cmd": "zuhoeren"})
        fertig_melden(r, helfer)
        aeusserung(r, uhr)
        a = steuer.evs("aufnahme")
        assert a and steuer.w and steuer.w[-1][:4] == b"RIFF"
        assert not r.m.stt.aufrufe                                    # Saga erkennt; lokal nichts
        r.befehl({"cmd": "stt_lokal"})                                # Saga nicht erreichbar -> lokal
        assert steuer.evs("text")[-1]["text"] == "wie spät ist es"
        assert r._letzte is None                                      # Aufnahme danach verworfen


def test_rechner_wecker_und_abbrechen():
    st = Stimme()
    with rechner(stimmen={"de": st}) as (r, helfer, steuer, uhr):
        r.befehl({"cmd": "sagen", "text": "Der Timer ist abgelaufen.", "sprache": "de", "ton": "wecker"})
        r.sprechen_warten()
        assert len(helfer.holen()) and helfer.p                       # Piepser + Stimme
        r.befehl({"cmd": "abbrechen"})
        assert helfer.evs("stopp", "cmd") and r.zustand == "lauschen"


def test_rechner_helfer_weg_mitten_in_der_ausgabe():
    with rechner() as (r, helfer, steuer, uhr):
        r.befehl({"cmd": "sagen", "text": "Hallo", "sprache": "de", "danach": "zuhoeren"})
        r.q.put(("weg", "helfer", r.helfer))
        r.schritt(0)
        assert r.zustand == "lauschen" and steuer.evs("gesprochen")
        assert steuer.evs("status")[-1]["helfer"] is False


def test_rechner_frist_ohne_rueckmeldung():
    with rechner() as (r, helfer, steuer, uhr):
        r.befehl({"cmd": "sagen", "text": "Hallo", "sprache": "de"})
        uhr.t += 30
        r.schritt(0)
        assert r.zustand == "lauschen"


def test_rechner_konfig(tmp_path):
    p = tmp_path / "raum.toml"
    p.write_text('[sprache]\nsprache = "th"\nschwelle = 2\nstille_s = 1\nwhisper = 5\n')
    k = rmod.konfig_laden(str(p))
    assert k["sprache"] == "th" and k["schwelle"] == 0.99 and k["stille_s"] == 1.0 and k["whisper"] == "whisper/base"
    assert rmod.konfig_laden(str(tmp_path / "fehlt.toml"))["sprache"] == "de"


def test_modelle_pruefsummen(tmp_path):
    from saga_raum import rechner_modelle as rm
    (tmp_path / "m").mkdir()
    (tmp_path / "m" / "a.bin").write_bytes(b"abc")
    liste = tmp_path / "s.sha256"
    liste.write_text("# x\nba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad  a.bin\n")
    summen = rm.pruefsummen([str(liste)])
    assert rm.geprueft(str(tmp_path / "m"), "a.bin", summen).endswith("a.bin")
    (tmp_path / "m" / "a.bin").write_bytes(b"abd")
    with pytest.raises(rm.ModellFehler, match="Pruefsumme falsch"):
        rm.geprueft(str(tmp_path / "m"), "a.bin", summen)
    for rel in ("b.bin", "../a.bin", "/etc/passwd"):
        with pytest.raises(rm.ModellFehler):
            rm.geprueft(str(tmp_path / "m"), rel, summen)


def test_paket_pruefsummen_vollstaendig():
    from saga_raum import rechner_modelle as rm
    hier = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    s = rm.pruefsummen([os.path.join(hier, "data", "modelle.sha256")])
    k = rmod.STANDARD
    pflicht = {k["stimme_de"], k["stimme_de"] + ".json", k["wachwort"], "wach/melspectrogram.onnx",
               "wach/embedding_model.onnx"} | {f"{k['whisper']}/{f}" for f in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")}
    assert pflicht <= set(s)


@pytest.mark.skipif(not os.environ.get("RAUM_MODELLE"), reason="nur mit echten Modellen (RAUM_MODELLE)")
def test_wake_word_wie_openwakeword():
    """Abgleich mit openwakeword.Model (falls installiert) auf derselben Aufnahme (RAUM_WAKE_WAV, 16 kHz mono)."""
    import wave
    oww = pytest.importorskip("openwakeword.model")
    from saga_raum import rechner_modelle as rm
    m = os.environ["RAUM_MODELLE"]
    with wave.open(os.environ["RAUM_WAKE_WAV"]) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    np.random.seed(1)
    ref = oww.Model(wakeword_models=[f"{m}/wach/hey_jarvis_v0.1.onnx"], melspec_model_path=f"{m}/wach/melspectrogram.onnx",
                    embedding_model_path=f"{m}/wach/embedding_model.onnx", inference_framework="onnx")
    np.random.seed(1)
    ref_s = [list(ref.predict(x[i:i + 1280]).values())[0] for i in range(0, len(x) - 1279, 1280)]
    eigen = rm.WachWort(f"{m}/wach/hey_jarvis_v0.1.onnx", f"{m}/wach/melspectrogram.onnx", f"{m}/wach/embedding_model.onnx",
                        rng=np.random.RandomState(1))
    eigen_s = [eigen.score(x[i:i + 1280]) for i in range(0, len(x) - 1279, 1280)]
    assert max(ref_s) > 0.5 and max(eigen_s) > 0.5
    assert np.max(np.abs(np.array(ref_s) - np.array(eigen_s))) < 0.02


# --- Audio-Helfer mit Attrappen fuer arecord/aplay ------------------------------------------------------------------
def test_audio_helfer(tmp_path):
    from saga_raum.audio_helfer import Helfer
    pfad = str(tmp_path / "audio.sock")
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(pfad)
    srv.listen(1)
    ausgabe = tmp_path / "gespielt.raw"
    aufnahme = [sys.executable, "-c", "import sys,time\nwhile True:\n sys.stdout.buffer.write(b'\\x07\\x00'*1280); sys.stdout.flush(); time.sleep(0.02)"]
    h = Helfer(pfad, aufnahme=aufnahme, wiedergabe=lambda rate: [sys.executable, "-c",
               f"import sys; open({str(ausgabe)!r},'wb').write(sys.stdin.buffer.read())"], log=lambda m: None)
    t = threading.Thread(target=h.lauf, daemon=True)
    t.start()
    c, _ = srv.accept()
    g = Gegenueber(c)
    assert rahmen.json_lesen(rahmen.lesen(c)[1])["ev"] == "hallo"
    c.settimeout(0.3)
    with pytest.raises(socket.timeout):                         # ohne Befehl: Mikrofon zu, kein Audio
        rahmen.lesen(c)
    g.senden({"cmd": "mikro", "an": True})
    c.settimeout(5)
    art, b = rahmen.lesen(c)
    assert art == b"A" and len(b) == 2560 and b[:2] == b"\x07\x00"
    g.senden({"cmd": "mikro", "an": False})
    g.senden({"cmd": "spielen", "id": 7, "rate": 22050})
    c.sendall(rahmen.packen(b"P", b"\x01\x00" * 100))
    g.senden({"cmd": "ende", "id": 7})
    evs = []
    ende = time.monotonic() + 5
    while time.monotonic() < ende and not any(e.get("ev") == "fertig" for e in evs):
        art, b = rahmen.lesen(c)
        if art == b"J":
            evs.append(rahmen.json_lesen(b))
    assert [e["ev"] for e in evs if e.get("id") == 7] == ["start", "fertig"]
    assert ausgabe.read_bytes() == b"\x01\x00" * 100
    g.senden({"cmd": "spielen", "id": 8, "rate": 12345})        # unbekannte Rate: nichts starten
    c.settimeout(5)
    while True:
        art, b = rahmen.lesen(c)
        if art == b"J" and rahmen.json_lesen(b).get("id") == 8:
            assert rahmen.json_lesen(b) == {"ev": "fertig", "id": 8, "fehler": "rate"}
            break
    h.anhalten()
    c.close()
    srv.close()
    t.join(5)
    assert sorted(os.listdir(tmp_path)) == ["audio.sock", "gespielt.raw"]   # keine Aufnahme-Dateien


def test_audio_helfer_mikro_aus_waehrend_des_starts(monkeypatch):
    """'mikro aus' kommt, waehrend arecord startet: die Aufnahme darf danach nicht weiterlaufen."""
    from saga_raum import audio_helfer
    a, b = socket.socketpair()
    h = audio_helfer.Helfer("/nicht-da", aufnahme=[sys.executable, "-c", "import time; time.sleep(30)"],
                            log=lambda m: None)
    h.sock = a
    echt = subprocess.Popen
    gestartet = []

    def popen(*args, **kw):
        p = echt(*args, **kw)
        gestartet.append(p)
        h.mikro(False)                       # Befehl trifft ein, bevor _aufnahme den Prozess kennt
        return p
    monkeypatch.setattr(audio_helfer.subprocess, "Popen", popen)
    h._mikro_an = True
    t = threading.Thread(target=h._aufnahme, daemon=True)
    t.start()
    t.join(10)
    assert not t.is_alive() and len(gestartet) == 1
    assert gestartet[0].wait(timeout=5) is not None and h._mikro is None
    a.close()
    b.close()


# --- Sprachkette in saga-raum gegen die Server-Attrappe ----------------------------------------------------------------
class RechnerAttrappe:
    """Steuer-Socket wie der Rechner: nimmt Befehle an, schickt Ereignisse."""

    def __init__(self, pfad):
        self.pfad, self.cmds, self.w, self.server = pfad, [], None, None
        self.verbunden = asyncio.Event()

    async def starten(self):
        self.server = await asyncio.start_unix_server(self._neu, self.pfad)
        return self

    async def _neu(self, reader, writer):
        self.w = writer
        self.verbunden.set()
        try:
            while True:
                art, b = await rahmen.lesen_async(reader)
                self.cmds.append(rahmen.json_lesen(b))
        except (EOFError, OSError):
            pass

    def senden(self, d, wav=None):
        self.w.write(rahmen.json_packen(d) + (rahmen.packen(b"W", wav) if wav is not None else b""))

    def letzte(self, cmd):
        return [c for c in self.cmds if c.get("cmd") == cmd]

    async def stoppen(self):
        if self.w:
            self.w.close()
        self.server.close()


async def warte_bis(fn, timeout=10.0, was="Bedingung"):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        if fn():
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"{was} nicht erreicht")


async def hoert(ra, d):
    """Wie im echten Ablauf: vor Text und Aufnahme meldet der Rechner Wake Word oder Zuhoeren (phase "hoert")."""
    ra.senden({"ev": "wach"})
    await warte_bis(lambda: d.sprachkette.phase == "hoert", was="phase hoert")


@contextlib.asynccontextmanager
async def kette(ui=False, rechner_da=True, vorher=None, roh=None):
    att = await Attrappe(P_ATT).starten()
    tmp = tempfile.mkdtemp(prefix="raum-sprache-")
    pfad = os.path.join(tmp, "steuer.sock")
    logs = []
    if vorher:                                   # gemerkte Einstellungen vom letzten Lauf (z. B. 3193 mikro_aus)
        Einstellungen(tmp).setzen(**vorher)
    if roh is not None:                          # 3227: einstellungen.json mit genau diesem Inhalt (z. B. kaputt)
        with open(os.path.join(tmp, "einstellungen.json"), "wb") as f:
            f.write(roh)
    k = Konfig(saga_adresse=att.adresse, port=P_UI, zustand_dir=tmp, sprache_socket=pfad)
    d = Dienst(k, geheim.Speicher(tmp, "datei", log=logs.append), Einstellungen(tmp), "raum/9.9.9-test",
               ssl_kontext=att.client_ssl(), log=logs.append, rng=random.Random(5))
    d.min_poll_s, d.zustand_s, d.offline, d.sperre_zeiten = 0.01, 0.2, (0.05, 0.2), (0.05, 0.4)
    ra = await RechnerAttrappe(pfad).starten() if rechner_da else None
    runner = None
    if ui:
        runner = web.AppRunner(app_bauen(d, P_UI), access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", P_UI).start()
    d.starten()
    try:
        await warte_bis(lambda: d.kopplung and d.kopplung.get("status") == "wartet", was="Kopplung")
        att.einloesen()
        await warte_bis(lambda: d.ansicht() in ("gekoppelt", "ruhe") and d.zustand, was="Betrieb")
        if ra:
            await asyncio.wait_for(ra.verbunden.wait(), 10)
            ra.senden({"ev": "status", "helfer": True, "mikro": True, "laden": False, "wach": True, "stt": True,
                       "stimmen": ["de"], "zustand": "lauschen"})
            if not (vorher or {}).get("mikro_aus") and roh is None:
                await warte_bis(lambda: ra.letzte("einstellen") and ra.letzte("einstellen")[-1]["aktiv"], was="aktiv")
            await warte_bis(lambda: d.sprachkette.rechner, was="Status")
        yield att, d, ra, logs
    finally:
        await d.beenden()
        if ra:
            await ra.stoppen()
        if runner:
            await runner.cleanup()
        await att.stoppen()


def test_kette_antwort_karten_timer_folgefrage_und_messung():
    async def t():
        async with kette() as (att, d, ra, logs):
            assert d.sprachkette.mikro() == ("bereit", "")
            att.sprache_antworten.append(lambda a, b: {
                "sagen": "Milch steht drauf. Noch etwas?", "sprache": "de",
                "karten": [a.karte_eintrag("Hafermilch")], "client_actions": [{"art": "timer", "name": "Nudeln", "sekunden": 480}],
                "weiter_zuhoeren": True, "gespraech": "gs_eins"})
            ra.senden({"ev": "wach", "score": 0.8})
            await warte_bis(lambda: d.sprachkette.phase == "hoert")
            assert d.schnappschuss()["sprache"]["mikro"] == "hoert"
            t0 = time.monotonic()
            ra.senden({"ev": "text", "text": "setz Milch auf die Einkaufsliste", "t_satzende": t0 - 1.5, "stt_s": 0.9,
                       "stille_s": 1.4})
            await warte_bis(lambda: ra.letzte("sagen"), was="sagen")
            s = ra.letzte("sagen")[-1]
            assert s == {"cmd": "sagen", "text": "Milch steht drauf. Noch etwas?", "sprache": "de", "danach": "zuhoeren"}
            assert att.sprache_anfragen[-1] == {"text": "setz Milch auf die Einkaufsliste", "sprache": "de", "kann": ["nachlesen", "player"]}
            sp = d.schnappschuss()["sprache"]
            assert sp["phase"] == "antwort" and sp["karten"][0]["art"] == "eintrag" and sp["karten"][0]["undo"]
            assert [x["name"] for x in d.timer] == ["Nudeln"] and 479 < d.timer[0]["ende"] - time.time() <= 480
            ra.senden({"ev": "spricht", "t_start": time.monotonic()})
            await warte_bis(lambda: d.sprachkette.messungen)
            assert 1.4 < d.sprachkette.messungen[-1] < 5
            zeile = [z for z in logs if "Sprachantwort" in z][-1]
            assert "Milch" not in zeile and "Einkauf" not in zeile
            # Rueckgaengig ueber die Karte (lokale ID -> rg_-Token)
            st, r = await d.rueckgaengig(sp["karten"][0]["undo"])
            assert st == 200 and not any(e["text"] == "Hafermilch" for e in att.listen[0]["eintraege"])
            # Folgefrage mit derselben gespraech-ID
            ra.senden({"ev": "zuhoeren", "folge": True})
            await warte_bis(lambda: d.sprachkette.phase == "hoert" and d.sprachkette.folge)
            ra.senden({"ev": "text", "text": "Brot", "t_satzende": time.monotonic()})
            await warte_bis(lambda: len(att.sprache_anfragen) == 2)
            assert att.sprache_anfragen[-1]["gespraech"] == "gs_eins"
            # Text nie im Log
            alles = "\n".join(logs)
            assert "Milch" not in alles and "Brot" not in alles
    run(t())


@pytest.mark.parametrize("fall", ["ki_aus", "zu_viele", "entkoppelt", "offline"])
def test_kette_fehler_werden_gesagt(fall):
    async def t():
        async with kette() as (att, d, ra, logs):
            if fall == "ki_aus":
                att.sprache_antworten.append((503, {"code": "raum_ki_aus", "grund": "kein Schluessel!", "sagen": "Der Sprachassistent ist nicht eingerichtet."}, {}))
                erwartet = "Der Sprachassistent ist nicht eingerichtet."
            elif fall == "zu_viele":
                att.sprache_antworten.append((429, {"code": "raum_zu_viele", "error": "Zu viele Anfragen – bitte kurz warten."},
                                              {"Retry-After": "5"}))
                erwartet = "Zu viele Anfragen – bitte kurz warten."
            elif fall == "entkoppelt":
                att.erzwingen("/sprache", 401, {"code": "raum_gesperrt"})
                erwartet = "Dieses Display ist gerade gesperrt."
            else:
                await att.stoppen()
                erwartet = "Ich erreiche Saga gerade nicht. Bitte versuch es gleich noch einmal."
            await hoert(ra, d)
            ra.senden({"ev": "text", "text": "hallo", "t_satzende": time.monotonic()})
            await warte_bis(lambda: ra.letzte("sagen"), was="sagen")
            assert ra.letzte("sagen")[-1]["text"] == erwartet and ra.letzte("sagen")[-1]["danach"] == "ruhe"
            assert d.sprachkette.phase == "antwort"
            z = [x for x in logs if "Sprachanfrage nicht beantwortet" in x]
            assert z and "hallo" not in z[-1] and erwartet not in z[-1]
            if fall == "ki_aus":
                assert "Offline 503 raum_ki_aus" in z[-1]
            ra.senden({"ev": "gesprochen"})
            await warte_bis(lambda: d.sprachkette.bis > 0)
    run(t())


def test_kette_fehler_ohne_sagen_nie_fremde_sprache_mit_deutscher_stimme():
    """3029: aelterer Server liefert 429/500 nur mit "error" in der Kontosprache (hier Thai): eigener deutscher Satz mit
    sprache de, nie der fremde Text; liefert der Server sagen + sprache, gilt das (ohne Stimme nur als Text)."""
    async def t():
        async with kette() as (att, d, ra, logs):
            att.sprache_antworten.append((429, {"code": "raum_zu_viele", "error": "คำขอมากเกินไป – โปรดรอสักครู่"}, {"Retry-After": "5"}))
            att.sprache_antworten.append((500, {"code": "raum_ki_fehler", "grund": "intern", "error": "เกิดข้อผิดพลาด"}, {}))
            att.sprache_antworten.append((429, {"code": "raum_zu_viele", "error": "คำขอมากเกินไป", "sagen": "คำขอมากเกินไป", "sprache": "th"},
                                          {"Retry-After": "5"}))
            erwartet = [("Zu viele Anfragen – bitte kurz warten.", "de"), ("Ich erreiche Saga gerade nicht. Bitte versuch es gleich noch einmal.", "de")]
            for text, sp in erwartet:
                await hoert(ra, d)
                n = len(ra.letzte("sagen"))
                ra.senden({"ev": "text", "text": "hallo", "t_satzende": time.monotonic()})
                await warte_bis(lambda: len(ra.letzte("sagen")) > n, was="sagen")
                c = ra.letzte("sagen")[-1]
                assert c["text"] == text and c["sprache"] == sp, c
                assert d.sprachkette.sagen_sprache == "de" and d.sprachkette.nur_text is False
                ra.senden({"ev": "gesprochen"})
                await d.sprachkette.schliessen()
            # neuer Server: sagen + sprache th, keine Thai-Stimme -> deutsche Ansage, Antwort als Text
            await hoert(ra, d)
            n = len(ra.letzte("sagen"))
            ra.senden({"ev": "text", "text": "hallo", "t_satzende": time.monotonic()})
            await warte_bis(lambda: len(ra.letzte("sagen")) > n, was="sagen")
            c = ra.letzte("sagen")[-1]
            assert c["sprache"] == "de" and "Thai" in c["text"] and d.sprachkette.nur_text is True, c
            assert d.sprachkette.sagen == "คำขอมากเกินไป" and d.sprachkette.sagen_sprache == "th"
    run(t())


@pytest.mark.parametrize("name,vorgelesen", [("Ei", True), ("Äpfel 2", True), ("ชา", False), ("Чай", False), ("Tee ชา", False)])
def test_kette_timer_name_in_fremder_schrift_wird_nicht_vorgelesen(name, vorgelesen):
    """3029: ein Timer-Name in Thai/Kyrillisch wird von der deutschen Stimme nicht gelesen; er steht im Hinweis als Text."""
    async def t():
        async with kette() as (att, d, ra, logs):
            d.timer.append({"id": "x", "name": name, "ende": time.time() + 0.1, "dauer": 1})
            await warte_bis(lambda: [c for c in ra.letzte("sagen") if c.get("ton") == "wecker"], timeout=5, was="Wecker")
            c = [c for c in ra.letzte("sagen") if c.get("ton") == "wecker"][-1]
            assert c["sprache"] == "de"
            assert c["text"] == (f"Der Timer {name} ist abgelaufen." if vorgelesen else "Dein Timer ist abgelaufen."), c
            assert name in d.hinweis
    run(t())


def test_kette_502_behaelt_karten_und_timer():
    """raum_ki_fehler (502) nach schon gelaufenen Werkzeugen: Karte mit Rueckgaengig und Timer bleiben erhalten."""
    async def t():
        async with kette() as (att, d, ra, logs):
            att.sprache_antworten.append(lambda a, b: (502, {
                "error": "Das hat gerade nicht geklappt.", "code": "raum_ki_fehler", "grund": "dienst", "sprache": "de",
                "karten": [a.karte_eintrag("Tee")], "client_actions": [{"art": "timer", "name": "Ei", "sekunden": 60}],
                "weiter_zuhoeren": False, "gespraech": None, "sagen": "Das hat gerade nicht geklappt."}, {}))
            await hoert(ra, d)
            ra.senden({"ev": "text", "text": "Tee auf die Liste und Timer eine Minute", "t_satzende": time.monotonic()})
            await warte_bis(lambda: ra.letzte("sagen"), was="sagen")
            assert ra.letzte("sagen")[-1]["text"] == "Das hat gerade nicht geklappt."
            assert ra.letzte("sagen")[-1]["danach"] == "ruhe"
            sp = d.schnappschuss()["sprache"]
            assert sp["karten"] and sp["karten"][0]["art"] == "eintrag" and sp["karten"][0]["undo"]
            assert [x["name"] for x in d.timer] == ["Ei"]
    run(t())


def test_kette_unsinn_vom_rechner_beendet_nichts():
    """Werte, an denen ereignis() scheitert (riesige Zahl), verwirft saga-raum; die Verbindung bleibt."""
    async def t():
        async with kette() as (att, d, ra, logs):
            ra.senden({"ev": "wach"})
            await warte_bis(lambda: d.sprachkette.phase == "hoert")
            ra.w.write(rahmen.packen(b"J", b'{"ev": "pegel", "v": 1' + b"0" * 400 + b"}"))
            await warte_bis(lambda: any("verworfen" in z for z in logs), was="verworfen")
            ra.senden({"ev": "leer"})
            await warte_bis(lambda: d.sprachkette.phase == "antwort", was="weiter verbunden")   # 3047: "nicht verstanden"
            assert d.sprachkette._w is not None
    run(t())


def test_kette_leer_und_stt_fehler():
    async def t():
        async with kette() as (att, d, ra, logs):
            ra.senden({"ev": "wach"})
            ra.senden({"ev": "leer"})                                   # 3047: nach dem Wake Word -> "nicht verstanden"
            await warte_bis(lambda: ra.letzte("sagen"), was="sagen")
            assert ra.letzte("sagen")[-1] == {"cmd": "sagen", "text": "Ich hab dich nicht verstanden.", "sprache": "de",
                                              "danach": "ruhe"}
            ra.cmds.clear()
            ra.senden({"ev": "wach"})
            await warte_bis(lambda: d.sprachkette.phase == "hoert")
            ra.senden({"ev": "text", "text": "", "fehler": "stt"})
            await warte_bis(lambda: ra.letzte("sagen"))
            assert ra.letzte("sagen")[-1]["text"] == "Ich kann gerade keine Sprache erkennen."
            assert not att.sprache_anfragen
    run(t())


def test_kette_rueckfall_ueber_saga():
    async def t():
        async with kette() as (att, d, ra, logs):
            assert ra.letzte("einstellen")[-1]["rueckfall"] is False
            att.hoeren_status.update(an=True, formate=["ogg", "wav"])
            d.sprachkette._hoeren_naechste = 0
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["rueckfall"] is True, was="Rueckfall an")
            wav = rmod.wav(np.zeros(16000, dtype=np.int16))
            await hoert(ra, d)
            ra.senden({"ev": "aufnahme", "sprache": "de", "t_satzende": time.monotonic(), "dauer": 1.0}, wav)
            await warte_bis(lambda: att.sprache_anfragen, was="sprache")
            assert att.hoeren_bodies[-1] == ("audio/wav", len(wav), "de")
            assert att.sprache_anfragen[-1]["text"] == "wie spät ist es"
            assert ra.letzte("verwerfen")
            # Saga verweigert (Schalter inzwischen aus) -> lokal erkennen, Rueckfall aus
            att.hoeren_status["an"] = False
            await hoert(ra, d)
            ra.senden({"ev": "aufnahme", "sprache": "de"}, wav)
            await warte_bis(lambda: ra.letzte("stt_lokal"), was="stt_lokal")
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["rueckfall"] is False)
    run(t())


def test_kette_ohne_rechner_und_ui():
    async def t():
        async with kette(ui=True, rechner_da=False) as (att, d, ra, logs):
            sp = d.schnappschuss()["sprache"]
            assert sp["mikro"] == "aus" and sp["grund"] == "kein_rechner"
            o = {"Origin": UI, "Content-Type": "application/json"}
            async with aiohttp.ClientSession() as s:
                async with s.post(UI + "/api/zuhoeren", data="{}", headers=o) as r:
                    assert r.status == 409
                async with s.post(UI + "/api/timer_stopp", data='{"id": "x"}', headers=o) as r:
                    assert r.status == 404
            d.timer.append({"id": "t1", "name": "Tee", "ende": time.time() + 60, "dauer": 60})
            async with aiohttp.ClientSession() as s:
                async with s.post(UI + "/api/timer_stopp", data='{"id": "t1"}', headers=o) as r:
                    assert r.status == 200
            assert d.timer == []
            assert any("Sprachdienst nicht erreichbar" in z for z in logs)
    run(t())


def test_kette_timer_laeuft_ab():
    async def t():
        async with kette() as (att, d, ra, logs):
            att.sprache_antworten.append({"sagen": "Timer läuft.", "client_actions": [{"art": "timer", "name": "Ei", "sekunden": 1}]})
            await hoert(ra, d)
            ra.senden({"ev": "text", "text": "timer eine sekunde"})
            await warte_bis(lambda: d.timer)
            await warte_bis(lambda: [c for c in ra.letzte("sagen") if c.get("ton") == "wecker"], timeout=5, was="Wecker")
            assert not d.timer and "Ei" in d.hinweis
    run(t())


def test_kette_sperre_schaltet_mikro_ab():
    async def t():
        async with kette() as (att, d, ra, logs):
            att.erzwingen("/zustand", 403, {"code": "raum_gesperrt"}, dauer=True)
            d.jetzt_abfragen()
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["aktiv"] is False, was="inaktiv")
            att.aufheben()
            d.jetzt_abfragen()
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["aktiv"] is True, timeout=15, was="wieder aktiv")
    run(t())


def test_kette_ohne_stimme_deutsche_ansage_und_text():
    """3022: Sprache th ohne Thai-Stimme: Saga antwortet auf Thai, die deutsche Stimme sagt nur die Ansage, die Antwort
    steht als Text da (laenger). Eigene Fehlertexte bleiben Deutsch. Mit Thai-Stimme wird die Antwort gesprochen."""
    async def t():
        async with kette() as (att, d, ra, logs):
            att.zustand_extra = {"sprache": "th"}
            d.jetzt_abfragen()
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["sprache"] == "th", was="th")
            att.sprache_antworten.append({"sagen": "ตอนนี้เที่ยงตรงค่ะ", "sprache": "th"})
            await hoert(ra, d)
            ra.senden({"ev": "text", "text": "กี่โมงแล้ว"})
            await warte_bis(lambda: ra.letzte("sagen"), was="sagen")
            assert att.sprache_anfragen[-1]["sprache"] == "th"                  # nicht mehr "de" ohne Stimme
            assert ra.letzte("sagen")[-1] == {"cmd": "sagen", "sprache": "de", "danach": "ruhe",
                                              "text": "Für Thai habe ich noch keine Stimme – die Antwort steht auf dem Display."}
            sp = d.schnappschuss()["sprache"]
            assert sp["phase"] == "antwort" and sp["sagen"] == "ตอนนี้เที่ยงตรงค่ะ" and sp["nur_text"] is True
            assert sp["sagen_sprache"] == "th"
            ra.senden({"ev": "gesprochen"})
            await warte_bis(lambda: d.sprachkette.bis > 0)
            assert d.sprachkette.bis - time.time() > 25                          # Zeit zum Lesen
            # eigener Fehlertext (gesperrt) ist Deutsch und wird gesprochen
            att.erzwingen("/sprache", 401, {"code": "raum_gesperrt"})
            await hoert(ra, d)
            ra.senden({"ev": "text", "text": "hallo"})
            await warte_bis(lambda: len(ra.letzte("sagen")) == 2, was="sagen 2")
            assert ra.letzte("sagen")[-1]["text"] == "Dieses Display ist gerade gesperrt."
            assert ra.letzte("sagen")[-1]["sprache"] == "de" and d.schnappschuss()["sprache"]["nur_text"] is False
            await warte_bis(lambda: d.sperre is None and d.zustand, timeout=15, was="wieder frei")
            # mit Thai-Stimme: die Antwort selbst
            ra.senden({"ev": "status", "helfer": True, "mikro": True, "laden": False, "wach": True, "stt": True,
                       "stimmen": ["de", "th"], "zustand": "lauschen"})
            await warte_bis(lambda: "th" in (d.sprachkette.rechner or {}).get("stimmen", []))
            att.sprache_antworten.append({"sagen": "สวัสดีค่ะ", "sprache": "th"})
            await hoert(ra, d)
            ra.senden({"ev": "text", "text": "สวัสดี"})
            await warte_bis(lambda: len(ra.letzte("sagen")) == 3, was="sagen 3")
            assert ra.letzte("sagen")[-1] == {"cmd": "sagen", "text": "สวัสดีค่ะ", "sprache": "th", "danach": "ruhe"}
            assert d.schnappschuss()["sprache"]["nur_text"] is False
    run(t())


def test_kette_sprache_vom_server():
    """3018: Sprache aus /zustand gilt (Rechner per einstellen, POST /sprache), raum.toml nur als Rueckfall."""
    async def t():
        async with kette() as (att, d, ra, logs):
            kette_ = d.sprachkette
            assert kette_.sprache == "de" and ra.letzte("einstellen")[-1]["sprache"] == "de"     # aelterer Server: raum.toml
            assert d.zustand["sprache"] == "" and d.zustand["assistent"] == ""
            ra.senden({"ev": "status", "helfer": True, "mikro": True, "laden": False, "wach": True, "stt": True,
                       "stimmen": ["de", "th"], "zustand": "lauschen"})
            kette_.gespraech, kette_.gespraech_bis = "gs_alt", time.monotonic() + 60
            att.zustand_extra = {"sprache": "th", "assistent": "  Marin  "}
            d.jetzt_abfragen()
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["sprache"] == "th", was="einstellen th")
            assert d.zustand["sprache"] == "th" and d.zustand["assistent"] == "Marin" and kette_.gespraech is None
            n = len(ra.letzte("einstellen"))
            d.jetzt_abfragen()
            await asyncio.sleep(0.4)
            assert len(ra.letzte("einstellen")) == n                                             # gleich -> nichts senden
            await hoert(ra, d)
            ra.senden({"ev": "text", "text": "wie spät ist es"})
            await warte_bis(lambda: att.sprache_anfragen, was="sprache")
            assert att.sprache_anfragen[-1] == {"text": "wie spät ist es", "sprache": "th", "kann": ["nachlesen", "player"]}
            # offline: die zuletzt gemeldete Sprache bleibt
            att.erzwingen("/zustand", 503, {"error": "weg"}, dauer=True)
            d.jetzt_abfragen()
            await warte_bis(lambda: d.offline_info, was="offline")
            assert kette_.sprache == "th"
            att.aufheben()
            # unbekannte Sprache bzw. Feld fehlt (Server zurueckgerollt) -> raum.toml
            att.zustand_extra = {"sprache": "fr"}
            d.jetzt_abfragen()
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["sprache"] == "de", timeout=15, was="zurueck auf raum.toml")
            assert any("Sprache th -> de (raum.toml)" in z for z in logs)
    run(t())


def test_kette_sprachwechsel_waehrend_anfrage_beendet_gespraech():
    """3018: wechselt die Sprache, waehrend POST /sprache laeuft, uebernimmt die Antwort ihre gespraech-ID nicht."""
    async def t():
        async with kette() as (att, d, ra, logs):
            kette_ = d.sprachkette
            ra.senden({"ev": "status", "helfer": True, "mikro": True, "laden": False, "wach": True, "stt": True,
                       "stimmen": ["de", "th"], "zustand": "lauschen"})
            att.zustand_extra = {"sprache": "th"}
            d.jetzt_abfragen()
            await warte_bis(lambda: kette_.sprache == "th", was="sprache th")

            def antwort(a, b):
                a.zustand_extra = {"sprache": "de"}  # in Saga umgestellt ...
                kette_.server_sprache("de")          # ... und per /zustand gemeldet, waehrend die Anfrage laeuft
                return {"sagen": "ตอนนี้เที่ยงตรง", "sprache": "th", "gespraech": "gs_alt_th"}
            att.sprache_antworten.append(antwort)
            await hoert(ra, d)
            ra.senden({"ev": "text", "text": "กี่โมงแล้ว"})
            await warte_bis(lambda: ra.letzte("sagen"), was="sagen")
            assert kette_.sprache == "de" and kette_.gespraech is None
            assert ra.letzte("sagen")[-1]["sprache"] == "th"             # die Antwort selbst mit ihrer Stimme
    run(t())


def test_zustand_bereinigen_sprache_und_name():
    from saga_raum.dienst import zustand_bereinigen
    z = zustand_bereinigen({"sprache": "ru", "assistent": "A" * 80})
    assert z["sprache"] == "ru" and z["assistent"] == "A" * 30
    z = zustand_bereinigen({"sprache": ["de"], "assistent": 5})
    assert z["sprache"] == "" and z["assistent"] == ""


def test_zustand_bereinigen_theme():
    # 3027: nur bekannte Themes; aeltere Server ohne Feld und Unsinn -> "" (Hell wie bisher)
    from saga_raum.dienst import zustand_bereinigen
    for t in ("hell", "dunkel", "saga", "sayuri", "pergament"):
        assert zustand_bereinigen({"theme": t})["theme"] == t
    for t in (None, "", "Saga", "neon", ["saga"], 5, "saga<script>"):
        assert zustand_bereinigen({"theme": t})["theme"] == ""
    assert zustand_bereinigen({})["theme"] == ""


def test_konfig_sprache(tmp_path):
    p = tmp_path / "raum.toml"
    p.write_text('[sprache]\nan = false\nsprache = "th"\nsteuer = "/run/x.sock"\nstille_s = 1.2\n')
    k = laden(str(p))
    assert (k.sprache_an, k.sprache, k.sprache_socket) == (False, "th", "/run/x.sock")
    p.write_text('[sprache]\nsprache = "fr"\n')
    with pytest.raises(KonfigFehler):
        laden(str(p))


# --- Nacharbeiten 11b (Bugs-DB 3019) -------------------------------------------------------------------------------
def test_kette_schliessen_waehrend_erkennung_verwirft_text_und_aufnahme():
    async def t():
        async with kette() as (att, d, ra, logs):
            ra.senden({"ev": "wach"})
            await warte_bis(lambda: d.sprachkette.phase == "hoert")
            ra.senden({"ev": "erkenne"})
            await warte_bis(lambda: d.sprachkette.phase == "denkt")
            st, _ = await d.sprache_schliessen()
            assert st == 200 and d.sprachkette.phase == "ruhe"
            ra.senden({"ev": "text", "text": "Hafermilch auf die Liste", "t_satzende": time.monotonic()})
            wav = rmod.wav(np.zeros(16000, dtype=np.int16))
            ra.senden({"ev": "aufnahme", "sprache": "de", "t_satzende": time.monotonic()}, wav)
            await warte_bis(lambda: ra.letzte("verwerfen"), was="verwerfen")
            await asyncio.sleep(0.3)
            assert not att.sprache_anfragen and not att.hoeren_bodies and not ra.letzte("sagen")
            assert d.sprachkette.phase == "ruhe" and d.sprachkette.erkannt == "" and d.sprachkette.sagen == ""
            # naechste Aeusserung geht wieder normal
            ra.senden({"ev": "wach"})
            await warte_bis(lambda: d.sprachkette.phase == "hoert")
            ra.senden({"ev": "text", "text": "Brot", "t_satzende": time.monotonic()})
            await warte_bis(lambda: att.sprache_anfragen, was="Anfrage")
    run(t())


def test_kette_kein_upload_wenn_rueckfall_lokal_aus():
    async def t():
        async with kette() as (att, d, ra, logs):
            assert d.sprachkette.rueckfall is False
            ra.senden({"ev": "wach"})
            await warte_bis(lambda: d.sprachkette.phase == "hoert")
            wav = rmod.wav(np.zeros(16000, dtype=np.int16))
            ra.senden({"ev": "aufnahme", "sprache": "de", "t_satzende": time.monotonic()}, wav)
            await warte_bis(lambda: ra.letzte("stt_lokal"), was="stt_lokal")
            assert not att.hoeren_bodies and not att.sprache_anfragen
    run(t())


def test_rechner_konfig_max_s_begrenzt(tmp_path):
    p = tmp_path / "raum.toml"
    meldungen = []
    for roh, soll in (("120", rmod.MAX_S_GRENZE), ("30", 30.0), ("12.5", 12.5), ("0", rmod.MAX_S_MIN), ("-5", rmod.MAX_S_MIN),
                      ("nan", rmod.STANDARD["max_s"]), ("inf", rmod.MAX_S_GRENZE)):
        p.write_text(f"[sprache]\nmax_s = {roh}\n")
        meldungen.clear()
        assert rmod.konfig_laden(str(p), log=meldungen.append)["max_s"] == soll, roh
        assert bool(meldungen) == (roh not in ("30", "12.5")), roh
    p.write_text("[sprache]\nmax_s = 120\n")
    meldungen.clear()
    rmod.konfig_laden(str(p), log=meldungen.append)
    assert len(meldungen) == 1 and "max_s 120" in meldungen[0] and "30" in meldungen[0]
    assert rmod.konfig_laden(str(tmp_path / "fehlt.toml"), log=meldungen.append)["max_s"] == 8.0
    # eine Aufnahme mit der Obergrenze passt als WAV in einen Rahmen
    assert len(rmod.wav(np.zeros(int(rmod.MAX_S_GRENZE * rahmen.PCM_RATE), dtype=np.int16))) <= rahmen.MAX[b"W"]


def test_echter_rechner_meldet_vor_jeder_aeusserung_wach_oder_zuhoeren():
    """Pruefung 3019: Die Sprachkette verwirft text/aufnahme in phase "ruhe". Mit dem echten Rechner (Attrappen-Modelle)
    erreicht jede Aeusserung die Sprachkette: Wake Word, Antippen, Folgefrage (weiter_zuhoeren), Rueckfall ueber Saga,
    Rueckfall lokal aus (stt_lokal) und Folgefrage ohne Stimme."""
    from saga_raum.sprache import Sprachkette

    class Client:
        def __init__(self):
            self.texte, self.wavs, self.antworten = [], [], []

        async def sprache(self, token, text, sprache, gid):
            self.texte.append(text)
            return self.antworten.pop(0) if self.antworten else {"sagen": "Gut.", "sprache": "de"}

        async def hoeren(self, token, wav, sprache):
            self.wavs.append(len(wav))
            return {"text": "über saga erkannt"}

    class D:
        phase, sperre, _tok = "betrieb", None, "sgr_" + "A" * 43

        def __init__(self):
            self.timer, self.c = [], Client()

        def melden(self):
            pass

        def jetzt_abfragen(self):
            pass

        def _undo_merken(self, x):
            return None

        def _token(self):
            return self._tok

        def _client(self):
            return self.c

    async def t():
        d = D()
        kette_ = Sprachkette(d, log=lambda m: None)
        with rechner() as (r, helfer, steuer, uhr):
            kette_._w = object()                                       # nur fuer mikro(); senden geht direkt an den Rechner
            kette_.senden = lambda x: (r.befehl(x), True)[1]
            reader = asyncio.StreamReader()
            lesen = asyncio.ensure_future(kette_._lesen(reader))
            steuer.s.setblocking(False)

            async def pumpen():
                for _ in range(5):
                    try:
                        while True:
                            b = steuer.s.recv(1 << 20)
                            if not b:
                                break
                            reader.feed_data(b)
                    except BlockingIOError:
                        pass
                    for _ in range(5):
                        await asyncio.sleep(0)
                    await asyncio.sleep(0.01)

            async def sprechen():
                await pumpen()
                fertig_melden(r, helfer)                               # Piep bzw. Antwort zu Ende
                await pumpen()
                assert r.zustand == "aufnahme" and kette_.phase == "hoert"
                uhr.t += 0.2
                aeusserung(r, uhr)
                await pumpen()

            # 1. Wake Word; Antwort mit Folgefrage
            d.c.antworten.append({"sagen": "Auf welche Liste?", "sprache": "de", "weiter_zuhoeren": True})
            speisen(r, uhr, [block()] * 10 + [block(WACH)])
            await sprechen()
            assert d.c.texte == ["wie spät ist es"]
            # 2. Folgefrage ohne Wake Word (nach der gesprochenen Antwort)
            await sprechen()
            assert d.c.texte == ["wie spät ist es"] * 2 and kette_.phase == "antwort"
            fertig_melden(r, helfer)
            await pumpen()
            # 3. Antippen
            await pumpen()
            assert (await kette_.zuhoeren())[0] == 200
            await sprechen()
            assert len(d.c.texte) == 3
            fertig_melden(r, helfer)
            await pumpen()
            # 4. Rueckfall ueber Saga (WAV an Saga, Text von Saga)
            kette_.rueckfall = True
            r.befehl({"cmd": "einstellen", "rueckfall": True})
            speisen(r, uhr, [block()] * 10 + [block(WACH)])
            await sprechen()
            assert d.c.wavs and d.c.texte[-1] == "über saga erkannt"
            fertig_melden(r, helfer)
            await pumpen()
            # 5. Rueckfall beim Rechner noch an, in saga-raum schon aus: lokal erkannt, kein Upload
            kette_.rueckfall = False
            n_wav = len(d.c.wavs)
            speisen(r, uhr, [block()] * 10 + [block(WACH)])
            await sprechen()
            assert len(d.c.wavs) == n_wav and d.c.texte[-1] == "wie spät ist es" and len(d.c.texte) == 5
            fertig_melden(r, helfer)
            await pumpen()
            # 6. Folgefrage ohne Stimme fuer die Sprache (Antwort nur als Text, deutsche Ansage)
            r.befehl({"cmd": "einstellen", "rueckfall": False})
            d.c.antworten.append({"sagen": "สวัสดี", "sprache": "th", "weiter_zuhoeren": True})
            speisen(r, uhr, [block()] * 10 + [block(WACH)])
            await sprechen()
            await sprechen()
            assert len(d.c.texte) == 7
            lesen.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await lesen
    run(t())


# --- Folgemodus (3045) und "nicht verstanden" (3047) ------------------------------------------------------------------
async def frage(att, d, ra, antwort, folge=False, text="frage"):
    """Eine Aeusserung (nach Wake Word oder im Folgemodus) mit der gegebenen Antwort des Servers; liefert das sagen-Kommando."""
    n = len(ra.letzte("sagen"))
    att.sprache_antworten.append(antwort)
    ra.senden({"ev": "zuhoeren", "folge": True, "frist_s": 5.0} if folge else {"ev": "wach"})
    await warte_bis(lambda: d.sprachkette.phase == "hoert" and d.sprachkette.folge == folge, was="hoert")
    ra.senden({"ev": "text", "text": text})
    await warte_bis(lambda: len(ra.letzte("sagen")) > n, was="sagen")
    return ra.letzte("sagen")[-1]


def test_folgemodus_nur_nach_ki_antwort():
    async def t():
        async with kette() as (att, d, ra, logs):
            assert d.sprachkette.folgemodus is True                      # fehlt in /zustand -> an
            ki = {"sagen": "Antwort.", "sprache": "de", "ki": True, "weiter_zuhoeren": False}
            assert (await frage(att, d, ra, dict(ki), text="a"))["danach"] == "zuhoeren"
            schnell = {"sagen": "Zwei Eintraege.", "sprache": "de", "ki": False, "schnellweg": True, "weiter_zuhoeren": False}
            assert (await frage(att, d, ra, schnell, text="b"))["danach"] == "ruhe"
            assert (await frage(att, d, ra, (502, {"sagen": "Fehler.", "karten": [], "client_actions": []}, {}), text="c"))["danach"] == "ruhe"
            assert (await frage(att, d, ra, (429, {"sagen": "Zu viele."}, {}), text="d"))["danach"] == "ruhe"
            ablehnung = {"sagen": "Dabei kann ich nicht helfen.", "sprache": "de", "ki": False}
            assert (await frage(att, d, ra, ablehnung, text="e"))["danach"] == "ruhe"
            # aelterer Server ohne "ki": wie frueher nur bei einer Frage
            assert (await frage(att, d, ra, {"sagen": "Welche?", "sprache": "de", "weiter_zuhoeren": True}, text="f"))["danach"] == "zuhoeren"
            assert (await frage(att, d, ra, {"sagen": "Okay.", "sprache": "de"}, text="g"))["danach"] == "ruhe"
    run(t())


def test_theme_per_sprache_holt_zustand_sofort():
    """3049: "zustand_neu": true in der Sprachantwort -> /zustand sofort (nicht erst nach zustand_s); ohne das Feld nicht."""
    async def t():
        async with kette() as (att, d, ra, logs):
            d.zustand_s = 600.0                                         # der normale Takt kommt im Test nie dazwischen
            d.jetzt_abfragen()
            await warte_bis(lambda: d.zustand is not None, was="erster zustand")
            await asyncio.sleep(0.3)
            att.zustand_extra = {"theme": "sayuri"}
            assert d.zustand["theme"] == ""
            antwort = {"sagen": "Das Theme Sayuri ist an.", "sprache": "de", "ki": False, "schnellweg": True,
                       "zustand_neu": True, "karten": [], "client_actions": []}
            assert (await frage(att, d, ra, antwort, text="mach sayuri an"))["danach"] == "ruhe"
            await warte_bis(lambda: d.zustand["theme"] == "sayuri", timeout=10, was="Theme sofort")
            # ohne das Feld (Uhrzeit) holt er nichts
            att.zustand_extra = {"theme": "dunkel"}
            await frage(att, d, ra, {"sagen": "Es ist 5 Uhr.", "sprache": "de", "ki": False, "schnellweg": True}, text="uhr")
            await asyncio.sleep(0.5)
            assert d.zustand["theme"] == "sayuri"
    run(t())


def test_folgemodus_aus_und_kette_begrenzt():
    async def t():
        async with kette() as (att, d, ra, logs):
            ki = lambda: {"sagen": "Antwort.", "sprache": "de", "ki": True}  # noqa: E731
            att.zustand_extra = {"folgemodus": False}
            d.jetzt_abfragen()
            await warte_bis(lambda: d.sprachkette.folgemodus is False, was="aus")
            assert (await frage(att, d, ra, ki(), text="a"))["danach"] == "ruhe"
            # auch bei einer Frage ("?") ohne Folgemodus nie ohne Wake Word
            assert (await frage(att, d, ra, {"sagen": "Welche?", "sprache": "de", "ki": True, "weiter_zuhoeren": True}, text="b"))["danach"] == "ruhe"
            att.zustand_extra = {"folgemodus": "ja"}                      # unbrauchbar -> an
            d.jetzt_abfragen()
            await warte_bis(lambda: d.sprachkette.folgemodus is True, was="an")
            # Kette: nach dem Wake Word hoechstens FOLGE_MAX Aeusserungen ohne Wake Word
            from saga_raum.sprache import FOLGE_MAX
            assert (await frage(att, d, ra, ki(), text="w"))["danach"] == "zuhoeren"
            for i in range(FOLGE_MAX - 1):
                assert (await frage(att, d, ra, ki(), folge=True, text=f"f{i}"))["danach"] == "zuhoeren", i
            assert (await frage(att, d, ra, ki(), folge=True, text="letzte"))["danach"] == "ruhe"
            # neues Wake Word beginnt die Kette neu
            assert (await frage(att, d, ra, ki(), text="neu"))["danach"] == "zuhoeren"
    run(t())


def test_folge_ring_zustand_stille_und_stimme():
    async def t():
        async with kette() as (att, d, ra, logs):
            ra.senden({"ev": "zuhoeren", "folge": True, "frist_s": 5.0})
            await warte_bis(lambda: d.sprachkette.folge, was="folge")
            sp = d.schnappschuss()["sprache"]
            assert sp["folge_s"] == 5.0 and abs(sp["folge_seit"] - time.time()) < 3 and sp["stimme"] is False
            ra.senden({"ev": "pegel", "v": 0.6, "stimme": True})
            await warte_bis(lambda: d.sprachkette.stimme, was="stimme")
            ra.senden({"ev": "leer"})                                    # Stille im Folgemodus: still zurueck
            await warte_bis(lambda: d.sprachkette.phase == "ruhe", was="ruhe")
            await asyncio.sleep(0.2)
            sp = d.schnappschuss()["sprache"]
            assert sp["folge_s"] == 0.0 and sp["stimme"] is False and not ra.letzte("sagen") and sp["sagen"] == ""
            # frist_s unsinnig -> kein Ring
            ra.senden({"ev": "zuhoeren", "folge": True, "frist_s": -3})
            await warte_bis(lambda: d.sprachkette.folge, was="folge")
            assert d.sprachkette.folge_s == 0.0
            # Wecker bricht das Zuhoeren ab: Anzeige geht in Ruhe
            d.timer.append({"id": "x", "name": "", "ende": time.time() + 0.1, "dauer": 1})
            await warte_bis(lambda: d.sprachkette.phase == "ruhe", timeout=5, was="Wecker")
            # Pruefer 3046: "ruhe" ist gesetzt, bevor die Attrappe "sagen" gelesen hat - warten statt sofort pruefen
            await warte_bis(lambda: [c for c in ra.letzte("sagen") if c.get("ton") == "wecker"], was="Wecker-sagen")
    run(t())


def test_folge_leerer_text_still_aber_nach_wake_word_nicht_verstanden():
    async def t():
        async with kette() as (att, d, ra, logs):
            ra.senden({"ev": "zuhoeren", "folge": True, "frist_s": 5.0})
            await warte_bis(lambda: d.sprachkette.folge, was="folge")
            ra.senden({"ev": "text", "text": ""})
            await warte_bis(lambda: ra.letzte("abbrechen"), was="abbrechen")
            await warte_bis(lambda: d.sprachkette.phase == "ruhe", was="ruhe")
            assert not ra.letzte("sagen") and not att.sprache_anfragen
            await hoert(ra, d)
            ra.senden({"ev": "text", "text": ""})
            await warte_bis(lambda: ra.letzte("sagen"), was="sagen")
            assert ra.letzte("sagen")[-1]["text"] == "Ich hab dich nicht verstanden." and not att.sprache_anfragen
    run(t())


def test_nicht_verstanden_abbruch_antippen_und_sprachen():
    async def t():
        async with kette() as (att, d, ra, logs):
            # bewusst abgebrochen (Schliessen) -> spaetes "leer" bleibt still
            await hoert(ra, d)
            await d.sprachkette.schliessen()
            ra.senden({"ev": "leer"})
            await asyncio.sleep(0.3)
            assert not ra.letzte("sagen") and d.sprachkette.phase == "ruhe"
            # Antippen (zuhoeren ohne folge) zaehlt wie das Wake Word
            ra.senden({"ev": "zuhoeren", "folge": False})
            await warte_bis(lambda: d.sprachkette.phase == "hoert", was="hoert")
            ra.senden({"ev": "leer"})
            await warte_bis(lambda: ra.letzte("sagen"), was="sagen")
            ra.cmds.clear()
            # Englisch mit Stimme: gesprochen und angezeigt
            ra.senden({"ev": "status", "helfer": True, "mikro": True, "laden": False, "wach": True, "stt": True,
                       "stimmen": ["de", "en"], "zustand": "lauschen"})
            att.zustand_extra = {"sprache": "en"}
            d.jetzt_abfragen()
            await warte_bis(lambda: ra.letzte("einstellen") and ra.letzte("einstellen")[-1]["sprache"] == "en", was="en")
            await hoert(ra, d)
            ra.senden({"ev": "leer"})
            await warte_bis(lambda: ra.letzte("sagen"), was="sagen")
            assert ra.letzte("sagen")[-1] == {"cmd": "sagen", "text": "Sorry, I didn't catch that.", "sprache": "en", "danach": "ruhe"}
            assert d.schnappschuss()["sprache"]["sagen_sprache"] == "en"
            ra.cmds.clear()
            # Thai ohne Stimme: nur anzeigen, nie die deutsche Stimme, kurz
            att.zustand_extra = {"sprache": "th"}
            d.jetzt_abfragen()
            await warte_bis(lambda: ra.letzte("einstellen") and ra.letzte("einstellen")[-1]["sprache"] == "th", was="th")
            await hoert(ra, d)
            ra.senden({"ev": "leer"})
            await warte_bis(lambda: d.sprachkette.phase == "antwort", was="antwort")
            sp = d.schnappschuss()["sprache"]
            assert sp["sagen"] == "ฟังไม่เข้าใจ" and sp["nur_text"] is True and sp["sagen_sprache"] == "th"
            assert not ra.letzte("sagen") and 0 < sp["bis"] - time.time() <= 5.5
    run(t())


def test_zustand_bereinigen_folgemodus():
    from saga_raum.dienst import zustand_bereinigen
    assert zustand_bereinigen({})["folgemodus"] is True
    assert zustand_bereinigen({"folgemodus": False})["folgemodus"] is False
    assert zustand_bereinigen({"folgemodus": "nein"})["folgemodus"] is True


def test_zustand_bereinigen_hoeren():
    from saga_raum.dienst import zustand_bereinigen
    assert zustand_bereinigen({})["hoeren"] is None                      # aelterer Server
    assert zustand_bereinigen({"hoeren": True})["hoeren"] is True
    assert zustand_bereinigen({"hoeren": False})["hoeren"] is False
    assert zustand_bereinigen({"hoeren": "ja"})["hoeren"] is None


def test_kette_hoeren_ueber_zustand_ein_und_aus():
    """3046: Freigabe kommt mit /zustand (nicht erst nach 600 s); Ausschalten wirkt sofort, ohne Upload; unveraendert -> keine
    weiteren Anfragen."""
    async def t():
        async with kette() as (att, d, ra, logs):
            wav = rmod.wav(np.zeros(16000, dtype=np.int16))
            n0 = att.hoeren_status_n
            d.sprachkette._hoeren_naechste = time.monotonic() + 3600     # die 600-s-Uhr greift nicht
            att.hoeren_status.update(an=True, formate=["ogg", "wav"])
            att.zustand_extra = {"hoeren": True}
            d.jetzt_abfragen()
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["rueckfall"] is True, was="Rueckfall an")
            assert att.hoeren_status_n == n0 + 1
            # unveraendert: weitere /zustand-Runden fragen nicht noch einmal
            for _ in range(2):
                d.jetzt_abfragen()
                await asyncio.sleep(0.3)
            assert att.hoeren_status_n == n0 + 1
            # Aufnahme geht an Saga
            await hoert(ra, d)
            ra.senden({"ev": "aufnahme", "sprache": "de", "t_satzende": time.monotonic(), "dauer": 1.0}, wav)
            await warte_bis(lambda: att.hoeren_bodies, was="Upload")
            await warte_bis(lambda: att.sprache_anfragen, was="sprache")
            # Freigabe zurueckgenommen: nach dem naechsten /zustand kein Upload mehr, ohne GET /hoeren
            att.zustand_extra = {"hoeren": False}
            d.jetzt_abfragen()
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["rueckfall"] is False, was="Rueckfall aus")
            n_up = len(att.hoeren_bodies)
            await hoert(ra, d)
            ra.senden({"ev": "aufnahme", "sprache": "de"}, wav)
            await warte_bis(lambda: ra.letzte("stt_lokal"), was="stt_lokal")
            assert len(att.hoeren_bodies) == n_up and att.hoeren_status_n == n0 + 1
    run(t())


def test_kette_hoeren_feld_fehlt_alter_server():
    """3046: ohne Feld bleibt GET /hoeren (Uhr), /zustand allein schaltet nichts."""
    async def t():
        async with kette() as (att, d, ra, logs):
            # Pruefer 3046: die Uhr (Start: sofort faellig) darf vor dem Umschalten nicht schon "an" gesehen haben
            d.sprachkette._hoeren_naechste = time.monotonic() + 3600
            att.hoeren_status.update(an=True, formate=["ogg", "wav"])
            d.jetzt_abfragen()
            await asyncio.sleep(0.4)
            assert d.sprachkette._hoeren_gesehen is None and ra.letzte("einstellen")[-1]["rueckfall"] is False
            d.sprachkette._hoeren_naechste = 0
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["rueckfall"] is True, was="Rueckfall an per Uhr")
    run(t())


def test_kette_hoeren_zustand_frei_gegenprobe_nicht_uhr_fragt_weiter():
    """Pruefer 3046: /zustand sagt hoeren true, GET /hoeren aber (noch) nicht verfuegbar (Dienst gesperrt, kein wav) -> die
    600-s-Uhr fragt weiter nach wie vor 3046; sonst bliebe der Rueckfall bis zum Neustart aus. Ist er an, fragt sie nicht."""
    async def t():
        async with kette() as (att, d, ra, logs):
            d.sprachkette._hoeren_naechste = time.monotonic() + 3600
            n0 = att.hoeren_status_n
            att.hoeren_status.update(an=True, verfuegbar=False, formate=[])
            att.zustand_extra = {"hoeren": True}
            d.jetzt_abfragen()
            await warte_bis(lambda: d.sprachkette._hoeren_gesehen is True and att.hoeren_status_n > n0, was="Gegenprobe")
            await asyncio.sleep(0.3)
            assert ra.letzte("einstellen")[-1]["rueckfall"] is False and d.sprachkette._hoeren_gesehen is True
            att.hoeren_status.update(verfuegbar=True, formate=["ogg", "wav"])   # Admin behebt es
            d.sprachkette._hoeren_naechste = 0                                    # 600 s vergangen
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["rueckfall"] is True, was="Rueckfall an per Uhr")
            n = att.hoeren_status_n
            d.sprachkette._hoeren_naechste = 0
            await asyncio.sleep(1.2)                                              # an: die Uhr fragt nicht mehr
            assert att.hoeren_status_n == n
    run(t())


# --- Karte zum Nachlesen (3053) ---------------------------------------------------------------------------------------
from saga_raum import sprache as smod  # noqa: E402


def _rezept(titel="Pfannkuchen", **kw):
    k = {"art": "nachlesen", "rezept": True, "titel": titel, "zutaten": ["250 g Mehl", "3 Eier", "500 ml Milch"],
         "schritte": ["Alles verrühren.", "Ausbacken."], "hinweis": "Für 4 Personen",
         "texte": {"zutaten": "Zutaten", "schritte": "Zubereitung", "schliessen": "Schließen"}}
    k.update(kw)
    return k


def _ts(tz, *dt):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime(*dt, tzinfo=ZoneInfo(tz)).timestamp()


def test_nachlesen_bis_nacht_und_morgen():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    z = {"zeitzone": "Europe/Berlin"}
    tz = ZoneInfo("Europe/Berlin")
    # tagsueber: bis zum Beginn der Standard-Nacht (22:00)
    b = smod.nachlesen_bis(_ts("Europe/Berlin", 2026, 12, 3, 17, 45), z)
    assert datetime.fromtimestamp(b, tz).strftime("%d. %H:%M") == "03. 22:00"
    # in der Nacht (23:30): bis zum Morgen (06:30), nicht bis zur naechsten Nacht
    b = smod.nachlesen_bis(_ts("Europe/Berlin", 2026, 12, 3, 23, 30), z)
    assert datetime.fromtimestamp(b, tz).strftime("%d. %H:%M") == "04. 06:30"
    b = smod.nachlesen_bis(_ts("Europe/Berlin", 2026, 12, 4, 2, 0), z)
    assert datetime.fromtimestamp(b, tz).strftime("%d. %H:%M") == "04. 06:30"
    # Nachtzeit aus /zustand "helligkeit" (3054), auch ohne Mitternacht dazwischen
    zh = dict(z, helligkeit={"an": False, "nacht_von": "20:15", "nacht_bis": "07:00"})
    b = smod.nachlesen_bis(_ts("Europe/Berlin", 2026, 12, 3, 9, 0), zh)
    assert datetime.fromtimestamp(b, tz).strftime("%d. %H:%M") == "03. 20:15"
    # unbrauchbare Nachtzeit -> Standard; keine Nacht (von == bis) -> Hoechstdauer
    b = smod.nachlesen_bis(_ts("Europe/Berlin", 2026, 12, 3, 9, 0), dict(z, helligkeit={"nacht_von": "25:00", "nacht_bis": "x"}))
    assert datetime.fromtimestamp(b, tz).strftime("%H:%M") == "22:00"
    t0 = _ts("Europe/Berlin", 2026, 12, 3, 9, 0)
    assert smod.nachlesen_bis(t0, dict(z, helligkeit={"nacht_von": "22:00", "nacht_bis": "22:00"})) == t0 + smod.NACHLESEN_MAX_S
    # nie laenger als NACHLESEN_MAX_S (21:59 -> Nacht um 22:00 waere zwar nah; 06:31 -> 22:00 sind 15,5 h)
    t1 = _ts("Europe/Berlin", 2026, 12, 3, 6, 31)
    assert smod.nachlesen_bis(t1, z) - t1 <= smod.NACHLESEN_MAX_S
    # Sommerzeit-Wechsel in der Nacht (29.03.2026 02:00 -> 03:00): Wanduhr 06:30 stimmt
    b = smod.nachlesen_bis(_ts("Europe/Berlin", 2026, 3, 28, 23, 0), z)
    assert datetime.fromtimestamp(b, tz).strftime("%d. %H:%M") == "29. 06:30"
    # ohne Zeitzone (aelterer Server / noch kein /zustand): Ortszeit des Geraets
    b = smod.nachlesen_bis(time.time(), None)
    assert time.time() < b <= time.time() + smod.NACHLESEN_MAX_S


def test_nachlesen_karte_bereinigen():
    k = smod.nachlesen_karte([{"art": "liste"}, _rezept("Alt"), _rezept("Neu"), "x"], "de", 1000.0, {"zeitzone": "UTC"})
    assert k["titel"] == "Neu" and k["lang"] == "de" and k["id"] and k["bis"] > 1000
    assert k["texte"] == {"zutaten": "Zutaten", "schritte": "Zubereitung", "schliessen": "Schließen"}
    # Grenzen, leere Zeilen, fehlende/unsinnige Beschriftungen -> deutscher Rueckfall (Anleitung: Material/Schritte)
    k = smod.nachlesen_karte([_rezept("T" * 500, rezept=False, zutaten=["", "  "] + ["z"] * 100, schritte=["s" * 2000] * 50,
                                      hinweis=3, texte={"zutaten": 5, "schliessen": "Close"})], "xx", 0.0, None)
    assert len(k["titel"]) == smod.NL_TITEL_MAX and len(k["zutaten"]) == smod.NL_ZUTATEN_MAX and all(k["zutaten"])
    assert len(k["schritte"]) == smod.NL_SCHRITTE_MAX and all(len(x) == smod.NL_SCHRITT_MAX for x in k["schritte"])
    assert k["hinweis"] == "" and k["lang"] == "de"
    assert k["texte"] == {"zutaten": "Material", "schritte": "Schritte", "schliessen": "Close"}
    # leer oder keine Karte -> None
    assert smod.nachlesen_karte([_rezept(zutaten=[], schritte=[], hinweis="")], "de", 0.0, None) is None
    assert smod.nachlesen_karte([{"art": "eintrag"}], "de", 0.0, None) is None
    assert smod.nachlesen_karte("kaputt", "de", 0.0, None) is None


def test_kette_nachlesen_bleibt_bis_schliessen():
    """3053: Karte kommt mit der Antwort, bleibt nach dem Ausblenden der Antwort und hinter neuen Fragen stehen, eine neue
    ersetzt sie, Schliessen (nur mit passender id) entfernt sie; die Anfrage sagt "kann": ["nachlesen", "player"]."""
    async def t():
        async with kette(ui=True) as (att, d, ra, logs):
            sk = d.sprachkette
            s = await frage(att, d, ra, {"sagen": "Hier ist das Rezept für Pfannkuchen.", "sprache": "de", "ki": False,
                                         "karten": [_rezept()]}, text="rezept pfannkuchen")
            assert s["text"] == "Hier ist das Rezept für Pfannkuchen." and att.sprache_anfragen[-1]["kann"] == ["nachlesen", "player"]
            sp = d.schnappschuss()["sprache"]
            k = sp["nachlesen"]
            assert sp["phase"] == "antwort" and sp["karte_antwort"] is True and sp["karten"] == []
            assert k["titel"] == "Pfannkuchen" and k["zutaten"][0] == "250 g Mehl" and k["bis"] > time.time() + 60
            # nach dem Sprechen: Antwort weg (kurz), Karte bleibt
            ra.senden({"ev": "gesprochen"})
            await warte_bis(lambda: sk.phase == "ruhe", timeout=5, was="Antwort aus")
            assert d.schnappschuss()["sprache"]["nachlesen"]["id"] == k["id"]
            # neue kurze Frage: Antwort mit Ablauf, Karte bleibt dahinter
            await frage(att, d, ra, {"sagen": "Es ist zwölf Uhr.", "sprache": "de"}, text="uhr")
            sp = d.schnappschuss()["sprache"]
            assert sp["karte_antwort"] is False and sp["nachlesen"]["id"] == k["id"]
            ra.senden({"ev": "gesprochen"})
            await warte_bis(lambda: sk.bis > 0)
            assert sk.bis - time.time() > smod.ANTWORT_ZEIGEN_S - 1
            # neue Karte ersetzt die alte (Englisch: Beschriftungen vom Server, lang en)
            await frage(att, d, ra, {"sagen": "Here are the steps.", "sprache": "en", "karten": [_rezept(
                "Descale", rezept=False, texte={"zutaten": "You need", "schritte": "Steps", "schliessen": "Close"})]}, text="descale")
            k2 = d.schnappschuss()["sprache"]["nachlesen"]
            assert k2["id"] != k["id"] and k2["titel"] == "Descale" and k2["lang"] == "en" and k2["texte"]["schliessen"] == "Close"
            # Schliessen mit der alten id aendert nichts, mit der richtigen schliesst es - und beendet die laufende Antwort
            async with aiohttp.ClientSession() as h:
                async with h.post(UI + "/api/nachlesen_zu", json={"id": k["id"]}, headers={"Origin": UI}) as r:
                    assert r.status == 200 and (await r.json())["offen"] is True
                assert sk.nachlesen["id"] == k2["id"] and sk.phase == "antwort"
                n = len(ra.letzte("abbrechen"))
                async with h.post(UI + "/api/nachlesen_zu", json={"id": k2["id"]}, headers={"Origin": UI}) as r:
                    assert r.status == 200 and (await r.json())["offen"] is False
            assert sk.nachlesen is None and sk.phase == "ruhe" and len(ra.letzte("abbrechen")) == n + 1
            assert "Pfannkuchen" not in "\n".join(logs) and "Mehl" not in "\n".join(logs)
    run(t())


def test_kette_nachlesen_ablauf_sperre_und_alter_server():
    """3053: Karte verschwindet zur Nacht (bis) und bei einer Sperre; ein Server ohne Karte (aelter) aendert nichts."""
    async def t():
        async with kette() as (att, d, ra, logs):
            sk = d.sprachkette
            await frage(att, d, ra, {"sagen": "Bitte.", "sprache": "de", "karten": [_rezept()]}, text="rezept")
            assert sk.nachlesen is not None
            # Server ohne Kartenunterstuetzung: Antwort ohne Karte laesst die vorhandene stehen
            await frage(att, d, ra, {"sagen": "Pfannkuchen macht man aus Mehl.", "sprache": "de"}, text="rezept alt")
            assert sk.nachlesen is not None and sk.nachlesen["titel"] == "Pfannkuchen"
            sk.nachlesen["bis"] = time.time() - 1                         # Nacht erreicht
            await warte_bis(lambda: sk.nachlesen is None, timeout=3, was="Ablauf zur Nacht")
            await frage(att, d, ra, {"sagen": "Bitte.", "sprache": "de", "karten": [_rezept()]}, text="rezept")
            assert sk.nachlesen is not None
            att.erzwingen("/zustand", 403, {"code": "raum_gesperrt"}, dauer=True)
            d.jetzt_abfragen()
            await warte_bis(lambda: sk.nachlesen is None and d.ansicht() == "gesperrt", timeout=5, was="Sperre")
            att.aufheben()
    run(t())


# --- Mikrofon am Display aus (3193) --------------------------------------------------------------------------------------
def test_kette_mikro_aus_per_knopf_und_wieder_an():
    """3193: POST /api/mikro {aus: true} -> Rechner inaktiv (Aufnahme zu), laufendes Zuhoeren endet, Tipp = 409 ohne Befehl an den
    Rechner, gemerkt in einstellungen.json; {aus: false} -> wieder aktiv. Unsinn -> 400. Timer klingeln weiter."""
    async def t():
        async with kette(ui=True) as (att, d, ra, logs):
            o = {"Origin": UI, "Content-Type": "application/json"}
            await hoert(ra, d)                                      # mitten im Zuhoeren ausschalten
            n_ab = len(ra.letzte("abbrechen"))
            async with aiohttp.ClientSession() as s:
                async with s.post(UI + "/api/mikro", data='{"aus": "ja"}', headers=o) as r:
                    assert r.status == 400
                async with s.post(UI + "/api/mikro", data='{"aus": true}', headers=o) as r:
                    assert r.status == 200 and (await r.json()) == {"ok": True, "aus": True, "gemerkt": True}
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["aktiv"] is False, was="inaktiv")
            assert d.sprachkette.phase == "ruhe" and len(ra.letzte("abbrechen")) == n_ab + 1
            sp = d.schnappschuss()["sprache"]
            assert sp["stumm"] is True and sp["mikro"] == "aus" and sp["grund"] == "stumm"
            assert json.load(open(os.path.join(d.k.zustand_dir, "einstellungen.json")))["mikro_aus"] is True
            assert any("Mikrofon am Display ausgeschaltet" in z for z in logs)
            n_zu = len(ra.letzte("zuhoeren"))
            async with aiohttp.ClientSession() as s:
                async with s.post(UI + "/api/zuhoeren", data="{}", headers=o) as r:
                    assert r.status == 409 and (await r.json())["grund"] == "stumm"
            assert len(ra.letzte("zuhoeren")) == n_zu                # kein Zuhoeren an den Rechner
            # Nachzuegler des Rechners (Wake Word kurz vor dem Ausschalten): nichts hoert zu, kein Text geht an Saga
            n_sp = att.zahl("/sprache")
            ra.senden({"ev": "wach"})
            ra.senden({"ev": "text", "text": "geheim"})
            await asyncio.sleep(0.3)
            assert d.sprachkette.phase == "ruhe" and att.zahl("/sprache") == n_sp and d.sprachkette.erkannt == ""
            # andere Aenderungen (Sprache vom Server) lassen das Mikrofon aus
            att.zustand_extra = {"sprache": "en"}
            d.jetzt_abfragen()
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["sprache"] == "en", was="Sprache")
            assert all(e["aktiv"] is False for e in ra.letzte("einstellen")[-2:])
            # Timer laufen und klingeln weiter (der Rechner spricht auch inaktiv)
            d.timer.append({"id": "t1", "name": "Tee", "ende": time.time() + 0.3, "dauer": 1})
            await warte_bis(lambda: [c for c in ra.letzte("sagen") if c.get("ton") == "wecker"], timeout=5, was="Wecker")
            async with aiohttp.ClientSession() as s:
                async with s.post(UI + "/api/mikro", data='{"aus": false}', headers=o) as r:
                    assert r.status == 200
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["aktiv"] is True, was="wieder aktiv")
            assert d.schnappschuss()["sprache"]["mikro"] == "bereit"
            assert json.load(open(os.path.join(d.k.zustand_dir, "einstellungen.json")))["mikro_aus"] is False
            async with aiohttp.ClientSession() as s:
                async with s.post(UI + "/api/zuhoeren", data="{}", headers=o) as r:
                    assert r.status == 200
            assert len(ra.letzte("zuhoeren")) == n_zu + 1
    run(t())


def test_kette_mikro_aus_gilt_ab_dem_start():
    """3193: gemerktes mikro_aus -> schon die erste Einstellung an den Rechner ist aktiv=false (nie kurz offen)."""
    async def t():
        async with kette(vorher={"mikro_aus": True}) as (att, d, ra, logs):
            await warte_bis(lambda: ra.letzte("einstellen"), was="einstellen")
            await asyncio.sleep(0.5)                                  # mehrere /zustand-Runden
            assert ra.letzte("einstellen") and all(e["aktiv"] is False for e in ra.letzte("einstellen"))
            assert d.schnappschuss()["sprache"]["grund"] == "stumm"
            await d.mikro_schalten(False)
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["aktiv"] is True, was="aktiv")
    run(t())


def test_kette_unlesbare_einstellungen_mikro_aus():
    """3227: einstellungen.json vorhanden, aber unlesbar -> Mikrofon aus ab dem Start (fail-closed), der Rechner wird nie aktiv;
    Logeintrag. Einschalten am Display geht und wird gemerkt (die Datei ist danach wieder lesbar)."""
    async def t():
        async with kette(roh=b'{"mikro_aus": true, "theme": "dun') as (att, d, ra, logs):
            await warte_bis(lambda: ra.letzte("einstellen"), was="einstellen")
            await asyncio.sleep(0.5)                                  # mehrere /zustand-Runden
            assert all(e["aktiv"] is False for e in ra.letzte("einstellen"))
            sp = d.schnappschuss()["sprache"]
            assert sp["stumm"] is True and sp["grund"] == "stumm"
            assert any("einstellungen.json unlesbar" in z for z in logs)
            assert (await d.mikro_schalten(False))[1]["gemerkt"] is True
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["aktiv"] is True, was="aktiv")
            assert json.load(open(os.path.join(d.k.zustand_dir, "einstellungen.json")))["mikro_aus"] is False
    run(t())


def test_kette_mikro_aus_schreibfehler_wird_gemeldet():
    """3227: Schreiben von einstellungen.json scheitert -> Mikrofon trotzdem aus (im Speicher), Antwort gemerkt:false und
    anzeige.nicht_gemerkt = ["mikro_aus"] im Zustand; das naechste gelungene Schreiben merkt den Wert, der Hinweis verschwindet."""
    async def t():
        async with kette(ui=True) as (att, d, ra, logs):
            o = {"Origin": UI, "Content-Type": "application/json"}
            neu = os.path.join(d.k.zustand_dir, "einstellungen.json.neu")
            os.mkdir(neu)                                             # os.open der Zwischendatei scheitert (auch fuer root)
            async with aiohttp.ClientSession() as s:
                async with s.post(UI + "/api/mikro", data='{"aus": true}', headers=o) as r:
                    assert r.status == 200 and (await r.json()) == {"ok": True, "aus": True, "gemerkt": False}
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["aktiv"] is False, was="inaktiv")
            assert d.schnappschuss()["anzeige"]["nicht_gemerkt"] == ["mikro_aus"]
            assert "mikro_aus" not in json.load(open(os.path.join(d.k.zustand_dir, "einstellungen.json")))
            assert any("mikro_aus nicht gemerkt" in z for z in logs)
            os.rmdir(neu)
            assert (await d.player_anzeigen(False))[1]["gemerkt"] is True       # anderes Schreiben gelingt: alles gemerkt
            assert d.schnappschuss()["anzeige"]["nicht_gemerkt"] == []
            assert json.load(open(os.path.join(d.k.zustand_dir, "einstellungen.json")))["mikro_aus"] is True
            assert d.sprachkette.stumm is True
    run(t())


def test_kette_mikro_aus_behaelt_karte_zum_nachlesen():
    """3193: Mikrofon aus ist kein Sperren: die Karte zum Nachlesen bleibt stehen."""
    async def t():
        async with kette() as (att, d, ra, logs):
            d.sprachkette.nachlesen = {"id": "k1", "titel": "Tee", "zutaten": ["Wasser"], "schritte": [], "hinweis": "",
                                       "texte": {}, "lang": "de", "bis": time.time() + 600}
            await d.mikro_schalten(True)
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["aktiv"] is False, was="inaktiv")
            assert d.sprachkette.nachlesen is not None
    run(t())


def test_player_anzeige_gemerkt_und_im_zustand():
    """3193: Noten-Schalter - player_aus im Schnappschuss (anzeige), gemerkt fuer den naechsten Start, Unsinn -> 400."""
    async def t():
        async with kette(ui=True) as (att, d, ra, logs):
            assert d.schnappschuss()["anzeige"] == {"player_aus": False, "nicht_gemerkt": []}
            o = {"Origin": UI, "Content-Type": "application/json"}
            async with aiohttp.ClientSession() as s:
                async with s.post(UI + "/api/player_anzeige", data='{"aus": 1}', headers=o) as r:
                    assert r.status == 400
                async with s.post(UI + "/api/player_anzeige", data='{"aus": true}', headers=o) as r:
                    assert r.status == 200
                async with s.post(UI + "/api/player_anzeige", data='{"aus": true}', headers={"Content-Type": "application/json"}) as r:
                    assert r.status == 403                             # ohne Origin (fremde Seite): nie
            assert d.schnappschuss()["anzeige"] == {"player_aus": True, "nicht_gemerkt": []}
            tmp = d.k.zustand_dir
        d2 = Dienst(Konfig(saga_adresse="", port=P_UI, zustand_dir=tmp), geheim.Speicher(tmp, "datei", log=lambda m: None),
                    Einstellungen(tmp), "raum/9.9.9-test", log=lambda m: None)
        assert d2.anzeige() == {"player_aus": True, "nicht_gemerkt": []} and d2.sprachkette.stumm is False
    run(t())


class ZaehlWach(Wach):
    def __init__(self):
        super().__init__()
        self.n = 0

    def score(self, x):
        self.n += 1
        return super().score(x)


def test_mikro_aus_schliesst_die_aufnahme_wirklich(tmp_path):
    """3193, Ende zu Ende im Python-Dienst: saga-raum (Dienst) -> echter Rechner -> echter Audio-Helfer mit arecord-Attrappe.
    Aus: der arecord-Prozess endet, kein Audio mehr, keine Wake-Word-Auswertung (score wird nicht mehr gerufen), Zuhoeren
    geht nicht. Neustart von saga-raum: bleibt aus (Aufnahme startet nie). Wieder an: Aufnahme laeuft, Wake Word erkannt."""
    from saga_raum.audio_helfer import Helfer
    audio_pfad, steuer_pfad = str(tmp_path / "audio.sock"), str(tmp_path / "steuer.sock")
    zustand = str(tmp_path / "zustand")
    os.makedirs(zustand, mode=0o700)
    flagge, pids = tmp_path / "wach", tmp_path / "pids"
    # arecord-Attrappe: 80-ms-Bloecke, mit Flagge Bloecke voller WACH (Wake Word der Attrappe); jede Aufnahme schreibt ihre PID
    aufnahme = [sys.executable, "-c", "import os,sys,time\n"
                f"open({str(pids)!r},'a').write(str(os.getpid())+chr(10))\n"
                "z=(0).to_bytes(2,'little',signed=True)*1280\n"
                f"w=({WACH}).to_bytes(2,'little',signed=True)*1280\n"
                f"while True:\n sys.stdout.buffer.write(w if os.path.exists({str(flagge)!r}) else z); sys.stdout.flush(); time.sleep(0.04)"]
    wach = ZaehlWach()
    r = rmod.Rechner(dict(rmod.STANDARD), log=lambda m: None, peer_pruefen=False)
    r.m = rmod.Modelle(wach=wach, stt=Stt(), stimmen={"de": Stimme()})
    a_srv, s_srv = rmod._binden(audio_pfad), rmod._binden(steuer_pfad)
    for args in ((a_srv, "helfer"), (s_srv, "steuer")):
        threading.Thread(target=r.annehmen, args=args, daemon=True).start()
    threading.Thread(target=r.lauf, daemon=True).start()
    h = Helfer(audio_pfad, aufnahme=aufnahme, wiedergabe=lambda rate: [sys.executable, "-c", "import sys; sys.stdin.buffer.read()"],
               log=lambda m: None)
    threading.Thread(target=h.lauf, daemon=True).start()

    def lebt(pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        with open(f"/proc/{pid}/stat") as f:                       # Zombie zaehlt als beendet
            return f.read().split(") ")[-1][0] != "Z"

    def alle_pids():
        return [int(x) for x in pids.read_text().split()] if pids.exists() else []

    async def starten(att, logs):
        k = Konfig(saga_adresse=att.adresse, port=P_UI, zustand_dir=zustand, sprache_socket=steuer_pfad)
        d = Dienst(k, geheim.Speicher(zustand, "datei", log=logs.append), Einstellungen(zustand), "raum/9.9.9-test",
                   ssl_kontext=att.client_ssl(), log=logs.append, rng=random.Random(5))
        d.min_poll_s, d.zustand_s, d.offline, d.sperre_zeiten = 0.01, 0.2, (0.05, 0.2), (0.05, 0.4)
        d.starten()
        return d

    async def t():
        att = await Attrappe(P_ATT).starten()
        logs = []
        d = await starten(att, logs)
        try:
            await warte_bis(lambda: d.kopplung and d.kopplung.get("status") == "wartet", was="Kopplung")
            att.einloesen()
            await warte_bis(lambda: d.sprachkette.mikro()[0] == "bereit", timeout=15, was="Mikrofon bereit")
            await warte_bis(lambda: h._mikro is not None and wach.n > 5, was="Aufnahme und Wake Word laufen")
            p = h._mikro
            # --- aus
            assert (await d.mikro_schalten(True))[0] == 200
            await warte_bis(lambda: h._mikro is None and p.poll() is not None, was="arecord beendet")
            await warte_bis(lambda: r.zustand == "aus" and r.aktiv is False, was="Rechner aus")
            assert not [x for x in alle_pids() if lebt(x)]
            n = wach.n
            flagge.write_text("1")                                     # auch "gesprochenes Wake Word" bleibt ungehoert
            await asyncio.sleep(1.5)
            assert wach.n == n and r.zaehler["wach"] == 0 and h._mikro is None and d.sprachkette.phase == "ruhe"
            assert (await d.zuhoeren())[0] == 409
            await asyncio.sleep(0.3)
            assert r.zustand == "aus" and h._mikro is None
            # --- Neustart von saga-raum: bleibt aus
            await d.beenden()
            n_pids = len(alle_pids())
            d = await starten(att, logs)
            await warte_bis(lambda: d.phase == "betrieb" and d.sprachkette.rechner, timeout=15, was="wieder verbunden")
            await asyncio.sleep(1.5)
            assert d.sprachkette.stumm is True and h._mikro is None and len(alle_pids()) == n_pids and wach.n == n
            assert r.aktiv is False and r.zustand == "aus"
            # --- wieder an: Aufnahme und Wake Word laufen
            flagge.unlink()
            assert (await d.mikro_schalten(False))[0] == 200
            await warte_bis(lambda: h._mikro is not None and wach.n > n + 5, was="Aufnahme wieder an")
            flagge.write_text("1")
            await warte_bis(lambda: r.zaehler["wach"] >= 1, was="Wake Word erkannt")
            await warte_bis(lambda: d.sprachkette.phase == "hoert", was="Sprachkette hoert")
        finally:
            await d.beenden()
            await att.stoppen()
            h.anhalten()
            r.halt.set()
            for s in (a_srv, s_srv):
                s.close()
    run(t())


# --- Aktivierungswort (3188) ---------------------------------------------------------------------------------------------
def test_wachwoerter_finden_nur_mit_pruefsumme_und_datei():
    """3188: verfuegbar = im Ordner des Standard-Modells, mit Pruefsumme, als Datei da; ohne Hilfsmodelle; Kennung ohne Version."""
    tmp = tempfile.mkdtemp(prefix="raum-wach-")
    os.makedirs(os.path.join(tmp, "wach"))
    os.makedirs(os.path.join(tmp, "anders"))
    for f in ("wach/hey_jarvis_v0.1.onnx", "wach/hey_saga_v2.onnx", "wach/melspectrogram.onnx", "wach/embedding_model.onnx",
              "wach/ohne_summe.onnx", "anders/alexa.onnx", "wach/notiz.txt", "wach/Böse Datei.onnx"):
        open(os.path.join(tmp, f), "wb").close()
    summen = {f: "0" * 64 for f in ("wach/hey_jarvis_v0.1.onnx", "wach/hey_saga_v2.onnx", "wach/melspectrogram.onnx",
                                    "wach/embedding_model.onnx", "wach/fehlt_v0.1.onnx", "anders/alexa.onnx", "wach/notiz.txt",
                                    "wach/Böse Datei.onnx")}
    assert rmod.wachwoerter_finden(tmp, "wach/hey_jarvis_v0.1.onnx", summen) == {
        "hey_jarvis": "wach/hey_jarvis_v0.1.onnx", "hey_saga": "wach/hey_saga_v2.onnx"}
    assert rmod.wachwort_kennung("wach/hey_jarvis_v0.1.onnx") == "hey_jarvis"
    for text, soll in (("Hey Jarvis", "hey_jarvis"), ("hey_jarvis", "hey_jarvis"), ("  HEY-jarvis! ", "hey_jarvis"), ("", ""),
                       ("Hey Saga", "hey_saga")):
        assert rmod.wachwort_wunsch(text) == soll, text


def test_rechner_wachwort_aus_saga_mit_modell_sonst_standard():
    """3188: Status meldet Modelle und aktives; einstellen {wachwort} mit passendem Modell -> im Hintergrund laden und wechseln
    (Wake Word laeuft danach mit dem neuen Modell); ohne Modell -> Standard, eine Warnung je Wunsch; "" -> Standard;
    Ladefehler -> bleibt beim alten, kein neuer Versuch."""
    with rechner() as (r, helfer, steuer, uhr):
        logs = []
        r.log = logs.append
        r.m.wachwoerter = {"hey_jarvis": "wach/hey_jarvis_v0.1.onnx", "hey_saga": "wach/hey_saga_v2.onnx"}
        r.m.wachwort = "hey_jarvis"
        alt = r.m.wach
        geladen = []

        def laden(rel):
            geladen.append(rel)
            return Wach()
        r.wachwort_laden = laden

        def abarbeiten():
            for _ in range(50):
                if not r.q.empty():
                    r.schritt(0)
                elif r._ww_laedt is None:
                    return
                else:
                    time.sleep(0.01)
        st = r.status()
        assert st["wachwoerter"] == ["hey_jarvis", "hey_saga"] and st["wachwort"] == "hey_jarvis"
        r.befehl({"cmd": "einstellen", "wachwort": "Hey Saga"})
        abarbeiten()
        assert geladen == ["wach/hey_saga_v2.onnx"] and r.m.wachwort == "hey_saga" and r.m.wach is not alt
        assert r.status()["wachwort"] == "hey_saga" and any("Aktivierungswort jetzt hey_saga" in z for z in logs)
        r.befehl({"cmd": "einstellen", "wachwort": "hey saga"})          # gleicher Wunsch, anders geschrieben: nichts
        abarbeiten()
        assert len(geladen) == 1
        # ohne Modell: Standard (zurueck auf hey_jarvis), Warnung nur einmal je Wunsch
        for _ in range(3):
            r.befehl({"cmd": "einstellen", "wachwort": "Hey Computer"})
            abarbeiten()
        assert r.m.wachwort == "hey_jarvis" and geladen[-1] == "wach/hey_jarvis_v0.1.onnx"
        assert sum("Aktivierungswort hey_computer ohne Modell" in z for z in logs) == 1
        # Wake Word wirkt mit dem gewechselten Modell
        r.befehl({"cmd": "einstellen", "wachwort": "Hey Saga"})
        abarbeiten()
        n = len(steuer.evs("wach"))
        speisen(r, uhr, [np.full(rahmen.BLOCK, WACH, dtype=np.int16).tobytes()])
        assert len(steuer.evs("wach")) == n + 1
        # leer = Standard
        r.befehl({"cmd": "einstellen", "wachwort": ""})
        abarbeiten()
        assert r.m.wachwort == "hey_jarvis"
        # Ladefehler: bleibt beim alten, kein zweiter Versuch
        def kaputt(rel):
            raise RuntimeError("x")
        r.wachwort_laden = kaputt
        r.befehl({"cmd": "einstellen", "wachwort": "hey_saga"})
        abarbeiten()
        assert r.m.wachwort == "hey_jarvis" and "hey_saga" in r._ww_fehl
        assert any("Aktivierungswort hey_saga nicht geladen (RuntimeError)" in z for z in logs)
        # einstellen ohne wachwort (aelterer saga-raum) aendert nichts
        r.befehl({"cmd": "einstellen", "aktiv": True})
        assert r.m.wachwort == "hey_jarvis"


def test_rechner_wachwort_vor_dem_laden_der_modelle():
    """3188: Kommt der Wunsch, bevor die Modelle geladen sind, gilt er nach dem Laden."""
    k = dict(rmod.STANDARD)
    r = rmod.Rechner(k, log=lambda m: None, uhr=Uhr(), peer_pruefen=False)
    geladen = []
    r.wachwort_laden = lambda rel: geladen.append(rel) or Wach()
    r.befehl({"cmd": "einstellen", "wachwort": "Hey Saga"})
    assert r.m is None and r.status()["wachwoerter"] == [] and r.status()["wachwort"] == ""
    r.q.put(("geladen", rmod.Modelle(wach=Wach(), stt=Stt(), wachwort="hey_jarvis",
                                     wachwoerter={"hey_jarvis": "wach/hey_jarvis_v0.1.onnx", "hey_saga": "wach/hey_saga.onnx"})))
    for _ in range(50):
        r.schritt(0.02)
        if r.m is not None and r.m.wachwort == "hey_saga":
            break
    assert geladen == ["wach/hey_saga.onnx"] and r.m.wachwort == "hey_saga"


def test_kette_wachwort_von_saga_an_rechner_und_modelle_an_saga():
    """3188: wake_word aus /zustand geht als einstellen {wachwort} an den Rechner (fehlt es - aelterer Server -, kein Schluessel);
    meldet der Rechner Modelle, schickt saga-raum hallo erneut mit {wachwoerter: [{id, name}], wachwort}."""
    async def t():
        async with kette() as (att, d, ra, logs):
            assert all("wachwort" not in e for e in ra.letzte("einstellen"))
            tok = next(iter(att.geraete))
            assert att.geraete[tok]["hallo_daten"] == {}                       # noch nichts vom Rechner
            n = att.geraete[tok]["hallo"]
            ra.senden({"ev": "status", "helfer": True, "mikro": True, "laden": False, "wach": True, "stt": True, "stimmen": ["de"],
                       "zustand": "lauschen", "wachwoerter": ["hey_jarvis", "hey_saga", "Böse!", 7], "wachwort": "hey_jarvis"})
            await warte_bis(lambda: att.geraete[tok]["hallo"] == n + 1, was="hallo mit Modellen")
            assert att.geraete[tok]["hallo_daten"] == {"wachwoerter": [{"id": "hey_jarvis", "name": "Hey Jarvis"},
                                                                       {"id": "hey_saga", "name": "Hey Saga"}], "wachwort": "hey_jarvis"}
            ra.senden({"ev": "status", "helfer": True, "mikro": True, "laden": False, "wach": True, "stt": True, "stimmen": ["de"],
                       "zustand": "aufnahme", "wachwoerter": ["hey_saga", "hey_jarvis"], "wachwort": "hey_jarvis"})
            await asyncio.sleep(0.6)                                           # gleiche Liste: kein weiteres hallo
            assert att.geraete[tok]["hallo"] == n + 1
            att.zustand_extra = {"wake_word": "Hey Saga"}
            d.jetzt_abfragen()
            await warte_bis(lambda: ra.letzte("einstellen")[-1].get("wachwort") == "Hey Saga", was="wachwort an den Rechner")
            ra.senden({"ev": "status", "helfer": True, "mikro": True, "laden": False, "wach": True, "stt": True, "stimmen": ["de"],
                       "zustand": "lauschen", "wachwoerter": ["hey_jarvis", "hey_saga"], "wachwort": "hey_saga"})
            await warte_bis(lambda: att.geraete[tok]["hallo_daten"].get("wachwort") == "hey_saga", was="aktives Modell an Saga")
            att.zustand_extra = {"wake_word": ""}
            d.jetzt_abfragen()
            await warte_bis(lambda: ra.letzte("einstellen")[-1].get("wachwort") == "", was="Standard")
    run(t())


# --- 3473: Messung der Wake-Word-Ausloesungen (nur Journal, kein Verhalten) ---------------------------------------
ALT_MUSTER = r"Wake Word \(([\d.]+)\)"                         # so greift die vorhandene Auswertung auf die Zeile


def _felder(zeile):
    """schluessel=wert-Paare einer Messzeile -> dict (Werte als Text)."""
    return dict(t.split("=", 1) for t in zeile.split() if "=" in t)


class VadAttrappe:
    def __init__(self, probs=None, fehler=None):
        self.probs, self.fehler, self.aufrufe = probs, fehler, []

    def wahrscheinlichkeiten(self, audio):
        self.aufrufe.append(audio)
        if self.fehler:
            raise self.fehler
        return np.array(self.probs if self.probs is not None else [0.1] * (len(audio) // 512 + 1), dtype=np.float32)


def test_wach_zeile_format_ringpuffer_und_alte_auswertung():
    import re
    scores = [0.0] * 6 + [0.31, 0.1, 0.35, 0.5, 0.75, 0.92]
    vad = VadAttrappe(probs=[0.1, 0.9, 0.6, 0.2])
    ton = [np.full(rahmen.BLOCK, 3000, dtype=np.int16)] * rmod.WACH_TON
    z = rmod.wach_zeile(0.92, scores, [1000.0] * 12, [100.0] * 40, ton, vad)
    assert z.startswith("saga-raum-rechner: Wake Word (0.92) ")
    assert re.search(ALT_MUSTER, z).group(1) == "0.92"             # alte Auswertung liest weiter den Score
    f = _felder(z)
    assert f["anstieg"] == "4"                                     # 0.35, 0.5, 0.75, 0.92 direkt bis zur Ausloesung
    assert f["ueber03"] == "5" and f["max1s"] == "0.92"
    assert f["verlauf"] == "0.31,0.10,0.35,0.50,0.75,0.92"
    assert f["pegel_db"] == "-30" and f["grund_db"] == "-50"      # 20*log10(1000/32768), 20*log10(100/32768)
    assert f["vad_max"] == "0.90" and f["vad_mittel"] == "0.45" and f["vad_s"] == "0.06"   # 2 Fenster >= 0,5 = 64 ms
    assert int(f["vad_ms"]) >= 0
    a = vad.aufrufe[-1]                                            # 1,5 s float32 -1..1 fuer Silero
    assert a.dtype == np.float32 and len(a) == rmod.WACH_TON * rahmen.BLOCK and abs(float(a.max()) - 3000 / 32768) < 1e-6
    assert 1.5 <= len(a) / rahmen.PCM_RATE <= 1.6 and 0.9 <= rmod.WACH_VERLAUF * rmod.BLOCK_S <= 1.0
    # Ausreisser aus dem Nichts, Stille, ohne VAD
    z = rmod.wach_zeile(0.55, [0.0] * 11 + [0.55], [0.0] * 12, [0.0] * 40, ton, None)
    f = _felder(z)
    assert f["anstieg"] == "1" and f["ueber03"] == "1" and f["pegel_db"] == "-90" and f["grund_db"] == "-90"
    assert f["vad"] == "-" and "vad_max" not in f
    # leere Puffer (gleich nach dem Laden) brechen nichts
    f = _felder(rmod.wach_zeile(0.6, [], [], [], [], VadAttrappe()))
    assert f == {"anstieg": "0", "max1s": "-", "ueber03": "0", "verlauf": "-", "pegel_db": "-", "grund_db": "-", "vad": "-"}


def test_wach_zeile_vad_fehler_und_unsinn_ergibt_vad_strich():
    ton = [np.zeros(rahmen.BLOCK, dtype=np.int16)] * 3
    for vad in (VadAttrappe(fehler=RuntimeError("onnx")), VadAttrappe(probs=[]), VadAttrappe(probs=[0.2, float("nan")])):
        z = rmod.wach_zeile(0.7, [0.7], [10.0], [10.0], ton, vad)
        assert _felder(z)["vad"] == "-" and z.startswith("saga-raum-rechner: Wake Word (0.70) ")


def test_rechner_wach_messung_im_journal_ohne_text():
    """Je Ausloesung eine Zeile mit Merkmalen (nach dem Piep), danach das Ergebnis: Wortzahl, nie der Text."""
    vad = VadAttrappe()
    with rechner() as (r, helfer, steuer, uhr):
        logs = []
        r.log = logs.append
        r.m.vad = vad
        speisen(r, uhr, [block(laut=500)] * 30 + [block(WACH)])
        assert steuer.evs("wach") and r.zustand == "ton"
        assert helfer.evs("spielen", "cmd")                        # Piep ist raus, bevor gemessen wurde
        z = [x for x in logs if "Wake Word (" in x]
        assert len(z) == 1 and z[0].startswith("saga-raum-rechner: Wake Word (0.90) ")
        f = _felder(z[0])
        assert f["anstieg"] == "1" and f["ueber03"] == "1" and f["max1s"] == "0.90"
        assert len(f["verlauf"].split(",")) == rmod.WACH_VERLAUF_LOG
        assert f["vad_max"] == "0.10" and len(vad.aufrufe) == 1    # VAD genau einmal, nur beim Ausloesen
        assert len(vad.aufrufe[0]) == rmod.WACH_TON * rahmen.BLOCK  # Ringpuffer: nur die letzten ~1,5 s
        assert -50 < int(f["pegel_db"]) < -30
        fertig_melden(r, helfer)
        uhr.t += 0.2
        aeusserung(r, uhr, sek=1.0, stille=1.6)
        assert steuer.evs("text")[-1]["text"] == "wie spät ist es"
        e = [x for x in logs if "Text nach Wake Word" in x]
        assert e == ["saga-raum-rechner: Text nach Wake Word: woerter=4 dauer=" + f"{steuer.evs('text')[-1]['dauer']:.2f}"]
        assert not any("spät" in x for x in logs)
        assert len(vad.aufrufe) == 1                               # Aufnahme und Erkennung rechnen kein VAD
        # zurueck im Lauschen: Puffer leer, die naechste Messung beginnt neu
        r.befehl({"cmd": "abbrechen"})
        assert r.zustand == "lauschen" and not r._scores and not r._ton and not r._pegel_1s


def test_rechner_wach_messung_nichts_gehoert_und_kennzahlen_von_whisper():
    class SttMitMerkmalen(Stt):
        def text(self, audio, sprache):
            self.merkmale = {"segmente": 0, "sprache_s": 0.0}
            return ""
    with rechner(stt=SttMitMerkmalen()) as (r, helfer, steuer, uhr):
        logs = []
        r.log = logs.append
        speisen(r, uhr, [block()] * 10 + [block(WACH)])
        assert _felder([x for x in logs if "Wake Word (" in x][-1])["vad"] == "-"   # ohne Modell: vad=-
        fertig_melden(r, helfer)
        speisen(r, uhr, [block()] * int(4.5 / rmod.BLOCK_S))      # nichts gesagt -> leer
        assert steuer.evs("leer") and r.zustand == "lauschen"
        assert logs[-1] == "saga-raum-rechner: nach Wake Word nichts gehoert"
        speisen(r, uhr, [block()] * 10 + [block(WACH)])
        fertig_melden(r, helfer)
        aeusserung(r, uhr)                                         # Geraeusch ueber der Schwelle, Whisper leer
        assert steuer.evs("text")[-1]["text"] == ""
        z = [x for x in logs if "Text nach Wake Word" in x][-1]
        f = _felder(z)
        assert f["woerter"] == "0" and f["segmente"] == "0" and f["sprache_s"] == "0.00" and "dauer" in f


def test_rechner_wach_messung_nicht_bei_antippen_und_folgemodus():
    with rechner() as (r, helfer, steuer, uhr):
        logs = []
        r.log = logs.append
        r.befehl({"cmd": "zuhoeren"})                              # Antippen
        fertig_melden(r, helfer)
        aeusserung(r, uhr)
        assert steuer.evs("text")
        r.befehl({"cmd": "sagen", "text": "Noch etwas?", "sprache": "de", "danach": "zuhoeren"})
        r.sprechen_warten()
        fertig_melden(r, helfer)
        assert r.zustand == "aufnahme" and steuer.evs("zuhoeren")[-1]["folge"] is True
        speisen(r, uhr, [block()] * int(5.5 / rmod.BLOCK_S))      # Folgemodus: Stille -> leer
        assert steuer.evs("leer")
        r.befehl({"cmd": "zuhoeren"})                              # Antippen ohne Stimme
        fertig_melden(r, helfer)
        speisen(r, uhr, [block()] * int(4.5 / rmod.BLOCK_S))
        assert not [x for x in logs if "Wake Word" in x]
        # Wake Word, dann (waehrend der Antwort) Antippen: die zweite Aufnahme zaehlt nicht als Wake Word
        speisen(r, uhr, [block()] * 10 + [block(WACH)])
        fertig_melden(r, helfer)
        aeusserung(r, uhr)
        r.befehl({"cmd": "zuhoeren"})
        fertig_melden(r, helfer)
        aeusserung(r, uhr)
        assert len([x for x in logs if "Text nach Wake Word" in x]) == 1


def test_rechner_wach_messung_rueckfall_markiert_aufnahme_und_stt_lokal():
    with rechner() as (r, helfer, steuer, uhr):
        logs = []
        r.log = logs.append
        r.befehl({"cmd": "einstellen", "rueckfall": True})
        speisen(r, uhr, [block()] * 10 + [block(WACH)])
        fertig_melden(r, helfer)
        aeusserung(r, uhr)
        assert steuer.evs("aufnahme")[-1]["wach"] is True and steuer.w
        assert not [x for x in logs if "Text nach Wake Word" in x]   # den Text kennt erst Saga
        r.befehl({"cmd": "stt_lokal"})                             # Saga scheitert -> lokal, dann loggt der Rechner
        assert [x for x in logs if "Text nach Wake Word" in x] == [
            f"saga-raum-rechner: Text nach Wake Word: woerter=4 dauer={steuer.evs('text')[-1]['dauer']:.2f}"]
        r.befehl({"cmd": "abbrechen"})
        r.befehl({"cmd": "zuhoeren"})                              # Antippen: ohne wach
        fertig_melden(r, helfer)
        aeusserung(r, uhr)
        assert "wach" not in steuer.evs("aufnahme")[-1]


def test_kette_rueckfall_loggt_wortzahl_nach_wake_word():
    async def t():
        async with kette() as (att, d, ra, logs):
            att.hoeren_status.update(an=True, formate=["ogg", "wav"])
            d.sprachkette._hoeren_naechste = 0
            await warte_bis(lambda: ra.letzte("einstellen")[-1]["rueckfall"] is True, was="Rueckfall an")
            wav = rmod.wav(np.zeros(16000, dtype=np.int16))
            await hoert(ra, d)
            ra.senden({"ev": "aufnahme", "sprache": "de", "t_satzende": time.monotonic(), "wach": True}, wav)
            await warte_bis(lambda: att.sprache_anfragen, was="sprache")
            assert [z for z in logs if "Text nach Wake Word" in z] == ["saga-raum: Text nach Wake Word (Saga): woerter=4"]
            await hoert(ra, d)                                     # ohne wach (Antippen, aelterer Rechner): keine Zeile
            ra.senden({"ev": "aufnahme", "sprache": "de", "t_satzende": time.monotonic()}, wav)
            await warte_bis(lambda: len(att.sprache_anfragen) == 2, was="zweite Anfrage")
            assert len([z for z in logs if "Text nach Wake Word" in z]) == 1
            assert not any("spät" in z for z in logs)
    run(t())


# --- 3473: Lautstaerke-Grenze beim Wake Word (min_pegel_db, min_abstand_db; Standard aus) -------------------------
def test_wach_grenze_konfig_standard_aus_und_ungueltige_werte(tmp_path):
    p = tmp_path / "raum.toml"
    meldungen = []
    k = rmod.konfig_laden(str(tmp_path / "fehlt.toml"), log=meldungen.append)
    assert k["min_pegel_db"] is None and k["min_abstand_db"] is None and not meldungen
    p.write_text("[sprache]\nschwelle = 0.8\n")                    # wie heute in der Kueche: nichts aendert sich
    assert rmod.konfig_laden(str(p), log=meldungen.append)["min_pegel_db"] is None and not meldungen
    p.write_text("[sprache]\nmin_pegel_db = -33\nmin_abstand_db = 10.5\n")
    k = rmod.konfig_laden(str(p), log=meldungen.append)
    assert k["min_pegel_db"] == -33.0 and isinstance(k["min_pegel_db"], float) and k["min_abstand_db"] == 10.5
    assert meldungen == ["saga-raum-rechner: Wake Word nur ab min_pegel_db -33",
                         "saga-raum-rechner: Wake Word nur ab min_abstand_db 10.5"]
    for roh in ('"-33"', "true", "nan", "inf", "-inf", "5", "-91", "[-33]"):
        p.write_text(f"[sprache]\nmin_pegel_db = {roh}\n")
        meldungen.clear()
        assert rmod.konfig_laden(str(p), log=meldungen.append)["min_pegel_db"] is None, roh
        assert len(meldungen) == 1 and "min_pegel_db" in meldungen[0] and "Grenze aus" in meldungen[0], roh
    for roh, soll in (("0", 0.0), ("-90", -90.0)):
        p.write_text(f"[sprache]\nmin_pegel_db = {roh}\n")
        assert rmod.konfig_laden(str(p), log=meldungen.append)["min_pegel_db"] == soll
    for roh in ("-1", "61", "nan", "false"):
        p.write_text(f"[sprache]\nmin_abstand_db = {roh}\n")
        assert rmod.konfig_laden(str(p), log=meldungen.append)["min_abstand_db"] is None, roh


def test_wach_grenze_entscheidung():
    g = rmod.wach_grenze
    aus = {"min_pegel_db": None, "min_abstand_db": None}
    assert g(aus, -80, -90) is None and g({}, -80, -90) is None
    k = {"min_pegel_db": -33.0, "min_abstand_db": None}
    # Testreihe Kueche 12.12. 13:10: drei Rufe in der Kueche, einer aus dem Arbeitszimmer
    assert [g(k, p, gr) for p, gr in ((-27, -42), (-27, -45), (-23, -45), (-39, -46))] == [None, None, None, "leise"]
    assert g(k, -33, -50) is None and g(k, -34, -50) == "leise"     # gleich der Grenze ist laut genug
    assert g(k, None, -50) is None                                   # ohne Messwert nie verwerfen
    k = {"min_pegel_db": None, "min_abstand_db": 10.0}
    assert g(k, -27, -42) is None and g(k, -39, -46) == "abstand" and g(k, -30, -40) is None and g(k, -31, -40) == "abstand"
    assert g(k, -27, None) is None
    k = {"min_pegel_db": -33.0, "min_abstand_db": 10.0}
    assert g(k, -40, -42) == "leise" and g(k, -25, -30) == "abstand" and g(k, -25, -40) is None
    # dieselben Zahlen wie in der Messzeile
    pegel, grund = rmod.wach_pegel([1000.0] * 12, [100.0] * 40)
    assert (pegel, grund) == (-30, -50) and rmod.wach_pegel([], []) == (None, None)


def _wach_logs(logs):
    return [x for x in logs if "Wake Word (" in x and "Text nach" not in x]


def test_rechner_wach_grenze_leise_verwirft_ohne_piep_und_ohne_saga():
    vad = VadAttrappe()
    with rechner() as (r, helfer, steuer, uhr):
        logs = []
        r.log = logs.append
        r.m.vad = vad
        r.k["min_pegel_db"] = -33.0
        resets = r.m.wach.resets
        speisen(r, uhr, [block()] * 30 + [block(WACH)])          # leiser Ruf: 11 stille Bloecke + einer -> etwa -39 dBFS
        z = _wach_logs(logs)
        assert len(z) == 1 and z[0].startswith("saga-raum-rechner: Wake Word (0.90) ")
        f = _felder(z[0])
        assert f["verworfen"] == "leise" and int(f["pegel_db"]) < -33 and f["vad_max"] == "0.10"   # Messzeile vollstaendig
        assert not steuer.evs("wach") and not steuer.evs("zuhoeren")      # kein Ducking, keine Aufnahme an saga-raum
        assert not helfer.evs("spielen", "cmd")                        # kein Piep
        assert r.zustand == "lauschen" and r._auf is None and r._wach_offen is False
        assert r.m.wach.resets == resets + 1 and not r._scores and not r._ton and not r._pegel_1s
        assert r.zaehler["wach_verworfen"] == 1 and r.zaehler["wach"] == 0
        speisen(r, uhr, [block()] * int(5.0 / rmod.BLOCK_S))     # kein "nichts gehoert", kein "nicht verstanden"
        assert not steuer.evs("leer") and not steuer.evs("sagen") and not [x for x in logs if "nichts gehoert" in x]
        assert len(_wach_logs(logs)) == 1
        # laute Ansprache: wie bisher, ohne verworfen
        speisen(r, uhr, [block(laut=3000)] * 11 + [block(WACH)])
        z = _wach_logs(logs)[-1]
        assert "verworfen" not in z and int(_felder(z)["pegel_db"]) >= -33
        assert steuer.evs("wach") and r.zustand == "ton" and helfer.evs("spielen", "cmd")
        assert r.zaehler["wach"] == 1
        fertig_melden(r, helfer)
        uhr.t += 0.2
        aeusserung(r, uhr)
        assert steuer.evs("text")[-1]["text"] == "wie spät ist es"


def test_rechner_wach_grenze_abstand_zum_ruhepegel():
    with rechner() as (r, helfer, steuer, uhr):
        logs = []
        r.log = logs.append
        r.k["min_abstand_db"] = 10.0
        speisen(r, uhr, [block(laut=3000)] * 40 + [block(WACH)])  # laufender Fernseher: Pegel kaum ueber dem Ruhepegel
        f = _felder(_wach_logs(logs)[-1])
        assert f["verworfen"] == "abstand" and int(f["pegel_db"]) - int(f["grund_db"]) < 10
        assert not steuer.evs("wach") and r.zustand == "lauschen"
        speisen(r, uhr, [block()] * 40 + [block(laut=3000)] * 11 + [block(WACH)])   # ruhiger Raum, deutliche Ansprache
        f = _felder(_wach_logs(logs)[-1])
        assert "verworfen" not in f and steuer.evs("wach") and r.zustand == "ton"


def test_rechner_wach_grenze_gilt_nicht_fuer_antippen_und_folgemodus():
    with rechner() as (r, helfer, steuer, uhr):
        r.k["min_pegel_db"] = -1.0                                # so streng, dass jedes Wake Word verworfen wuerde
        r.k["min_abstand_db"] = 60.0
        r.befehl({"cmd": "zuhoeren"})                              # Antippen
        fertig_melden(r, helfer)
        assert r.zustand == "aufnahme"
        aeusserung(r, uhr)
        assert steuer.evs("text")[-1]["text"] == "wie spät ist es"
        r.befehl({"cmd": "sagen", "text": "Noch etwas?", "sprache": "de", "danach": "zuhoeren"})
        r.sprechen_warten()
        fertig_melden(r, helfer)
        assert r.zustand == "aufnahme" and steuer.evs("zuhoeren")[-1]["folge"] is True
        uhr.t += 0.5                                               # Nachlauf nach der eigenen Ansage
        aeusserung(r, uhr)
        assert len(steuer.evs("text")) == 2
        r.befehl({"cmd": "abbrechen"})
        assert r.zustand == "lauschen"
        speisen(r, uhr, [block(laut=3000)] * 11 + [block(WACH)])  # das Wake Word dagegen schon
        assert not steuer.evs("wach") and r.zaehler["wach_verworfen"] == 1


def test_rechner_wach_grenze_fehler_in_der_rechnung_verwirft_nicht(monkeypatch):
    with rechner() as (r, helfer, steuer, uhr):
        r.k["min_pegel_db"] = -33.0
        monkeypatch.setattr(rmod, "wach_pegel", lambda *a: (_ for _ in ()).throw(RuntimeError("x")))
        speisen(r, uhr, [block()] * 30 + [block(WACH)])
        assert steuer.evs("wach") and r.zustand == "ton"


def test_erkennung_merkmale_und_text_zeile():
    from types import SimpleNamespace as NS
    from saga_raum import rechner_modelle as rm
    segs = [NS(text=" Hallo", no_speech_prob=0.12, avg_logprob=-0.4), NS(text=" Welt", no_speech_prob=0.3, avg_logprob=-0.6)]
    m = rm.erkennung_merkmale(segs, NS(duration_after_vad=1.234))
    assert m == {"segmente": 2, "sprache_s": 1.23, "no_speech": 0.3, "logprob": -0.5}
    assert rm.erkennung_merkmale([], NS()) == {"segmente": 0}       # andere Version ohne Felder
    z = rmod.text_zeile("Hallo Welt", m, 2.5)
    assert z == "saga-raum-rechner: Text nach Wake Word: woerter=2 dauer=2.50 segmente=2 sprache_s=1.23 no_speech=0.30 logprob=-0.50"
    assert "Hallo" not in z and "Welt" not in z
    assert rmod.text_zeile("", None, None) == "saga-raum-rechner: Text nach Wake Word: woerter=0"
    assert rmod.text_zeile("a b", {"segmente": True, "logprob": "x"}) == "saga-raum-rechner: Text nach Wake Word: woerter=2"


def test_sprachtor_fenster_wie_faster_whisper():
    """SprachTor.wahrscheinlichkeiten baut die Eingabe wie faster_whisper.vad.SileroVADModel 1.2.1: 512 Samples je Fenster,
    davor 64 Samples Kontext aus dem vorigen Fenster (beim ersten Nullen), Laenge auf ganze Fenster aufgefuellt."""
    from saga_raum import rechner_modelle as rm

    class Sitzung:
        def run(self, _, feed):
            self.feed = feed
            return [np.full(feed["input"].shape[0], 0.25, dtype=np.float32), feed["h"], feed["c"]]
    tor = object.__new__(rm.SprachTor)
    tor._s = Sitzung()
    a = (np.arange(rmod.WACH_TON * rahmen.BLOCK) % 1000 / 1000.0).astype(np.float32)
    p = tor.wahrscheinlichkeiten(a)
    x = tor._s.feed["input"]
    assert x.shape == (48, 576) and x.dtype == np.float32 and len(p) == 48       # 24320 -> 24576 Samples
    assert not x[0, :64].any() and np.array_equal(x[0, 64:], a[:512])
    assert np.array_equal(x[5, :64], a[5 * 512 - 64:5 * 512]) and np.array_equal(x[5, 64:], a[5 * 512:6 * 512])
    assert not x[-1, 64 + (len(a) - 47 * 512):].any()                            # Auffuellung mit Nullen
    assert tor._s.feed["h"].shape == (1, 1, 128) and tor._s.feed["c"].shape == (1, 1, 128)
    assert len(tor.wahrscheinlichkeiten(np.zeros(0, dtype=np.float32))) == 0


def test_vad_fehlt_messung_ohne_vad(monkeypatch):
    from saga_raum import rechner_modelle as rm
    import importlib.util as iu
    monkeypatch.setattr(iu, "find_spec", lambda name, *a: None)
    with pytest.raises(rm.ModellFehler):
        rm.vad_pfad()
    logs = []
    assert rmod.vad_laden(log=logs.append) is None
    assert logs == ["saga-raum-rechner: VAD fuer die Messung nicht geladen (ModellFehler)"]
    assert rmod.Modelle().vad is None


@pytest.mark.skipif(not os.environ.get("RAUM_VAD"), reason="RAUM_VAD=<silero_vad_v6.onnx> fuer den echten Abgleich")
def test_sprachtor_echtes_modell():
    """Mit der echten Datei (und onnxruntime): Eingaenge wie erwartet, Stille und Sinuston sind keine Sprache."""
    pytest.importorskip("onnxruntime")
    from saga_raum import rechner_modelle as rm
    tor = rm.SprachTor(os.environ["RAUM_VAD"])
    t = np.arange(24320) / 16000
    for a in (np.zeros(24320, dtype=np.float32), (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)):
        p = tor.wahrscheinlichkeiten(a)
        assert len(p) == 48 and float(p.max()) < 0.5
    ton = [np.zeros(rahmen.BLOCK, dtype=np.int16)] * rmod.WACH_TON
    f = _felder(rmod.wach_zeile(0.8, [0.8], [1.0], [1.0], ton, tor))
    assert float(f["vad_max"]) < 0.5 and f["vad_s"] == "0.00" and int(f["vad_ms"]) < 500
