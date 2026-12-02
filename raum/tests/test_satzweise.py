"""Tests der satzweisen Sprachausgabe (Ticket 3050): Satzteilung (de, th), Pipeline im Rechner (erster Satz sofort, Puffer
hoechstens 1-2 Saetze voraus, keine Luecke), Abbruch mitten in der Pipeline, Ende der Wiedergabe = Ende des letzten Satzes
(Folgemodus 3045), Audio-Helfer mit vollem aplay-Puffer, Messwert "erster Ton". Piper wird durch eine Attrappe mit
kuenstlicher Laufzeit je Zeichen ersetzt (kein Modell noetig)."""
import socket
import sys
import threading
import time

import pytest

from saga_raum import rahmen, saetze
from saga_raum import rechner as rmod
from test_sprache import hoert, kette, rechner, run, warte_bis  # noqa: F401  (Fixture/Hilfen aus der Sprachkette-Testdatei)


# --- Satzteilung -----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text,erwartet", [
    ("Es ist zwölf Uhr. Das Wetter ist schön. Morgen regnet es leider den ganzen Tag lang.",
     ["Es ist zwölf Uhr. Das Wetter ist schön.", "Morgen regnet es leider den ganzen Tag lang."]),
    ("Das kostet z. B. 3.5 Euro und dauert ca. fünf Minuten, siehe Nr. 5 in der Liste. Danach ist Schluss damit.",
     ["Das kostet z. B. 3.5 Euro und dauert ca. fünf Minuten, siehe Nr. 5 in der Liste.", "Danach ist Schluss damit."]),
    ("Der Termin ist am 2.12. um 10.30 Uhr, also am 3. Mai ist nichts. Wir sehen uns dann später im Büro.",
     ["Der Termin ist am 2.12. um 10.30 Uhr, also am 3. Mai ist nichts.", "Wir sehen uns dann später im Büro."]),
    ("Kommst du? Ich warte hier auf dich! Ja, gern, bis gleich dann, ich beeile mich.",
     ["Kommst du? Ich warte hier auf dich!", "Ja, gern, bis gleich dann, ich beeile mich."]),
    ("Ja. Gern.", ["Ja. Gern."]),                                         # sehr kurze Saetze zusammen
    ("Hallo", ["Hallo"]),
    ("", []),
    ("   \n ", []),
    ('Er sagte: "Das ist gut." Dann ging er langsam weiter durch den Park nach Hause.',
     ['Er sagte: "Das ist gut."', "Dann ging er langsam weiter durch den Park nach Hause."]),    # Schluss-Anfuehrung bleibt dran
    ("Das ist z. B. so. Und das hier ist ein ganz anderer Satz, der laenger ist. Noch ein dritter Satz zum Schluss.",
     ["Das ist z. B. so. Und das hier ist ein ganz anderer Satz, der laenger ist.", "Noch ein dritter Satz zum Schluss."]),
])
def test_saetze_de(text, erwartet):
    assert saetze.teilen(text, "de") == erwartet


def test_saetze_de_kein_text_geht_verloren():
    text = ("Heute ist der 3. Dezember. Es sind ca. 12.5 Grad, z. B. in Köln. Um 7.15 Uhr geht die Sonne auf, "
            "und gegen 16.30 Uhr wird es dunkel. Bitte nimm den Schirm mit, denn es kann regnen! Wirklich? Ja.")
    teile = saetze.teilen(text, "de")
    assert " ".join(teile) == text and len(teile) >= 2
    assert all(len(t) <= saetze.STANDARD_GRENZEN[1] for t in teile)
    assert not any(t.endswith(("z.", "ca.", "Nr.")) for t in teile)


def test_saetze_de_lange_saetze_an_klauseln_und_erster_teil_kurz():
    lang = ("Es ist zwölf Uhr, und das Wetter ist heute wirklich sehr schön, sodass wir spazieren gehen könnten, "
            "wenn du magst, aber vielleicht regnet es später noch einmal, und dann wären wir nass bis auf die Haut.")
    teile = saetze.teilen(lang, "de")
    assert " ".join(teile) == lang
    assert len(teile[0]) <= saetze.STANDARD_GRENZEN[2] and teile[0].endswith(",") and len(teile) >= 2
    ohne = "wort " * 100                                                  # ganz ohne Satzzeichen: an Leerraum
    t2 = saetze.teilen(ohne, "de")
    assert " ".join(t2) == ohne.strip() and all(len(t) <= 220 for t in t2) and len(t2) >= 2


