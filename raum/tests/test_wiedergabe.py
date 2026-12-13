"""Wiedergabe auf dem Display selbst (Ticket 3128, saga_raum/wiedergabe.py): Long-Poll-Befehle, Meldungen, Durchreichen des Stroms,
Deckel der Ruhezeit, lokales Ducking, Abriss und Neuverbinden, offline, gesperrt, aelterer Server - gegen die Server-Attrappe."""
import asyncio
import json
import os
import re
import time

import aiohttp
import pytest

from saga_raum import kiosk
from saga_raum.wiedergabe import DUCK_FAKTOR
from test_raum import P_UI, UI, run, umgebung, vorkoppeln, warte_bis

SID = "S" * 8 + "t" * 8 + "r" * 8 + "m" * 8              # 32 Zeichen, wie eine Strom-ID von Saga
SID2 = "Z" * 32
MP3 = (b"ID3" + bytes(range(256)) * 20)[:5000]


async def _betrieb(att, d, sp, bruecke=True):
    tok = vorkoppeln(att, sp)
    att.bruecke = bruecke
    w = d.wiedergabe
    w.zyklus_min_s, w.melden_min_s, w.melden_takt_s = 0.01, 0.05, 0.3
    w.neu_warten_s, w.wache_s, w.leer_warten_s = (0.05, 0.05), 0.05, 0.05
    w.offline_backoff, w.sperre_backoff = (0.05, 0.2), (0.05, 0.2)
    d.starten()
    await warte_bis(lambda: d.ansicht() == "ruhe" and d.zustand is not None, was="Ruhezustand")
    return tok


def _spielen(att, sid=SID, **kw):
    att.br_strom(sid, MP3)
    return att.br_befehl("play_media", strom=sid, typ="music", titel="Der Titel", kuenstler="Die Band", album="Album", dauer=200,
                         lautstaerke=kw.pop("lautstaerke", 0.5), **kw)


async def _laeuft(att, d, sid=SID, **kw):
    _spielen(att, sid, **kw)
    await warte_bis(lambda: d.wiedergabe.sid == sid, was="play_media angewendet")
    return d.wiedergabe


def ereignis(w, e, **kw):
    w.ui_ereignis(dict({"t": "audio", "gen": w.gen, "e": e}, **kw))


# --- Befehle ------------------------------------------------------------------------------------------------------------
def test_aelterer_server_ohne_endpunkte_pausiert_lange_und_stoert_nichts():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp, bruecke=False)
            d.wiedergabe.alt_backoff = (30.0, 60.0)
            await warte_bis(lambda: att.zahl("/medien/befehle") >= 1 and d.wiedergabe.unterstuetzt is False, was="404 erkannt")
            n = att.zahl("/medien/befehle")
            z = att.zahl("/zustand")
            await asyncio.sleep(0.8)
            assert att.zahl("/medien/befehle") == n                      # lange Pause, kein Dauerfeuer
            assert att.zahl("/zustand") > z and d.ansicht() == "ruhe" and d.offline_info is None and d.sperre is None
            assert att.zahl("/medien/meldung") == 0
            assert d.schnappschuss()["wiedergabe"]["src"] == "" and d.wiedergabe.soll == "stop"
    run(t())


def test_long_poll_nach_epoche_und_reihenfolge():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            w = d.wiedergabe
            await warte_bis(lambda: len(att.br_polls) >= 2, was="Long-Poll laeuft")
            assert w.epoche == att.br_epoche and w.unterstuetzt is True
            att.br_befehl("volume_set", level=0.8)
            att.br_befehl("volume_mute", muted=True)
            await warte_bis(lambda: w.stumm is True and abs(w.basis - 0.8) < 1e-9, was="Befehle angewendet")
            assert w.nach == 2
            await warte_bis(lambda: att.br_polls[-1][0] == 2, was="nach quittiert")
            assert att.br_polls[-1][1] == att.br_epoche
            # Saga neu gestartet: neue Epoche, Zaehlung von vorn - die neuen Befehle (Nummer 1) werden nicht uebersehen
            att.br_epoche, att.br_befehle, att.br_seq = "ff00ff00", [], 0
            await warte_bis(lambda: w.epoche == "ff00ff00" and w.nach == 0, was="Epoche gewechselt")
            att.br_befehl("volume_mute", muted=False)
            await warte_bis(lambda: w.stumm is False and w.nach == 1, was="Befehl nach Neustart angewendet")
    run(t())


