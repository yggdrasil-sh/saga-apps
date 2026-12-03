"""Tests fuer die automatische Helligkeit (Ticket 3054): Regler in saga-raum (saga_raum.helligkeit), Schreiber
saga-raum-licht (saga_raum.licht). Sensor und Hintergrundbeleuchtung als Fake-sysfs in einem Temp-Ordner."""
import asyncio
import json
import os
import shutil
import tempfile
import threading
import time
import urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo

import aiohttp
import pytest

from saga_raum import helligkeit as H
from saga_raum import licht as L
from saga_raum.konfig import Einstellungen
from test_raum import P_UI, UI, run, umgebung, vorkoppeln, warte_bis

BERLIN = ZoneInfo("Europe/Berlin")


def um(h, m=0):
    """Unix-Zeit eines festen Tages um h:m in Berlin."""
    return datetime(2026, 12, 3, h, m, tzinfo=BERLIN).timestamp()


class Uhr:
    def __init__(self, t, mono=1000.0):
        self.t, self.m = t, mono

    def uhr(self):
        return self.t

    def mono(self):
        return self.m

    def weiter(self, s):
        self.t += s
        self.m += s


class FakeSensor:
    def __init__(self):
        self.wert = None

    def lesen(self, mono=None):
        return self.wert


@pytest.fixture
def tmp():
    d = tempfile.mkdtemp(prefix="raum-hell-")
    yield d
    shutil.rmtree(d, ignore_errors=True)


def schreiben(pfad, text):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w") as f:
        f.write(text)


def iio(wurzel, n, name, **dateien):
    d = os.path.join(wurzel, f"iio:device{n}")
    schreiben(os.path.join(d, "name"), name + "\n")
    for k, v in dateien.items():
        schreiben(os.path.join(d, k), str(v) + "\n")
    return d


def regler(uhr, **e):
    r = H.Regler(sensor=FakeSensor(), log=lambda m: None, uhr=uhr.uhr, mono=uhr.mono)
    r.einstellen(dict({"an": True}, **e), False, "Europe/Berlin")
    return r


def messreihe(r, uhr, lux, n=H.FENSTER, s=H.TAKT_S):
    for _ in range(n):
        uhr.weiter(s)
        r.messen(lux)
        r.berechnen()


# --- Einstellungen und Kurven ------------------------------------------------------------------------------------------
def test_bereinigen():
    assert H.bereinigen(None) == H.STANDARD and H.STANDARD["an"] is False
    e = H.bereinigen({"an": True, "min": 20, "max": 80, "nacht_von": "23:15", "nacht_bis": "05:00", "x": 1})
    assert e == {"an": True, "min": 20, "max": 80, "nacht_von": "23:15", "nacht_bis": "05:00"}
    kaputt = H.bereinigen({"an": "ja", "min": 0, "max": 101, "nacht_von": "24:00", "nacht_bis": "7:00"})
    assert kaputt == H.STANDARD
    assert H.bereinigen({"min": True, "max": 50.5})["min"] == 10 and H.bereinigen({"max": 50.5})["max"] == 100
    assert H.bereinigen({"min": 70, "max": 40}) == dict(H.STANDARD, min=40, max=40)      # min nie ueber max


def test_nachtzeit_nur_ganz_gueltig():
    """3054-Pruefung: "22:00\n" ging per re.match mit $ durch. Jetzt fullmatch wie sprache._minuten (3053)."""
    from saga_raum import sprache
    for v in ("22:00\n", "22:00 ", " 22:00", "22:00\r", "2200", "22:0", "24:00", "7:00", "22:60", "\n", "", None, 22):
        assert H.minuten(v) is None and sprache._minuten(v) is None, repr(v)
    for v, m in (("00:00", 0), ("06:30", 390), ("22:00", 1320), ("23:59", 1439)):
        assert H.minuten(v) == m == sprache._minuten(v)
    e = H.bereinigen({"nacht_von": "22:00\n", "nacht_bis": "05:00\n"})
    assert e["nacht_von"] == H.STANDARD["nacht_von"] and e["nacht_bis"] == H.STANDARD["nacht_bis"]
    e = H.bereinigen({"nacht_von": "21:45", "nacht_bis": "06:05"})
    assert (e["nacht_von"], e["nacht_bis"]) == ("21:45", "06:05")
    assert type(e["nacht_von"]) is str


def test_nacht_und_tageskurve():
    von, bis = H.minuten("22:00"), H.minuten("06:30")
    assert H.in_nacht(23 * 60, von, bis) and H.in_nacht(3 * 60, von, bis) and not H.in_nacht(12 * 60, von, bis)
    assert H.in_nacht(22 * 60, von, bis) and not H.in_nacht(6 * 60 + 30, von, bis)
    assert H.in_nacht(14 * 60, 13 * 60, 15 * 60) and not H.in_nacht(16 * 60, 13 * 60, 15 * 60)
    assert not H.in_nacht(5, 600, 600)                       # von == bis: keine Nacht
    e = H.bereinigen({"an": True})
    assert H.tagesanteil(12 * 60, e) == 1.0
    assert H.tagesanteil(23 * 60, e) == 0.0 and H.tagesanteil(2 * 60, e) == 0.0
    assert H.tagesanteil(19 * 60, e) == 1.0                  # Abend beginnt 3 h vor der Nacht
    assert H.tagesanteil(20 * 60 + 30, e) == pytest.approx(0.65)
    assert H.tagesanteil(21 * 60 + 59, e) == pytest.approx(0.3, abs=0.01)
    assert H.tagesanteil(6 * 60 + 30, e) == pytest.approx(0.3) and H.tagesanteil(7 * 60, e) == pytest.approx(0.65)
    assert H.tagesanteil(7 * 60 + 30, e) == 1.0


def test_lichtanteil():
    assert H.lichtanteil(0) == 0.0 and H.lichtanteil(1) == 0.0
    assert H.lichtanteil(20) == pytest.approx(0.5, abs=0.01)
    assert H.lichtanteil(400) == 1.0 and H.lichtanteil(50000) == 1.0
    assert H.lichtanteil(10) < H.lichtanteil(100) < H.lichtanteil(300)


# --- Sensor (Fake-sysfs) -----------------------------------------------------------------------------------------------
def test_sensor_findet_als_und_rechnet_lux(tmp):
    iio(tmp, 0, "accel_3d", in_illuminance_raw=999)          # falsches Geraet mit passender Datei
    d = iio(tmp, 8, "als", in_illuminance_raw=123456, in_illuminance_scale="0.001000000", in_illuminance_offset=0)
    s = H.Sensor(tmp)
    assert s.lesen(0.0) == pytest.approx(123.456) and s.pfad == d
    schreiben(os.path.join(d, "in_illuminance_offset"), "1000")
    assert s.lesen(1.0) == pytest.approx(124.456)
    schreiben(os.path.join(d, "in_illuminance_input"), "77.5")       # fertiger Lux-Wert hat Vorrang
    assert s.lesen(2.0) == 77.5
    schreiben(os.path.join(d, "in_illuminance_input"), "kaputt")
    assert s.lesen(3.0) is None and s.pfad is None                    # Lesefehler: spaeter neu suchen
    assert s.lesen(4.0) is None                                       # ... nicht bei jedem Takt
    os.remove(os.path.join(d, "in_illuminance_input"))
    assert s.lesen(3.0 + H.SUCHEN_S) == pytest.approx(124.456)


def test_sensor_ohne_scale_und_ohne_geraet(tmp):
    s = H.Sensor(os.path.join(tmp, "gibt-es-nicht"))
    assert s.lesen(0.0) is None
    iio(tmp, 1, "als", in_illuminance_raw=40)
    s = H.Sensor(tmp)
    assert s.lesen(0.0) == 40.0
    iio(tmp, 2, "als")                                                # als ohne Messdatei zaehlt nicht
    assert H.Sensor(tmp).pfad is None and H.Sensor(tmp).lesen(0.0) == 40.0


# --- Regler ------------------------------------------------------------------------------------------------------------
def test_aus_steuert_nicht():
    u = Uhr(um(12))
    r = H.Regler(sensor=FakeSensor(), log=lambda m: None, uhr=u.uhr, mono=u.mono)
    r.berechnen()
    assert r.stand["ziel"] is None and r.stand["quelle"] == "aus"
    r.einstellen({"an": True}, False, "Europe/Berlin")
    assert r.stand["ziel"] == 100 and r.stand["quelle"] == "uhr"
    s = r.stand["stand"]
    r.einstellen({"an": False}, False, "Europe/Berlin")
    assert r.stand["ziel"] is None and r.stand["stand"] == s + 1


