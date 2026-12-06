"""Tests der Cloud-Stimme (Ticket 3172): Rechner mit einem falschen saga-raum auf dem Steuer-Socket (Erfolg, Zeitgrenze,
Fehler, Kontingent, Rueckfall mitten in der Antwort, Abbruch, Rate, Ausrichtung auf ganze Samples), Sprachkette gegen die
Server-Attrappe (kann=stimme, Bereinigung, Stream, 429, 404, langsam mit Abbruch) und ein Durchlauf echter Rechner +
echte Sprachkette. Die Zeitgrenze ist injiziert (Rechner.cloud_frist_s): keine echten 1,5-s-Wartezeiten."""
import asyncio
import contextlib
import threading
import time
import types

import pytest

import test_sprache
from saga_raum import rahmen, saetze
from saga_raum.dienst import stimme_bereinigen, zustand_bereinigen
from saga_raum.saga_api import KANN_ZUSTAND, StimmeFehler, _l16_passt, stimme_grund
from test_sprache import RechnerAttrappe, kette, rechner, run, warte_bis  # noqa: F401

np = pytest.importorskip("numpy")
from saga_raum import rechner as rmod  # noqa: E402
from test_satzweise import DREI, ZeitStimme, warte  # noqa: E402

CLOUD = b"\x07\x01"                     # Muster der Cloud-Daten (Piper-Attrappe liefert \x00\x01)
RATEN = [16000, 22050, 24000, 44100]


def cloud_pcm(n_samples=1500):
    return CLOUD * n_samples


# --- Hilfen: Helfer-Seite und falscher saga-raum -----------------------------------------------------------------------
class Helfer:
    """Liest alles, was der Rechner an den Audio-Helfer schickt (Befehle und PCM mit Inhalt)."""

    def __init__(self, gegenueber):
        self.s, self.e = gegenueber.s, []
        self.s.settimeout(None)
        threading.Thread(target=self._lauf, daemon=True).start()

    def _lauf(self):
        try:
            while True:
                art, b = rahmen.lesen(self.s)
                self.e.append((art, rahmen.json_lesen(b) if art == b"J" else b))
        except (EOFError, OSError, rahmen.ProtokollFehler):
            pass

    def abfolge(self):
        return ["P" if a == b"P" else d.get("cmd") for a, d in list(self.e) if a == b"P" or d.get("cmd") != "mikro"]

    def pcm(self):
        return [b for a, b in list(self.e) if a == b"P"]


class FalscherDienst:
    """saga-raum auf dem Steuer-Socket: beantwortet stimme_hol je Satz nach plan(n) -> dict:
    art "ok" | "fehler" | "stumm", pcm, stueck (Bytes je S-Rahmen), stueck_s, verzug (bis zum ersten Byte), grund."""

    def __init__(self, gegenueber, plan):
        self.s, self.plan = gegenueber.s, plan
        self.s.settimeout(None)
        self.evs, self.hol, self.stopps = [], [], []
        self._lock = threading.Lock()
        threading.Thread(target=self._lauf, daemon=True).start()

    def _lauf(self):
        try:
            while True:
                art, b = rahmen.lesen(self.s)
                d = rahmen.json_lesen(b)
                self.evs.append(d)
                if d.get("ev") == "stimme_hol":
                    self.hol.append((time.monotonic(), d))
                    threading.Thread(target=self._antworten, args=(d,), daemon=True).start()
                elif d.get("ev") == "stimme_stopp":
                    self.stopps.append((time.monotonic(), d.get("id")))
        except (EOFError, OSError, rahmen.ProtokollFehler):
            pass

    def _senden(self, roh):
        with self._lock:
            try:
                self.s.sendall(roh)
            except OSError:
                pass

    def _antworten(self, d):
        p = self.plan(d["n"]) or {}
        art = p.get("art", "ok")
        if p.get("verzug"):
            time.sleep(p["verzug"])
        if art == "stumm":
            return
        pcm = p.get("pcm", cloud_pcm() if art == "ok" else b"")
        n = p.get("stueck", 1000)
        for i in range(0, len(pcm), n):
            self._senden(rahmen.stimme_packen(d["id"], d["n"], pcm[i:i + n]))
            if p.get("stueck_s"):
                time.sleep(p["stueck_s"])
        ende = {"cmd": "stimme_ende", "id": d["id"], "n": d["n"], "ok": art == "ok"}
        if art != "ok":
            ende["grund"] = p.get("grund", "anbieter")
        self._senden(rahmen.json_packen(ende))

    def ev(self, name):
        return [d for d in list(self.evs) if d.get("ev") == name]


