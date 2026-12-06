"""Lokale Oberflaeche: http://127.0.0.1:<port> (nur Loopback), WebSocket /ws fuer Zustaende, POST /api/<aktion>.

Schutz gegen fremde Webseiten im selben Browser und DNS-Rebinding:
  - Host-Kopf muss genau 127.0.0.1:<port> oder localhost:<port> sein (sonst 421/403)
  - Ausnahme vom Origin-Zwang: nur GET /api/medien/<id>/cover und GET /api/bibliothek/<id>/bild (Bilder fuer <img>, 3051/3192) und GET /strom/<kennung> (<audio>, 3128: nur die
    aktuelle, zufaellige Kennung; der Dienst holt den Strom mit seinem Token von Saga, Firefox sieht weder Token noch Saga-Adresse)
  - POST und WebSocket nur mit Origin http://127.0.0.1:<port> bzw. http://localhost:<port>, POST nur als JSON
  - keine CORS-Koepfe, CSP ohne fremde Quellen, Rahmen verboten
Der Browser bekommt nie ein Token; Eingaben (z. B. das WLAN-Passwort) werden nicht geloggt."""
import asyncio
import html
import json
import os

from aiohttp import WSMsgType, web

UI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
BODY_MAX = 16 * 1024
HELL_WARTEN_S = 25.0
_TYPEN = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2",
          ".ttf": "font/ttf"}


def _dateien(wurzel):
    """Erlaubte Pfade -> Datei (fest beim Start, kein Pfad aus der Anfrage erreicht das Dateisystem direkt)."""
    out = {}
    for d, _, files in os.walk(wurzel):
        for f in files:
            ext = os.path.splitext(f)[1]
            if ext in _TYPEN:
                p = os.path.join(d, f)
                out["/" + os.path.relpath(p, wurzel).replace(os.sep, "/")] = p
    out["/"] = out.get("/index.html", "")
    return out


def _darstellung_einsetzen(body, d):
    """3039: gemerktes Theme schon im ersten HTML setzen (kein kurzes Hell beim Start); die Oberflaeche uebernimmt danach."""
    attr = (' data-theme="%s"' % d["theme"] if d.get("theme") else "") + (" data-ruhig" if d.get("ruhig") else "")
    return body.replace(b'<html lang="de">', b'<html lang="de"' + attr.encode() + b">", 1) if attr else body


def _version_einsetzen(body, version):
    """3086: Version des Dienstes, der diese Seite ausliefert. Meldet der Dienst spaeter (nach einem Update und
    Neustart) ueber den WebSocket eine andere Version, laedt sich die Seite im Ruhezustand selbst neu (app.js)."""
    v = html.escape(str(version or ""), quote=True).encode()
    return body.replace(b'<meta name="saga-raum-version" content="">', b'<meta name="saga-raum-version" content="' + v + b'">', 1)


def _sicherheit(resp, port):
    h = resp.headers
    h["X-Content-Type-Options"] = "nosniff"
    h["Referrer-Policy"] = "no-referrer"
    h["X-Frame-Options"] = "DENY"
    h["Cross-Origin-Resource-Policy"] = "same-origin"
    h["Cross-Origin-Opener-Policy"] = "same-origin"
    h["Content-Security-Policy"] = (f"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; "
                                    f"media-src 'self'; connect-src 'self' ws://127.0.0.1:{port} ws://localhost:{port}; base-uri 'none'; "
                                    f"form-action 'none'; frame-ancestors 'none'")
    h.setdefault("Cache-Control", "no-store")         # auch HTML/JS/CSS: ein Neuladen nach einem Update holt die neuen Dateien