def test_uhrzeit_ohne_sensor_tag_abend_nacht():
    u = Uhr(um(12))
    r = regler(u, min=10, max=90)
    assert r.stand["ziel"] == 90 and r.stand["quelle"] == "uhr"
    u.t = um(20, 30)
    r.berechnen()
    assert r.stand["ziel"] == pytest.approx(10 + 80 * 0.65, abs=0.1)
    u.t = um(23)
    r.berechnen()
    assert r.stand["ziel"] == 10 and r.stand["quelle"] == "nacht"
    u.t = um(5, 59)
    r.berechnen()
    assert r.stand["ziel"] == 10


def test_zeitzone_aus_zustand():
    u = Uhr(um(23))                                          # 23:00 Berlin = 14:00 Los Angeles
    r = regler(u)
    assert r.stand["quelle"] == "nacht"
    r.einstellen({"an": True}, False, "America/Los_Angeles")
    assert r.stand["quelle"] == "uhr" and r.stand["ziel"] == 100
    r.einstellen({"an": True}, False, "Mars/Olympus")       # unbekannt: Ortszeit des Geraets, kein Fehler
    assert r.stand["ziel"] is not None


def test_sensor_bestimmt_tagsueber_nachts_min():
    u = Uhr(um(12))
    r = regler(u, min=10, max=100)
    messreihe(r, u, 400.0)
    assert r.stand["quelle"] == "sensor" and r.stand["ziel"] == 100 and r.stand["lux"] == 400.0
    messreihe(r, u, 5.0)
    assert r.stand["ziel"] == pytest.approx(10 + 90 * H.lichtanteil(5.0), abs=0.1)
    u.t = um(22, 30)
    messreihe(r, u, 400.0)
    assert r.stand["quelle"] == "nacht" and r.stand["ziel"] == 10    # nachts fast aus, auch bei Licht


def test_sensor_der_nur_null_liefert_gilt_nicht():
    u = Uhr(um(12))
    r = regler(u)
    messreihe(r, u, 0.0, n=60)
    assert r.stand["quelle"] == "uhr" and r.stand["ziel"] == 100     # nicht tagsueber dunkel
    messreihe(r, u, 150.0)
    assert r.stand["quelle"] == "sensor"
    messreihe(r, u, 0.0)                                              # einmal gelebt: dunkler Raum ist echt dunkel
    assert r.stand["quelle"] == "sensor" and r.stand["ziel"] == 10
    u.weiter(H.SENSOR_VERTRAUEN_S + 12 * 3600)                        # ueber 36 h nur 0 (wieder mittags): Uhrzeit
    messreihe(r, u, 0.0)
    assert r.stand["quelle"] == "uhr"


def test_sensor_weg_faellt_auf_uhrzeit_zurueck():
    u = Uhr(um(12))
    r = regler(u)
    messreihe(r, u, 5.0)
    assert r.stand["quelle"] == "sensor" and r.stand["ziel"] < 60
    for _ in range(40):                                               # Lesefehler: None
        u.weiter(H.TAKT_S)
        r.messen(None)
        r.berechnen()
    assert r.stand["quelle"] == "uhr" and r.stand["ziel"] == 100


def test_vorbeilaufende_person_aendert_nichts():
    u = Uhr(um(12))
    r = regler(u)
    messreihe(r, u, 300.0)
    stand, ziel = r.stand["stand"], r.stand["ziel"]
    messreihe(r, u, 0.5, n=7)                                         # 14 s Schatten
    messreihe(r, u, 300.0, n=10)
    assert r.stand["stand"] == stand and r.stand["ziel"] == ziel


def test_hysterese_kein_pendeln():
    u = Uhr(um(12))
    r = regler(u, min=10, max=100)
    messreihe(r, u, 30.0)
    z = r.stand["ziel"]
    stand = r.stand["stand"]
    for lux in (26.0, 34.0, 27.0, 33.0):                              # wenige Prozentpunkte hin und her
        messreihe(r, u, lux)
    assert r.stand["stand"] == stand and r.stand["ziel"] == z
    messreihe(r, u, 300.0)                                            # deutlich heller: folgt
    assert r.stand["ziel"] > z + H.HYSTERESE
    messreihe(r, u, 380.0)                                            # knapp unter dem Anschlag ...
    messreihe(r, u, 1000.0)                                           # ... und am Anschlag: genau Max
    assert r.stand["ziel"] == 100


def test_aktivierung_kurz_heller_und_zurueck():
    u = Uhr(um(23))
    r = regler(u, min=10, max=90)
    assert r.stand["ziel"] == 10
    r.aktivitaet()
    assert r.stand["ziel"] == pytest.approx(10 + 80 * H.BOOST_ANTEIL) and r.stand["dauer"] == H.DAUER["hoch"]
    assert r.stand["quelle"] == "nacht+aktiv"
    s = r.stand["stand"]
    u.weiter(H.BOOST_S - 5)
    r.aktivitaet()                                                    # verlaengert, kein neuer Stand
    assert r.stand["stand"] == s
    u.weiter(H.BOOST_S - 1)
    r.berechnen()
    assert r.stand["stand"] == s
    u.weiter(2)
    r.berechnen()
    assert r.stand["ziel"] == 10 and r.stand["dauer"] == H.DAUER["runter"] and r.stand["quelle"] == "nacht"


def test_aktivierung_tagsueber_bleibt_hell():
    u = Uhr(um(12))
    r = regler(u, min=10, max=90)
    s = r.stand["stand"]
    r.aktivitaet()
    assert r.stand["ziel"] == 90 and r.stand["quelle"] == "uhr+aktiv" and r.stand["stand"] == s + 1


def test_aktivierung_bei_aus_ohne_wirkung():
    u = Uhr(um(23))
    r = H.Regler(sensor=FakeSensor(), log=lambda m: None, uhr=u.uhr, mono=u.mono)
    r.aktivitaet()
    assert r.stand["ziel"] is None


def test_bewegung_reduzieren_sanfter():
    u = Uhr(um(23))
    r = regler(u)
    r.einstellen({"an": True}, True, "Europe/Berlin")
    r.aktivitaet()
    assert r.stand["dauer"] == H.DAUER_RUHIG["hoch"] > H.DAUER["hoch"]
    u.weiter(H.BOOST_S + 1)
    r.berechnen()
    assert r.stand["dauer"] == H.DAUER_RUHIG["runter"]
    r.einstellen({"an": True, "min": 30}, True, "Europe/Berlin")
    assert r.stand["dauer"] == H.DAUER_RUHIG["normal"] and r.stand["ziel"] == 30


def test_min_max_eingehalten():
    u = Uhr(um(12))
    r = regler(u, min=25, max=60)
    messreihe(r, u, 100000.0)
    assert r.stand["ziel"] == 60
    messreihe(r, u, 0.0)
    assert r.stand["ziel"] == 25
    r.aktivitaet()
    assert 25 <= r.stand["ziel"] <= 60


def test_takt_liest_sensor_nur_wenn_an(tmp):
    iio(tmp, 8, "als", in_illuminance_raw=200000, in_illuminance_scale="0.001")
    u = Uhr(um(12))
    r = H.Regler(sensor=H.Sensor(tmp), log=lambda m: None, uhr=u.uhr, mono=u.mono)

    async def t():
        await r.takt()
        assert len(r._werte) == 0                                     # aus: kein Lesen (HID-Sensor bleibt in Ruhe)
        r.einstellen({"an": True}, False, "Europe/Berlin")
        await r.takt()
        assert list(r._werte) == [200.0] and r.stand["quelle"] == "sensor"
    run(t())


def test_lange_anfrage():
    u = Uhr(um(12))
    r = regler(u)

    async def t():
        s = r.stand["stand"]
        assert (await r.warten(s + 5, 5))["stand"] == s               # anderer Stand: sofort
        t0 = time.monotonic()
        assert (await r.warten(s, 0.2))["stand"] == s                 # nichts passiert: nach timeout
        assert time.monotonic() - t0 >= 0.15
        fut = asyncio.ensure_future(r.warten(s, 5))
        await asyncio.sleep(0.05)
        r.einstellen({"an": True, "max": 50}, False, "Europe/Berlin")
        d = await asyncio.wait_for(fut, 1)
        assert d["stand"] == s + 1 and d["ziel"] == 50
    run(t())