@contextlib.contextmanager
def cloud_rechner(plan, frist=0.15, stimme=None):
    """Rechner mit Piper-Attrappe, Lese-Faden auf dem Steuer-Socket (S-Rahmen, stimme_ende) und falschem saga-raum."""
    st = stimme or ZeitStimme(je_zeichen=0.0, audio_je_zeichen=0.002)
    with rechner(stimmen={"de": st}) as (r, helfer, steuer, uhr):
        st.rechner = r
        r.cloud_frist_s = frist
        threading.Thread(target=r._lesen, args=(r.steuer, "steuer"), daemon=True).start()
        h, fd = Helfer(helfer), FalscherDienst(steuer, plan)
        yield r, st, h, fd


def sagen(r, text=DREI, **kw):
    r.befehl(dict({"cmd": "sagen", "text": text, "sprache": "de", "danach": "ruhe", "stimme": "cloud", "raten": RATEN}, **kw))
    return r._spiel["id"]


def spricht(r, fd, sid):
    """Wie der Helfer beim ersten Ton: start -> Ereignis spricht an saga-raum."""
    r.helfer_ereignis({"ev": "start", "id": sid, "t": r.uhr()})
    assert warte(lambda: fd.ev("spricht"))
    return fd.ev("spricht")[-1]


def ende_da(h):
    return warte(lambda: "ende" in h.abfolge() or "stopp" in h.abfolge())


# --- Rechner ---------------------------------------------------------------------------------------------------------------
def test_cloud_erfolg_alle_saetze_aus_der_cloud(monkeypatch):
    monkeypatch.setattr(rmod, "VORLAUF_MIN_S", 0.1)
    teile = saetze.teilen(DREI, "de")
    with cloud_rechner(lambda n: {"art": "ok"}) as (r, st, h, fd):
        sid = sagen(r)
        r.sprechen_warten()
        assert ende_da(h)
        assert st.aufrufe == []                                           # Piper nie gefragt
        hol = [d for _, d in fd.hol]
        assert [d["n"] for d in hol] == list(range(len(teile))) and [d["text"] for d in hol] == teile
        assert all(d["id"] == sid and d["rate"] == st.rate for d in hol)
        folge = h.abfolge()
        assert folge[0] == "spielen" and folge[-1] == "ende" and set(folge[1:-1]) == {"P"} and folge.count("spielen") == 1
        assert b"".join(h.pcm()) == cloud_pcm() * len(teile)
        assert not fd.stopps
        sp = spricht(r, fd, sid)
        assert sp["synth_quelle"] == "cloud" and "rueckfall" not in sp and sp["synth_s"] >= 0


def test_cloud_zeitgrenze_erster_satz_alles_lokal_und_spaete_daten_verworfen():
    teile = saetze.teilen(DREI, "de")
    # Cloud antwortet erst nach 0,5 s (Frist 0,15 s): dieser und alle weiteren Saetze lokal
    with cloud_rechner(lambda n: {"art": "ok", "verzug": 0.5}, frist=0.15) as (r, st, h, fd):
        sid = sagen(r)
        r.sprechen_warten()
        job = r._spiel["job"]
        assert 0.14 <= job.erster_s < 0.6                                 # erster Ton kurz nach der Frist, lokal
        assert [a[1] for a in st.aufrufe] == teile
        assert len(fd.hol) == 1                                           # nie zurueck zur Cloud
        assert warte(lambda: fd.stopps) and fd.stopps[0][1] == sid
        assert fd.stopps[0][0] - fd.hol[0][0] < 0.5                      # Abruf sofort beendet
        time.sleep(0.6)                                                   # spaete Cloud-Daten kommen an ...
        assert all(CLOUD not in b for b in h.pcm())                       # ... und werden verworfen
        assert h.abfolge().count("spielen") == 1 and h.abfolge().count("ende") == 1
        sp = spricht(r, fd, sid)
        assert sp["synth_quelle"] == "lokal" and sp["rueckfall"] == "zeit"