def test_play_media_pause_play_stop_und_ungueltige_befehle():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            w = await _laeuft(att, d)
            s = d.schnappschuss()["wiedergabe"]
            assert s["gen"] == w.gen and s["soll"] == "play" and s["src"].startswith("/strom/") and len(s["src"]) > 20
            assert s["titel"] == "Der Titel" and abs(s["lautstaerke"] - 0.5) < 1e-9
            assert SID not in str(d.schnappschuss()) and "sgr_" not in str(d.schnappschuss())     # weder Strom-ID noch Token zur Oberflaeche
            att.br_befehl("pause")
            await warte_bis(lambda: w.soll == "pause")
            att.br_befehl("play")
            await warte_bis(lambda: w.soll == "play")
            n = w.nach
            att.br_befehl("volume_set", level=5)                                            # ungueltig
            att.br_befehl("volume_set", level="laut")
            att.br_befehl("volume_mute", muted="ja")
            att.br_befehl("ausschalten")
            att.br_befehl("play_media", strom="../../x", typ="music")                       # ungueltige Strom-ID
            att.br_befehl("play_media", strom=SID2, typ="music", gueltig_s=0)               # abgelaufen
            await warte_bis(lambda: w.nach == n + 6)
            assert w.sid == SID and w.soll == "play" and abs(w.basis - 0.5) < 1e-9 and w.stumm is False
            att.br_befehl("stop")
            await warte_bis(lambda: w.sid == "")
            assert w.soll == "stop" and d.schnappschuss()["wiedergabe"]["src"] == ""
            await warte_bis(lambda: att.br_meldungen and att.br_meldungen[-1]["state"] == "idle", was="idle gemeldet")
            assert att.br_meldungen[-1].get("strom") == SID                                 # Saga erfaehrt, welcher Strom zu Ende ist
    run(t())


def test_neues_play_media_macht_den_alten_lokalen_pfad_sofort_ungueltig():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            w = await _laeuft(att, d, SID)
            pfad1 = d.schnappschuss()["wiedergabe"]["src"]
            async with aiohttp.ClientSession() as s:
                async with s.get(UI + pfad1) as r:
                    assert r.status == 200
            await _laeuft(att, d, SID2)
            pfad2 = d.schnappschuss()["wiedergabe"]["src"]
            assert pfad1 != pfad2 and w.gen >= 2
            async with aiohttp.ClientSession() as s:
                async with s.get(UI + pfad1) as r:
                    assert r.status == 404
                async with s.get(UI + pfad2) as r:
                    assert r.status == 200
    run(t())


# --- Durchreichen ---------------------------------------------------------------------------------------------------------
def test_strom_wird_durchgereicht_token_bleibt_im_dienst():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            tok = await _betrieb(att, d, sp)
            await _laeuft(att, d)
            pfad = d.schnappschuss()["wiedergabe"]["src"]
            async with aiohttp.ClientSession() as s:
                async with s.get(UI + pfad) as r:
                    assert r.status == 200 and r.content_type == "audio/mpeg"
                    body = await r.read()
                    kopf = str(r.headers)
                    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["Cache-Control"] == "no-store"
            assert body == MP3
            assert tok not in kopf and SID not in kopf and SID not in pfad and "sgr_" not in pfad
            auf = [a for a in att.br_strom_aufrufe if a[0] == SID]
            assert auf and auf[0][2] == "Bearer " + tok                  # das Token geht nur an Saga (Kopf), nie an Firefox
            assert all(tok not in x and SID not in x for x in logs)      # und nie ins Log
            # falsche, fremde, geratene Kennungen; falscher Host; nur GET
            async with aiohttp.ClientSession() as s:
                for falsch in ("x" * 22, pfad[:-1] + ("B" if pfad[-1] != "B" else "C"), "..%2f..%2fetc", SID):
                    async with s.get(UI + "/strom/" + falsch) as r:
                        assert r.status == 404, falsch
                async with s.get(UI + pfad, headers={"Host": "evil.example"}) as r:
                    assert r.status == 421
                async with s.get(UI + pfad, headers={"Sec-Fetch-Site": "cross-site"}) as r:
                    assert r.status == 403
                async with s.post(UI + pfad, data="{}", headers={"Origin": UI, "Content-Type": "application/json"}) as r:
                    assert r.status in (404, 405)
                async with s.get(UI + "/") as r:
                    assert "media-src 'self'" in r.headers["Content-Security-Policy"]
    run(t())