def test_beenden_bricht_lange_anfrage_ab():
    """3054-Pruefung: runner.cleanup() wartete bis zu 25 s auf offene lange Anfragen (jedes Update)."""
    u = Uhr(um(12))
    r = regler(u)

    async def t():
        r.starten()
        s = r.stand["stand"]
        futs = [asyncio.ensure_future(r.warten(s, 25)) for _ in range(2)]
        await asyncio.sleep(0.05)
        t0 = time.monotonic()
        await r.beenden()
        assert await asyncio.wait_for(asyncio.gather(*futs), 1) == [None, None]   # None = Ende, nicht "ziel": null
        assert time.monotonic() - t0 < 1.0
        assert await r.warten(s + 5, 25) is None                             # nach dem Ende: sofort
        r.starten()                                                           # wieder gestartet: normal
        assert (await r.warten(s + 5, 1))["stand"] == s
        await r.beenden()
    run(t())


def test_beenden_dienst_antwortet_503_schnell():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            a = await asyncio.to_thread(L.holen, P_UI, None, 5)
            b = asyncio.ensure_future(asyncio.to_thread(L.holen, P_UI, a["stand"], 30))
            await asyncio.sleep(0.2)
            assert not b.done()
            t0 = time.monotonic()
            await d.licht.beenden()
            with pytest.raises(urllib.error.HTTPError) as fehler:            # Fehler, nicht "Automatik aus"
                await asyncio.wait_for(b, 2)
            assert fehler.value.code == 503 and time.monotonic() - t0 < 1.0
    run(t())


# --- Dienst: Einstellungen aus /zustand, Beruehrung, Aktivierung, lokale Schnittstelle -----------------------------------
def test_dienst_uebernimmt_helligkeit_und_meldet_aktivierung():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            d.licht.sensor = FakeSensor()
            assert d.licht.stand["ziel"] is None                      # Standard aus
            att.zustand_extra = {"helligkeit": {"an": True, "min": 15, "max": 80, "nacht_von": "00:00", "nacht_bis": "00:00"},
                                 "ruhig": True}
            d.starten()
            await warte_bis(lambda: d.licht.stand["ziel"] is not None, was="helligkeit an")
            assert d.licht.e == {"an": True, "min": 15, "max": 80, "nacht_von": "00:00", "nacht_bis": "00:00"}
            assert d.licht.ruhig is True and d.licht.zeitzone == "Europe/Berlin" and d.licht.stand["ziel"] == 80
            assert Einstellungen(tmp).get("helligkeit")["min"] == 15  # gemerkt fuer den naechsten Start (auch offline)
            # lokale Schnittstelle: nur mit Origin (wie alle /api/), lange Anfrage
            async with aiohttp.ClientSession() as cs:
                async with cs.get(UI + "/api/helligkeit") as r:
                    assert r.status == 403
                o = {"Origin": UI}
                async with cs.get(UI + "/api/helligkeit", headers=o) as r:
                    j = await r.json()
                assert r.status == 200 and j["ziel"] == 80 and j["quelle"].startswith("uhr")
                # Beruehrung: kurz heller - tagsueber schon Max, also nachts pruefen (Nacht ganztags)
                att.zustand_extra["helligkeit"] = {"an": True, "min": 15, "max": 80, "nacht_von": "00:00", "nacht_bis": "23:59"}
                d.jetzt_abfragen()
                await warte_bis(lambda: d.licht.stand["quelle"] == "nacht", was="nacht")
                d.licht._boost_bis = 0.0
                d.licht.berechnen()
                s = d.licht.stand["stand"]
                warten = asyncio.ensure_future(cs.get(UI + f"/api/helligkeit?stand={s}", headers=o))
                await asyncio.sleep(0.1)
                async with cs.post(UI + "/api/beruehrt", json={}, headers=o) as r:
                    assert r.status == 200
                r = await asyncio.wait_for(warten, 5)
                j = await r.json()
                r.release()
                assert j["stand"] != s and j["quelle"] == "nacht+aktiv" and j["ziel"] == pytest.approx(15 + 65 * H.BOOST_ANTEIL)
                assert j["dauer"] == H.DAUER_RUHIG["hoch"]
            # Aktivierung ueber die Sprachkette (allgemein: jede Phase ausser Ruhe)
            d.licht._boost_bis = 0.0
            d.licht.berechnen()
            assert d.licht.stand["quelle"] == "nacht"
            d.sprachkette.phase = "hoert"
            d.melden()
            assert d.licht.stand["quelle"] == "nacht+aktiv"
            d.sprachkette.phase = "ruhe"
            d.licht._boost_bis = 0.0
            d.licht.berechnen()
            d.hinweis = "Der Timer ist abgelaufen."                  # neuer Hinweis: heller
            d.melden()
            assert d.licht.stand["quelle"] == "nacht+aktiv"
            # aelterer Server ohne Feld: aus
            att.zustand_extra = {}
            d.jetzt_abfragen()
            await warte_bis(lambda: d.licht.stand["ziel"] is None, was="aus")
            # Trennen vergisst die Einstellung
            att.zustand_extra = {"helligkeit": {"an": True}}
            d.jetzt_abfragen()
            await warte_bis(lambda: d.licht.stand["ziel"] is not None, was="wieder an")
            await d.trennen()
            assert d.licht.stand["ziel"] is None and Einstellungen(tmp).get("helligkeit")["an"] is False
    run(t())


def test_dienst_startet_mit_gemerkter_helligkeit(tmp):
    from saga_raum.dienst import Dienst
    from saga_raum.konfig import Konfig
    from saga_raum import geheim
    Einstellungen(tmp).setzen(helligkeit={"an": True, "min": 20, "max": 70, "nacht_von": "22:00", "nacht_bis": "06:30"},
                              ruhig=True)
    d = Dienst(Konfig(saga_adresse="", port=P_UI, zustand_dir=tmp), geheim.Speicher(tmp, "datei", log=lambda m: None),
               Einstellungen(tmp), "raum/9.9.9-test", log=lambda m: None)
    assert d.licht.e["an"] is True and d.licht.e["max"] == 70 and d.licht.ruhig is True and d.licht.stand["ziel"] is not None


# --- saga-raum-licht ---------------------------------------------------------------------------------------------------
def backlight(wurzel, name, typ, max_roh, wert):
    d = os.path.join(wurzel, name)
    schreiben(os.path.join(d, "type"), typ)
    schreiben(os.path.join(d, "max_brightness"), str(max_roh))
    schreiben(os.path.join(d, "brightness"), str(wert))
    return d


def test_geraet_finden(tmp):
    assert L.geraet_finden(os.path.join(tmp, "nichts")) is None
    backlight(tmp, "acpi_video0", "firmware", 0, 0)                 # max 0 zaehlt nicht
    backlight(tmp, "intel_backlight", "raw", 1500, 1500)
    assert L.geraet_finden(tmp)[0] == "intel_backlight"
    backlight(tmp, "dell_backlight", "platform", 15, 7)
    assert L.geraet_finden(tmp)[0] == "dell_backlight"              # platform vor raw


def test_roh_und_prozent():
    assert L.roh(100, 1500) == 1500 and L.roh(0, 1500) == 15 and L.roh(50, 1500) == 375
    assert L.roh(1, 1500) == 15 and L.roh(0, 100) == 1 and L.roh(0, 7) == 1       # nie roh 0: max(1, round(1 % von max))
    assert L.roh(10, 1500) == 15 and L.roh(150, 1500) == 1500 and L.roh(-5, 1500) == 15
    for w in (15, 375, 1500):
        assert L.roh(L.prozent(w, 1500), 1500) == w


def langsam_bis(fn, s=5.0):
    t = time.monotonic()
    while time.monotonic() - t < s:
        if fn():
            return True
        time.sleep(0.01)
    return False


