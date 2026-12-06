"""Jetzt laeuft (Bugs-DB 3051): /zustand?kann=ha,medien, Befehle der Kachel, Cover ueber Saga, Takt, lokale Schnittstelle und
Ducking beim Wake Word (Sprachkette meldet an Saga, blockiert nie, Sicherheitsnetz liegt bei Saga)."""
import asyncio
import time

import aiohttp
import pytest

from saga_raum.dienst import MEDIEN_MAX, TEXT_MEDIEN_UNBEKANNT, zustand_bereinigen
from test_raum import P_UI, UI, run, umgebung, vorkoppeln, warte_bis
from test_sprache import kette
from test_sprache import warte_bis as warte_bis2

ALLE = ["abspielen", "pausieren", "naechste", "vorherige", "lauter", "leiser"]
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\xdac"
       b"d`\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x35\x81\x84\x00\x00\x00\x00IEND\xaeB`\x82")


def medium(i="m1a2b3c4", name="Musik", zustand="playing", **kw):
    m = {"id": i, "name": name, "erreichbar": True, "zustand": zustand, "titel": "Der Titel", "kuenstler": "Die Band", "album": "",
         "serie": "", "staffel": None, "folge": None, "app": "Spotify", "funktionen": list(ALLE), "lautstaerke": 0.5, "stumm": False,
         "position": 50.0, "dauer": 200.0, "cover": "abcdef012345"}
    m.update(kw)
    return m


MEDIEN = [medium(), medium("m5e6f7a8", "Fernseher", "paused", titel="Folge Eins", kuenstler="", serie="Die Serie", staffel=2, folge=5,
                           app="Netflix", funktionen=["abspielen", "pausieren", "naechste", "vorherige"], lautstaerke=None,
                           position=None, dauer=None, cover=""),
          medium("m9a8b7c6", "Aus-Player", "off", titel="", kuenstler="", app="", cover="", position=None, dauer=None)]


async def _betrieb(att, d, sp, medien=None):
    vorkoppeln(att, sp)
    att.medien = [dict(m) for m in (MEDIEN if medien is None else medien)]
    d.zustand_s = 30
    d.starten()
    await warte_bis(lambda: d.ansicht() == "ruhe" and d.zustand and d.zustand["medien"] is not None, was="Ruhezustand")


def test_bereinigen_medien_grenzen_und_typen():
    roh = [dict(medium(f"id{i}", "N" * 100), titel="T" * 300, kuenstler="K" * 300, app="A" * 100, serie="S" * 300) for i in range(12)]
    roh[1:1] = ["x", {"id": True, "name": "Bool"}, {"id": "ohne-name"}, {"id": "id0", "name": "doppelt"},
                {"id": "light.kueche zu", "name": "Leerzeichen"}, {"id": "../x", "name": "Pfad"}, {"id": 5, "name": "Zahl"}]
    z = zustand_bereinigen({"medien": roh})
    m = z["medien"]
    assert len(m) == MEDIEN_MAX == 8 and [x["id"] for x in m] == [f"id{i}" for i in range(8)]       # Ungueltiges und Doppeltes weg
    assert len(m[0]["name"]) == 60 and len(m[0]["titel"]) == 120 and len(m[0]["kuenstler"]) == 120 and len(m[0]["app"]) == 60
    assert set(m[0]) == {"id", "name", "erreichbar", "zustand", "titel", "kuenstler", "album", "serie", "staffel", "folge", "app",
                         "funktionen", "lautstaerke", "stumm", "geduckt", "position", "dauer", "cover",
                         "kann", "zufall", "wiederholen", "position_zeit", "deckel", "als_naechstes", "eigen", "bibliothek"}
    assert "entity_id" not in str(m)
    # 3191: eigen nur bei echtem true; aeltere Server ohne das Feld -> False
    assert m[0]["eigen"] is False and zustand_bereinigen({"medien": [medium(eigen=True)]})["medien"][0]["eigen"] is True
    assert zustand_bereinigen({"medien": [medium(eigen="ja")]})["medien"][0]["eigen"] is False
    assert zustand_bereinigen({"medien": [medium(eigen=1)]})["medien"][0]["eigen"] is False
    assert m[0]["geduckt"] is False and zustand_bereinigen({"medien": [medium(geduckt=True)]})["medien"][0]["geduckt"] is True
    assert zustand_bereinigen({"medien": [medium(geduckt="ja")]})["medien"][0]["geduckt"] is False
    # ungueltige Felder -> leer/None; Funktionen nur bekannte, in fester Reihenfolge; Cover nur als 12 Hex-Zeichen
    x = zustand_bereinigen({"medien": [{"id": "a1", "name": "P", "erreichbar": "ja", "zustand": "playing\n<b>", "funktionen": ["leiser", "ausschalten",
                                                                                                                            "abspielen", 5],
                                         "lautstaerke": 7, "position": -3, "dauer": "x", "cover": "../etc/passwd", "staffel": True,
                                         "folge": -1, "stumm": 1}]})["medien"][0]
    assert x["erreichbar"] is False and x["zustand"] == "playingb" and x["funktionen"] == ["abspielen", "leiser"]
    assert x["lautstaerke"] is None and x["position"] is None and x["dauer"] is None and x["cover"] == ""
    assert x["staffel"] is None and x["folge"] is None and x["stumm"] is False
    assert zustand_bereinigen({"medien": [medium(position=500.0, dauer=200.0)]})["medien"][0]["position"] == 500.0   # Oberflaeche klemmt
    assert zustand_bereinigen({"medien": [medium(position=5.0, dauer=None)]})["medien"][0]["position"] is None       # nur zusammen
    # aeltere Server: Feld fehlt oder ist kaputt -> leer; ducking fehlt -> an, False bleibt
    assert zustand_bereinigen({})["medien"] == [] and zustand_bereinigen({"medien": "x"})["medien"] == []
    assert zustand_bereinigen({})["ducking"] is True and zustand_bereinigen({"ducking": False})["ducking"] is False
    assert zustand_bereinigen({"ducking": "nein"})["ducking"] is True
    assert zustand_bereinigen({})["ducking_pause"] is True and zustand_bereinigen({"ducking_pause": False})["ducking_pause"] is False