def test_strom_nur_audio_und_nur_ohne_encoding_fehler_von_saga():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            for typ, status, kopf, soll in (("text/html", 200, None, 502), ("video/mp4", 200, None, 502), ("audio/ogg", 200, None, 200),
                                            ("application/ogg", 200, None, 200), ("audio/mpeg", 200, {"Content-Encoding": "gzip"}, 502),
                                            ("audio/mpeg", 500, None, 502)):
                sid = "T" * 24 + "%08d" % (hash((typ, status)) % 10 ** 8)
                att.br_strom(sid, MP3, typ=typ, status=status, kopf=kopf)
                att.br_befehl("play_media", strom=sid, typ="music")
                await warte_bis(lambda: d.wiedergabe.sid == sid)
                async with aiohttp.ClientSession() as s:
                    async with s.get(UI + d.schnappschuss()["wiedergabe"]["src"]) as r:
                        assert r.status == soll, (typ, status, r.status)
                        if soll == 200:
                            assert (await r.read()) == MP3
            # Saga kennt den Strom nicht mehr -> 404 und kein Neuverbinden
            att.br_befehl("play_media", strom=SID2, typ="music")
            await warte_bis(lambda: d.wiedergabe.sid == SID2)
            async with aiohttp.ClientSession() as s:
                async with s.get(UI + d.schnappschuss()["wiedergabe"]["src"]) as r:
                    assert r.status == 404
            assert d.wiedergabe.strom_ok is False
    run(t())


def test_range_wird_nur_als_einfacher_bytebereich_weitergegeben():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            att.br_strom(SID, b"R" * 10, kopf={"Content-Range": "bytes 5-14/100", "Accept-Ranges": "bytes"})
            att.br_befehl("play_media", strom=SID, typ="music")
            await warte_bis(lambda: d.wiedergabe.sid == SID)
            pfad = d.schnappschuss()["wiedergabe"]["src"]
            async with aiohttp.ClientSession() as s:
                async with s.get(UI + pfad, headers={"Range": "bytes=5-14"}) as r:
                    assert r.status == 206 and (await r.read()) == b"R" * 10 and r.headers["Content-Range"] == "bytes 5-14/100"
                async with s.get(UI + pfad, headers={"Range": "bytes=0-1,5-9"}) as r:
                    await r.read()
            assert [a[1] for a in att.br_strom_aufrufe] == ["bytes=5-14", None]
    run(t())


def test_eine_verbindung_zur_zeit_die_neueste_gewinnt():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            att.br_strom(SID, b"B" * 512, endlos=True)
            att.br_befehl("play_media", strom=SID, typ="music")
            await warte_bis(lambda: d.wiedergabe.sid == SID)
            pfad = d.schnappschuss()["wiedergabe"]["src"]
            async with aiohttp.ClientSession() as s:
                r1 = await s.get(UI + pfad)
                await r1.content.read(1024)
                await warte_bis(lambda: att.br_strom_offen == 1)
                r2 = await s.get(UI + pfad)
                await r2.content.read(1024)
                # die erste Verbindung wird beendet (der Rest ist hoechstens, was schon unterwegs war)
                gelesen = 0
                for _ in range(2000):
                    teil = await asyncio.wait_for(r1.content.read(65536), 5)
                    if not teil:
                        break
                    gelesen += len(teil)
                assert gelesen < 2000 * 65536
                r1.release()
                r2.release()
            # Stop beendet auch die zweite
            att.br_befehl("stop")
            await warte_bis(lambda: d.wiedergabe.sid == "")
            await warte_bis(lambda: att.br_strom_offen == 0, was="Upstream geschlossen")
    run(t())


