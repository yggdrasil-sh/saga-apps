"""Probelauf der ganzen Kette ohne Surface (Ticket 3128): ECHTER Saga-Server (Branch mit Saga-Bruecke, saga/raum_bruecke.py) ->
Display-Dienst saga-raum (dieses Paket, mit seiner lokalen Oberflaeche) -> "Firefox" (ein HTTP-Client, der den lokalen Pfad abruft);
dazu eine Attrappe von Music Assistant mit einem kleinen echten MP3-Strom (gueltige MPEG-1-Layer-3-Rahmen, 128 kbit/s) und die
HA-Seite (API-Token mit dem Bereich raum_medien) als Test-Client. Zeigt: Bytes gehen unveraendert durch, Content-Type stimmt, das Token
erreicht weder Firefox noch die Attrappe, Befehle und Meldungen laufen ueber Saga, der Deckel der Ruhezeit kommt am Display an.

Kein pytest-Test (zu viel Umgebung): Lauf in der Testumgebung von saga-test, im Namensraum, mit dem Server dort:
  source /srv/saga-test/env.sh   (Saga-Arbeitsbaum mit der Bruecke; diese Datei dorthin nach tests/ kopieren)
  UMG_PYX=<saga-apps>/raum:<pylib mit aiohttp> SAGA_RAUM_NACHT_STUNDE=23 SAGA_RAUM_POLL_S=3 \\
      tools/testumgebung/umgebung.sh lauf server <slot> probelauf_kette.py
Der Dienst spricht https, der Test-Server nur http: der Client wird hier auf http umgebogen (nur in diesem Probelauf)."""
import asyncio
import base64
import json
import os
import random
import secrets
import shutil
import socket
import sys
import tempfile
import time
import urllib.parse

import aiohttp
from aiohttp import web
from itsdangerous import TimestampSigner

import auth
from db import connect
from saga.core import _tok_hash

from saga_raum import geheim
from saga_raum.dienst import Dienst
from saga_raum.konfig import Einstellungen, Konfig
from saga_raum.saga_api import SagaClient
from saga_raum.web import app_bauen

B = urllib.parse.urlparse(os.environ.get("HK_TEST_BASE", "http://127.0.0.1:8099"))
S = TimestampSigner(os.environ["SESSION_SECRET"])
PW = "Raum-Kette-123"
A = "rkt-anna"
res = []
UI_PORT = int(os.environ.get("RAUM_KETTE_UI", "19871"))
MA_PORT = int(os.environ.get("RAUM_KETTE_MA", "19872"))


def ok(n, c, info=None):
    res.append(bool(c))
    print(("OK  " if c else "FAIL"), n + ("" if c or info is None else f" -> {str(info)[:400]}"), flush=True)


def mp3(rahmen=60):
    """Gueltige MP3-Rahmen (MPEG-1 Layer 3, 128 kbit/s, 44,1 kHz, Stereo, Stille): Kopf FF FB 90 00, 417 Bytes je Rahmen."""
    return (bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)) * rahmen


MP3 = mp3()


def ck(u):
    d = {"uid": u, "name": u, "pwc": time.time() + 5, "lo": secrets.token_hex(6)}
    return S.sign(base64.b64encode(json.dumps(d).encode())).decode()


async def http(session, m, p, tok=None, body=None, cookie=None):
    h = {"Host": urllib.parse.urlparse(os.environ["BASE_URL"]).netloc}
    if tok:
        h["Authorization"] = "Bearer " + tok
    if cookie:
        h["Cookie"] = "saga=" + ck(cookie)
        h["X-Saga"] = "1"
    async with session.request(m, f"http://{B.hostname}:{B.port}{p}", json=body, headers=h) as r:
        txt = await r.text()
        try:
            d = json.loads(txt)
        except ValueError:
            d = {}
        return r.status, d if isinstance(d, dict) else {}


class HttpClient(SagaClient):
    """Wie SagaClient, aber gegen den http-Testserver (nur fuer diesen Probelauf)."""

    def __init__(self, adresse, version):
        super().__init__("https://platzhalter.example", version)
        self.adresse = adresse.rstrip("/")