def test_zustand_meldet_kann_medien_und_uebernimmt_player():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            assert att.zustand_kann and all(set(k.split(",")) == {"ha", "medien", "stimme", "bibliothek"} for k in att.zustand_kann)
            m = d.zustand["medien"]
            assert [x["name"] for x in m] == ["Musik", "Fernseher", "Aus-Player"] and m[0]["funktionen"] == ALLE
            assert m[1]["serie"] == "Die Serie" and m[1]["staffel"] == 2 and m[1]["folge"] == 5 and m[2]["zustand"] == "off"
            assert "media_player." not in str(d.schnappschuss()) and "sgr_" not in str(d.schnappschuss())
    run(t())


def test_aelterer_server_ohne_medien_bleibt_wie_bisher():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            att.kennt_kann = False
            att.medien = [dict(m) for m in MEDIEN]
            d.starten()
            await warte_bis(lambda: d.ansicht() == "ruhe" and d.zustand is not None)
            assert d.zustand["medien"] == [] and d.zustand["ducking"] is True and d.offline_info is None
            st, r = await d.medien_befehl("m1a2b3c4", "pausieren")
            assert st == 404 and att.zahl("/befehl") == 0
            assert await d.medien_cover("m1a2b3c4", "abcdef012345") is None and att.zahl("/cover") == 0
    run(t())


def test_befehl_nur_bekannte_id_und_funktion():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            for mid in ("fremd123", "", None, 5, ["m1a2b3c4"], "media_player.musik", "../x"):
                st, r = await d.medien_befehl(mid, "pausieren")
                assert st == 404 and r["fehler"] == TEXT_MEDIEN_UNBEKANNT, mid
            for bef in ("ausschalten", "einschalten", "turn_off", "volume_set", "play_media", "", None, 5, ["pausieren"], "PAUSIEREN"):
                st, r = await d.medien_befehl("m1a2b3c4", bef)
                assert st == 400, bef
            st, r = await d.medien_befehl("m5e6f7a8", "lauter")             # Fernseher kann keine Lautstaerke
            assert st == 400 and r["fehler"] == "Das kann dieser Player nicht."
            assert att.zahl("/befehl") == 0                                  # bis hierher ging nichts an Saga
            n = att.zahl("/befehl")
            att.medien[0]["erreichbar"] = False
            d.jetzt_abfragen()
            await warte_bis(lambda: not d.zustand["medien"][0]["erreichbar"])
            st, r = await d.medien_befehl("m1a2b3c4", "pausieren")
            assert st == 404 and att.zahl("/befehl") == n                    # nicht erreichbar: kein Befehl
            assert att.medien_befehle == []
    run(t())