def test_saetze_th_mit_und_ohne_satzpunkt():
    mit = "สวัสดีค่ะ วันนี้อากาศดีมาก. ฉันอยากไปเดินเล่นที่สวนสาธารณะ! แต่ฝนอาจจะตก เลยต้องพกร่มไปด้วยนะคะ"
    t = saetze.teilen(mit, "th")
    assert " ".join(t) == mit and len(t) >= 2
    ohne = "สวัสดีค่ะ วันนี้อากาศดีมาก ฉันอยากไปเดินเล่นที่สวนสาธารณะ แต่ฝนอาจจะตก เลยต้องพกร่มไปด้วยนะคะ ขอบคุณค่ะ"
    t = saetze.teilen(ohne, "th")
    assert " ".join(t) == ohne and len(t) >= 2
    assert len(t[0]) <= saetze.GRENZEN["th"][2] and all(len(x) <= saetze.GRENZEN["th"][1] for x in t)


def test_saetze_th_ohne_leerraum_reisst_kein_wort_auseinander():
    wort = "ประเทศไทยเป็นประเทศที่สวยงามมากและผู้คนใจดีเสมอ"            # ohne Leerraum, mit Vokal- und Tonzeichen
    text = wort * 8
    t = saetze.teilen(text, "th")
    assert "".join(t) == text and len(t) >= 3
    assert all(len(x) <= saetze.GRENZEN["th"][1] for x in t)
    for x in t[1:]:
        o = ord(x[0])
        assert not (o == 0x0E31 or 0x0E34 <= o <= 0x0E3A or 0x0E47 <= o <= 0x0E4E)     # kein Teil beginnt mit Folgezeichen
    for x in t[:-1]:
        assert not 0x0E40 <= ord(x[-1]) <= 0x0E44                                         # keiner endet mit Vordervokal


# --- Hilfen fuer die Pipeline-Tests ----------------------------------------------------------------------------------
class ZeitStimme:
    """Piper-Attrappe mit kuenstlicher Laufzeit je Zeichen: Synthese braucht je_zeichen s, das Audio dauert
    audio_je_zeichen s (rate 22050, S16LE)."""
    rate = 22050

    def __init__(self, je_zeichen=0.002, audio_je_zeichen=0.012, ganz=False, zaehler=None):
        self.je, self.audio = je_zeichen, audio_je_zeichen
        self.aufrufe = []                    # (Zeit, Text, Puffer des Auftrags bei Beginn)
        self.ganz = ganz
        self.rechner = None
        self.fehler_bei = None
        self.sperre = threading.Event()      # Test haelt die Synthese an, bis gesetzt (Event gesetzt = frei)
        self.sperre.set()

    def bloecke(self, text):
        sp = self.rechner._spiel if self.rechner is not None else None
        puffer = sp["job"].puffer_s() if sp and sp.get("job") else None
        self.aufrufe.append((time.monotonic(), text, puffer))
        if self.fehler_bei is not None and len(self.aufrufe) == self.fehler_bei:
            raise RuntimeError("synth")
        time.sleep(self.je * len(text))
        self.sperre.wait(10)
        yield b"\x00\x01" * int(self.rate * self.audio * len(text))


class Strom:
    """Liest alles, was der Rechner an den Helfer schickt, geordnet mit Zeit (eigener Faden)."""

    def __init__(self, gegenueber):
        self.s, self.ereignisse, self.stopp = gegenueber.s, [], False
        self.s.settimeout(None)
        self.t = threading.Thread(target=self._lauf, daemon=True)
        self.t.start()

    def _lauf(self):
        try:
            while True:
                art, b = rahmen.lesen(self.s)
                self.ereignisse.append((time.monotonic(), art, rahmen.json_lesen(b) if art == b"J" else len(b)))
        except (EOFError, OSError, rahmen.ProtokollFehler):
            pass

    def cmds(self):
        return [(t, e["cmd"]) for t, a, e in list(self.ereignisse) if a == b"J" and "cmd" in e]

    def abfolge(self):
        """Kurzform: Befehle und 'P' je Audiorahmen, in Reihenfolge."""
        return ["P" if a == b"P" else e.get("cmd") for _, a, e in list(self.ereignisse) if a == b"P" or e.get("cmd") != "mikro"]


