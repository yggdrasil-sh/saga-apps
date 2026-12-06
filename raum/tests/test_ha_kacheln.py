"""Home Assistant im Ruhezustand (Bugs-DB 3082, Leiste 3086): /zustand?kann=ha, Uebernahme von "aktionen" und
"ha_anzeigen" (3086: mit art, zustand, erreichbar) und der lokale Ausloese-Endpunkt POST /api/aktion (nur ids aus dem
letzten /zustand, Ursprungspruefung, ehrliche Fehlersaetze, erwarteter Zustand, zweite Abfrage kurz danach)."""
import asyncio
import html

import aiohttp

from saga_raum.dienst import HA_AKTIONEN_MAX, HA_ANZEIGEN_MAX, TEXT_HA_UNBEKANNT, zustand_bereinigen
from saga_raum.saga_api import HaFehler, Offline, einordnen
from test_raum import UI, run, umgebung, vorkoppeln, warte_bis

AKTIONEN = [{"id": "a1b2c3d4", "name": "Küchenlicht an", "wirkung": "einschalten", "art": "light", "zustand": "off", "erreichbar": True},
            {"id": "e5f60718", "name": "Küchenlicht aus", "wirkung": "ausschalten", "art": "light", "zustand": "off", "erreichbar": True}]
ANZEIGEN = [{"id": "9f8e7d6c", "name": "Temperatur", "zustand": "21.5", "einheit": "°C", "erreichbar": True, "art": "sensor"},
            {"id": "11223344", "name": "Musik", "zustand": "playing", "einheit": "", "erreichbar": True, "art": "media_player"}]


async def _betrieb(att, d, sp):
    vorkoppeln(att, sp)
    att.ha_aktionen, att.ha_anzeigen = [dict(a) for a in AKTIONEN], [dict(a) for a in ANZEIGEN]
    d.zustand_s = 30
    d.ha_sperre_s = 0                              # Sperre nach dem Ausloesen hat einen eigenen Test
    d.starten()
    await warte_bis(lambda: d.ansicht() == "ruhe" and d.zustand and d.zustand["aktionen"], was="Ruhezustand mit Aktionen")


def test_bereinigen_ha_anzeigen_grenzen_und_typen():
    roh = [{"id": f"id{i}", "name": "N" * 100, "zustand": "z" * 100, "einheit": "e" * 50, "erreichbar": True} for i in range(15)]
    roh[1:1] = ["x", {"id": True, "name": "Bool"}, {"id": "ohne-name"}, {"id": "id0", "name": "doppelt"},
                {"id": "light.kueche zu", "name": "Leerzeichen"}, {"id": 7, "name": "Zahl", "erreichbar": "ja"}]
    z = zustand_bereinigen({"ha_anzeigen": roh, "aktionen": [{"id": f"a{i}", "name": "A", "wirkung": "w" * 99} for i in range(25)]})
    a = z["ha_anzeigen"]
    assert len(a) == HA_ANZEIGEN_MAX == 12 and len(z["aktionen"]) == HA_AKTIONEN_MAX == 20      # wie Saga
    assert [x["id"] for x in a[:2]] == ["id0", "7"]                        # Zahl als Text, Ungueltiges und Doppeltes weg
    assert a[1] == {"id": "7", "name": "Zahl", "zustand": "", "einheit": "", "erreichbar": False, "art": ""}
    assert len(a[0]["name"]) == 60 and len(a[0]["zustand"]) == 60 and len(a[0]["einheit"]) == 20 and a[0]["erreichbar"] is True
    assert set(a[0]) == {"id", "name", "zustand", "einheit", "erreichbar", "art"}
    assert len(z["aktionen"][0]["wirkung"]) == 40
    assert z["aktionen"][0] == {"id": "a0", "name": "A", "wirkung": "w" * 40, "art": "", "zustand": "", "erreichbar": False}
    # aeltere Server: Felder fehlen oder sind kaputt -> leer
    assert zustand_bereinigen({})["ha_anzeigen"] == [] and zustand_bereinigen({"ha_anzeigen": "x"})["ha_anzeigen"] == []