def test_blende_weich_ohne_spruenge(tmp):
    d = backlight(tmp, "intel_backlight", "raw", 1500, 1500)
    werte = []

    class Mit(L.Datei):
        def setzen(self, w):
            werte.append(w)
            super().setzen(w)
    b = L.Blende(Mit(d), 1500, 1500, takt_s=0.01)
    th = threading.Thread(target=b.lauf, daemon=True)
    th.start()
    b.ziel(10, 0.4)
    assert langsam_bis(lambda: b.ruhig.is_set() and b.roh == 15)
    assert open(os.path.join(d, "brightness")).read() == "15"
    assert len(werte) >= 10 and werte == sorted(werte, reverse=True)          # stetig fallend, kein Hin und Her
    assert max(a - c for a, c in zip(werte, werte[1:])) < 600                  # weich: keine grossen Spruenge
    # neues Ziel mitten in der Blende: vom aktuellen Wert aus weiter, ohne Sprung zurueck
    werte.clear()
    b.ziel(100, 1.0)
    time.sleep(0.3)
    b.ziel(40, 0.3)
    assert langsam_bis(lambda: b.ruhig.is_set() and b.roh == L.roh(40, 1500))
    gipfel = werte.index(max(werte))
    assert werte[:gipfel + 1] == sorted(werte[:gipfel + 1]) and werte[gipfel:] == sorted(werte[gipfel:], reverse=True)
    b.ziel(40, 0)                                                              # gleiches Ziel: nichts schreiben
    n = len(werte)
    time.sleep(0.1)
    assert len(werte) == n
    b.beenden()
    th.join(2)
    assert not th.is_alive()


def test_licht_aus_kehrt_zur_ausgangshelligkeit_zurueck(tmp):
    d = backlight(tmp, "intel_backlight", "raw", 1500, 900)
    b = L.Blende(L.Datei(d), 1500, 900, takt_s=0.01)
    threading.Thread(target=b.lauf, daemon=True).start()
    li = L.Licht(b, 900)
    li.folgen({"stand": 1, "ziel": None, "dauer": 0})                         # aus von Anfang an: nichts anfassen
    time.sleep(0.05)
    assert b.ruhig.is_set() and open(os.path.join(d, "brightness")).read() == "900"
    li.folgen({"stand": 2, "ziel": 10, "dauer": 0.05})
    assert langsam_bis(lambda: b.ruhig.is_set() and b.roh == 15)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(L, "ZURUECK_S", 0.05)
        li.folgen({"stand": 3, "ziel": None, "dauer": 0})
        assert langsam_bis(lambda: b.ruhig.is_set() and b.roh == 900)
    li.folgen({"stand": 4, "ziel": 50, "dauer": 0.05})
    assert langsam_bis(lambda: b.ruhig.is_set() and b.roh == 375)
    li.zuruecksetzen()                                                         # Dienst endet: Ausgangswert
    assert open(os.path.join(d, "brightness")).read() == "900"
    li.folgen({"stand": 5, "ziel": "x", "dauer": True})                        # Unsinn: wie aus, keine Ausnahme


def lesen(d):
    try:
        return int(open(os.path.join(d, "brightness")).read())
    except ValueError:                                                          # Datei wird gerade geschrieben
        return -1


def licht_mit_state(tmp, wert, max_roh=1500, vorher=None):
    d = backlight(tmp, "intel_backlight", "raw", max_roh, wert)
    st = os.path.join(tmp, "state", "saga-raum", "helligkeit-ausgang")
    if vorher is not None:
        os.makedirs(os.path.dirname(st), exist_ok=True)
        open(st, "w").write(str(vorher))
    b = L.Blende(L.Datei(d), max_roh, wert, takt_s=0.01)
    b.starten()
    return d, st, b, L.Licht(b, wert, st, log=lambda m: None)


def test_neustart_gedimmt_aus_stellt_gemerkten_wert_her(tmp):
    d, st, b, li = licht_mit_state(tmp, 1200)                                   # 1. Lauf: Ausgang 1200, gespeichert
    li.folgen({"stand": 1, "ziel": 10, "dauer": 0})
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == 15)
    assert open(st).read() == "1200"                                            # nie ein selbst geschriebener Wert
    li.folgen({"stand": 2, "ziel": 5, "dauer": 0})
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == L.roh(5, 1500))
    assert open(st).read() == "1200"
    b.beenden(2)                                                                # kill -9: Datei bleibt, Wert gedimmt
    gedimmt = lesen(d)
    assert gedimmt < 100
    b2 = L.Blende(L.Datei(d), 1500, gedimmt, takt_s=0.01)                       # 2. Lauf (Neustart in der Nacht)
    b2.starten()
    li2 = L.Licht(b2, gedimmt, st, log=lambda m: None)
    li2.folgen({"stand": 1, "ziel": None, "dauer": 0})                          # Automatik inzwischen aus
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(L, "ZURUECK_S", 0.05)
        li2.folgen({"stand": 2, "ziel": None, "dauer": 0})
    assert langsam_bis(lambda: b2.ruhig.is_set() and lesen(d) == 1200)
    assert open(st).read() == "1200"                                            # erst nach geschriebener Rueckkehr weg:
    li2.folgen({"stand": 3, "ziel": None, "dauer": 0})                          # naechste Antwort raeumt auf
    assert not os.path.exists(st)                                               # wieder "nicht gesteuert"
    li2.zuruecksetzen()
    assert lesen(d) == 1200
    b2.beenden(2)


def test_neustart_gedimmt_ende_stellt_her(tmp):
    d, st, b, li = licht_mit_state(tmp, 40, vorher=900)                          # Rest eines Absturzes: Datei da, Wert gedimmt
    li.zuruecksetzen()
    assert lesen(d) == 900 and not os.path.exists(st)


def test_ausgang_fehlt_mindestens_halbes_maximum(tmp):
    d, st, b, li = licht_mit_state(tmp, 300)
    li.folgen({"stand": 1, "ziel": 10, "dauer": 0})
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == 15)
    os.unlink(st)                                                               # Datei weg
    assert li.wiederherstellen_roh() == 750                                     # max(15, 50 % von 1500)
    open(st, "w").write("quatsch")                                              # unlesbar
    assert li.wiederherstellen_roh() == 750
    li.zuruecksetzen()
    assert lesen(d) == 750
    # gespeicherter Wert ist sehr dunkel: Untergrenze "gut lesbar"
    d2, st2, b2, li2 = licht_mit_state(tmp, 3, vorher=3)
    li2.zuruecksetzen()
    assert lesen(d2) == L.roh(L.LESBAR_PROZENT, 1500)


def test_state_pfad_und_atomar(tmp, monkeypatch):
    monkeypatch.delenv("STATE_DIRECTORY", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", tmp)
    assert L.state_pfad() == os.path.join(tmp, "saga-raum", "helligkeit-ausgang")
    # 3054-Pruefung: $STATE_DIRECTORY (systemd StateDirectory=) zuerst; relatives XDG_STATE_HOME gilt nicht
    sd = os.path.join(tmp, "sd")
    assert L.state_pfad({"STATE_DIRECTORY": sd + ":/anders", "XDG_STATE_HOME": tmp}) == os.path.join(sd, "helligkeit-ausgang")
    heim = os.path.join(os.path.expanduser("~"), ".local", "state", "saga-raum", "helligkeit-ausgang")
    assert L.state_pfad({"STATE_DIRECTORY": "relativ", "XDG_STATE_HOME": "auch/relativ"}) == heim
    assert L.state_pfad({}) == heim
    p = L.state_pfad()
    assert L.ausgang_schreiben(p, 321) and L.ausgang_lesen(p, 1500) == 321 and L.ausgang_lesen(p, 100) == 100
    assert os.listdir(os.path.dirname(p)) == ["helligkeit-ausgang"]            # keine Temp-Reste
    assert os.stat(p).st_mode & 0o777 == 0o600
    assert L.ausgang_lesen(os.path.join(tmp, "nix"), 1500) is None
    open(p, "w").write("0")
    assert L.ausgang_lesen(p, 1500) is None


def test_endpunkt_null_schreibt_nie_roh_null(tmp):
    d, st, b, li = licht_mit_state(tmp, 1000)
    werte = []
    orig = b.setzer.setzen
    b.setzer.setzen = lambda w: (werte.append(w), orig(w))[1]
    li.folgen({"stand": 1, "ziel": 0, "dauer": 0})
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == 15)
    assert werte and min(werte) >= 15 and 0 not in werte
    n = len(werte)
    for kaputt in (float("nan"), float("inf"), "x", True, [1], {}, 10 ** 400, -10 ** 400):   # ungueltig: nichts aendern
        li.folgen({"stand": 2, "ziel": kaputt, "dauer": 0})
    li.folgen({"stand": 3, "dauer": 0})                                         # fehlt: nichts aendern
    time.sleep(0.1)
    assert len(werte) == n and li.steuert and os.path.exists(st)
    b.beenden(2)