def warte(bed, timeout=10.0):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        if bed():
            return True
        time.sleep(0.005)
    return False


DREI = "Es ist zwölf Uhr und das Wetter ist schön. Heute bleibt es den ganzen Tag trocken und mild. Morgen regnet es dann leider."


# --- Pipeline im Rechner ---------------------------------------------------------------------------------------------
def test_pipeline_erster_satz_sofort_und_keine_luecke(monkeypatch):
    monkeypatch.setattr(rmod, "VORLAUF_MIN_S", 0.3)
    st = ZeitStimme(je_zeichen=0.004, audio_je_zeichen=0.012)
    with rechner(stimmen={"de": st}) as (r, helfer, steuer, uhr):
        st.rechner = r
        strom = Strom(helfer)
        teile = saetze.teilen(DREI, "de")
        assert len(teile) >= 2
        r.befehl({"cmd": "sagen", "text": DREI, "sprache": "de", "danach": "ruhe"})
        r.sprechen_warten()
        assert [a[1] for a in st.aufrufe] == teile
        job = r._spiel["job"]
        # erster Ton: nach der Synthese des ERSTEN Satzes, nicht der ganzen Antwort
        ganz = st.je * len(DREI)
        assert job.erster_s < 0.6 * ganz + 0.05 and job.erster_s >= st.je * len(teile[0]) - 0.001
        # keine Luecke: jeder weitere Satz wurde begonnen, solange noch Audio im Puffer war
        assert all(p is not None and p > 0 for _, _, p in st.aufrufe[1:])
        # genau EINE Wiedergabe: spielen, nur P, ende - kein Neustart zwischen den Saetzen
        folge = strom.abfolge()
        assert warte(lambda: strom.abfolge().count("ende") == 1)
        folge = strom.abfolge()
        assert folge[0] == "spielen" and folge[-1] == "ende" and set(folge[1:-1]) == {"P"}
        assert folge.count("spielen") == 1 and "stopp" not in folge


def test_pipeline_puffer_hoechstens_ein_bis_zwei_saetze(monkeypatch):
    monkeypatch.setattr(rmod, "VORLAUF_MIN_S", 0.1)
    st = ZeitStimme(je_zeichen=0.0005, audio_je_zeichen=0.01)
    text = " ".join(f"Das ist der {n}. Satz dieser langen Antwort hier." for n in ("erste", "zweite", "dritte", "vierte",
                                                                                     "fuenfte", "sechste"))
    with rechner(stimmen={"de": st}) as (r, helfer, steuer, uhr):
        st.rechner = r
        Strom(helfer)
        r.befehl({"cmd": "sagen", "text": text, "sprache": "de"})
        r.sprechen_warten()
        teile = [a[1] for a in st.aufrufe]
        assert len(teile) >= 3
        dauer = [len(t) * 0.01 for t in teile]
        for (_, _, puffer), d_vorher in zip(st.aufrufe[1:], dauer):
            assert puffer <= max(d_vorher, 0.1) + 0.05                  # hoechstens der letzte Satz noch im Puffer
        # die Pipeline lief nicht in Echtzeit-Abstand komplett voraus: Dauer ~ Gesamtlaenge minus letzter Puffer
        assert time.monotonic() - st.aufrufe[0][0] > sum(dauer[:-2]) * 0.8


def test_gespielt_erst_nach_dem_letzten_satz_und_folgemodus(monkeypatch):
    """3045: "danach: zuhoeren" startet das Zuhoeren erst nach dem Ende der gesamten Wiedergabe (letzter Satz)."""
    st = ZeitStimme(je_zeichen=0.001, audio_je_zeichen=0.002)
    with rechner(stimmen={"de": st}) as (r, helfer, steuer, uhr):
        st.rechner = r
        strom = Strom(helfer)
        r.befehl({"cmd": "sagen", "text": DREI, "sprache": "de", "danach": "zuhoeren"})
        sid = r._spiel["id"]
        assert warte(lambda: "P" in strom.abfolge())
        r.helfer_ereignis({"ev": "start", "id": sid, "t": r.uhr()})      # erster Ton gespielt
        assert r.zustand == "spricht" and not steuer.evs("zuhoeren")
        r.sprechen_warten()
        assert warte(lambda: "ende" in strom.abfolge())
        assert r.zustand == "spricht" and not steuer.evs("zuhoeren")     # alles gesendet, aber noch nicht zu Ende gespielt
        assert not steuer.evs("gesprochen")
        r.helfer_ereignis({"ev": "fertig", "id": sid})                   # erst das Ende des letzten Satzes
        assert r.zustand == "aufnahme" and steuer.evs("zuhoeren")[-1]["folge"] is True
        assert len(steuer.evs("gesprochen")) == 1
        sp = steuer.evs("spricht")
        assert sp and sp[0]["synth_s"] > 0                              # Messwert fuer sprache.py