def test_befehl_loest_aus_holt_zustand_und_sperrt_doppeltipp():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            d.medien_sperre_s, d.medien_nachfrage_s = 0.5, 0.3
            n = att.zahl("/zustand")
            st, r = await d.medien_befehl("m1a2b3c4", "pausieren")
            assert st == 200 and r == {"ok": True} and att.medien_befehle == [("m1a2b3c4", "pausieren")]
            assert [a[3] for a in att.aufrufe if a[1].endswith("/befehl")] == [{"befehl": "pausieren"}]      # nur der Befehl, nie eine Entitaet
            await warte_bis(lambda: att.zahl("/zustand") > n, timeout=3, was="sofortige Abfrage")
            n2 = att.zahl("/zustand")
            await warte_bis(lambda: att.zahl("/zustand") > n2, timeout=3, was="zweite Abfrage kurz danach")
            st, r = await d.medien_befehl("m1a2b3c4", "pausieren")           # Doppeltipp
            assert st == 409 and att.medien_befehle == [("m1a2b3c4", "pausieren")]
            st, r = await d.medien_befehl("m1a2b3c4", "lauter")              # anderer Befehl: sofort erlaubt (Lautstaerke tippen)
            assert st == 200 and att.medien_befehle[-1] == ("m1a2b3c4", "lauter")
            await asyncio.sleep(0.6)
            assert (await d.medien_befehl("m1a2b3c4", "pausieren"))[0] == 200
    run(t())


def test_befehl_serverfehler_bringen_ehrliche_saetze():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            d.medien_sperre_s = 0
            att.erzwingen("/befehl", 404, {"error": "not found", "code": "raum_nicht_gefunden"})
            st, r = await d.medien_befehl("m1a2b3c4", "pausieren")
            assert st == 404 and r["fehler"] == TEXT_MEDIEN_UNBEKANNT
            att.erzwingen("/befehl", 409, {"error": "Das kann dieser Player nicht.", "code": "raum_medien_nicht_unterstuetzt"})
            st, r = await d.medien_befehl("m1a2b3c4", "pausieren")
            assert st == 400 and r["fehler"] == "Das kann dieser Player nicht."
            att.erzwingen("/befehl", 502, {"error": "Home Assistant antwortet nicht.", "code": "raum_ha_fehler", "sagen": "Home Assistant antwortet nicht."})
            st, r = await d.medien_befehl("m1a2b3c4", "pausieren")
            assert st == 502 and r["fehler"] == "Home Assistant antwortet nicht."
            att.erzwingen("/befehl", 429, {"code": "raum_zu_viele"}, headers={"Retry-After": "5"})
            assert (await d.medien_befehl("m1a2b3c4", "pausieren"))[0] == 429
            att.erzwingen("/befehl", 502, {})
            st, r = await d.medien_befehl("m1a2b3c4", "pausieren")
            assert st == 503 and d.offline_info is None and d.ansicht() == "ruhe"
    run(t())


def test_takt_schneller_solange_ein_player_spielt():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            d.medien_takt_s = 0.5
            assert d._takt() == 0.5                                      # Musik spielt
            for m in att.medien:
                m["zustand"] = "off"
            d.jetzt_abfragen()
            await warte_bis(lambda: d.zustand["medien"][0]["zustand"] == "off")
            assert d._takt() == d.zustand_s == 30                        # nichts spielt: normaler Takt
            att.medien[1]["zustand"] = "paused"
            d.jetzt_abfragen()
            await warte_bis(lambda: d.zustand["medien"][1]["zustand"] == "paused")
            assert d._takt() == 0.5                                      # pausiert zaehlt auch (Titel, Fortschritt)
            z0 = d.zustand
            d.zustand = None
            assert d._takt() == 30
            d.zustand = z0
    run(t())