def test_beenden_waehrend_blende(tmp):
    d, st, b, li = licht_mit_state(tmp, 1200)
    li.folgen({"stand": 1, "ziel": 100, "dauer": 0})
    assert langsam_bis(lambda: lesen(d) == 1500)
    li.folgen({"stand": 2, "ziel": 5, "dauer": 5.0})                            # lange Blende nach unten, laeuft noch
    assert langsam_bis(lambda: lesen(d) < 1450)
    li.zuruecksetzen()
    assert not b._thread.is_alive()
    time.sleep(0.2)
    assert lesen(d) == 1200 and not os.path.exists(st)                          # kein spaeter Schreibschritt der Blende


def test_ende_waehrend_rueckkehr(tmp):
    """3054-Pruefung: SIGTERM in den 2 s der Rueckkehr liess den Wert halb dunkel (19/1500 statt 1200), die Datei war weg."""
    d, st, b, li = licht_mit_state(tmp, 1200)
    li.folgen({"stand": 1, "ziel": 5, "dauer": 0})
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == L.roh(5, 1500))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(L, "ZURUECK_S", 5.0)
        li.folgen({"stand": 2, "ziel": None, "dauer": 0})                      # Rueckkehr laeuft ...
    assert langsam_bis(lambda: 15 < lesen(d) < 600)
    assert not li.steuert and li.zurueck == 1200 and open(st).read() == "1200"  # ... Datei noch da
    li.zuruecksetzen()                                                          # ... SIGTERM mittendrin
    assert not b._thread.is_alive()
    time.sleep(0.2)
    assert lesen(d) == 1200 and not os.path.exists(st)


def test_absturz_waehrend_rueckkehr(tmp):
    d, st, b, li = licht_mit_state(tmp, 1200)
    li.folgen({"stand": 1, "ziel": 5, "dauer": 0})
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == L.roh(5, 1500))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(L, "ZURUECK_S", 5.0)
        li.folgen({"stand": 2, "ziel": None, "dauer": 0})
    assert langsam_bis(lambda: 15 < lesen(d) < 600)
    b.beenden(2)                                                                # kill -9 mitten in der Rueckkehr
    halb = lesen(d)
    assert halb < 1200 and open(st).read() == "1200"                            # Datei bleibt
    b2 = L.Blende(L.Datei(d), 1500, halb, takt_s=0.01)
    b2.starten()
    li2 = L.Licht(b2, halb, st, log=lambda m: None)                             # Neustart: Rest gilt
    li2.zuruecksetzen()
    assert lesen(d) == 1200 and not os.path.exists(st)


def test_rueckkehr_abgebrochen_durch_neues_ziel(tmp):
    """Automatik aus und gleich wieder an: die Datei bleibt beim Ausgangswert, kein halber Wert wird gemerkt."""
    d, st, b, li = licht_mit_state(tmp, 1200)
    li.folgen({"stand": 1, "ziel": 5, "dauer": 0})
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == L.roh(5, 1500))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(L, "ZURUECK_S", 5.0)
        li.folgen({"stand": 2, "ziel": None, "dauer": 0})
    assert langsam_bis(lambda: 15 < lesen(d) < 600)
    li.folgen({"stand": 3, "ziel": 20, "dauer": 0})
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == L.roh(20, 1500))
    assert open(st).read() == "1200" and li.steuert and li.zurueck is None
    li.zuruecksetzen()
    assert lesen(d) == 1200 and not os.path.exists(st)


def test_zahl_overflow_und_unsinn(tmp):
    """3054-Pruefung: math.isfinite(10**400) warf OverflowError (Neustart-Schleife ohne Zuruecksetzen)."""
    for v in (10 ** 400, -10 ** 400, float("nan"), float("inf"), True, "5", None, [5]):
        assert L._zahl(v) is None
    assert L._zahl(5) == 5.0 and L._zahl(0.5) == 0.5
    d, st, b, li = licht_mit_state(tmp, 1000)
    li.folgen({"stand": 1, "ziel": 10 ** 400, "dauer": 10 ** 400})            # keine Ausnahme, nichts geaendert
    assert not li.steuert and not os.path.exists(st)
    li.folgen({"stand": 2, "ziel": 50, "dauer": 10 ** 400})                   # Dauer unsinnig: Standard 2 s
    assert li.steuert and b.letztes == (50.0, 2.0)
    li.folgen({"stand": 3, "ziel": 50, "dauer": -10 ** 400})
    assert b.letztes == (50.0, 2.0)
    b.beenden(2)


def test_hauptschleife_faengt_alles(tmp, monkeypatch):
    monkeypatch.setattr(L, "log", lambda m: None)
    antworten = [RecursionError("tief"), ValueError("kaputt"), {"stand": 1, "ziel": 10 ** 400},
                 {"stand": 2, "ziel": 50, "dauer": 0}, {"stand": 3, "ziel": 50, "dauer": 0}]
    gefragt = []

    def holen(port, stand):
        gefragt.append(stand)
        a = antworten.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    class Kaputt:
        n = 0
        steuert = False

        def aufraeumen(self):
            pass

        def folgen(self, d):
            self.n += 1
            if d["stand"] == 2:
                raise RuntimeError("unerwartet")
    k = Kaputt()
    L.schleife(k, 1, holen=holen, schlafen=lambda s: None, runden=5)
    assert k.n == 3 and gefragt == [None, None, None, 1, 2]                  # Stand vor folgen gemerkt: kein Dauerfehler


def test_holen_prueft_stand():
    """Ein unsinniger Stand (zu gross, negativ, bool) wird nie gemerkt - sonst ValueError bei jeder Anfrage."""
    import http.server
    antwort = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            b = json.dumps(antwort).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]
        for st in (10 ** 400, 1 << 62, -1, True, 1.5, "3"):
            antwort.clear()
            antwort.update({"stand": st, "ziel": None})
            with pytest.raises(ValueError):
                L.holen(port, None, 5)
        antwort.update({"stand": 7})
        assert L.holen(port, 6, 5)["stand"] == 7
    finally:
        srv.shutdown()
        srv.server_close()


def test_state_datei_symlink_und_fifo(tmp):
    """3054-Pruefung: Temp-Datei O_EXCL|O_NOFOLLOW 0600, Lesen ohne Symlink-Folgen, kein Ordner per Symlink."""
    ordner = os.path.join(tmp, "st", "saga-raum")
    os.makedirs(ordner)
    p = os.path.join(ordner, "helligkeit-ausgang")
    ziel = os.path.join(tmp, "fremd")
    open(ziel, "w").write("777")
    os.symlink(ziel, p)
    assert L.ausgang_lesen(p, 1500) is None                                   # Symlink wird nicht gelesen
    assert L.ausgang_schreiben(p, 321)                                        # ersetzt den Link, nicht das Ziel
    assert open(ziel).read() == "777" and not os.path.islink(p) and L.ausgang_lesen(p, 1500) == 321
    assert sorted(os.listdir(ordner)) == ["helligkeit-ausgang"]
    # Ordner selbst ein Symlink: nicht schreiben
    echt = os.path.join(tmp, "echt")
    os.makedirs(echt)
    link = os.path.join(tmp, "st", "link")
    os.symlink(echt, link)
    assert not L.ausgang_schreiben(os.path.join(link, "helligkeit-ausgang"), 5)
    assert os.listdir(echt) == []
    # FIFO statt Datei: kein Haenger, gilt nicht
    fifo = os.path.join(tmp, "fifo")
    os.mkfifo(fifo)
    assert L.ausgang_lesen(fifo, 1500) is None
    # Licht mit Symlink als Zustandsdatei: kein fremder Wert, Ausgang ist der echte Startwert
    os.unlink(p)
    os.symlink(ziel, p)
    d = backlight(tmp, "intel_backlight", "raw", 1500, 1100)
    b = L.Blende(L.Datei(d), 1500, 1100, takt_s=0.01)
    b.starten()
    li = L.Licht(b, 1100, p, log=lambda m: None)
    assert li.alt is None and li.ausgang == 1100
    li.folgen({"stand": 1, "ziel": 10, "dauer": 0})
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == 15)
    assert open(ziel).read() == "777" and L.ausgang_lesen(p, 1500) == 1100
    li.zuruecksetzen()
    assert lesen(d) == 1100