@pytest.mark.parametrize("wie", ["abbrechen", "einstellen_aus", "neues_sagen", "sprachwechsel", "helfer_weg", "zuhoeren"])
def test_abbruch_mitten_in_der_pipeline(monkeypatch, wie):
    """Keine weiteren Saetze nach einem Abbruch, Pipeline leer, nach "stopp" kein Audio und kein "ende" mehr."""
    monkeypatch.setattr(rmod, "VORLAUF_MIN_S", 0.2)
    st = ZeitStimme(je_zeichen=0.0005, audio_je_zeichen=0.01)
    text = " ".join(f"Dies ist der Satz Nummer {n} dieser Antwort." for n in range(1, 9))
    with rechner(stimmen={"de": st}) as (r, helfer, steuer, uhr):
        st.rechner = r
        strom = Strom(helfer)
        r.befehl({"cmd": "sagen", "text": text, "sprache": "de", "danach": "zuhoeren"})
        assert warte(lambda: len(st.aufrufe) >= 2)
        if wie == "abbrechen":
            r.befehl({"cmd": "abbrechen"})
        elif wie == "einstellen_aus":
            r.befehl({"cmd": "einstellen", "aktiv": False})
        elif wie == "neues_sagen":
            r.befehl({"cmd": "sagen", "text": "Timer.", "sprache": "de", "ton": "wecker", "danach": "ruhe"})
        elif wie == "sprachwechsel":
            r.befehl({"cmd": "einstellen", "sprache": "en"})
        elif wie == "helfer_weg":
            r.q.put(("weg", "helfer", r.helfer))
            r.schritt(0)
        elif wie == "zuhoeren":
            r.befehl({"cmd": "zuhoeren"})
        n = len(st.aufrufe)
        r.sprechen_warten()
        time.sleep(0.2)
        assert len(st.aufrufe) <= n + 1                               # hoechstens der gerade laufende Satz wird noch fertig
        assert len(st.aufrufe) < 8                                    # nie die ganze Antwort
        folge = strom.abfolge()
        if wie != "helfer_weg":
            assert "stopp" in folge
            ab = folge.index("stopp")
            nach = folge[ab + 1:]
            if wie == "neues_sagen":
                # der alte Auftrag sendet nichts mehr; ab "spielen" gehoert alles zum neuen
                assert nach[0] == "spielen"
            elif wie == "zuhoeren":
                assert nach[0] == "spielen" and nach.count("ende") == 1           # nur der Piep
            else:
                assert nach == [] and "ende" not in folge[ab:]
        assert r._spiel is None or r._spiel["id"] > 1
        if wie in ("abbrechen", "einstellen_aus", "sprachwechsel", "helfer_weg"):
            assert r.zustand in ("lauschen", "aus")
            assert not steuer.evs("zuhoeren")                             # kein Folgemodus nach einem Abbruch


def test_abbruch_waehrend_der_synthese_sendet_nichts_mehr():
    st = ZeitStimme(je_zeichen=0.0, audio_je_zeichen=0.01)
    st.sperre.clear()                                                    # Synthese des ersten Satzes haengt
    with rechner(stimmen={"de": st}) as (r, helfer, steuer, uhr):
        st.rechner = r
        strom = Strom(helfer)
        r.befehl({"cmd": "sagen", "text": DREI, "sprache": "de"})
        assert warte(lambda: len(st.aufrufe) == 1)
        r.befehl({"cmd": "abbrechen"})
        st.sperre.set()                                                  # Synthese kommt zurueck - ohne Wirkung
        r.sprechen_warten()
        time.sleep(0.1)
        assert len(st.aufrufe) == 1 and strom.abfolge() == ["spielen", "stopp"]
        assert "P" not in strom.abfolge() and "ende" not in strom.abfolge()