def test_bereinigen_art_zustand_erreichbar_3086():
    """art nur als Domain [a-z_]{1,32} (sonst ""), zustand als Text hoechstens 60 Zeichen, erreichbar nur bei True."""
    arten = ["light", "media_player", "input_boolean", "Light", "light.kueche", "x" * 33, 5, None, ["scene"], "lícht",
             "scene\n", "a" * 32]                         # 12 = HA_ANZEIGEN_MAX
    roh = [{"id": f"a{i}", "name": "A", "art": art, "zustand": "z" * 99 if i == 0 else ("on" if i % 2 else 7),
            "erreichbar": True if i < 3 else "ja"} for i, art in enumerate(arten)]
    z = zustand_bereinigen({"aktionen": roh, "ha_anzeigen": [dict(r, id="w" + r["id"]) for r in roh]})
    for liste in (z["aktionen"], z["ha_anzeigen"]):
        assert [x["art"] for x in liste] == ["light", "media_player", "input_boolean"] + [""] * 8 + ["a" * 32]
        assert [x["erreichbar"] for x in liste] == [True] * 3 + [False] * 9
    assert len(z["aktionen"][0]["zustand"]) == 60 and z["aktionen"][1]["zustand"] == "on" and z["aktionen"][2]["zustand"] == ""
    # aeltere Server ohne die Felder: leer und nicht erreichbar (die Oberflaeche zeigt dann wie bisher die Wirkung)
    alt = zustand_bereinigen({"aktionen": [{"id": "a1", "name": "Licht", "wirkung": "einschalten"}]})["aktionen"]
    assert alt == [{"id": "a1", "name": "Licht", "wirkung": "einschalten", "art": "", "zustand": "", "erreichbar": False}]


def test_einordnen_ha_fehler_bleibt_offline():
    f = einordnen(502, {"code": "raum_ha_fehler", "error": "Home Assistant antwortet nicht."})
    assert isinstance(f, HaFehler) and isinstance(f, Offline) and f.text == "Home Assistant antwortet nicht."
    assert type(einordnen(502, {})) is Offline and type(einordnen(502, {"code": "raum_ki_fehler"})) is Offline


def test_zustand_meldet_kann_ha_und_uebernimmt_listen():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            assert att.zustand_kann and all(k == "ha,medien,stimme,bibliothek" for k in att.zustand_kann)
            assert d.zustand["aktionen"] == AKTIONEN and d.zustand["ha_anzeigen"] == ANZEIGEN
            assert "light." not in str(d.schnappschuss())
    run(t())


def test_aelterer_server_ohne_kann_bleibt_wie_bisher():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            att.kennt_kann = False                     # ignoriert den Query-Parameter, liefert leere Listen wie vor 2962
            att.ha_aktionen = [dict(a) for a in AKTIONEN]
            d.starten()
            await warte_bis(lambda: d.ansicht() == "ruhe" and d.zustand is not None)
            assert d.zustand["aktionen"] == [] and d.zustand["ha_anzeigen"] == [] and d.offline_info is None
            st, r = await d.aktion("a1b2c3d4")
            assert st == 404 and att.zahl("/ha/aktion") == 0
    run(t())


def test_aktion_loest_aus_und_holt_zustand():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            n = att.zahl("/zustand")
            st, r = await d.aktion("a1b2c3d4")
            assert st == 200 and r == {"ok": True, "sagen": "Küchenlicht an ist erledigt.", "undo": None,   # ohne Gegen-Aktion
                                       "zustand_erwartet": ""}                                     # aelterer Server
            assert att.ha_ausgeloest == ["a1b2c3d4"]
            assert [a[3] for a in att.aufrufe if a[1].endswith("/ha/aktion")] == [{"id": "a1b2c3d4"}]
            await warte_bis(lambda: att.zahl("/zustand") > n, timeout=3, was="sofortige Abfrage")
    run(t())


def test_fremde_id_wird_im_dienst_abgelehnt():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            for aid in ("fremd123", "", None, 5, ["a1b2c3d4"], "light.kueche"):
                st, r = await d.aktion(aid)
                assert st == 404 and r["fehler"] == TEXT_HA_UNBEKANNT, aid
            assert att.zahl("/ha/aktion") == 0
            # inzwischen in Saga entzogen: Saga sagt 404, der Dienst sagt es auf Deutsch und fragt den Zustand neu
            att.erzwingen("/ha/aktion", 404, {"error": "not found", "code": "raum_nicht_gefunden"})
            st, r = await d.aktion("a1b2c3d4")
            assert st == 404 and r["fehler"] == TEXT_HA_UNBEKANNT
    run(t())


