"""Bibliothek in der Vollansicht (Bugs-DB 3192): Positivliste im Dienst, Bereinigung der Antworten von Saga, Bilder nur fuer Kennungen aus
Antworten, lokale Schnittstelle (Origin nur bei POST, Bild ohne Origin), alter Server (404) und Fehler von Saga."""
import aiohttp

from saga_raum.dienst import BIB_BILD_N, TEXT_BIB_ABGELAUFEN, TEXT_MEDIEN_UNBEKANNT
from test_medien import MEDIEN
from test_raum import UI, run, umgebung, vorkoppeln, warte_bis

MID = "m1a2b3c4"


def eintrag(k, titel, art="album", **kw):
    return dict({"k": k, "titel": titel, "unter": "", "art": art, "spielbar": True, "oeffnen": art != "track", "bild": True}, **kw)


async def _betrieb(att, d, sp, bib=True, medien=None):
    vorkoppeln(att, sp)
    att.medien = [dict(m, bibliothek=bib) if m["id"] == MID else dict(m) for m in (MEDIEN if medien is None else medien)]
    if bib:
        att.bib_bauen(albums=12, titel=30, kuenstler=3, playlists=2)
    d.zustand_s = 30
    d.starten()
    await warte_bis(lambda: d.ansicht() == "ruhe" and d.zustand and d.zustand["medien"], was="Ruhezustand")


def test_bibliothek_flag_nur_mit_true_und_bei_dem_player():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            assert [m["bibliothek"] for m in d.zustand["medien"]] == [True, False, False]
            assert d.zustand["medien"][0]["bibliothek"] is True
            att.medien[0]["bibliothek"] = "ja"
            d.jetzt_abfragen()
            await warte_bis(lambda: d.zustand["medien"][0]["bibliothek"] is False, was="kein echtes true")
    run(t())


def test_nur_player_mit_bibliothek_und_nur_gueltige_kennungen():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            st, o = await d.bibliothek(MID)
            assert st == 200 and [x["art"] for x in o["ordner"]] == ["playlists", "albums", "artists", "tracks"], o
            for mid in ("m5e6f7a8", "fremd", None, 5, "../x", "media_player.musik"):             # ohne Bibliothek / unbekannt / ungueltig
                assert (await d.bibliothek(mid))[0] == 404, mid
                assert (await d.bibliothek_suche(mid, "abc"))[0] == 404
                assert (await d.bibliothek_spielen(mid, "0123456789abcdef", "play"))[0] == 404
                assert await d.bibliothek_bild(mid, "0123456789abcdef") is None
            n = len(att.bib_abrufe)
            for k in ("library://album/1", "ZZZZZZZZZZZZZZZZ", "0123456789abcde", "0123456789abcdef0", "", 5, ["0123456789abcdef"], "../0123456789abcd"):
                assert (await d.bibliothek(MID, k))[0] == 400, k
                assert (await d.bibliothek_spielen(MID, k, "play"))[0] == 400, k
                assert await d.bibliothek_bild(MID, k) is None, k
            for q in ("", "a", "x" * 81, None, 5, "\x00\x00"):
                assert (await d.bibliothek_suche(MID, q))[0] == 400, q
            ok_k = att.bib["ordner"][1]["k"]
            for enq in ("replace", "add", "", None, 1, ["play"], "PLAY"):
                assert (await d.bibliothek_spielen(MID, ok_k, enq))[0] == 400, enq
            assert len(att.bib_abrufe) == n and att.bib_suchen == [] and att.bib_spielen == [] and att.bib_bilder_abrufe == []   # nichts zu Saga
    run(t())