def test_synthese_fehler_in_der_mitte_beendet_sauber():
    st = ZeitStimme(je_zeichen=0.0, audio_je_zeichen=0.01)
    st.fehler_bei = 2
    with rechner(stimmen={"de": st}) as (r, helfer, steuer, uhr):
        st.rechner = r
        strom = Strom(helfer)
        r.befehl({"cmd": "sagen", "text": DREI, "sprache": "de"})
        r.sprechen_warten()
        assert warte(lambda: "ende" in strom.abfolge())
        assert len(st.aufrufe) == 2                                      # der Rest wird nicht mehr versucht


def test_wecker_toene_und_text_ueber_denselben_pfad():
    st = ZeitStimme(je_zeichen=0.0, audio_je_zeichen=0.005)
    with rechner(stimmen={"de": st}) as (r, helfer, steuer, uhr):
        st.rechner = r
        strom = Strom(helfer)
        r.befehl({"cmd": "sagen", "text": "Dein Timer ist abgelaufen.", "sprache": "de", "ton": "wecker"})
        r.sprechen_warten()
        assert warte(lambda: "ende" in strom.abfolge())
        assert st.aufrufe[0][1] == "Dein Timer ist abgelaufen." and strom.abfolge().count("P") >= 3


def test_messung_erster_ton_sinkt_bei_drei_saetzen():
    """3050: Zeit bis zum ersten Ton bei einer 3-Satz-Antwort: satzweise gegen ganze Antwort auf einmal (Attrappe mit
    Laufzeit je Zeichen, 5 ms/Zeichen = grob Piper auf dem Display)."""
    je = 0.005
    messungen = []
    for _ in range(3):
        st = ZeitStimme(je_zeichen=je, audio_je_zeichen=0.012)
        # vorher: die ganze Antwort wird zuerst synthetisiert, dann geht das Audio an den Helfer
        t0 = time.monotonic()
        next(iter(st.bloecke(DREI)))
        vorher = time.monotonic() - t0
        st2 = ZeitStimme(je_zeichen=je, audio_je_zeichen=0.012)
        with rechner(stimmen={"de": st2}) as (r, helfer, steuer, uhr):
            st2.rechner = r
            Strom(helfer)
            r.befehl({"cmd": "sagen", "text": DREI, "sprache": "de"})
            r.sprechen_warten()
            nachher = r._spiel["job"].erster_s
        messungen.append((vorher, nachher))
    vor = sorted(m[0] for m in messungen)[1]
    nach = sorted(m[1] for m in messungen)[1]
    print(f"\nMESSUNG erster Ton, 3 Saetze ({len(DREI)} Zeichen, {je * 1000:.0f} ms/Zeichen): "
          f"vorher {vor:.3f} s, nachher {nach:.3f} s ({100 * (1 - nach / vor):.0f} % weniger); je Lauf {messungen}")
    assert nach < 0.6 * vor


# --- Audio-Helfer: stopp greift auch bei vollem aplay-Puffer und nach "ende" ------------------------------------------
def _helfer_mit(tmp_path, wiedergabe):
    from saga_raum.audio_helfer import Helfer
    pfad = str(tmp_path / "audio.sock")
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(pfad)
    srv.listen(1)
    h = Helfer(pfad, aufnahme=[sys.executable, "-c", "import time; time.sleep(30)"], wiedergabe=wiedergabe, log=lambda m: None)
    t = threading.Thread(target=h.lauf, daemon=True)
    t.start()
    c, _ = srv.accept()
    rahmen.lesen(c)                                                       # hallo
    return h, t, c, srv


def _ereignisse(c, bis_id, art, timeout=5.0):
    c.settimeout(timeout)
    out = []
    ende = time.monotonic() + timeout
    while time.monotonic() < ende:
        a, b = rahmen.lesen(c)
        if a == b"J":
            d = rahmen.json_lesen(b)
            out.append(d)
            if d.get("ev") == art and d.get("id") == bis_id:
                break
    return out