@pytest.mark.parametrize("grund", ["anbieter", "kontingent", "zu_viele", "schluessel", "alt", "offline", "stimme_unbekannt"])
def test_cloud_fehler_sofort_lokal(grund):
    teile = saetze.teilen(DREI, "de")
    with cloud_rechner(lambda n: {"art": "fehler", "grund": grund}, frist=5.0) as (r, st, h, fd):
        sid = sagen(r)
        r.sprechen_warten()
        assert r._spiel["job"].erster_s < 1.0                             # nicht erst nach der Frist (5 s)
        assert [a[1] for a in st.aufrufe] == teile and len(fd.hol) == 1
        sp = spricht(r, fd, sid)
        assert sp["synth_quelle"] == "lokal" and sp["rueckfall"] == grund


def test_cloud_rueckfall_mitten_in_der_antwort_rest_lokal_satz_ganz_neu():
    teile = saetze.teilen(DREI, "de")
    assert len(teile) >= 3
    teil1 = CLOUD * 300

    def plan(n):
        return {"art": "ok"} if n == 0 else {"art": "fehler", "grund": "abbruch", "pcm": teil1}   # Satz 2 bricht ab
    with cloud_rechner(plan, frist=5.0) as (r, st, h, fd):
        sid = sagen(r)
        r.sprechen_warten()
        assert ende_da(h)
        assert [a[1] for a in st.aufrufe] == teile[1:]                   # Satz 2 ganz neu und der Rest lokal
        assert [d["n"] for _, d in fd.hol] == [0, 1]                     # Satz 3 nie mehr aus der Cloud
        pcm = b"".join(h.pcm())
        assert pcm.startswith(cloud_pcm() + teil1) and CLOUD not in pcm[len(cloud_pcm() + teil1):]
        folge = h.abfolge()
        assert folge.count("spielen") == 1 and folge.count("ende") == 1 and "stopp" not in folge
        assert warte(lambda: fd.stopps)
        sp = spricht(r, fd, sid)
        assert sp["synth_quelle"] == "cloud" and "rueckfall" not in sp   # der erste Ton kam aus der Cloud


def test_cloud_stocken_mitten_im_satz_ist_zeit():
    teile = saetze.teilen(DREI, "de")
    # erstes Stueck sofort, dann 1 s Pause zwischen den Stuecken (Frist 0,15 s)
    with cloud_rechner(lambda n: {"art": "ok", "stueck": 1000, "stueck_s": 1.0}, frist=0.15) as (r, st, h, fd):
        sagen(r)
        r.sprechen_warten()
        assert [a[1] for a in st.aufrufe] == teile and len(fd.hol) == 1 and warte(lambda: fd.stopps)
        assert r._spiel["job"].quelle == "cloud"


@pytest.mark.parametrize("wie", ["abbrechen", "zuhoeren", "neues_sagen"])
def test_cloud_abbruch_stoppt_den_abruf(wie):
    with cloud_rechner(lambda n: {"art": "stumm"}, frist=5.0) as (r, st, h, fd):
        sid = sagen(r)
        assert warte(lambda: fd.hol)
        t0 = time.monotonic()
        if wie == "abbrechen":
            r.befehl({"cmd": "abbrechen"})
        elif wie == "zuhoeren":                                           # Antippen bzw. Wake Word waehrend der Antwort
            r.befehl({"cmd": "zuhoeren"})
        else:
            r.befehl({"cmd": "sagen", "text": "Dein Timer ist abgelaufen.", "sprache": "de", "ton": "wecker"})
        assert warte(lambda: any(i == sid for _, i in fd.stopps), timeout=1.0)
        assert fd.stopps[0][0] - t0 < 0.5
        r.sprechen_warten()
        assert len(fd.hol) == 1
        folge = h.abfolge()
        ab = folge.index("stopp")
        assert folge[:ab] == ["spielen"] and "P" not in folge[:ab]
        if wie == "abbrechen":
            assert st.aufrufe == [] and folge[ab + 1:] == []