def test_antworten_werden_bereinigt_und_begrenzt():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            k1, k2 = "a" * 16, "b" * 16
            att.bib["ordner"] = [{"k": k1, "art": "albums", "titel": "A" * 100}, {"k": k2, "art": "albums", "titel": "doppelt"},
                                 {"k": "x", "art": "tracks", "titel": "kaputt"}, {"k": "c" * 16, "art": "radio", "titel": "Radio"},
                                 {"k": "d" * 16, "art": "tracks", "titel": ""}, "x", {"k": "e" * 16, "art": "tracks", "titel": "Titel"}]
            st, o = await d.bibliothek(MID)
            assert [x["art"] for x in o["ordner"]] == ["albums", "tracks"] and len(o["ordner"][0]["titel"]) == 40, o
            viele = [eintrag(f"{i:016x}", "T" * 300, "track", unter="U" * 300) for i in range(700)]
            att.bib["listen"][k1] = ("L" * 300, "ordner", viele + [eintrag(f"{1:016x}", "doppelt"), eintrag("kaputt", "x"), eintrag("f" * 16, "x", art="radio"),
                                                                     eintrag("e" * 16, "", "album"), "x", eintrag("9" * 16, "Alb", spielbar="ja", oeffnen=1, bild=None)], True)
            st, l = await d.bibliothek(MID, k1)
            assert st == 200 and len(l["eintraege"]) == 500 and l["gekappt"] is True and len(l["titel"]) == 120, (st, len(l["eintraege"]))
            e = l["eintraege"][0]
            assert set(e) == {"k", "titel", "unter", "art", "spielbar", "oeffnen", "bild"} and len(e["titel"]) == 120 and len(e["unter"]) == 80
            assert len({x["k"] for x in l["eintraege"]}) == 500
            att.bib["listen"][k1] = ("X", "ordner", [eintrag("9" * 16, "Alb", spielbar="ja", oeffnen=1, bild=None)], False)
            st, l = await d.bibliothek(MID, k1)
            assert l["eintraege"] == [{"k": "9" * 16, "titel": "Alb", "unter": "", "art": "album", "spielbar": False, "oeffnen": False, "bild": False}]
            assert l["gekappt"] is False
            assert "http" not in str(l) and "media_player" not in str(l)
    run(t())


def test_spielen_nur_mit_k_und_play_next_fehler_von_saga():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            st, o = await d.bibliothek(MID)
            k = o["ordner"][1]["k"]
            st, l = await d.bibliothek(MID, k)
            ek = l["eintraege"][0]["k"]
            assert (await d.bibliothek_spielen(MID, ek, "play")) == (200, {"ok": True}) and att.bib_spielen == [(MID, ek, "play")]
            assert (await d.bibliothek_spielen(MID, ek, "play"))[0] == 409                         # Doppeltipp
            assert (await d.bibliothek_spielen(MID, ek, "next")) == (200, {"ok": True})
            att.bib_fehler["spielen"] = (403, "raum_bibliothek_unbekannt")
            st, r = await d.bibliothek_spielen(MID, "0" * 16, "play")
            assert st == 410 and r == {"fehler": TEXT_BIB_ABGELAUFEN, "neu": True}, (st, r)
            att.bib_fehler["spielen"] = (502, "raum_ha_fehler")
            st, r = await d.bibliothek_spielen(MID, l["eintraege"][1]["k"], "next")
            assert st == 502 and "fehler" in r
            att.bib_fehler["liste"] = (404, "raum_keine_bibliothek")
            st, r = await d.bibliothek(MID)
            assert st == 404 and r == {"fehler": TEXT_MEDIEN_UNBEKANNT, "keine": True}
            att.bib_fehler["liste"] = (429, "raum_zu_viele")
            assert (await d.bibliothek(MID))[0] == 429
            st, r = await d.bibliothek(MID, "f" * 16)                                                # Saga: unbekannte Kennung (403) -> 410
            assert st == 410 and r["neu"] is True
    run(t())


def test_aelterer_server_ohne_endpunkte_still_404():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp, bib=False)
            att.medien[0]["bibliothek"] = True                      # Saga meldet es, die Endpunkte gibt es nicht (att.bib ist None: 404 wie FastAPI)
            d.jetzt_abfragen()
            await warte_bis(lambda: d.zustand["medien"][0]["bibliothek"] is True)
            assert att.bib is None
            st, r = await d.bibliothek(MID)
            assert st == 404 and r.get("keine") is True
            assert (await d.bibliothek_suche(MID, "abc"))[0] == 404 and (await d.bibliothek_spielen(MID, "0" * 16, "play"))[0] == 404
            assert await d.bibliothek_bild(MID, "0" * 16) is None
    run(t())


def test_bilder_nur_fuer_kennungen_im_speicher_und_begrenzt():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            k = att.bib["ordner"][1]["k"]
            st, l = await d.bibliothek(MID, k)
            ks = [e["k"] for e in l["eintraege"] if e["bild"]]
            assert ks
            typ, roh = await d.bibliothek_bild(MID, ks[0])
            assert typ == "image/png" and roh.startswith(b"\x89PNG")
            assert await d.bibliothek_bild(MID, ks[0]) == (typ, roh) and att.bib_bilder_abrufe == [(MID, ks[0])]     # aus dem Speicher
            ohne = next(e["k"] for e in l["eintraege"] if not e["bild"])
            assert await d.bibliothek_bild(MID, ohne) is None and len(att.bib_bilder_abrufe) == 2
            assert await d.bibliothek_bild(MID, ohne) is None and len(att.bib_bilder_abrufe) == 2                       # Fehlschlag: kurz nicht erneut
            assert await d.bibliothek_bild(MID, "0" * 16) is None                                                         # Saga: unbekannt (403)
            for kk in ks:
                await d.bibliothek_bild(MID, kk)
            assert len(d._bib_bilder) <= BIB_BILD_N and d._bib_bytes == sum(len(v[1]) for v in d._bib_bilder.values())
            # der Player verliert die Bibliothek: Bilder weg
            att.medien[0]["bibliothek"] = False
            d.jetzt_abfragen()
            await warte_bis(lambda: d.zustand["medien"][0]["bibliothek"] is False)
            assert d._bib_bilder == {} and d._bib_bytes == 0
            assert await d.bibliothek_bild(MID, ks[0]) is None
    run(t())