def test_helfer_stopp_bei_vollem_puffer_und_nach_ende(tmp_path):
    langsam = lambda rate: [sys.executable, "-c", "import time,sys; time.sleep(60)"]   # liest nie von stdin
    h, t, c, srv = _helfer_mit(tmp_path, langsam)
    try:
        c.sendall(rahmen.json_packen({"cmd": "spielen", "id": 5, "rate": 22050}))
        stueck = rahmen.packen(b"P", b"\x00\x01" * 16000)
        for _ in range(60):                                               # ~2 MB: weit mehr als Pipe und Socket fassen
            c.sendall(stueck)
        c.sendall(rahmen.json_packen({"cmd": "ende", "id": 5}))           # alles gesendet, aplay hat noch nichts gelesen
        t0 = time.monotonic()
        c.sendall(rahmen.json_packen({"cmd": "stopp"}))                   # muss sofort greifen (Lese-Faden nie blockiert)
        evs = _ereignisse(c, 5, "fertig")
        assert time.monotonic() - t0 < 3.0
        fertig = [e for e in evs if e.get("ev") == "fertig" and e.get("id") == 5]
        assert fertig == [{"ev": "fertig", "id": 5, "abgebrochen": True}]
    finally:
        h.anhalten()
        c.close()
        srv.close()
        t.join(5)


def test_helfer_normale_wiedergabe_bleibt_gleich(tmp_path):
    ausgabe = tmp_path / "gespielt.raw"
    h, t, c, srv = _helfer_mit(tmp_path, lambda rate: [sys.executable, "-c",
                                                       f"import sys; open({str(ausgabe)!r},'wb').write(sys.stdin.buffer.read())"])
    try:
        c.sendall(rahmen.json_packen({"cmd": "spielen", "id": 1, "rate": 22050}))
        for i in range(3):
            c.sendall(rahmen.packen(b"P", bytes([i, 0]) * 500))
        c.sendall(rahmen.json_packen({"cmd": "ende", "id": 1}))
        evs = _ereignisse(c, 1, "fertig")
        assert [e["ev"] for e in evs if e.get("id") == 1] == ["start", "fertig"]
        assert ausgabe.read_bytes() == b"".join(bytes([i, 0]) * 500 for i in range(3))
    finally:
        h.anhalten()
        c.close()
        srv.close()
        t.join(5)


# --- Sprachkette (saga-raum): Messwert und Sprachwechsel ---------------------------------------------------------------
def test_kette_logt_zeit_bis_zum_ersten_ton_mit_synthese():
    async def t():
        async with kette() as (att, d, ra, logs):
            att.sprache_antworten.append({"sagen": DREI, "sprache": "de", "ki": True})
            await hoert(ra, d)
            t0 = time.monotonic()
            ra.senden({"ev": "text", "text": "wie wird das wetter", "t_satzende": t0 - 3.0, "stt_s": 0.8, "stille_s": 1.4})
            await warte_bis(lambda: ra.letzte("sagen"), was="sagen")
            assert ra.letzte("sagen")[-1]["text"] == DREI                     # der Rechner teilt die Saetze, nicht die Kette
            ra.senden({"ev": "spricht", "t_start": time.monotonic(), "synth_s": 0.42})
            await warte_bis(lambda: d.sprachkette.messungen and d.sprachkette.synth_messungen)
            assert d.sprachkette.synth_messungen[-1] == 0.42
            zeile = [z for z in logs if "Sprachantwort" in z][-1]
            assert "bis zum ersten Ton" in zeile and "Synthese des ersten Satzes 0.42 s" in zeile
            assert "Wetter" not in zeile and "wetter" not in zeile
    run(t())


def test_kette_sprachwechsel_beendet_laufende_sprachausgabe():
    async def t():
        async with kette() as (att, d, ra, logs):
            ra.senden({"ev": "status", "helfer": True, "mikro": True, "laden": False, "wach": True, "stt": True,
                       "stimmen": ["de", "th"], "zustand": "lauschen"})
            att.sprache_antworten.append({"sagen": DREI, "sprache": "de"})
            await hoert(ra, d)
            ra.senden({"ev": "text", "text": "hallo"})
            await warte_bis(lambda: ra.letzte("sagen") and d.sprachkette.phase == "antwort", was="antwort")
            n = len(ra.letzte("abbrechen"))
            att.zustand_extra = {"sprache": "th"}
            d.jetzt_abfragen()
            await warte_bis(lambda: len(ra.letzte("abbrechen")) == n + 1, was="abbrechen nach Sprachwechsel")
            assert d.sprachkette.phase == "ruhe" and d.sprachkette.sprache == "th"
    run(t())