# --- Meldungen, Lautstaerke, Ducking, Deckel --------------------------------------------------------------------------------------
def test_meldungen_zustand_position_und_takt():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            w = await _laeuft(att, d)
            ereignis(w, "playing", pos=3.5, dauer=200)
            await warte_bis(lambda: any(m["state"] == "playing" for m in att.br_meldungen), was="playing gemeldet")
            m = [x for x in att.br_meldungen if x["state"] == "playing"][-1]
            assert m["strom"] == SID and m["muted"] is False and abs(m["volume"] - 0.5) < 1e-9 and m["position"] == 3.5 and m["duration"] == 200
            n = len(att.br_meldungen)
            await warte_bis(lambda: len(att.br_meldungen) >= n + 2, timeout=5, was="Takt waehrend des Spielens")
            ereignis(w, "pause")                                      # Pause ohne Soll "pause" (z. B. Pufferpause): keine Zustandsaenderung
            assert w.ui["state"] == "playing"
            att.br_befehl("pause")
            await warte_bis(lambda: w.soll == "pause")
            ereignis(w, "pause", pos=10)
            await warte_bis(lambda: att.br_meldungen[-1]["state"] == "paused", was="paused gemeldet")
            ereignis(w, "waiting")
            await warte_bis(lambda: att.br_meldungen[-1]["state"] == "buffering")
            # Ereignisse anderer Generationen und Muell werden ignoriert
            v = w.ui["state"]
            w.ui_ereignis({"t": "audio", "gen": w.gen - 1, "e": "playing"})
            w.ui_ereignis({"t": "audio", "gen": True, "e": "playing"})
            w.ui_ereignis({"t": "x", "gen": w.gen, "e": "playing"})
            w.ui_ereignis("playing")
            w.ui_ereignis({"t": "audio", "gen": w.gen, "e": "gibtsnicht", "pos": "x", "dauer": -1})
            assert w.ui["state"] == v and w.ui["dauer"] is None
            # Meldungen sind begrenzt: kein Sturm bei vielen Ereignissen
            n = len(att.br_meldungen)
            for _ in range(200):
                ereignis(w, "waiting")
            await asyncio.sleep(0.5)
            assert len(att.br_meldungen) - n <= 12
    run(t())


def test_ducking_lokal_basis_lautstaerke_bleibt_wie_sie_ist():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            assert d.sprachkette.lokales_ducking == d.wiedergabe.ducking          # Haken der Sprachkette
            w = await _laeuft(att, d, lautstaerke=0.6)
            ereignis(w, "playing")
            await warte_bis(lambda: att.br_meldungen and att.br_meldungen[-1]["state"] == "playing")
            vor = len(att.br_meldungen)
            d.sprachkette._lokal_duck(True)
            s = d.schnappschuss()["wiedergabe"]
            assert abs(s["lautstaerke"] - 0.6 * DUCK_FAKTOR) < 1e-3                     # das <audio>-Element wird leiser
            await asyncio.sleep(0.4)
            assert all(abs(m["volume"] - 0.6) < 1e-9 for m in att.br_meldungen[vor - 1:])  # gemeldet bleibt die eigentliche Lautstaerke
            d.sprachkette._lokal_duck(False)
            assert abs(d.schnappschuss()["wiedergabe"]["lautstaerke"] - 0.6) < 1e-3
            # ein volume_set waehrend des Duckings gilt als eigentliche Lautstaerke, das Ducking bleibt davor
            d.sprachkette._lokal_duck(True)
            att.br_befehl("volume_set", level=0.4)
            await warte_bis(lambda: abs(w.basis - 0.4) < 1e-9)
            assert abs(d.schnappschuss()["wiedergabe"]["lautstaerke"] - 0.4 * DUCK_FAKTOR) < 1e-3
            d.sprachkette._lokal_duck(False)
    run(t())


def test_deckel_kappt_sofort_volume_set_und_play_media():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            w = await _laeuft(att, d, lautstaerke=0.8)
            ereignis(w, "playing")
            assert abs(w.basis - 0.8) < 1e-9
            att.br_deckel = 0.25                                                      # es wird Nacht
            await warte_bis(lambda: w.deckel == 0.25 and abs(w.basis - 0.25) < 1e-9, was="laufende Lautstaerke gekappt")
            assert d.schnappschuss()["wiedergabe"]["lautstaerke"] <= 0.25
            await warte_bis(lambda: att.br_meldungen[-1]["volume"] <= 0.25, was="gekappt gemeldet")
            att.br_befehl("volume_set", level=0.9)
            await warte_bis(lambda: w.nach >= 2)
            assert w.basis <= 0.25 and d.schnappschuss()["wiedergabe"]["lautstaerke"] <= 0.25
            await _laeuft(att, d, SID2, lautstaerke=0.9)
            assert w.basis <= 0.25
            att.br_deckel = None                                                      # morgens: der Deckel faellt, nichts springt hoch
            await warte_bis(lambda: w.deckel is None)
            assert w.basis <= 0.25
            att.br_deckel = 5                                                         # Muell: ignoriert
            await asyncio.sleep(0.2)
            assert w.deckel is None
    run(t())