def test_cover_nur_fuer_bekannte_kennung_nur_bilder_und_im_speicher():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            att.medien_covers["m1a2b3c4"] = ("image/png", PNG)
            assert await d.medien_cover("m1a2b3c4", "abcdef012345") == ("image/png", PNG)
            assert att.medien_cover_abrufe == [("m1a2b3c4", "abcdef012345")]
            assert await d.medien_cover("m1a2b3c4", "abcdef012345") == ("image/png", PNG) and len(att.medien_cover_abrufe) == 1   # Speicher
            for mid, v in (("m1a2b3c4", "falsch0000000"), ("m1a2b3c4", ""), ("m1a2b3c4", None), ("m5e6f7a8", "abcdef012345"),
                           ("fremd", "abcdef012345"), (None, "x"), ("../x", "abcdef012345")):
                assert await d.medien_cover(mid, v) is None, (mid, v)
            assert len(att.medien_cover_abrufe) == 1                       # nie fuer etwas, das /zustand nicht genannt hat
            # Server liefert etwas, das kein erlaubtes Bild ist
            att.medien[0]["cover"] = "0123456789ab"
            d.jetzt_abfragen()
            await warte_bis(lambda: d.zustand["medien"][0]["cover"] == "0123456789ab")
            for typ, roh in (("image/svg+xml", b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>"), ("text/html", b"<html>"),
                             ("image/png", b""), ("image/png", PNG + b"\0" * (1100 * 1024))):
                att.medien_covers["m1a2b3c4"] = (typ, roh)
                assert await d.medien_cover("m1a2b3c4", "0123456789ab") is None, typ
            att.medien_covers.pop("m1a2b3c4")
            assert await d.medien_cover("m1a2b3c4", "0123456789ab") is None          # 404 raum_kein_cover
            att.medien_covers["m1a2b3c4"] = ("image/jpeg", b"\xff\xd8\xff\xe0")
            assert (await d.medien_cover("m1a2b3c4", "0123456789ab"))[0] == "image/jpeg"
            assert not any("cover" in str(x).lower() or "bild" in str(x).lower() for x in logs if "sgr_" in str(x))
            assert len(d._cover) <= 6 and all(k[1] == "0123456789ab" for k in d._cover)   # das alte Bild ist weg
            # Player verschwindet aus /zustand: das Bild wird verworfen
            att.medien = []
            d.jetzt_abfragen()
            await warte_bis(lambda: d.zustand["medien"] == [])
            assert d._cover == {}
    run(t())


def test_lokale_schnittstelle_cover_ohne_origin_befehl_mit_origin():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            att.medien_covers["m1a2b3c4"] = ("image/png", PNG)
            gut = {"Origin": UI, "Content-Type": "application/json"}
            async with aiohttp.ClientSession() as s:
                async with s.get(UI + "/api/medien/m1a2b3c4/cover?v=abcdef012345") as r:          # <img> schickt keinen Origin
                    assert r.status == 200 and r.content_type == "image/png" and await r.read() == PNG
                    assert r.headers["X-Content-Type-Options"] == "nosniff" and "max-age" in r.headers["Cache-Control"]
                    assert r.headers["Cross-Origin-Resource-Policy"] == "same-origin" and "Access-Control-Allow-Origin" not in r.headers
                for pfad in ("/api/medien/m1a2b3c4/cover?v=falsch0000000", "/api/medien/fremd/cover?v=abcdef012345", "/api/medien/m1a2b3c4/cover",
                             "/api/medien/m5e6f7a8/cover?v=abcdef012345", "/api/medien/..%2Fx/cover?v=abcdef012345"):
                    async with s.get(UI + pfad) as r:
                        assert r.status == 404, pfad
                for host in ("evil.example", f"evil.example:{P_UI}", f"127.0.0.2:{P_UI}"):
                    async with s.get(UI + "/api/medien/m1a2b3c4/cover?v=abcdef012345", headers={"Host": host}) as r:
                        assert r.status == 421, host                                     # DNS-Rebinding: weiter nur der eigene Host
                async with s.post(UI + "/api/medien_befehl", data='{"id": "m1a2b3c4", "befehl": "pausieren"}',
                                  headers={"Content-Type": "application/json"}) as r:
                    assert r.status == 403 and att.medien_befehle == []                   # schreibend: Origin Pflicht
                async with s.post(UI + "/api/medien_befehl", data='{"id": "m1a2b3c4", "befehl": "pausieren"}', headers=dict(gut, Origin="http://evil.example")) as r:
                    assert r.status == 403
                async with s.post(UI + "/api/medien_befehl", data='{"id": "m1a2b3c4", "befehl": "pausieren"}', headers=gut) as r:
                    assert r.status == 200 and (await r.json()) == {"ok": True}
                assert att.medien_befehle == [("m1a2b3c4", "pausieren")]
                async with s.post(UI + "/api/medien_befehl", data='{"id": "media_player.musik", "befehl": "pausieren"}', headers=gut) as r:
                    assert r.status == 404
                async with s.get(UI + "/api/helligkeit") as r:                             # andere GET unter /api/ brauchen weiter Origin
                    assert r.status == 403
                async with s.get(UI + "/api/medien/m1a2b3c4/anderes") as r:
                    assert r.status in (403, 404)
                async with s.post(UI + "/api/medien/m1a2b3c4/cover?v=abcdef012345", data="{}", headers={"Content-Type": "application/json"}) as r:
                    assert r.status in (403, 405)                                            # nur GET ohne Origin
    run(t())


# --- Ducking -----------------------------------------------------------------------------------------------------------
def _eng(d, erneuern=30.0, aus=0.15):
    d.sprachkette.duck_erneuern_s, d.sprachkette.duck_aus_s = erneuern, aus


async def _mit_player(att, d, medien=None, **extra):
    att.medien = [dict(m) for m in (MEDIEN if medien is None else medien)]
    att.zustand_extra.update(extra)
    d.jetzt_abfragen()
    await warte_bis2(lambda: bool(d.zustand["medien"]) == bool(att.medien) and d.zustand["ducking"] == att.zustand_extra.get("ducking", True)
                     and d.zustand["ducking_pause"] == att.zustand_extra.get("ducking_pause", True),
                     was="Zustand")


def test_ducking_beim_wake_word_an_und_am_ende_aus():
    async def t():
        async with kette() as (att, d, ra, logs):
            _eng(d)
            await _mit_player(att, d)
            t0 = time.monotonic()
            ra.senden({"ev": "wach"})
            await warte_bis2(lambda: att.ducking == [True], timeout=2, was="Ducking an")
            assert time.monotonic() - t0 < 1.0 and d.sprachkette.phase == "hoert"
            ra.senden({"ev": "text", "text": "wie spaet ist es", "t_satzende": time.monotonic()})
            await warte_bis2(lambda: ra.letzte("sagen"), was="sagen")
            assert att.ducking == [True]                                     # waehrend Denken und Antwort bleibt es leise
            ra.senden({"ev": "gesprochen"})
            await warte_bis2(lambda: att.ducking == [True, False], timeout=3, was="Ducking aus nach der Antwort")
            await d.sprachkette.schliessen()
            await asyncio.sleep(0.4)
            assert att.ducking == [True, False]                              # kein zweites Ende
    run(t())


def test_ducking_mikro_antippen_gleiche_meldung_und_schliessen_beendet():
    async def t():
        async with kette() as (att, d, ra, logs):
            _eng(d)
            await _mit_player(att, d)
            ra.senden({"ev": "zuhoeren"})                                    # Antippen des Mikros: Rechner meldet "zuhoeren" ohne folge
            await warte_bis2(lambda: att.ducking == [True], timeout=2, was="an")
            await d.sprachkette.schliessen()                                 # Nutzer bricht ab
            await warte_bis2(lambda: att.ducking == [True, False], timeout=3, was="aus nach Schliessen")
    run(t())


def test_ducking_erneuert_waehrend_es_laeuft():
    async def t():
        async with kette() as (att, d, ra, logs):
            _eng(d, erneuern=0.25)
            await _mit_player(att, d)
            ra.senden({"ev": "wach"})
            await warte_bis2(lambda: att.ducking.count(True) >= 4, timeout=4, was="Erneuerungen")
            assert False not in att.ducking
            await d.sprachkette.schliessen()
            await warte_bis2(lambda: att.ducking[-1] is False, timeout=3, was="aus")
            n = len(att.ducking)
            await asyncio.sleep(0.6)
            assert len(att.ducking) == n                                     # nach dem Ende keine Erneuerung mehr
    run(t())


def test_ducking_folgemodus_schaltet_nicht_hin_und_her():
    async def t():
        async with kette() as (att, d, ra, logs):
            _eng(d, aus=0.4)
            await _mit_player(att, d)
            att.sprache_antworten.append({"sagen": "Antwort.", "sprache": "de", "ki": True, "weiter_zuhoeren": False})
            ra.senden({"ev": "wach"})
            await warte_bis2(lambda: att.ducking == [True], was="an")
            ra.senden({"ev": "text", "text": "frage"})
            await warte_bis2(lambda: ra.letzte("sagen"), was="sagen")
            ra.senden({"ev": "gesprochen"})
            await asyncio.sleep(0.1)
            ra.senden({"ev": "zuhoeren", "folge": True, "frist_s": 5.0})       # Folgemodus: gleich wieder zuhoeren
            await asyncio.sleep(0.9)
            assert att.ducking and set(att.ducking) == {True}, att.ducking     # nie zwischendurch "aus" (nur Erneuerungen)
            ra.senden({"ev": "leer"})                                          # Stille im Folgemodus: zurueck in den Ruhezustand
            await warte_bis2(lambda: att.ducking[-1] is False, timeout=3, was="aus am Ende des Folgemodus")
            assert att.ducking.count(False) == 1
    run(t())


def test_ducking_nur_mit_playern_und_nicht_wenn_aus():
    async def t():
        async with kette() as (att, d, ra, logs):
            _eng(d)
            await _mit_player(att, d, medien=[])                             # nichts freigegeben: gar kein Aufruf
            ra.senden({"ev": "wach"})
            await warte_bis2(lambda: d.sprachkette.phase == "hoert", was="hoert")
            await d.sprachkette.schliessen()
            await asyncio.sleep(0.5)
            assert att.ducking == [] and att.zahl("/ducking") == 0
            await _mit_player(att, d, ducking=False, ducking_pause=False)   # Besitzer hat beides abgeschaltet
            ra.senden({"ev": "wach"})
            await warte_bis2(lambda: d.sprachkette.phase == "hoert", was="hoert")
            await d.sprachkette.schliessen()
            await asyncio.sleep(0.5)
            assert att.zahl("/ducking") == 0
            await _mit_player(att, d, ducking=True, ducking_pause=True)
            ra.senden({"ev": "wach"})
            await warte_bis2(lambda: att.ducking == [True], was="wieder an")
    run(t())


def test_ducking_blockiert_den_wake_word_weg_nie():
    async def t():
        async with kette() as (att, d, ra, logs):
            _eng(d)
            await _mit_player(att, d)
            att.ducking_warten = 3.0                                         # Saga haengt
            t0 = time.monotonic()
            ra.senden({"ev": "wach"})
            await warte_bis2(lambda: d.sprachkette.phase == "hoert", timeout=1, was="hoert ohne Wartezeit")
            assert time.monotonic() - t0 < 1.0
            ra.senden({"ev": "text", "text": "wie spaet ist es", "t_satzende": time.monotonic()})
            await warte_bis2(lambda: ra.letzte("sagen"), timeout=2, was="Antwort trotz haengendem Ducking")
            assert time.monotonic() - t0 < 2.5 and att.ducking == []        # Meldung noch unterwegs, der Sprachweg lief
            await d.sprachkette.schliessen()
    run(t())


def test_ducking_fehler_von_saga_stoeren_nicht_und_stehen_nur_als_typ_im_journal():
    async def t():
        async with kette() as (att, d, ra, logs):
            _eng(d)
            await _mit_player(att, d)
            att.erzwingen("/ducking", 404, {"error": "not found"})
            att.erzwingen("/ducking", 502, {})
            ra.senden({"ev": "wach"})
            await warte_bis2(lambda: att.zahl("/ducking") >= 1, was="Aufruf")
            await d.sprachkette.schliessen()
            await warte_bis2(lambda: att.zahl("/ducking") >= 2, timeout=3, was="Ende gemeldet")
            await asyncio.sleep(0.2)
            assert d.ansicht() in ("ruhe", "gekoppelt") and d.offline_info is None
            assert any("Ducking nicht gemeldet" in str(x) for x in logs)
            assert not any("sgr_" in str(x) and "ducking" in str(x).lower() for x in logs)
    run(t())


def test_ducking_beim_beenden_wird_das_ende_gemeldet():
    async def t():
        async with kette() as (att, d, ra, logs):
            _eng(d)
            await _mit_player(att, d)
            ra.senden({"ev": "wach"})
            await warte_bis2(lambda: att.ducking == [True], was="an")
            await d.sprachkette.beenden()
            assert att.ducking == [True, False]                              # Dienst endet: der Player bleibt nicht leise
    run(t())


def test_ducking_gesperrtes_display_meldet_nichts():
    async def t():
        async with kette() as (att, d, ra, logs):
            _eng(d)
            await _mit_player(att, d)
            att.erzwingen("/zustand", 403, {"code": "raum_gesperrt", "error": "gesperrt"}, dauer=True)
            d.jetzt_abfragen()
            await warte_bis2(lambda: d.sperre is not None, timeout=5, was="gesperrt")
            n = att.zahl("/ducking")
            ra.senden({"ev": "wach"})
            await asyncio.sleep(0.5)
            assert att.zahl("/ducking") == n
    run(t())


@pytest.mark.parametrize("spec", [{"funktionen": ["abspielen"]}, {"funktionen": []}])
def test_oberflaeche_bekommt_nur_gemeldete_funktionen(spec):
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp, medien=[medium(**spec)])
            assert d.zustand["medien"][0]["funktionen"] == spec["funktionen"]
            st, r = await d.medien_befehl("m1a2b3c4", "pausieren")
            assert st == 400 and att.medien_befehle == []
    run(t())