class Wackel(L.Datei):
    """Schreibt erst nach n Fehlversuchen (Kiosk-Sitzung kommt spaeter)."""

    def __init__(self, pfad, n):
        super().__init__(pfad)
        self.n, self.versuche = n, 0

    def setzen(self, w):
        self.versuche += 1
        if self.n > 0:
            self.n -= 1
            raise OSError("keine eigene Sitzung mit Sitz")
        super().setzen(w)


def test_wiederholung_nach_schreibfehler(tmp):
    """3054-Pruefung: Schreibfehler wurden erst bei der naechsten Stand-Aenderung nachgeholt; je Blendenschritt ein Versuch."""
    d = backlight(tmp, "intel_backlight", "raw", 1500, 1200)
    w = Wackel(d, 3)
    meldungen = []
    b = L.Blende(w, 1500, 1200, takt_s=0.01, pause_s=0.1, log=meldungen.append)
    b.starten()
    st = os.path.join(tmp, "state", "helligkeit-ausgang")
    li = L.Licht(b, 1200, st, log=lambda m: None)
    li.folgen({"stand": 1, "ziel": 10, "dauer": 0.5})                         # lange Blende, Sitzung noch nicht da
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == 15, 5)        # ohne neuen Stand nachgeholt
    assert w.versuche <= 3 + 60 and len(meldungen) == 1                       # je Fehler ein Versuch, nicht je Schritt
    assert not b.fehler
    # Rueckkehr mit Schreibfehlern: Datei bleibt, bis sie geschrieben ist
    w.n = 2
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(L, "ZURUECK_S", 0.05)
        li.folgen({"stand": 2, "ziel": None, "dauer": 0})
    time.sleep(0.05)
    li.folgen({"stand": 2, "ziel": None, "dauer": 0})                         # Antwort waehrend des Fehlers: Datei bleibt
    assert os.path.exists(st)
    assert langsam_bis(lambda: b.ruhig.is_set() and not b.fehler and lesen(d) == 1200, 5)
    li.folgen({"stand": 2, "ziel": None, "dauer": 0})
    assert not os.path.exists(st)
    b.beenden(2)


def test_logind_sucht_nicht_je_schritt():
    """Ohne Kiosk-Sitzung (Linger: Dienst vor seat0 gestartet) kein ListSessions je Blendenschritt."""
    uhr = Uhr(0)
    lauf = Lauf([["25", 1000, "raum", "", "/org/freedesktop/login1/session/_325"]])
    lg = L.Logind("intel_backlight", lauf=lauf, uid=1000, mono=uhr.mono)
    for _ in range(20):
        with pytest.raises(OSError):
            lg.setzen(15)
    assert sum("ListSessions" in c for c in lauf.aufrufe) == 1
    uhr.weiter(L.SUCHE_PAUSE_S + 0.1)
    lauf.sitzungen.append(["2", 1000, "raum", "seat0", "/org/freedesktop/login1/session/_32"])
    lg.setzen(15)                                                             # Sitzung da: gefunden und gemerkt
    lg.setzen(16)
    assert sum("ListSessions" in c for c in lauf.aufrufe) == 2 and lauf.aufrufe[-1][-1] == "16"


class Weg:
    """holen-Fake: liefert Antworten oder wirft (404, Verbindungsfehler); Uhr laeuft je schlafen() um die Pause weiter."""

    def __init__(self, antworten, beobachten=None):
        self.antworten = list(antworten)
        self.t = 1000.0
        self.gefragt = []
        self.beobachten = beobachten

    def holen(self, port, stand):
        if self.beobachten:
            self.beobachten(len(self.gefragt))
        self.gefragt.append((port, stand))
        a = self.antworten.pop(0) if len(self.antworten) > 1 else self.antworten[0]
        if isinstance(a, Exception):
            raise a
        return a

    def schlafen(self, s):
        self.t += s
        time.sleep(0.01)                                                      # Blende (echter Thread) laufen lassen

    def mono(self):
        return self.t


def nf404():
    return urllib.error.HTTPError("http://127.0.0.1/api/helligkeit", 404, "Not Found", {}, None)


def test_saga_raum_dauerhaft_weg_zurueck_zur_ausgangshelligkeit(tmp, monkeypatch):
    """3054-Pruefung: saga-raum dauerhaft weg (Downgrade ohne /api/helligkeit = 404, gestoppt): nicht nachts gedimmt bis in
    den Tag. Nach WEG_S einmal der Rueckweg; die Datei verschwindet erst nach geschriebener Rueckkehr."""
    monkeypatch.setattr(L, "log", lambda m: None)
    monkeypatch.setattr(L, "ZURUECK_S", 0.05)
    d, st, b, li = licht_mit_state(tmp, 1200)
    lage = []
    w = Weg([{"stand": 1, "ziel": 5, "dauer": 0}, nf404()],
            beobachten=lambda i: lage.append((li.steuert, lesen(d), os.path.exists(st))))
    n = int(L.WEG_S // L.FEHLER_PAUSE_S) + 1                                  # Fehler Nr. n kommt WEG_S nach dem ersten
    L.schleife(li, 1, holen=w.holen, schlafen=w.schlafen, mono=w.mono, runden=n + 2)
    assert lage[n] == (True, L.roh(5, 1500), True)                            # bis kurz vor WEG_S: nichts
    assert lage[n + 1][0] is False and li.zurueck == 1200                     # dann einmal der Rueckweg
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == 1200)
    L.schleife(li, 1, holen=w.holen, schlafen=w.schlafen, mono=w.mono, runden=1)
    assert not os.path.exists(st)                                             # Rueckkehr bestaetigt, ohne Antwort
    # saga-raum wieder da: normal weiter
    w.antworten = [{"stand": 9, "ziel": 20, "dauer": 0}]
    L.schleife(li, 1, holen=w.holen, schlafen=w.schlafen, mono=w.mono, runden=1)
    assert li.steuert and langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == L.roh(20, 1500))
    assert open(st).read() == "1200"
    b.beenden(2)