# --- Abriss, offline, gesperrt ---------------------------------------------------------------------------------------------------
def test_abriss_verbindet_hoechstens_zweimal_neu_dann_idle_mit_fehler():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            w = await _laeuft(att, d)
            ereignis(w, "playing", pos=30, dauer=None)                               # Dauerstrom (Flow): unbekannte Laenge
            g0, k0 = w.gen, w.kennung
            ereignis(w, "error")
            assert w.kennung == "" and w.ui["state"] == "buffering"                  # alter lokaler Pfad sofort ungueltig
            await warte_bis(lambda: w.gen > g0 and w.kennung and w.kennung != k0, was="Neuverbinden 1")
            ereignis(w, "ended", pos=40, dauer=None)
            await warte_bis(lambda: w.neu == 2 and w.kennung, was="Neuverbinden 2")
            g2 = w.gen
            ereignis(w, "error")
            await warte_bis(lambda: w.sid == "", was="aufgegeben")
            assert w.fehler == "stream_abgerissen" and w.gen > g2
            await warte_bis(lambda: att.br_meldungen and att.br_meldungen[-1]["state"] == "idle"
                            and att.br_meldungen[-1]["fehler"] == "stream_abgerissen", was="idle + Fehler gemeldet")
    run(t())


def test_fehler_geht_nicht_verloren_wenn_eine_aeltere_meldung_noch_unterwegs_ist():
    """3229: Eine vor dem Ende gebaute Meldung wird erst nach dem Ende quittiert; sie darf den Fehler nicht loeschen."""
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            w = await _laeuft(att, d)
            ereignis(w, "playing", pos=5, dauer=None)
            await warte_bis(lambda: att.br_meldungen and att.br_meldungen[-1]["state"] == "playing", was="playing gemeldet")
            await asyncio.sleep(0.1)
            att.br_meldung_warten = 0.5                                               # die naechste Meldung bleibt in der Luft
            n = len(att.br_meldungen)
            ereignis(w, "waiting")
            await warte_bis(lambda: len(att.br_meldungen) > n, was="Meldung unterwegs")
            assert att.br_meldungen[-1]["state"] == "buffering"
            ereignis(w, "blockiert")                                                   # Ende mit Fehler, waehrend sie noch haengt
            assert w.sid == "" and w.fehler == "autoplay_blockiert"
            await warte_bis(lambda: any(m["state"] == "idle" and m["fehler"] == "autoplay_blockiert" for m in att.br_meldungen),
                            timeout=5, was="idle + Fehler gemeldet")
            # erst die Quittung genau dieser Meldung loescht den Fehler - er bleibt nicht kleben, danach kommt keine leere Meldung
            await warte_bis(lambda: w.fehler == "" and w._alt_sid == "", timeout=5, was="Fehler nach der Quittung geloescht")
            await asyncio.sleep(0.2)
            assert att.br_meldungen[-1]["state"] == "idle" and att.br_meldungen[-1]["fehler"] == "autoplay_blockiert"
    run(t())


def test_ende_mit_bekannter_laenge_ist_einfach_zu_ende_ohne_neuverbinden():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            w = await _laeuft(att, d)
            ereignis(w, "playing", pos=1, dauer=120)
            ereignis(w, "ended", pos=119.5, dauer=120)
            assert w.sid == "" and w.neu == 0 and w.fehler == ""
            await warte_bis(lambda: att.br_meldungen and att.br_meldungen[-1]["state"] == "idle")
            assert att.br_meldungen[-1]["fehler"] == "" and att.br_meldungen[-1].get("strom") == SID
    run(t())


def test_strom_ungueltig_und_autoplay_blockiert_enden_ohne_neuverbinden():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            w = await _laeuft(att, d)
            w.strom_ok = False                                                         # Saga hat den Strom nicht mehr (404)
            ereignis(w, "error")
            assert w.sid == "" and w.fehler == "strom_ungueltig" and w.neu == 0
            w = await _laeuft(att, d, SID2)
            ereignis(w, "blockiert")
            assert w.sid == "" and w.fehler == "autoplay_blockiert"
    run(t())


def test_kein_kontakt_zu_saga_beendet_die_wiedergabe_und_meldet_es_spaeter():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            w = await _laeuft(att, d)
            ereignis(w, "playing")
            w.kontakt_max_s = 0.4
            att.erzwingen("/medien/befehle", 503, dauer=True)
            att.erzwingen("/medien/meldung", 503, dauer=True)
            await warte_bis(lambda: w.sid == "", timeout=5, was="Wiedergabe beendet")
            assert w.fehler == "kontakt_verloren" and d.schnappschuss()["wiedergabe"]["src"] == ""
            att.aufheben()                                                             # Saga ist wieder da
            await warte_bis(lambda: att.br_meldungen and att.br_meldungen[-1]["state"] == "idle"
                            and att.br_meldungen[-1]["fehler"] == "kontakt_verloren", timeout=8, was="Fehler gemeldet")
    run(t())