def test_ducking_nur_pause_schalter_reicht_und_lokaler_haken_wird_gerufen():
    async def t():
        async with kette() as (att, d, ra, logs):
            _eng(d)
            haken = []
            d.sprachkette.lokales_ducking = haken.append                     # Schritt 3: lokale Wiedergabe haengt sich hier ein
            await _mit_player(att, d, ducking=False, ducking_pause=True)      # nur "Player ohne Lautstaerkeregelung pausieren" an
            assert d.zustand["ducking"] is False and d.zustand["ducking_pause"] is True
            ra.senden({"ev": "wach"})
            await warte_bis2(lambda: att.ducking == [True], timeout=2, was="an")
            assert haken == [True]
            await d.sprachkette.schliessen()
            await warte_bis2(lambda: att.ducking[-1] is False and haken == [True, False], timeout=3, was="aus")
            await _mit_player(att, d, ducking=False, ducking_pause=False)     # beide aus: gar kein Aufruf
            n = att.zahl("/ducking")
            ra.senden({"ev": "wach"})
            await asyncio.sleep(0.4)
            assert att.zahl("/ducking") == n and haken == [True, False]
    run(t())


def test_ducking_haken_fehler_stoert_den_sprachweg_nicht():
    async def t():
        async with kette() as (att, d, ra, logs):
            _eng(d)

            def kaputt(an):
                raise RuntimeError("x")
            d.sprachkette.lokales_ducking = kaputt
            await _mit_player(att, d)
            ra.senden({"ev": "wach"})
            await warte_bis2(lambda: att.ducking == [True] and d.sprachkette.phase == "hoert", timeout=2, was="an trotz Fehler im Haken")
            assert any("lokales Ducking" in str(x) for x in logs)
    run(t())