def test_lokale_schnittstelle_origin_und_bild():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            gut = {"Origin": UI, "Content-Type": "application/json"}
            async with aiohttp.ClientSession() as s:
                async with s.post(UI + "/api/bibliothek", data=f'{{"id": "{MID}"}}', headers={"Content-Type": "application/json"}) as r:
                    assert r.status == 403 and att.bib_abrufe == []                                 # POST ohne Origin
                async with s.post(UI + "/api/bibliothek", data=f'{{"id": "{MID}"}}', headers=dict(gut, Origin="http://evil.example")) as r:
                    assert r.status == 403
                async with s.post(UI + "/api/bibliothek", data=f'{{"id": "{MID}"}}', headers=gut) as r:
                    o = await r.json()
                    assert r.status == 200 and len(o["ordner"]) == 4
                k = o["ordner"][1]["k"]
                async with s.post(UI + "/api/bibliothek", data=f'{{"id": "{MID}", "k": "{k}"}}', headers=gut) as r:
                    l = await r.json()
                    assert r.status == 200 and len(l["eintraege"]) == 12
                async with s.post(UI + "/api/bibliothek_suche", data=f'{{"id": "{MID}", "q": "Album 01"}}', headers=gut) as r:
                    assert r.status == 200 and (await r.json())["eintraege"]
                async with s.post(UI + "/api/bibliothek_spielen", data=f'{{"id": "{MID}", "k": "{l["eintraege"][0]["k"]}", "enqueue": "play"}}', headers=gut) as r:
                    assert r.status == 200 and (await r.json()) == {"ok": True}
                async with s.post(UI + "/api/bibliothek_spielen", data=f'{{"id": "{MID}", "k": "{l["eintraege"][0]["k"]}", "enqueue": "replace"}}', headers=gut) as r:
                    assert r.status == 400
                async with s.post(UI + "/api/bibliothek_spielen", data=f'{{"id": "{MID}", "k": "library://album/1", "enqueue": "play"}}', headers=gut) as r:
                    assert r.status == 400
                assert len(att.bib_spielen) == 1
                bk = next(e["k"] for e in l["eintraege"] if e["bild"])
                async with s.get(UI + f"/api/bibliothek/{MID}/bild?k={bk}") as r:                      # <img> schickt keinen Origin
                    assert r.status == 200 and r.content_type == "image/png" and (await r.read()).startswith(b"\x89PNG")
                    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["Cross-Origin-Resource-Policy"] == "same-origin"
                    assert "Access-Control-Allow-Origin" not in r.headers
                for pfad in (f"/api/bibliothek/{MID}/bild?k=library%3A%2F%2Falbum%2F1", f"/api/bibliothek/fremd/bild?k={bk}", f"/api/bibliothek/{MID}/bild",
                             f"/api/bibliothek/m5e6f7a8/bild?k={bk}", f"/api/bibliothek/..%2Fx/bild?k={bk}", f"/api/bibliothek/{MID}/bild?k={'0' * 16}"):
                    async with s.get(UI + pfad) as r:
                        assert r.status == 404, pfad
                for host in ("evil.example", f"127.0.0.2:{UI.rsplit(':', 1)[1]}"):
                    async with s.get(UI + f"/api/bibliothek/{MID}/bild?k={bk}", headers={"Host": host}) as r:
                        assert r.status == 421, host
                async with s.get(UI + f"/api/bibliothek/{MID}/anderes") as r:
                    assert r.status in (403, 404)                                                      # andere GET unter /api/ brauchen Origin
                async with s.post(UI + f"/api/bibliothek/{MID}/bild?k={bk}", data="{}", headers={"Content-Type": "application/json"}) as r:
                    assert r.status in (403, 405)
                async with s.get(UI + "/api/bibliothek") as r:
                    assert r.status in (403, 405)
    run(t())