def test_cloud_nur_in_erlaubter_rate_sonst_gar_nicht_versucht():
    teile = saetze.teilen(DREI, "de")
    with cloud_rechner(lambda n: {"art": "ok"}) as (r, st, h, fd):
        sid = sagen(r, raten=[16000, 24000])                              # Piper-Attrappe spricht 22050
        r.sprechen_warten()
        assert fd.hol == [] and [a[1] for a in st.aufrufe] == teile
        sp = spricht(r, fd, sid)
        assert sp["synth_quelle"] == "lokal" and sp["rueckfall"] == "rate"


def test_ohne_cloud_wie_bisher():
    with cloud_rechner(lambda n: {"art": "ok"}) as (r, st, h, fd):
        sid = sagen(r, stimme=None)
        r.sprechen_warten()
        assert fd.hol == [] and not fd.stopps
        sp = spricht(r, fd, sid)
        assert sp["synth_quelle"] == "lokal" and "rueckfall" not in sp


def test_cloud_saga_raum_weg_mitten_im_abruf_lokal():
    """Pruefung 3172: Der Steuer-Socket reisst nach stimme_hol ab - nach der Frist lokal, nie stumm, kein Haenger."""
    teile = saetze.teilen(DREI, "de")
    with cloud_rechner(lambda n: {"art": "stumm"}, frist=0.15) as (r, st, h, fd):
        sagen(r)
        assert warte(lambda: fd.hol)
        fd.s.close()                                                      # saga-raum weg
        r.sprechen_warten()
        assert ende_da(h)
        job = r._spiel["job"]
        assert [a[1] for a in st.aufrufe] == teile and len(fd.hol) == 1
        assert job.quelle == "lokal" and job.rueckfall == "zeit"


def test_cloud_ohne_saga_raum_sofort_lokal():
    """Pruefung 3172: Ist saga-raum beim Satz nicht verbunden (melden scheitert), sofort lokal ("getrennt"), ohne Frist."""
    teile = saetze.teilen(DREI, "de")
    with cloud_rechner(lambda n: {"art": "ok"}, frist=5.0) as (r, st, h, fd):
        r.steuer = None
        sagen(r)
        r.sprechen_warten()
        assert ende_da(h)
        job = r._spiel["job"]
        assert [a[1] for a in st.aufrufe] == teile and fd.hol == []
        assert job.erster_s < 1.0 and job.quelle == "lokal" and job.rueckfall == "getrennt"


def test_cloud_nur_ganze_samples_auch_ueber_stueckgrenzen():
    pcm = bytes(range(1, 256)) * 9 + b"\x05"                             # 2296 Bytes, Stuecke ungerader Laenge
    with cloud_rechner(lambda n: {"art": "ok", "pcm": pcm[:2295], "stueck": 333}) as (r, st, h, fd):
        sagen(r, text="Hallo zusammen, wie geht es euch heute?")
        r.sprechen_warten()
        assert ende_da(h)
        assert all(len(b) % 2 == 0 for b in h.pcm())                     # der Helfer verwirft ungerade Rahmen
        assert b"".join(h.pcm()) == pcm[:2294]                           # das letzte halbe Sample faellt weg
        assert st.aufrufe == []


def test_cloud_ok_ohne_daten_ist_rueckfall():
    with cloud_rechner(lambda n: {"art": "ok", "pcm": b""}, frist=5.0) as (r, st, h, fd):
        sid = sagen(r, text="Hallo zusammen, wie geht es euch heute?")
        r.sprechen_warten()
        assert len(st.aufrufe) == 1 and spricht(r, fd, sid)["rueckfall"] == "leer"


def test_s_rahmen_rundreise_und_grenzen():
    a = rahmen.stimme_packen(7, 3, b"\x01\x02" * 10)
    art, n = rahmen._kopf(a[:rahmen.KOPF.size])
    assert art == b"S" and rahmen.stimme_lesen(a[rahmen.KOPF.size:]) == (7, 3, b"\x01\x02" * 10)
    with pytest.raises(rahmen.ProtokollFehler):
        rahmen.stimme_packen(1, 0, b"\x00" * (rahmen.STIMME_TEIL + 2))
    with pytest.raises(rahmen.ProtokollFehler):
        rahmen.stimme_lesen(b"\x00\x01")


# --- saga-raum: Zustand, Gruende, Logzeile -----------------------------------------------------------------------------
def test_kann_enthaelt_stimme():
    assert "stimme" in KANN_ZUSTAND and {"ha", "medien"} <= set(KANN_ZUSTAND)