# --- Vollwertiger Player (3128) --------------------------------------------------------------------------------------------
KANN = ["zurueck", "weiter", "spulen", "zufall", "wiederholen", "lautstaerke"]


def spieler(**kw):
    o = dict(kann=list(KANN), zufall=False, wiederholen="aus", position_zeit=1796000000.5, deckel=None, lautstaerke=0.17,
             als_naechstes=[{"titel": "Lied Zwei", "kuenstler": "Band Zwei", "cover": ""}])
    o.update(kw)
    return medium(**o)


def test_bereinigen_player_felder():
    m = zustand_bereinigen({"medien": [spieler(deckel=0.25)]})["medien"][0]
    assert m["kann"] == KANN and m["zufall"] is False and m["wiederholen"] == "aus" and m["position_zeit"] == 1796000000.5
    assert m["deckel"] == 0.25 and m["lautstaerke"] == 0.17                      # nicht auf eine Stelle gerundet (Regler, Nachtmarke)
    assert m["als_naechstes"] == [{"titel": "Lied Zwei", "kuenstler": "Band Zwei"}]
    # unbekannte Faehigkeiten fallen weg, die Reihenfolge ist fest; Muell wird zu None/leer
    x = zustand_bereinigen({"medien": [spieler(kann=["lautstaerke", "ausschalten", "spulen", 5, ["x"]], zufall="ja", wiederholen="immer",
                                               deckel="0.25", position_zeit="x",
                                               als_naechstes=["x", {"titel": ""}, {"titel": "A" * 300, "kuenstler": "<b>K</b>"}, {"kuenstler": "ohne"}]
                                               + [{"titel": f"T{i}"} for i in range(20)])]})["medien"][0]
    assert x["kann"] == ["spulen", "lautstaerke"] and x["zufall"] is None and x["wiederholen"] is None and x["deckel"] is None
    assert x["position_zeit"] is None and len(x["als_naechstes"]) == 8 and len(x["als_naechstes"][0]["titel"]) == 120
    assert x["als_naechstes"][0]["kuenstler"] == "<b>K</b>"                      # bleibt Text (die Oberflaeche nimmt textContent)
    # aelterer Server: nichts davon da -> kann None (die Kachel nimmt dann "funktionen"), Liste leer
    y = zustand_bereinigen({"medien": [medium()]})["medien"][0]
    assert y["kann"] is None and y["zufall"] is None and y["deckel"] is None and y["als_naechstes"] == [] and y["position_zeit"] is None