def test_server_fehler_bringt_ehrlichen_satz():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            att.erzwingen("/ha/aktion", 502, {"error": "Home Assistant antwortet nicht.", "code": "raum_ha_fehler",
                                               "sagen": "Home Assistant antwortet nicht."})
            st, r = await d.aktion("a1b2c3d4")
            assert st == 502 and r["fehler"] == "Home Assistant antwortet nicht."
            att.erzwingen("/ha/aktion", 409, {"error": "Home Assistant ist nicht eingerichtet.", "code": "raum_ha_aus"})
            st, r = await d.aktion("a1b2c3d4")
            assert st == 400 and r["fehler"] == "Home Assistant ist nicht eingerichtet."
            att.erzwingen("/ha/aktion", 429, {"code": "raum_zu_viele"}, headers={"Retry-After": "5"})
            assert (await d.aktion("a1b2c3d4"))[0] == 429
            att.erzwingen("/ha/aktion", 502, {})                        # Proxy ohne JSON: wie bisher "nicht erreichbar"
            st, r = await d.aktion("a1b2c3d4")
            assert st == 503 and r["fehler"] == "Saga ist nicht erreichbar."
            assert d.offline_info is None and d.ansicht() == "ruhe"     # ein Knopf-Fehler macht das Display nicht offline
    run(t())


def test_doppeltes_ausloesen_laeuft_nur_einmal():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            att.ha_warten = 0.3
            r = await asyncio.gather(d.aktion("a1b2c3d4"), d.aktion("a1b2c3d4"), d.aktion("e5f60718"))
            assert sorted(x[0] for x in r) == [200, 200, 409]
            assert sorted(att.ha_ausgeloest) == ["a1b2c3d4", "e5f60718"]
            assert (await d.aktion("a1b2c3d4"))[0] == 200                # danach wieder frei
    run(t())


def test_lokaler_endpunkt_prueft_ursprung():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            async with aiohttp.ClientSession() as s:
                for h in ({}, {"Origin": "http://evil.example"}, {"Origin": "null"}):
                    async with s.post(UI + "/api/aktion", json={"id": "a1b2c3d4"}, headers=h) as r:
                        assert r.status == 403 and (await r.text()) == "falscher Ursprung", h
                async with s.post(UI + "/api/aktion", data='{"id": "a1b2c3d4"}',
                                  headers={"Origin": UI, "Content-Type": "text/plain"}) as r:
                    assert r.status == 415
                assert att.zahl("/ha/aktion") == 0
                async with s.post(UI + "/api/aktion", json={"id": "fremd123"}, headers={"Origin": UI}) as r:
                    assert r.status == 404
                async with s.post(UI + "/api/aktion", json={"id": "a1b2c3d4"}, headers={"Origin": UI}) as r:
                    assert r.status == 200 and (await r.json())["ok"] is True
            assert att.ha_ausgeloest == ["a1b2c3d4"]
    run(t())


def test_sperre_nach_dem_ausloesen():
    """Zwei schnelle Tipps (oder ein zweites Fenster) schalten ein "toggle" nicht hin und gleich wieder zurueck."""
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            d.ha_sperre_s = 0.5
            assert (await d.aktion("a1b2c3d4"))[0] == 200
            st, r = await d.aktion("a1b2c3d4")
            assert st == 409 and att.ha_ausgeloest == ["a1b2c3d4"]
            assert (await d.aktion("e5f60718"))[0] == 200                # andere Aktion: frei
            att.erzwingen("/ha/aktion", 502, {"error": "Home Assistant antwortet nicht.", "code": "raum_ha_fehler"})
            await asyncio.sleep(0.55)
            assert (await d.aktion("a1b2c3d4"))[0] == 502                # auch nach einem Fehler kurz gesperrt
            assert (await d.aktion("a1b2c3d4"))[0] == 409
            await asyncio.sleep(0.55)
            assert (await d.aktion("a1b2c3d4"))[0] == 200
    run(t())