async def warte(fn, s=20.0, was="Bedingung"):
    end = time.monotonic() + s
    while time.monotonic() < end:
        v = fn()
        if asyncio.iscoroutine(v):
            v = await v
        if v:
            return v
        await asyncio.sleep(0.1)
    return None


async def run():
    from saga import raum
    # --- Music-Assistant-Attrappe mit MP3 (endlich) und einem Dauerstrom (Flow) ---
    ma = {"anfragen": [], "offen": 0}

    async def h_mp3(request):
        ma["anfragen"].append((request.path, request.headers.get("Authorization"), request.headers.get("Range")))
        return web.Response(body=MP3, content_type="audio/mpeg")

    async def h_flow(request):
        ma["anfragen"].append((request.path, request.headers.get("Authorization"), request.headers.get("Range")))
        resp = web.StreamResponse()
        resp.content_type = "audio/mpeg"
        await resp.prepare(request)
        ma["offen"] += 1
        try:
            while True:
                await resp.write(MP3[:417 * 8])               # ca. 0,2 s je Block, wie ein durchgehender Strom
                await asyncio.sleep(0.05)
        except ConnectionError:                               # Saga legt auf (stop): kein Traceback im Protokoll der Attrappe
            pass
        finally:
            ma["offen"] -= 1
        return resp

    app = web.Application()
    app.router.add_get("/flow/test.mp3", h_mp3)
    app.router.add_get("/flow/endlos.mp3", h_flow)
    ma_runner = web.AppRunner(app, access_log=None)
    await ma_runner.setup()
    await web.TCPSite(ma_runner, "127.0.0.1", MA_PORT).start()

    async with aiohttp.ClientSession() as sess:
        # --- Konto, Display, API-Token, MA-Adresse ---
        did, dtok = raum.anlegen(A, "Kueche", "Küche")
        from saga import apitok
        htok = apitok.PREFIX + secrets.token_urlsafe(32)
        with connect() as c, c:
            c.execute("INSERT INTO api_token (uid, name, hash, prefix, scopes, created, expires) VALUES (?,?,?,?,?,?,?)",
                      (A, "kette", _tok_hash(htok), htok[:12], json.dumps(["raum_medien"]), time.time(), time.time() + 3600))
        st, d = await http(sess, "PUT", "/api/settings/ha", body={"ma_url": f"http://127.0.0.1:{MA_PORT}"}, cookie=A)
        ok("MA-Adresse im Konto gespeichert", st == 200 and d.get("ma_url") == f"http://127.0.0.1:{MA_PORT}", (st, d))

        # --- Display-Dienst mit lokaler Oberflaeche ---
        tmp = tempfile.mkdtemp(prefix="kette-")
        logs = []
        k = Konfig(saga_adresse="https://platzhalter.example", port=UI_PORT, zustand_dir=tmp)
        sp = geheim.Speicher(tmp, "datei", log=logs.append)
        sp.schreiben(geheim.TOKEN, dtok)                       # gekoppelt (die Kopplung selbst prueft test_raum.py)
        d_ = Dienst(k, sp, Einstellungen(tmp), "raum/9.9.9-kette", log=logs.append, rng=random.Random(5))
        cli = HttpClient(f"http://{B.hostname}:{B.port}", "raum/9.9.9-kette")
        d_._client = lambda: cli
        d_.zustand_s = 5
        w = d_.wiedergabe
        w.melden_min_s, w.melden_takt_s = 0.3, 2.0
        ui = web.AppRunner(app_bauen(d_, UI_PORT), access_log=None)
        await ui.setup()
        await web.TCPSite(ui, "127.0.0.1", UI_PORT).start()
        d_.starten()
        try:
            ok("Dienst im Betrieb (hallo und zustand gegen den echten Server)", await warte(lambda: d_.ansicht() == "ruhe" and d_.zustand is not None, 20), d_.ansicht())
            ok("Long-Poll laeuft gegen den echten Server", await warte(lambda: w.unterstuetzt and w.epoche, 10), (w.unterstuetzt, w.epoche))

            # --- HA-Seite: Display ist online, Raum, noch idle ---
            async def zeile():
                st, d = await http(sess, "GET", "/api/v1/raum/displays", htok)
                return next((x for x in d.get("displays", []) if x["id"] == did), None)
            z = await warte(lambda: zeile(), 10)
            ok("HA sieht das Display: online, Raum Küche, idle", z and z["online"] is True and z["raum"] == "Küche" and z["zustand"] == "idle", z)
            ok("Ruhezeit: Deckel kommt vom Server am Display an (Stunde fest 23)", await warte(lambda: w.deckel == 0.25, 10) and z["deckel"] == 0.25, (w.deckel, z))

            # --- Endlicher MP3-Strom ---
            st, d = await http(sess, "POST", f"/api/v1/raum/displays/{did}/befehl", htok,
                               {"befehl": "play_media", "url": f"http://127.0.0.1:{MA_PORT}/flow/test.mp3", "media_type": "music",
                                "metadata": {"title": "Stille", "artist": "Probelauf", "album": "Kette", "duration": 1.5}})
            ok("play_media ueber Saga angenommen", st == 200 and d.get("ok") is True, (st, d))
            ok("Befehl beim Display angekommen (lokaler Pfad im Schnappschuss)", await warte(lambda: d_.schnappschuss()["wiedergabe"]["src"].startswith("/strom/"), 10),
               d_.schnappschuss()["wiedergabe"])
            wg = d_.schnappschuss()["wiedergabe"]
            ok("Lautstaerke am Display auf den Deckel begrenzt", wg["lautstaerke"] <= 0.25 and wg["titel"] == "Stille", wg)
            async with sess.get(f"http://127.0.0.1:{UI_PORT}{wg['src']}") as r:         # "Firefox": kein Token, kein Origin
                kopf = dict(r.headers)
                body = await r.read()
                typ, status = r.content_type, r.status
            ok("Firefox bekommt 200 audio/mpeg", status == 200 and typ == "audio/mpeg", (status, typ))
            ok("die MP3-Bytes gehen unveraendert durch (Saga-Proxy und Dienst)", body == MP3, (len(body), len(MP3)))
            ok("Content-Length stimmt", kopf.get("Content-Length") == str(len(MP3)), kopf.get("Content-Length"))
            ok("Music Assistant sah genau einen Abruf, ohne Authorization (kein HA-Token, kein Display-Token)",
               [a for a in ma["anfragen"] if a[0] == "/flow/test.mp3"] and all(a[1] is None for a in ma["anfragen"]), ma["anfragen"])
            alle = "".join(logs) + str(kopf) + wg["src"] + json.dumps(d_.schnappschuss())
            ok("Token und Strom-ID: nicht bei Firefox (Kopf, Pfad, Schnappschuss) und nicht im Log", dtok not in alle and w.sid not in alle and w.sid, w.sid[:4])
            # Wiedergabe laeuft (Firefox meldet) -> HA sieht playing, Titel, Position
            w.ui_ereignis({"t": "audio", "gen": w.gen, "e": "playing", "pos": 0.5, "dauer": 1.5})
            async def spielt():
                x = await zeile()
                return x if x and x["zustand"] == "playing" and x["position"] == 0.5 else None
            z = await warte(spielt, 8)
            ok("HA sieht playing mit Titel, Position und Dauer", z and z["titel"] == "Stille" and z["kuenstler"] == "Probelauf" and z["dauer"] == 1.5, z)
            # volume_set ueber den Deckel -> gekappt am Display
            st, d = await http(sess, "POST", f"/api/v1/raum/displays/{did}/befehl", htok, {"befehl": "volume_set", "level": 0.9})
            ok("volume_set 0,9 wird gekappt (Server) und kommt so am Display an", st == 200 and await warte(lambda: abs(w.basis - 0.25) < 1e-6, 8), (st, w.basis))
            st, d = await http(sess, "POST", f"/api/v1/raum/displays/{did}/befehl", htok, {"befehl": "pause"})
            ok("pause kommt am Display an", st == 200 and await warte(lambda: w.soll == "pause", 8), (st, w.soll))
            w.ui_ereignis({"t": "audio", "gen": w.gen, "e": "pause", "pos": 0.7, "dauer": 1.5})
            async def pausiert():
                x = await zeile()
                return x and x["zustand"] == "paused"
            ok("HA sieht paused", await warte(pausiert, 8))
            # Ende: Firefox meldet ended -> idle ohne Fehler, Strom beendet
            w.ui_ereignis({"t": "audio", "gen": w.gen, "e": "ended", "pos": 1.5, "dauer": 1.5})
            async def idle():
                x = await zeile()
                return x and x["zustand"] == "idle" and x["medien"] == ""
            ok("nach dem Ende: HA sieht idle", await warte(idle, 8))

            # --- Dauerstrom (Flow wie Music Assistant) ---
            st, d = await http(sess, "POST", f"/api/v1/raum/displays/{did}/befehl", htok,
                               {"befehl": "play_media", "url": f"http://127.0.0.1:{MA_PORT}/flow/endlos.mp3", "media_type": "music"})
            ok("play_media (Dauerstrom) angenommen", st == 200, (st, d))
            await warte(lambda: d_.schnappschuss()["wiedergabe"]["src"].startswith("/strom/"), 10)
            src = d_.schnappschuss()["wiedergabe"]["src"]
            got = bytearray()
            async with sess.get(f"http://127.0.0.1:{UI_PORT}{src}") as r:
                ok("Dauerstrom: 200 audio/mpeg ohne Content-Length", r.status == 200 and r.content_type == "audio/mpeg" and "Content-Length" not in r.headers, dict(r.headers))
                while len(got) < 60000:
                    teil = await asyncio.wait_for(r.content.read(8192), 10)
                    if not teil:
                        break
                    got += teil
            ok("Dauerstrom: >= 60 kB, nur gueltige MP3-Rahmen (Kopf FF FB 90 00 im Abstand 417)", len(got) >= 60000 and all(got[i:i + 4] == b"\xff\xfb\x90\x00" for i in range(0, len(got) - 417, 417)),
               (len(got), bytes(got[:8])))
            st, d = await http(sess, "POST", f"/api/v1/raum/displays/{did}/befehl", htok, {"befehl": "stop"})
            ok("stop: Display lässt los, Saga schliesst den Upstream (Music Assistant sieht keine offene Verbindung mehr)",
               st == 200 and await warte(lambda: w.sid == "" and ma["offen"] == 0, 10), (st, w.sid, ma["offen"]))
            async with sess.get(f"http://127.0.0.1:{UI_PORT}{src}") as r:
                ok("der alte lokale Pfad ist nach stop ungueltig", r.status == 404, r.status)
            ok("kein Traceback im Dienst-Log", not any("Traceback" in x for x in logs), logs[-3:])
        finally:
            await d_.beenden()
            await ui.cleanup()
            await ma_runner.cleanup()
            shutil.rmtree(tmp, ignore_errors=True)