@pytest.mark.parametrize("roh,erwartet", [
    (None, {"anbieter": "lokal", "raten": []}),
    ("elevenlabs", {"anbieter": "lokal", "raten": []}),
    ({"anbieter": "elevenlabs", "raten": RATEN}, {"anbieter": "elevenlabs", "raten": RATEN}),
    ({"anbieter": "ElevenLabs", "raten": RATEN}, {"anbieter": "lokal", "raten": RATEN}),
    ({"anbieter": "lokal", "raten": "22050"}, {"anbieter": "lokal", "raten": []}),
    ({"anbieter": "elevenlabs", "raten": [22050, True, "24000", 22050.0, 3, 10 ** 9, 22050, 24000]},
     {"anbieter": "elevenlabs", "raten": [22050, 24000]}),
])
def test_stimme_bereinigen(roh, erwartet):
    assert stimme_bereinigen(roh) == erwartet
    z = zustand_bereinigen({} if roh is None else {"stimme": roh})
    assert z["stimme"] == erwartet


@pytest.mark.parametrize("status,d,grund", [
    (429, {"fehler": "kontingent"}, "kontingent"), (429, {"fehler": "zu_viele"}, "zu_viele"), (429, {}, "zu_viele"),
    (409, {"fehler": "aus"}, "aus"), (409, {"fehler": "kein_schluessel"}, "kein_schluessel"),
    (400, {"fehler": "anfrage"}, "anfrage"), (502, {"fehler": "schluessel"}, "schluessel"), (502, {"fehler": "anbieter"}, "anbieter"),
    (504, {"fehler": "zeit"}, "zeit"), (409, {"detail": {"fehler": "aus"}}, "aus"),
    (502, {"fehler": "stimme_unbekannt"}, "stimme_unbekannt"),
    (401, {"error": "x", "code": "raum_entkoppelt"}, "anmeldung"), (403, {"error": "x", "code": "raum_gesperrt"}, "anmeldung"),
    (404, {"detail": "Not Found"}, "alt"), (500, {"fehler": "<script>"}, "fehler"),
])
def test_stimme_grund(status, d, grund):
    assert stimme_grund(status, d) == grund


def test_l16_kopf():
    assert _l16_passt("audio/L16; rate=22050; channels=1", 22050) and _l16_passt("audio/l16", 22050)
    assert not _l16_passt("audio/L16; rate=24000; channels=1", 22050) and not _l16_passt("audio/wav", 22050)
    assert not _l16_passt("audio/L16; rate=22050; channels=2", 22050) and not _l16_passt(None, 22050)


def test_logzeile_nennt_die_quelle():
    from saga_raum.sprache import Sprachkette
    logs = []
    k = Sprachkette(types.SimpleNamespace(melden=lambda: None), log=logs.append)
    for quelle, rueckfall in (("cloud", None), ("lokal", "zeit"), ("lokal", None), (None, None), ("lokal", "x y")):
        k._mess = {"t_satzende": 100.0, "stt_s": 0.5, "stille_s": 1.4}
        k._messen(103.0, 0.61, quelle, rueckfall)
    z = [x for x in logs if "Sprachantwort" in x]
    assert z[0].endswith("Synthese des ersten Satzes 0.61 s (ElevenLabs))")
    assert z[1].endswith("Synthese des ersten Satzes 0.61 s (lokal, Rueckfall: zeit))")
    assert all(x.endswith("Synthese des ersten Satzes 0.61 s)") for x in z[2:])


# --- saga-raum gegen die Server-Attrappe -------------------------------------------------------------------------------
class StimmeRechnerAttrappe(RechnerAttrappe):
    """Wie RechnerAttrappe, nimmt aber auch S-Rahmen an (PCM der Cloud-Stimme)."""

    def __init__(self, pfad):
        super().__init__(pfad)
        self.s = []                                                       # (sid, n, pcm)

    async def _neu(self, reader, writer):
        self.w = writer
        self.verbunden.set()
        try:
            while True:
                art, b = await rahmen.lesen_async(reader)
                if art == b"S":
                    self.s.append(rahmen.stimme_lesen(b))
                else:
                    self.cmds.append(rahmen.json_lesen(b))
        except (EOFError, OSError):
            pass

    def pcm(self, sid, n):
        return b"".join(p for i, m, p in self.s if (i, m) == (sid, n))