def test_rueckgaengig_ueber_den_bestehenden_weg():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            att.ha_gegen = {"a1b2c3d4": "e5f60718"}
            st, r = await d.aktion("a1b2c3d4")
            assert st == 200 and r["undo"] and not r["undo"].startswith("rg_")     # Server-Token bleibt im Dienst
            n = att.zahl("/rueckgaengig")
            st, x = await d.rueckgaengig(r["undo"])
            assert st == 200 and att.zahl("/rueckgaengig") == n + 1
            assert att.ha_ausgeloest == ["a1b2c3d4", "e5f60718"]
            assert (await d.rueckgaengig(r["undo"]))[0] == 410                    # nur einmal
            # Saga meldet den HA-Fehler beim Rueckgaengig: ehrlicher Satz
            st, r = await d.aktion("a1b2c3d4")
            att.erzwingen("/rueckgaengig", 502, {"error": "Home Assistant antwortet nicht.", "code": "raum_ha_fehler"})
            st, x = await d.rueckgaengig(r["undo"])
            assert st == 502 and x["fehler"] == "Home Assistant antwortet nicht."
            # Gegen-Aktion inzwischen entzogen: 410 mit Satz von Saga
            st, r = await d.aktion("a1b2c3d4")
            att.ha_aktionen = [a for a in att.ha_aktionen if a["id"] != "e5f60718"]
            st, x = await d.rueckgaengig(r["undo"])
            assert st == 400 and x["fehler"] == "Rückgängig ist nicht mehr möglich."
    run(t())


def test_aktion_reicht_zustand_erwartet_durch_3086():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            att.ha_erwartet = {"a1b2c3d4": "on", "e5f60718": "x" * 99}
            st, r = await d.aktion("a1b2c3d4")
            assert st == 200 and r["zustand_erwartet"] == "on"
            st, r = await d.aktion("e5f60718")
            assert st == 200 and r["zustand_erwartet"] == "x" * 60
            att.ha_erwartet = {"a1b2c3d4": 5}
            assert (await d.aktion("a1b2c3d4"))[1]["zustand_erwartet"] == ""
    run(t())


def test_zweite_abfrage_kurz_nach_dem_knopf_3086():
    """Nach einem Knopf holt der Dienst den Zustand sofort und ha_nachfrage_s spaeter noch einmal (HA meldet den neuen
    Zustand oft erst nach dem Dienstaufruf); mehrere Tipps kurz hintereinander planen nur eine zweite Abfrage."""
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            d.ha_nachfrage_s = 0.6
            att.ha_schaltet = {"a1b2c3d4": "on"}
            n = att.zahl("/zustand")
            assert (await d.aktion("a1b2c3d4"))[0] == 200
            assert (await d.aktion("e5f60718"))[0] == 200
            await warte_bis(lambda: att.zahl("/zustand") >= n + 1, timeout=0.5, was="sofortige Abfrage")
            await asyncio.sleep(0.3)
            m = att.zahl("/zustand")
            assert m <= n + 2                                            # vor der Frist keine weitere
            await warte_bis(lambda: att.zahl("/zustand") == m + 1, timeout=1.5, was="zweite Abfrage")
            await asyncio.sleep(1.0)
            assert att.zahl("/zustand") == m + 1                          # genau eine (zustand_s ist 30 s)
            assert d.zustand["aktionen"][0]["zustand"] == "on"
    run(t())


def test_seite_traegt_version_und_wird_nicht_gecacht_3086():
    """Die Oberflaeche erkennt ein Update an der Version (meta in index.html, version im Zustand); HTML, JS und CSS kommen
    mit Cache-Control: no-store, damit ein Neuladen wirklich die neuen Dateien holt."""
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            d.version = 'raum/2.5.1-rc.7"<x>'
            async with aiohttp.ClientSession() as s:
                for pfad in ("/", "/index.html", "/app.js", "/style.css", "/themes.css", "/tastatur.js"):
                    async with s.get(UI + pfad) as r:
                        assert r.status == 200 and r.headers.get("Cache-Control") == "no-store", pfad
                        text = await r.text()
                    if pfad in ("/", "/index.html"):
                        assert ('<meta name="saga-raum-version" content="%s">' % html.escape(d.version, quote=True)) in text
                        assert text.count("saga-raum-version") == 1
            assert d.schnappschuss()["version"] == d.version
    run(t())