def main():
    from saga.userdata import delete_user_data
    auth.create_user(A, PW, "Raum Kette")
    snap = {k: dict(auth.settings(fresh=True).get(k) or {}) if k in ("raum", "api") else auth.settings(fresh=True).get(k)
            for k in ("raum", "api", "allowed_hosts", "allow_private_hosts")}
    auth.save_setting("raum", dict(snap["raum"] or auth.DEFAULTS["raum"], enabled=True, groups=[], api_key=""))
    auth.save_setting("api", {**(auth.DEFAULTS.get("api") or {}), **(snap["api"] or {}), "enabled": True, "group": ""})
    auth.save_setting("allowed_hosts", ", ".join(x for x in ((snap["allowed_hosts"] or "").split(",") + ["127.0.0.1"]) if x.strip()))
    time.sleep(5.6)
    try:
        asyncio.run(asyncio.wait_for(run(), 180))
    finally:
        delete_user_data(A, drop_user=True)
        with connect() as c, c:
            for tb in ("raum_device", "user_ha", "api_token"):
                c.execute(f"DELETE FROM {tb} WHERE uid=?", (A,))
        auth.save_setting("allowed_hosts", snap["allowed_hosts"] or "")
        auth.save_setting("raum", snap["raum"] or dict(auth.DEFAULTS["raum"]))
        auth.save_setting("api", snap["api"] or dict(auth.DEFAULTS.get("api") or {}))


if __name__ == "__main__":
    socket.setdefaulttimeout(60)
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
        res.append(False)
    print(f"\nPROBELAUF-KETTE {sum(res)}/{len(res)}", "- ALLES GRUEN" if res and all(res) else "- FEHLER")
    sys.exit(0 if res and all(res) else 1)
