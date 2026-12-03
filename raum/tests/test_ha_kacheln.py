"""Home Assistant im Ruhezustand (Bugs-DB 3082): /zustand?kann=ha, Uebernahme von "aktionen" und "ha_anzeigen" und der
lokale Ausloese-Endpunkt POST /api/aktion (nur ids aus dem letzten /zustand, Ursprungspruefung, ehrliche Fehlersaetze)."""
import asyncio

import aiohttp

from saga_raum.dienst import HA_AKTIONEN_MAX, HA_ANZEIGEN_MAX, TEXT_HA_UNBEKANNT, zustand_bereinigen
from saga_raum.saga_api import HaFehler, Offline, einordnen
from test_raum import UI, run, umgebung, vorkoppeln, warte_bis

AKTIONEN = [{"id": "a1b2c3d4", "name": "Küchenlicht an", "wirkung": "einschalten"},
            {"id": "e5f60718", "name": "Küchenlicht aus", "wirkung": "ausschalten"}]
ANZEIGEN = [{"id": "9f8e7d6c", "name": "Temperatur", "zustand": "21.5", "einheit": "°C", "erreichbar": True},
            {"id": "11223344", "name": "Musik", "zustand": "playing", "einheit": "", "erreichbar": True}]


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
    assert a[1] == {"id": "7", "name": "Zahl", "zustand": "", "einheit": "", "erreichbar": False}
    assert len(a[0]["name"]) == 60 and len(a[0]["zustand"]) == 60 and len(a[0]["einheit"]) == 20 and a[0]["erreichbar"] is True
    assert set(a[0]) == {"id", "name", "zustand", "einheit", "erreichbar"}
    assert len(z["aktionen"][0]["wirkung"]) == 40 and set(z["aktionen"][0]) == {"id", "name", "wirkung"}
    # aeltere Server: Felder fehlen oder sind kaputt -> leer
    assert zustand_bereinigen({})["ha_anzeigen"] == [] and zustand_bereinigen({"ha_anzeigen": "x"})["ha_anzeigen"] == []


def test_einordnen_ha_fehler_bleibt_offline():
    f = einordnen(502, {"code": "raum_ha_fehler", "error": "Home Assistant antwortet nicht."})
    assert isinstance(f, HaFehler) and isinstance(f, Offline) and f.text == "Home Assistant antwortet nicht."
    assert type(einordnen(502, {})) is Offline and type(einordnen(502, {"code": "raum_ki_fehler"})) is Offline


def test_zustand_meldet_kann_ha_und_uebernimmt_listen():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            assert att.zustand_kann and all(k == "ha" for k in att.zustand_kann)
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
            assert st == 200 and r == {"ok": True, "sagen": "Küchenlicht an ist erledigt.", "undo": None}   # ohne Gegen-Aktion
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