@contextlib.asynccontextmanager
async def stimme_kette(monkeypatch, zustand=True):
    monkeypatch.setattr(test_sprache, "RechnerAttrappe", StimmeRechnerAttrappe)
    async with kette() as (att, d, ra, logs):
        if zustand:
            att.stimme_zustand = {"anbieter": "elevenlabs", "raten": RATEN}
            d.jetzt_abfragen()
            await warte_bis(lambda: d.zustand["stimme"]["anbieter"] == "elevenlabs", was="stimme im Zustand")
        yield att, d, ra, logs


def hol(ra, sid=7, n=0, text="Hallo Welt, wie geht es dir?", rate=22050):
    ra.senden({"ev": "stimme_hol", "id": sid, "n": n, "text": text, "rate": rate})


def test_kette_meldet_kann_stimme_und_bekommt_den_anbieter(monkeypatch):
    async def t():
        async with stimme_kette(monkeypatch) as (att, d, ra, logs):
            assert att.zustand_kann and all("stimme" in k.split(",") for k in att.zustand_kann)
            assert d.zustand["stimme"] == {"anbieter": "elevenlabs", "raten": RATEN}
    run(t())


def test_kette_sagen_mit_cloud_nur_fuer_echte_antworten(monkeypatch):
    async def t():
        async with stimme_kette(monkeypatch) as (att, d, ra, logs):
            s = await test_sprache.frage(att, d, ra, {"sagen": DREI, "sprache": "de", "ki": True})
            assert s["stimme"] == "cloud" and s["raten"] == RATEN and s["text"] == DREI
            # Fehler von Saga: eigener Satz, lokal
            att.erzwingen("/sprache", 502, {"error": "x", "code": "raum_ki_fehler"})
            s = await test_sprache.frage(att, d, ra, {"sagen": "egal", "sprache": "de"})
            assert "stimme" not in s and "raten" not in s
            # Einstellung lokal (oder aelterer Server): kein Zusatz
            att.stimme_zustand = {"anbieter": "lokal", "raten": RATEN}
            d.jetzt_abfragen()
            await warte_bis(lambda: d.zustand["stimme"]["anbieter"] == "lokal")
            s = await test_sprache.frage(att, d, ra, {"sagen": DREI, "sprache": "de", "ki": True})
            assert "stimme" not in s
    run(t())


def test_kette_holt_den_satz_ueber_saga_als_s_rahmen(monkeypatch):
    async def t():
        async with stimme_kette(monkeypatch) as (att, d, ra, logs):
            pcm = bytes(range(256)) * 300                                 # 76800 Bytes: mehr als ein S-Rahmen
            att.stimme = {"pcm": pcm, "stueck": 5000}
            hol(ra)
            await warte_bis(lambda: ra.letzte("stimme_ende"), was="stimme_ende")
            assert ra.letzte("stimme_ende")[-1] == {"cmd": "stimme_ende", "id": 7, "n": 0, "ok": True}
            assert ra.pcm(7, 0) == pcm and all(len(p) <= rahmen.STIMME_TEIL for _, _, p in ra.s)
            body, auth = att.stimme_anfragen[-1]
            assert body == {"text": "Hallo Welt, wie geht es dir?", "rate": 22050} and auth.startswith("Bearer sgr_")
            assert not any("Hallo Welt" in z for z in logs)
    run(t())


@pytest.mark.parametrize("status,fehler,grund", [
    (429, "kontingent", "kontingent"), (429, "zu_viele", "zu_viele"), (409, "kein_schluessel", "kein_schluessel"),
    (502, "anbieter", "anbieter"), (400, "anfrage", "anfrage"), (504, "zeit", "zeit"),
])
def test_kette_fehler_von_saga_ergeben_stimme_ende_mit_grund(monkeypatch, status, fehler, grund):
    async def t():
        async with stimme_kette(monkeypatch) as (att, d, ra, logs):
            att.stimme = {"status": status, "fehler": fehler}
            hol(ra)
            await warte_bis(lambda: ra.letzte("stimme_ende"), was="stimme_ende")
            assert ra.letzte("stimme_ende")[-1] == {"cmd": "stimme_ende", "id": 7, "n": 0, "ok": False, "grund": grund}
            assert ra.s == [] and any(f"({grund}, {status})" in z for z in logs)
    run(t())