def app_bauen(dienst, port, ui_dir=UI_DIR):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
    dateien = _dateien(ui_dir)

    @web.middleware
    async def schutz(request, handler):
        if request.headers.get("Host", "").lower() not in hosts or len(request.headers.getall("Host", [])) != 1:
            return web.Response(status=421, text="falscher Host")
        schreibend = request.method not in ("GET", "HEAD")
        ws = request.headers.get("Upgrade", "").lower() == "websocket"
        # 3051: Bilder (<img>) schickt der Browser bei gleichem Ursprung ohne Origin-Kopf; das Cover ist nur lesbar fuer die eigene
        # Seite (Cross-Origin-Resource-Policy same-origin, Host-Pruefung gegen DNS-Rebinding) und kennt nur Kennungen des letzten /zustand
        bild = request.method == "GET" and ((request.path.startswith("/api/medien/") and request.path.endswith("/cover"))
                                            or (request.path.startswith("/api/bibliothek/") and request.path.endswith("/bild")))
        if schreibend or ws or (request.path.startswith("/api/") and not bild):
            if request.headers.get("Origin", "") not in origins:
                return web.Response(status=403, text="falscher Ursprung")
        if schreibend:
            if request.method != "POST":
                return web.Response(status=405)
            if request.content_type != "application/json":
                return web.Response(status=415)
            if (request.content_length or 0) > BODY_MAX:
                return web.Response(status=413)
        resp = await handler(request)
        if isinstance(resp, web.StreamResponse) and not isinstance(resp, web.WebSocketResponse) and not resp.prepared:
            _sicherheit(resp, port)
        return resp

    async def datei(request):
        p = dateien.get(request.path)
        if not p:
            return web.Response(status=404, text="nicht gefunden")
        with open(p, "rb") as f:
            body = f.read()
        if request.path in ("/", "/index.html"):
            body = _version_einsetzen(_darstellung_einsetzen(body, dienst.darstellung()), dienst.version)
        return web.Response(body=body, content_type=_TYPEN[os.path.splitext(p)[1]].split(";")[0],
                            charset="utf-8" if "charset" in _TYPEN[os.path.splitext(p)[1]] else None)

    async def qr_svg(request):
        if not dienst.qr_svg:
            return web.Response(status=404)
        return web.Response(text=dienst.qr_svg, content_type="image/svg+xml")

    async def ws(request):
        w = web.WebSocketResponse(heartbeat=30, max_msg_size=4096)
        await w.prepare(request)
        neu = asyncio.Event()
        letzter = [dienst.schnappschuss()]

        def melden(s):                                # nur der neueste Stand zaehlt (zusammenfassen)
            letzter[0] = s
            neu.set()

        async def schreiber():
            while not w.closed:
                await neu.wait()
                neu.clear()
                await w.send_str(json.dumps(letzter[0], ensure_ascii=False))
        dienst.beobachten(melden)
        neu.set()
        t = asyncio.ensure_future(schreiber())
        try:
            async for msg in w:                       # die Oberflaeche sendet nichts ausser "ping"
                if msg.type == WSMsgType.TEXT and msg.data == "ping":
                    melden(dienst.schnappschuss())
                elif msg.type == WSMsgType.TEXT and msg.data.startswith("{"):      # 3128: Ereignisse des <audio>-Elements
                    try:
                        dienst.wiedergabe.ui_ereignis(json.loads(msg.data))
                    except ValueError:
                        pass
                elif msg.type in (WSMsgType.ERROR, WSMsgType.CLOSE):
                    break
        finally:
            dienst.vergessen(melden)
            t.cancel()
        return w

    async def _json(request):
        try:
            b = await request.json()
        except (ValueError, UnicodeDecodeError):
            return None
        return b if isinstance(b, dict) else None

    def aktion(fn):
        async def h(request):
            b = await _json(request)
            if b is None:
                return web.json_response({"fehler": "ungültige Anfrage"}, status=400)
            st, d = await fn(b)
            return web.json_response(d, status=st)
        return h

    async def medien_cover(request):
        """3051: Cover eines Players - Saga hat es von Home Assistant geholt; hier kommt es nur aus dem Arbeitsspeicher. Die Seite
        fragt nur Kennungen aus dem letzten /zustand (der Dienst prueft sie); alles andere 404."""
        r = await dienst.medien_cover(request.match_info.get("mid", ""), request.query.get("v", ""))
        if r is None:
            return web.Response(status=404, text="kein Bild")
        typ, roh = r
        return web.Response(body=roh, content_type=typ, headers={"Cache-Control": "private, max-age=3600",
                                                                  "X-Content-Type-Options": "nosniff"})

    async def bibliothek_bild(request):
        """3192: Cover eines Eintrags der Bibliothek - Saga holt es vom Music-Assistant-Rechner; hier nur aus dem Arbeitsspeicher. Die Seite
        fragt nur Kennungen aus Antworten von Saga (der Dienst prueft sie); alles andere 404."""
        r = await dienst.bibliothek_bild(request.match_info.get("mid", ""), request.query.get("k", ""))
        if r is None:
            return web.Response(status=404, text="kein Bild")
        typ, roh = r
        return web.Response(body=roh, content_type=typ, headers={"Cache-Control": "private, max-age=3600",
                                                                  "X-Content-Type-Options": "nosniff"})

    async def helligkeit(request):
        """3054: Zielwert fuer saga-raum-licht (lokaler Prozess, schickt Origin mit). ?stand=<n>: lange Anfrage, kehrt
        zurueck, sobald sich der Stand aendert (hoechstens HELL_WARTEN_S)."""
        try:
            stand = int(request.query.get("stand", "-1"))
        except ValueError:
            stand = -1
        d = await dienst.licht.warten(stand, HELL_WARTEN_S)
        if d is None:                           # saga-raum endet: Fehler, nicht "ziel": null
            return web.json_response({"fehler": "saga-raum endet"}, status=503)
        return web.json_response(d)

    app = web.Application(middlewares=[schutz], client_max_size=BODY_MAX)
    r = app.router
    r.add_get("/ws", ws)
    r.add_get("/qr.svg", qr_svg)
    r.add_post("/api/einrichtung", aktion(lambda b: dienst.einrichten(b.get("adresse"))))
    r.add_post("/api/adresse_aendern", aktion(lambda b: dienst.adresse_aendern()))
    r.add_post("/api/adresse_behalten", aktion(lambda b: dienst.adresse_behalten()))
    r.add_post("/api/wlan", aktion(lambda b: dienst.wlan(b.get("ssid"), b.get("passwort"))))
    r.add_post("/api/neu_koppeln", aktion(lambda b: dienst.neu_koppeln()))
    r.add_post("/api/weiter", aktion(lambda b: dienst.weiter()))
    r.add_post("/api/trennen", aktion(lambda b: dienst.trennen()))
    r.add_post("/api/abhaken", aktion(lambda b: dienst.abhaken(b.get("liste"), b.get("eintrag"))))
    r.add_post("/api/oeffnen", aktion(lambda b: dienst.oeffnen(b.get("liste"), b.get("eintrag"))))
    r.add_post("/api/eintrag", aktion(lambda b: dienst.eintrag(b.get("liste"), b.get("text"))))
    r.add_post("/api/rueckgaengig", aktion(lambda b: dienst.rueckgaengig(b.get("undo"))))
    r.add_post("/api/aktion", aktion(lambda b: dienst.aktion(b.get("id"))))
    r.add_post("/api/zuhoeren", aktion(lambda b: dienst.zuhoeren()))
    r.add_post("/api/mikro", aktion(lambda b: dienst.mikro_schalten(b.get("aus"))))            # 3193: Mikrofon am Display aus/an
    r.add_post("/api/player_anzeige", aktion(lambda b: dienst.player_anzeigen(b.get("aus"))))  # 3193: Player-Karte aus/ein
    r.add_post("/api/sprache_zu", aktion(lambda b: dienst.sprache_schliessen()))
    r.add_post("/api/nachlesen_zu", aktion(lambda b: dienst.nachlesen_schliessen(b.get("id"))))
    r.add_post("/api/timer_stopp", aktion(lambda b: dienst.timer_stoppen(b.get("id"))))
    r.add_post("/api/beruehrt", aktion(lambda b: dienst.beruehrt()))
    r.add_post("/api/medien_befehl", aktion(lambda b: dienst.medien_befehl(b.get("id"), b.get("befehl"), b.get("wert"))))
    r.add_get("/api/medien/{mid}/cover", medien_cover)
    r.add_post("/api/bibliothek", aktion(lambda b: dienst.bibliothek(b.get("id"), b.get("k"))))               # 3192: Ordner/Inhalt (k aus Saga)
    r.add_post("/api/bibliothek_suche", aktion(lambda b: dienst.bibliothek_suche(b.get("id"), b.get("q"))))
    r.add_post("/api/bibliothek_spielen", aktion(lambda b: dienst.bibliothek_spielen(b.get("id"), b.get("k"), b.get("enqueue"))))
    r.add_get("/api/bibliothek/{mid}/bild", bibliothek_bild)
    r.add_get("/api/helligkeit", helligkeit)
    r.add_get("/strom/{kennung}", dienst.wiedergabe.strom)      # 3128: der Strom von Saga (zufaelliger, kurzlebiger Pfad)
    for pfad in dateien:
        r.add_get(pfad, datei)
    return app