def test_stellbefehle_nur_mit_kann_und_geprueftem_wert():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp, [spieler(), dict(spieler(kann=["zurueck"]), id="m5e6f7a8", name="Ohne", zustand="paused")])
            n = att.zahl("/befehl")
            for bef, wert in (("spulen", None), ("spulen", -1), ("spulen", "5"), ("spulen", True), ("spulen", 1e9), ("zufall", "ja"), ("zufall", 1),
                              ("zufall", None), ("wiederholen", "immer"), ("wiederholen", True), ("lautstaerke", 1.5), ("lautstaerke", -0.1),
                              ("lautstaerke", "0.5"), ("lautstaerke", None), ("lautstaerke", False), ("springen", 3), (["spulen"], 1)):
                st, r = await d.medien_befehl("m1a2b3c4", bef, wert)
                assert st == 400, (bef, wert)
            for bef, wert in (("spulen", 5), ("zufall", True), ("wiederholen", "alle"), ("lautstaerke", 0.3)):
                st, r = await d.medien_befehl("m5e6f7a8", bef, wert)                 # dieser Player nennt es nicht in "kann"
                assert st == 400 and r["fehler"] == "Das kann dieser Player nicht.", bef
            assert att.zahl("/befehl") == n                                        # bis hierher ging nichts an Saga
            st, r = await d.medien_befehl("fremd123", "spulen", 5)
            assert st == 404 and att.zahl("/befehl") == n
    run(t())