def test_kette_alter_server_404_und_falsches_format(monkeypatch):
    async def t():
        async with stimme_kette(monkeypatch) as (att, d, ra, logs):
            hol(ra)                                                       # att.stimme None: Endpunkt fehlt
            await warte_bis(lambda: ra.letzte("stimme_ende"))
            assert ra.letzte("stimme_ende")[-1]["grund"] == "alt"
            att.stimme = {"pcm": b"RIFF" * 100, "typ": "audio/wav"}
            hol(ra, n=1)
            await warte_bis(lambda: len(ra.letzte("stimme_ende")) == 2)
            assert ra.letzte("stimme_ende")[-1]["grund"] == "format" and ra.s == []
    run(t())


def test_kette_einstellung_lokal_kein_text_an_saga(monkeypatch):
    async def t():
        async with stimme_kette(monkeypatch, zustand=False) as (att, d, ra, logs):
            att.stimme = {"pcm": cloud_pcm()}
            hol(ra)
            await warte_bis(lambda: ra.letzte("stimme_ende"))
            assert ra.letzte("stimme_ende")[-1]["grund"] == "aus" and att.stimme_anfragen == []
            hol(ra, n=1, text="x" * 601)                                  # zu lang: gar nicht erst
            hol(ra, n=2, rate=12345)
            await warte_bis(lambda: len(ra.letzte("stimme_ende")) == 3)
            assert [e["grund"] for e in ra.letzte("stimme_ende")[1:]] == ["anfrage", "anfrage"]
    run(t())


def test_kette_langsam_und_stimme_stopp_bricht_den_abruf_ab(monkeypatch):
    async def t():
        async with stimme_kette(monkeypatch) as (att, d, ra, logs):
            att.stimme = {"pcm": cloud_pcm(200000), "stueck": 2000, "stueck_s": 0.05}
            hol(ra)
            await warte_bis(lambda: ra.s, was="erste Daten")
            ra.senden({"ev": "stimme_stopp", "id": 7})
            await warte_bis(lambda: att.stimme_abgebrochen == 1, was="Abbruch bei Saga")
            await warte_bis(lambda: not d.sprachkette._stimme_tasks, was="Abruf beendet")
            n = len(ra.s)
            await asyncio.sleep(0.2)
            assert len(ra.s) == n and not ra.letzte("stimme_ende")          # nach dem Stopp nichts mehr
    run(t())


def test_kette_neue_antwort_bricht_alten_abruf_ab(monkeypatch):
    async def t():
        async with stimme_kette(monkeypatch) as (att, d, ra, logs):
            att.stimme = {"pcm": cloud_pcm(200000), "stueck": 2000, "stueck_s": 0.05}
            hol(ra, sid=7)
            await warte_bis(lambda: ra.s, was="erste Daten")
            att.stimme = {"pcm": cloud_pcm(100)}
            hol(ra, sid=8)
            await warte_bis(lambda: att.stimme_abgebrochen == 1, was="alter Abruf abgebrochen")
            await warte_bis(lambda: ra.letzte("stimme_ende"))
            assert [(e["id"], e["ok"]) for e in ra.letzte("stimme_ende")] == [(8, True)]
            assert ra.pcm(8, 0) == cloud_pcm(100)
    run(t())


# --- Durchlauf: echter Rechner + echte Sprachkette (Steuer-Socket als socketpair) -------------------------------------------
class SagaErsatz:
    """Client-Ersatz fuer saga-raum: stimme() wie SagaClient.stimme (asynchroner Iterator), Verhalten je Anfrage."""

    def __init__(self, plan):
        self.plan, self.anfragen, self.abgebrochen = plan, [], 0

    async def stimme(self, token, text, rate):
        self.anfragen.append((text, rate))
        p = self.plan(len(self.anfragen) - 1)
        try:
            if p.get("erst_s"):
                await asyncio.sleep(p["erst_s"])
            if p.get("grund"):
                raise StimmeFehler(p.get("status", 502), p["grund"])
            pcm = cloud_pcm()
            for i in range(0, len(pcm), 1001):
                yield pcm[i:i + 1001]
        except (asyncio.CancelledError, GeneratorExit):
            self.abgebrochen += 1
            raise