def test_kurzer_ausfall_aendert_nichts(tmp, monkeypatch):
    monkeypatch.setattr(L, "log", lambda m: None)
    d, st, b, li = licht_mit_state(tmp, 1200)
    fehler = [ConnectionRefusedError("weg"), nf404(), urllib.error.URLError("weg")]
    kurz = [fehler[i % 3] for i in range(int(L.WEG_S // L.FEHLER_PAUSE_S) - 1)]   # knapp unter WEG_S
    w = Weg([{"stand": 1, "ziel": 5, "dauer": 0}] + kurz + [{"stand": 2, "ziel": 5, "dauer": 0}] + kurz
            + [{"stand": 3, "ziel": 5, "dauer": 0}])
    L.schleife(li, 1, holen=w.holen, schlafen=w.schlafen, mono=w.mono, runden=2 * len(kurz) + 3)
    assert li.steuert and li.zurueck is None and os.path.exists(st)          # Zaehler nach jeder Antwort neu
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == L.roh(5, 1500))
    b.beenden(2)


def test_port_bei_fehler_neu_gelesen(monkeypatch):
    monkeypatch.setattr(L, "log", lambda m: None)

    class Still:
        steuert = False

        def aufraeumen(self):
            pass

        def folgen(self, d):
            pass
    w = Weg([{"stand": 4, "ziel": None}, ConnectionRefusedError("weg"), {"stand": 5, "ziel": None}])
    ports = iter([9031])
    L.schleife(Still(), 9025, holen=w.holen, schlafen=w.schlafen, mono=w.mono, runden=4, port_neu=lambda: next(ports))
    assert w.gefragt == [(9025, None), (9025, 4), (9031, None), (9031, 5)]  # neuer Port: Stand vergessen


class Lauf:
    """Fake fuer subprocess.run (busctl)."""

    def __init__(self, sitzungen, fehler=0):
        self.sitzungen = sitzungen
        self.fehler = fehler
        self.aufrufe = []

    def __call__(self, cmd, **kw):
        self.aufrufe.append(cmd)

        class R:
            returncode, stdout, stderr = 0, "", ""
        r = R()
        if "ListSessions" in cmd:
            r.stdout = json.dumps({"type": "a(susso)", "data": [self.sitzungen]})
        elif "SetBrightness" in cmd and self.fehler:
            self.fehler -= 1
            r.returncode, r.stderr = 1, "Call failed: Unknown object"
        return r


def test_logind_eigene_sitzung_mit_sitz():
    s = [["c1", 0, "root", "", "/org/freedesktop/login1/session/c1"],
         ["25", 1000, "raum", "", "/org/freedesktop/login1/session/_325"],          # ohne Sitz (ssh)
         ["7", 1001, "anders", "seat0", "/org/freedesktop/login1/session/_37"],     # fremder Benutzer
         ["2", 1000, "raum", "seat0", "/org/freedesktop/login1/session/_32"]]
    lauf = Lauf(s)
    lg = L.Logind("intel_backlight", lauf=lauf, uid=1000)
    lg.setzen(15)
    assert lauf.aufrufe[-1] == ["busctl", "call", "org.freedesktop.login1", "/org/freedesktop/login1/session/_32",
                                "org.freedesktop.login1.Session", "SetBrightness", "ssu", "backlight", "intel_backlight", "15"]
    n = len(lauf.aufrufe)
    lg.setzen(16)
    assert len(lauf.aufrufe) == n + 1                                          # Sitzung gemerkt
    lauf.fehler = 1                                                            # Kiosk neu gestartet: einmal neu suchen
    lg.setzen(17)
    assert lauf.aufrufe[-2][-1] == "ListSessions" and lauf.aufrufe[-1][-1] == "17"
    lauf.fehler = 2
    with pytest.raises(OSError):
        lg.setzen(18)
    with pytest.raises(OSError):
        L.Logind("intel_backlight", lauf=Lauf(s[:3]), uid=1000).setzen(1)       # keine eigene Sitzung mit Sitz


def test_holen_gegen_dienst():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            d.licht.sensor = FakeSensor()
            d.licht.einstellen({"an": True, "max": 55, "nacht_von": "00:00", "nacht_bis": "00:00"}, False, "Europe/Berlin")
            a = await asyncio.to_thread(L.holen, P_UI, None, 5)
            assert a["ziel"] == 55
            b = asyncio.ensure_future(asyncio.to_thread(L.holen, P_UI, a["stand"], 5))
            await asyncio.sleep(0.2)
            assert not b.done()                                                # lange Anfrage wartet
            d.licht.einstellen({"an": False}, False, "Europe/Berlin")
            b = await asyncio.wait_for(b, 5)
            assert b["stand"] != a["stand"] and b["ziel"] is None
    run(t())


def test_unit_und_paket():
    hier = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    unit = open(os.path.join(hier, "data", "saga-raum-licht.service")).read()
    assert "ExecStart=/usr/libexec/saga-raum/saga-raum-licht" in unit and "WantedBy=default.target" in unit
    assert "Restart=on-failure" in unit and "Restart=always" not in unit                # ohne Backlight Ende mit 0, kein Neustart
    # 3054-Pruefung: ohne StateDirectory ist unter ProtectSystem=strict/ProtectHome=read-only nichts schreibbar
    dienst = unit.split("[Service]")[1].split("[Install]")[0].splitlines()
    assert "StateDirectory=saga-raum" in dienst and "StateDirectoryMode=0700" in dienst
    assert "ProtectSystem=strict" in dienst and "ProtectHome=read-only" in dienst
    assert "schreibt keine Dateien" not in unit
    spec = open(os.path.join(hier, "saga-raum.spec")).read()
    assert "saga-raum-licht.service" in spec and "data/saga-raum-licht " in spec
    abschnitt, kopf = {}, ""                                                   # %install/%files getrennt pruefen
    for z in spec.splitlines():
        w = z.split()[0] if z.split() else ""
        if w in ("%prep", "%build", "%install", "%check", "%post", "%preun", "%postun", "%files", "%changelog"):
            kopf = w
            continue
        abschnitt.setdefault(kopf, []).append(z)
    assert "%{_userunitdir}/saga-raum-licht.service" in abschnitt["%files"]
    assert not [z for z in abschnitt["%install"] if z.startswith("%{")]        # keine %files-Zeile im %install
    assert "udev" not in spec                                                  # keine udev-Regel, keine Rechte-Aenderung
    haupt = open(os.path.join(hier, "data", "saga-raum.service")).read()
    assert "ProtectKernelTunables=yes" in haupt and "/sys" not in haupt.split("[Service]")[1]


# --- 3078: Restfaelle ---------------------------------------------------------------------------------------------------
def test_neustart_gedimmt_saga_raum_weg_zurueck(tmp, monkeypatch):
    """saga-raum-licht startet gedimmt neu (kill, Absturz, Reboot), saga-raum bleibt weg: Datei da, steuert False. Nach
    WEG_S einmal der Rueckweg - vorher blieb das Display dunkel."""
    meldungen = []
    monkeypatch.setattr(L, "log", meldungen.append)
    monkeypatch.setattr(L, "ZURUECK_S", 0.05)
    d, st, b, li = licht_mit_state(tmp, 40, vorher=1200)
    assert not li.steuert and li.alt == 1200
    lage = []
    w = Weg([ConnectionRefusedError("weg")], beobachten=lambda i: lage.append((li.zurueck, lesen(d), os.path.exists(st))))
    n = int(L.WEG_S // L.FEHLER_PAUSE_S)                                      # Fehler Nr. n kommt WEG_S nach dem ersten
    L.schleife(li, 1, holen=w.holen, schlafen=w.schlafen, mono=w.mono, runden=n + 40)   # danach weiter weg
    assert lage[n] == (None, 40, True)                                        # bis WEG_S: nichts
    assert lage[n + 1][0] == 1200                                             # dann einmal der Rueckweg
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == 1200)
    L.schleife(li, 1, holen=w.holen, schlafen=w.schlafen, mono=w.mono, runden=1)
    assert not os.path.exists(st) and li.alt is None and li.zurueck is None and lesen(d) == 1200
    assert sum("zurueck zur Ausgangshelligkeit" in m for m in meldungen) == 1
    b.beenden(2)


def test_ohne_datei_und_ohne_steuern_bleibt_wert(tmp, monkeypatch):
    """Absichtlich dunkles Display (keine Datei, nie gesteuert): saga-raum weg aendert nichts."""
    monkeypatch.setattr(L, "log", lambda m: None)
    d, st, b, li = licht_mit_state(tmp, 40)
    w = Weg([ConnectionRefusedError("weg")])
    L.schleife(li, 1, holen=w.holen, schlafen=w.schlafen, mono=w.mono, runden=int(L.WEG_S // L.FEHLER_PAUSE_S) + 10)
    time.sleep(0.1)
    assert lesen(d) == 40 and li.zurueck is None and not os.path.exists(st)
    b.beenden(2)


def test_nicht_speicherbar_absturz_mindestens_halbes_maximum(tmp, monkeypatch):
    """Zustandsdatei nicht schreibbar, dann Absturz gedimmt: beim Neustart gilt der gedimmte Wert nicht als Ausgang -
    "aus" fuehrt mindestens auf 50 % des Maximums. Ein heller Startwert bleibt der Ausgang."""
    monkeypatch.setattr(L, "ZURUECK_S", 0.05)
    blockiert = os.path.join(tmp, "datei")
    open(blockiert, "w").write("x")                                            # Ordner der Zustandsdatei ist eine Datei
    st = os.path.join(blockiert, "saga-raum", "helligkeit-ausgang")
    d = backlight(tmp, "intel_backlight", "raw", 1500, 1200)
    b = L.Blende(L.Datei(d), 1500, 1200, takt_s=0.01)
    b.starten()
    li = L.Licht(b, 1200, st, log=lambda m: None)
    li.folgen({"stand": 1, "ziel": 10, "dauer": 0})
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == 15) and not li.gemerkt
    b.beenden(2)                                                                # Absturz: nichts gespeichert
    b2 = L.Blende(L.Datei(d), 1500, 15, takt_s=0.01)
    b2.starten()
    li2 = L.Licht(b2, 15, st, log=lambda m: None)
    assert li2.alt is None and li2.ausgang == 15
    li2.folgen({"stand": 1, "ziel": 10, "dauer": 0})
    li2.folgen({"stand": 2, "ziel": None, "dauer": 0})
    assert langsam_bis(lambda: b2.ruhig.is_set() and lesen(d) == 750)          # max(15, 50 % von 1500)
    li2.folgen({"stand": 3, "ziel": 10, "dauer": 0})
    assert langsam_bis(lambda: b2.ruhig.is_set() and lesen(d) == 15)
    li2.zuruecksetzen()                                                         # Ende ebenso
    assert lesen(d) == 750
    # heller Startwert, nicht speicherbar: der Startwert gilt
    open(os.path.join(d, "brightness"), "w").write("1400")
    b3 = L.Blende(L.Datei(d), 1500, 1400, takt_s=0.01)
    b3.starten()
    li3 = L.Licht(b3, 1400, st, log=lambda m: None)
    li3.folgen({"stand": 1, "ziel": 10, "dauer": 0})
    assert langsam_bis(lambda: b3.ruhig.is_set() and lesen(d) == 15)
    li3.zuruecksetzen()
    assert lesen(d) == 1400


def test_speicherbar_absichtlich_dunkel_bleibt(tmp, monkeypatch):
    """Zustandsdatei schreibbar, Display absichtlich dunkel (300): Automatik an und wieder aus fuehrt auf 300 zurueck."""
    monkeypatch.setattr(L, "ZURUECK_S", 0.05)
    d, st, b, li = licht_mit_state(tmp, 300)
    li.folgen({"stand": 1, "ziel": 10, "dauer": 0})
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == 15) and open(st).read() == "300"
    li.folgen({"stand": 2, "ziel": None, "dauer": 0})
    assert langsam_bis(lambda: b.ruhig.is_set() and lesen(d) == 300)
    b.beenden(2)


def test_sensor_vertrauen_uebersteht_neustart():
    """Nach einem Neustart von saga-raum im dunklen Raum (0 lx) gilt der Sensor weiter, wenn er vorher Licht gemessen hat
    (abends Min statt Uhrzeit-Kurve). Gemerkt wird hoechstens einmal je MERKEN_S."""
    u = Uhr(um(12))
    gemerkt = []
    r = H.Regler(sensor=FakeSensor(), log=lambda m: None, uhr=u.uhr, mono=u.mono, merken=gemerkt.append)
    r.einstellen({"an": True}, False, "Europe/Berlin")
    messreihe(r, u, 150.0)
    assert len(gemerkt) == 1 and gemerkt[0] == pytest.approx(um(12) + H.SENSOR_VERTRAUEN_S, abs=60)
    messreihe(r, u, 150.0, n=100)                                     # innerhalb einer Stunde: nicht erneut
    assert len(gemerkt) == 1
    u.weiter(H.MERKEN_S)
    messreihe(r, u, 150.0)
    assert len(gemerkt) == 2 and gemerkt[1] > gemerkt[0]
    # Neustart abends (vor der Nacht), dunkler Raum
    u2 = Uhr(um(20), mono=5.0)
    r2 = H.Regler(sensor=FakeSensor(), log=lambda m: None, uhr=u2.uhr, mono=u2.mono, vertrauen_bis=gemerkt[-1])
    r2.einstellen({"an": True}, False, "Europe/Berlin")
    messreihe(r2, u2, 0.0)
    assert r2.stand["quelle"] == "sensor" and r2.stand["ziel"] == 10
    # ohne gemerktes Vertrauen, abgelaufen oder unsinnig: Uhrzeit wie bisher
    for v in (None, um(19), "x", True, float("nan"), float("inf"), 10 ** 400, -10 ** 400, [1], {"a": 1},
              um(20) + H.SENSOR_VERTRAUEN_S + H.MERKEN_S + 60):     # 3078-Pruefung: zu weit in der Zukunft verwerfen
        u3 = Uhr(um(20), mono=5.0)
        r3 = H.Regler(sensor=FakeSensor(), log=lambda m: None, uhr=u3.uhr, mono=u3.mono, vertrauen_bis=v)
        r3.einstellen({"an": True}, False, "Europe/Berlin")
        messreihe(r3, u3, 0.0)
        assert r3.stand["quelle"] == "uhr", v
    # knapp ueber SENSOR_VERTRAUEN_S (Uhr leicht nachgestellt): gilt, aber hoechstens SENSOR_VERTRAUEN_S
    r4 = H.Regler(sensor=FakeSensor(), log=lambda m: None, uhr=u2.uhr, mono=u2.mono,
                  vertrauen_bis=um(20) + H.SENSOR_VERTRAUEN_S + H.MERKEN_S / 2)
    assert r4._lebt_bis - u2.mono() == H.SENSOR_VERTRAUEN_S
    r5 = H.Regler(sensor=FakeSensor(), log=lambda m: None, uhr=u2.uhr, mono=u2.mono, vertrauen_bis=um(20) + 10 ** 9)
    assert r5._lebt_bis is None and r5._gemerkt_bis is None                 # weit in der Zukunft: verworfen


def test_sensor_vertrauen_merken_fehler_und_dienst(tmp):
    meldungen = []

    def kaputt(bis):
        raise OSError("schreibgeschuetzt")
    u = Uhr(um(12))
    r = H.Regler(sensor=FakeSensor(), log=meldungen.append, uhr=u.uhr, mono=u.mono, merken=kaputt)
    r.einstellen({"an": True}, False, "Europe/Berlin")
    messreihe(r, u, 150.0)                                            # keine Ausnahme, einmal gemeldet
    assert r.stand["quelle"] == "sensor" and sum("nicht gemerkt" in m for m in meldungen) == 1
    # Dienst: Vertrauen aus einstellungen.json, Ende dorthin
    from saga_raum.dienst import Dienst
    from saga_raum.konfig import Konfig
    from saga_raum import geheim
    Einstellungen(tmp).setzen(helligkeit_sensor_bis=round(time.time()) + 3600)
    d = Dienst(Konfig(saga_adresse="", port=P_UI, zustand_dir=tmp), geheim.Speicher(tmp, "datei", log=lambda m: None),
               Einstellungen(tmp), "raum/9.9.9-test", log=lambda m: None)
    assert d.licht._lebt_bis is not None and 3500 < d.licht._lebt_bis - time.monotonic() <= 3601
    d.licht.messen(200.0)
    bis = Einstellungen(tmp).get("helligkeit_sensor_bis")
    assert bis == pytest.approx(time.time() + H.SENSOR_VERTRAUEN_S, abs=60)


def test_dienst_startet_trotz_unsinn_in_einstellungen(tmp):
    """3078-Pruefung: ein kaputter Wert in einstellungen.json (z. B. 10**400: OverflowError in math.isfinite) darf den
    Start von saga-raum nie verhindern."""
    from saga_raum.dienst import Dienst
    from saga_raum.konfig import Konfig
    from saga_raum import geheim
    unsinn = [10 ** 400, -10 ** 400, "x", True, None, [1], {"a": 1}, 1.5, ""]
    for v in unsinn:
        with open(os.path.join(tmp, "einstellungen.json"), "w") as f:
            json.dump({"helligkeit_sensor_bis": v, "theme": v, "ruhig": v, "saga_adresse": v,
                       "helligkeit": {"an": True, "min": v, "max": v, "nacht_von": v, "nacht_bis": v}}, f)
        d = Dienst(Konfig(saga_adresse="", port=P_UI, zustand_dir=tmp), geheim.Speicher(tmp, "datei", log=lambda m: None),
                   Einstellungen(tmp), "raum/9.9.9-test", log=lambda m: None)
        assert d.licht._lebt_bis is None and d.licht.e["min"] == H.STANDARD["min"], v
        assert d.darstellung()["theme"] == "" and d.adresse in ("", "https://x")      # "x" ist eine gueltige Adresse
    # Gleitkomma-Unendlich im JSON-Text (1e400) ebenso
    with open(os.path.join(tmp, "einstellungen.json"), "w") as f:
        f.write('{"helligkeit_sensor_bis": 1e400, "helligkeit": {"an": true, "min": 1e400}}')
    d = Dienst(Konfig(saga_adresse="", port=P_UI, zustand_dir=tmp), geheim.Speicher(tmp, "datei", log=lambda m: None),
               Einstellungen(tmp), "raum/9.9.9-test", log=lambda m: None)
    assert d.licht._lebt_bis is None and d.licht.e["an"] is True


def test_paket_startet_licht_beim_update_nicht_neu():
    """3078: ein Neustart beim Update stellte nachts kurz die Ausgangshelligkeit her (bewusst kein *_with_restart)."""
    spec = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "saga-raum.spec")).read()
    zeilen = [z for z in spec.splitlines() if not z.lstrip().startswith("#")]
    assert not [z for z in zeilen if "saga-raum-licht" in z and "postun" in z]