def test_stellbefehle_gehen_mit_wert_an_saga_und_sind_nicht_gesperrt():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp, [spieler(deckel=0.25)])
            d.medien_nachfrage_s = 0.3
            for bef, wert, erw in (("spulen", 61.26, {"befehl": "spulen", "sek": 61.3}), ("zufall", True, {"befehl": "zufall", "an": True}),
                                   ("wiederholen", "titel", {"befehl": "wiederholen", "modus": "titel"}),
                                   ("lautstaerke", 0.333, {"befehl": "lautstaerke", "wert": 0.33})):
                st, r = await d.medien_befehl("m1a2b3c4", bef, wert)
                assert st == 200 and r["ok"] is True, (bef, r)
                assert [a[3] for a in att.aufrufe if a[1].endswith("/befehl")][-1] == erw
            # zwei Werte kurz hintereinander (Regler): kein "Laeuft schon" nach der ersten Anfrage
            assert (await d.medien_befehl("m1a2b3c4", "lautstaerke", 0.2))[0] == 200
            assert (await d.medien_befehl("m1a2b3c4", "lautstaerke", 0.21))[0] == 200
            # Nachtdeckel: die Antwort von Saga meldet gedeckelt und den gesetzten Wert, der Dienst reicht sie weiter
            st, r = await d.medien_befehl("m1a2b3c4", "lautstaerke", 0.9)
            assert st == 200 and r == {"ok": True, "gedeckelt": True, "lautstaerke": 0.25}
            st, r = await d.medien_befehl("m1a2b3c4", "lautstaerke", 0.1)
            assert st == 200 and r == {"ok": True, "gedeckelt": False, "lautstaerke": 0.1}
    run(t())


def test_player_befehl_aus_client_actions():
    from types import SimpleNamespace

    from saga_raum.sprache import Sprachkette
    k = object.__new__(Sprachkette)
    k.d = SimpleNamespace(player_befehl={"n": 0, "aktion": ""}, timer=[], melden=lambda: None)
    k._timer_aus([{"art": "player", "aktion": "zeigen"}])
    assert k.d.player_befehl == {"n": 1, "aktion": "zeigen"}
    k._timer_aus([{"art": "player", "aktion": "festhalten"}, {"art": "player", "aktion": "schliessen"}])
    assert k.d.player_befehl == {"n": 3, "aktion": "schliessen"}
    k._timer_aus([{"art": "player", "aktion": "löschen"}, {"art": "player"}, {"art": "player", "aktion": ["zeigen"]}, "x", None])
    assert k.d.player_befehl["n"] == 3 and k.d.timer == []                    # unbekanntes wird ignoriert