async def durchlauf(plan, frist):
    from saga_raum.sprache import Sprachkette
    st = ZeitStimme(je_zeichen=0.0, audio_je_zeichen=0.002)
    c = SagaErsatz(plan)
    d = types.SimpleNamespace(melden=lambda: None, jetzt_abfragen=lambda: None, _token=lambda: "sgr_" + "A" * 43,
                              _client=lambda: c, zustand={"stimme": {"anbieter": "elevenlabs", "raten": RATEN}})
    logs = []
    k = Sprachkette(d, log=logs.append)
    with rechner(stimmen={"de": st}) as (r, helfer, steuer, uhr):
        st.rechner = r
        r.cloud_frist_s = frist
        h = Helfer(helfer)
        stopp = threading.Event()
        threading.Thread(target=r._lesen, args=(r.steuer, "steuer"), daemon=True).start()

        def schleife():
            while not stopp.is_set():
                r.schritt(0.01)
        threading.Thread(target=schleife, daemon=True).start()
        steuer.s.setblocking(False)
        reader, writer = await asyncio.open_unix_connection(sock=steuer.s)
        k._w = writer
        lesen = asyncio.ensure_future(k._lesen(reader))
        try:
            k.senden({"cmd": "sagen", "text": DREI, "sprache": "de", "danach": "ruhe", **k._stimme_wahl()})
            await warte_bis(lambda: "ende" in h.abfolge(), was="Antwort gesendet")
            sid = [e for a, e in h.e if a == b"J" and e.get("cmd") == "spielen"][0]["id"]
            r.q.put(("helfer", r.helfer, {"ev": "start", "id": sid, "t": r.uhr()}))
            await asyncio.sleep(0.1)
            return r, st, h, c, k, logs
        finally:
            stopp.set()
            lesen.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await lesen
            writer.close()


def test_durchlauf_cloud_erfolg():
    async def t():
        r, st, h, c, k, logs = await durchlauf(lambda i: {}, frist=2.0)
        teile = saetze.teilen(DREI, "de")
        assert [x[0] for x in c.anfragen] == teile and st.aufrufe == []
        assert b"".join(h.pcm()) == cloud_pcm() * len(teile) and all(len(b) % 2 == 0 for b in h.pcm())
        assert h.abfolge().count("spielen") == 1 and not k._stimme_tasks
    run(t())


def test_durchlauf_cloud_zu_langsam_lokal_und_abruf_beendet():
    async def t():
        r, st, h, c, k, logs = await durchlauf(lambda i: {"erst_s": 1.0}, frist=0.15)
        teile = saetze.teilen(DREI, "de")
        assert len(c.anfragen) == 1 and [a[1] for a in st.aufrufe] == teile
        assert c.abgebrochen == 1 and not k._stimme_tasks                # stimme_stopp hat den Abruf beendet
        assert all(CLOUD not in b for b in h.pcm())
    run(t())


def test_durchlauf_stimme_unbekannt_sofort_lokal_mit_grund():
    """3172b: Saga meldet sofort stimme_unbekannt -> lokal ohne die 1,5-s-Frist abzuwarten, Grund im Journal."""
    async def t():
        r, st, h, c, k, logs = await durchlauf(lambda i: {"grund": "stimme_unbekannt", "status": 502}, frist=5.0)
        assert len(c.anfragen) == 1 and len(st.aufrufe) == len(saetze.teilen(DREI, "de"))
        assert r._spiel is None or r._spiel["job"].erster_s < 1.0
        assert k.stimme_gruende == ["stimme_unbekannt"]
        assert any("Stimme ueber Saga nicht moeglich (stimme_unbekannt, 502) - lokal" in x for x in logs), logs
    run(t())


def test_durchlauf_kontingent_sofort_lokal():
    async def t():
        r, st, h, c, k, logs = await durchlauf(lambda i: {"grund": "kontingent", "status": 429}, frist=5.0)
        assert len(c.anfragen) == 1 and len(st.aufrufe) == len(saetze.teilen(DREI, "de"))
        assert r._spiel is None or r._spiel["job"].erster_s < 1.0
        assert k.stimme_gruende == ["kontingent"]
    run(t())