def test_gesperrt_und_entkoppelt_beenden_sofort():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            w = await _laeuft(att, d)
            att.erzwingen("/zustand", 403, {"code": "raum_gesperrt", "error": "gesperrt"}, dauer=True)
            await warte_bis(lambda: w.sid == "", timeout=5, was="gesperrt: Schluss")
            att.aufheben()
            await warte_bis(lambda: d.sperre is None and d.ansicht() == "ruhe", timeout=8)
            w = await _laeuft(att, d, SID2)
            att.erzwingen("/zustand", 401, {"code": "raum_entkoppelt", "error": "weg"}, dauer=True)
            await warte_bis(lambda: w.sid == "", timeout=5, was="entkoppelt: Schluss")
            assert d.hinweis
    run(t())


def test_kein_token_in_snapshot_log_oder_meldung():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            tok = await _betrieb(att, d, sp)
            w = await _laeuft(att, d)
            ereignis(w, "playing")
            att.br_befehl("stop")
            await warte_bis(lambda: w.sid == "")
            await asyncio.sleep(0.3)
            assert tok not in json.dumps(d.schnappschuss()) and all(tok not in x and SID not in x for x in logs)
            assert all(tok not in json.dumps(m) for m in att.br_meldungen)
    run(t())


# --- WebSocket der Oberflaeche -------------------------------------------------------------------------------------------------------
def test_ereignisse_der_oberflaeche_kommen_ueber_den_websocket():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            await _betrieb(att, d, sp)
            w = await _laeuft(att, d)
            async with aiohttp.ClientSession() as s:
                ws = await s.ws_connect(UI + "/ws", origin=UI)
                snap = json.loads((await ws.receive(timeout=5)).data)
                assert snap["wiedergabe"]["gen"] == w.gen and snap["wiedergabe"]["src"].startswith("/strom/")
                await ws.send_str(json.dumps({"t": "audio", "gen": w.gen, "e": "playing", "pos": 1.5, "dauer": 90}))
                await warte_bis(lambda: w.ui["state"] == "playing" and w.ui["pos"] == 1.5)
                await ws.send_str("{kaputt")
                await ws.send_str("ping")
                msg = await ws.receive(timeout=5)
                assert json.loads(msg.data)["ansicht"] == "ruhe"
                await ws.close()
    run(t())


# --- Kiosk-Profil (Autoplay nur dort) ---------------------------------------------------------------------------------------------------
def test_kiosk_profil_mit_autoplay_nur_im_eigenen_profil(tmp_path):
    pfad = kiosk.profil_vorbereiten({"XDG_RUNTIME_DIR": str(tmp_path)})
    assert pfad == str(tmp_path / kiosk.PROFIL_NAME) and (os.stat(pfad).st_mode & 0o777) == 0o700
    js = open(os.path.join(pfad, "user.js"), encoding="utf-8").read()
    assert 'user_pref("media.autoplay.default", 0);' in js and 'user_pref("media.autoplay.blocking_policy", 0);' in js
    assert 'user_pref("browser.shell.checkDefaultBrowser", false);' in js
    assert all(re.fullmatch(r'(//.*|user_pref\("[A-Za-z0-9._-]+", ("[^"]*"|\d+|true|false)\);)', z) for z in js.splitlines())
    alt = os.path.join(pfad, "alt.lock")
    open(alt, "w").write("x")
    assert kiosk.profil_vorbereiten({"XDG_RUNTIME_DIR": str(tmp_path)}) == pfad and not os.path.exists(alt)      # frisch bei jedem Start
    cmd = kiosk.befehl(8790, pfad)
    assert cmd == ["cage", "-d", "--", "firefox", "--kiosk", "--private-window", "--no-remote", "--profile", pfad, "http://127.0.0.1:8790/"]
    assert kiosk.befehl(8790)[-1] == "http://127.0.0.1:8790/" and "--profile" not in kiosk.befehl(8790)
    fallback = kiosk.profil_vorbereiten({})                                        # ohne XDG_RUNTIME_DIR: Temp-Ordner
    assert os.path.isfile(os.path.join(fallback, "user.js"))
    import shutil
    shutil.rmtree(fallback, ignore_errors=True)
