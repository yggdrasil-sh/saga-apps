"""Buehne fuer die Browser-Tests (tests/browser/raum_ui.js): Server-Attrappe (HTTPS, RAUM_ATT_PORT), saga-raum mit
Oberflaeche (RAUM_UI_PORT) und eine kleine Steuerung fuer den Test (HTTP, RAUM_CTL_PORT) - alles nur auf 127.0.0.1.
Die WLAN-Andockstelle ist ein Testskript, das SSID und Passwort (stdin) in Dateien schreibt."""
import asyncio
import base64
import datetime
import os
import random
import shutil
import sys
import tempfile
import time

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HIER)))
sys.path.insert(0, os.path.dirname(HIER))

from aiohttp import web  # noqa: E402

from attrappe import Attrappe  # noqa: E402
from saga_raum import rahmen  # noqa: E402
from saga_raum.dienst import Dienst  # noqa: E402
from saga_raum.geheim import Speicher  # noqa: E402
from saga_raum.konfig import Einstellungen, Konfig  # noqa: E402
from saga_raum.web import app_bauen  # noqa: E402

ATT = int(os.environ.get("RAUM_ATT_PORT", "9024"))
UI = int(os.environ.get("RAUM_UI_PORT", "9025"))
CTL = int(os.environ.get("RAUM_CTL_PORT", "9026"))


def termine():
    tz = datetime.timezone(datetime.timedelta(hours=1))
    heute = datetime.datetime.now(tz).replace(minute=0, second=0, microsecond=0)
    t = lambda d, h: (heute + datetime.timedelta(days=d)).replace(hour=h).isoformat()  # noqa: E731
    morgen = (heute + datetime.timedelta(days=1)).date()
    return [{"titel": "Zahnarzt", "start": t(0, 23), "ende": t(0, 23), "ganztag": False},
            {"titel": "Müll rausbringen", "start": morgen.isoformat(), "ende": (morgen + datetime.timedelta(days=1)).isoformat(),
             "ganztag": True},
            {"titel": "Elternabend", "start": t(1, 19), "ende": t(1, 21), "ganztag": False},
            {"titel": "Geburtstag Oma", "start": t(3, 15), "ende": t(3, 18), "ganztag": False}]


def wav(sekunden=4.0, hz=440, rate=44100):
    """Kleiner Ton (WAV, 16 Bit mono) fuer die Wiedergabe-Tests - ohne Bibliothek."""
    import math
    import struct
    n = int(sekunden * rate)
    daten = b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * hz * i / rate))) for i in range(n))
    kopf = b"RIFF" + struct.pack("<I", 36 + len(daten)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) \
        + b"data" + struct.pack("<I", len(daten))
    return kopf + daten


def cover_png(n=240, farbe=(180, 60, 100)):
    """Kleines Test-Cover (Verlauf mit Ring) als PNG - ohne Bibliothek (zlib), nur fuer die Bilder der Tests."""
    import struct
    import zlib
    zeilen = bytearray()
    for y in range(n):
        zeilen.append(0)
        for x in range(n):
            d = ((x - n / 2) ** 2 + (y - n / 2) ** 2) ** .5
            ring = 1.0 if abs(d - n * .28) < n * .05 else 0.0
            zeilen += bytes(min(255, int(c * (.5 + .5 * y / n) + 90 * ring)) for c in farbe)

    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(bytes(zeilen))) + chunk(b"IEND", b"")


async def main():
    att = await Attrappe(ATT, poll_s=0.5).starten()
    att.bruecke = os.environ.get("RAUM_BRUECKE") == "1"          # 3128: Saga-Bruecke an (sonst wie ein aelterer Server: 404)
    att.termine = termine()
    tmp = tempfile.mkdtemp(prefix="raum-buehne-")
    skript = os.path.join(tmp, "wlan")
    with open(skript, "w") as f:
        f.write(f"#!/bin/sh\nprintf '%s' \"$1\" > {tmp}/wlan.ssid\ncat > {tmp}/wlan.pw\n")
    os.chmod(skript, 0o755)
    # Sprach-Rechner-Attrappe am Steuer-Socket: der Test schickt Ereignisse (wach, text, ...) ueber die Steuerung
    rechner = {"w": None, "cmds": []}

    async def rechner_neu(reader, writer):
        rechner["w"] = writer
        writer.write(rahmen.json_packen({"ev": "status", "helfer": True, "mikro": True, "laden": False, "wach": True,
                                         "stt": True, "stimmen": ["de"], "zustand": "lauschen"}))
        try:
            while True:
                _, b = await rahmen.lesen_async(reader)
                rechner["cmds"].append(rahmen.json_lesen(b))
        except (EOFError, OSError):
            pass
    steuer = os.path.join(tmp, "steuer.sock")
    rechner_srv = await asyncio.start_unix_server(rechner_neu, steuer)
    k = Konfig(saga_adresse="", port=UI, zustand_dir=os.path.join(tmp, "zustand"), wlan_befehl=skript, zustand_s=2,
               sprache_socket=steuer)
    os.makedirs(k.zustand_dir, mode=0o700)

    def dienst_bauen():
        d = Dienst(k, Speicher(k.zustand_dir, "datei"), Einstellungen(k.zustand_dir), "raum/9.9.9-test",
                   ssl_kontext=att.client_ssl(), rng=random.Random(3), log=lambda m: print(m, flush=True))
        d.min_poll_s = 0.2
        d.offline = (1, 3)
        d.sperre_zeiten = (1, 3)
        return d
    d = dienst_bauen()
    ui = web.AppRunner(app_bauen(d, UI), access_log=None, shutdown_timeout=1.0)
    await ui.setup()
    await web.TCPSite(ui, "127.0.0.1", UI).start()
    stop = asyncio.Event()

    async def status(request):
        return web.json_response({"ansicht": d.ansicht(), "phase": d.phase, "starts": att.zahl("koppeln/start"),
                                  "entkoppeln": att.zahl("/entkoppeln"), "oeffnen": att.zahl("/oeffnen"), "geraete": len(att.geraete),
                                  "ha_ausgeloest": att.ha_ausgeloest, "zustand_kann": att.zustand_kann[-1:],
                                  "ha_zustaende": {a["id"]: a.get("zustand") for a in att.ha_aktionen},
                                  "listen": att.listen, "medien_befehle": att.medien_befehle, "medien_befehle_daten": att.medien_befehle_daten, "ducking": att.ducking,
                                  "bib_abrufe": att.bib_abrufe, "bib_suchen": att.bib_suchen, "bib_spielen": att.bib_spielen,
                                  "bib_bilder": len(att.bib_bilder_abrufe)})

    async def einloesen(request):
        b = await request.json() if request.can_read_body else {}
        att.einloesen(**{f: b[f] for f in ("besitzer", "name", "raum") if isinstance(b.get(f), str)})   # 3077: z. B. name ""
        return web.json_response({"ok": True})

    async def erzwingen(request):
        b = await request.json()
        att.erzwingen(b["endung"], b["status"], b.get("body") or {}, dauer=bool(b.get("dauer")))
        d.jetzt_abfragen()
        return web.json_response({"ok": True})

    async def aufheben(request):
        att.aufheben()
        d.jetzt_abfragen()
        return web.json_response({"ok": True})

    async def wlan(request):
        out = {}
        for n in ("ssid", "pw"):
            p = os.path.join(tmp, "wlan." + n)
            out[n] = base64.b64encode(open(p, "rb").read()).decode() if os.path.exists(p) else None
        return web.json_response(out)

    async def rechner_ev(request):
        b = await request.json()
        if rechner["w"] is None:
            return web.json_response({"ok": False}, status=409)
        rechner["w"].write(rahmen.json_packen(b))
        return web.json_response({"ok": True})

    async def rechner_weg(request):
        if rechner["w"] is not None:
            rechner["w"].close()
            rechner["w"] = None
        return web.json_response({"ok": True})

    async def sprache_antwort(request):
        b = await request.json()
        if b.pop("eintrag", None):
            b["karten"] = [att.karte_eintrag(b.pop("eintrag_text", "Tee"))]
        att.sprache_antworten.append(b)
        return web.json_response({"ok": True})

    async def seite(request):
        # 3044: Checklisten-Seite mit Rubriken (wie der Server sie liefert: flache eintraege + gruppen)
        e = [{"id": 201, "text": "Bananen"}, {"id": 202, "text": "Baguette"}, {"id": 203, "text": "Joghurt"}]
        att.listen.append({"id": 21, "art": "seite", "titel": "Einkaufszettel", "icon": "", "bearbeiten": True, "mehr": False,
                           "eintraege": e, "gruppen": [{"titel": "Obst & Gemüse", "eintraege": [e[0]]},
                                                       {"titel": "Backwaren", "eintraege": [e[1]]},
                                                       {"titel": "Kühlregal", "eintraege": [e[2]]}]})
        # 3044 (Nachtrag): abgehakte Punkte mit Restzeit (Standard: einer in "Backwaren"), Rubrikfolge wie auf der Seite
        att.listen[-1]["erledigt"] = [{"id": 204, "text": "Mehl", "rubrik": "Backwaren", "rest_s": 3000},
                                      {"id": 205, "text": "Zitronen", "rubrik": "Obst & Gemüse", "rest_s": 1800}]
        att.listen[-1]["rubriken_folge"] = ["Obst & Gemüse", "Backwaren", "Kühlregal"]
        d.jetzt_abfragen()
        return web.json_response({"ok": True})

    async def listen(request):
        att.listen = (await request.json())["listen"]          # 3193: z. B. eine lange Einkaufsliste mit Rubriken
        d.jetzt_abfragen()
        return web.json_response({"ok": True})

    async def erledigt_setzen(request):
        jetzt = time.time()           # rest_s -> fester Zeitpunkt, die Attrappe rechnet bei jeder Abfrage die Restzeit neu
        att.listen[-1]["erledigt"] = [dict({k: v for k, v in e.items() if k != "rest_s"}, ende=jetzt + e["rest_s"])
                                      for e in (await request.json()).get("erledigt", [])]
        d.jetzt_abfragen()
        return web.json_response({"ok": True})

    async def zustand_extra(request):
        att.zustand_extra = await request.json()          # 3018: z. B. {"sprache": "th"}
        d.jetzt_abfragen()
        return web.json_response({"ok": True})

    async def ha(request):
        # 3082: Home Assistant wie Saga ab 2962 (nur mit ?kann=ha): aktionen, anzeigen, warten (s je Knopf)
        b = await request.json()
        att.ha_aktionen = b.get("aktionen", att.ha_aktionen)
        att.ha_anzeigen = b.get("anzeigen", att.ha_anzeigen)
        att.ha_warten = float(b.get("warten", 0))
        att.ha_gegen = b.get("gegen", att.ha_gegen)
        att.ha_erwartet = b.get("erwartet", att.ha_erwartet)      # 3086: zustand_erwartet der Antwort je id
        att.ha_schaltet = b.get("schaltet", att.ha_schaltet)      # 3086: Zustand, den "HA" nach dem Knopf meldet ...
        att.ha_schaltet_s = float(b.get("schaltet_s", att.ha_schaltet_s))   # ... erst nach so vielen Sekunden
        d.jetzt_abfragen()
        return web.json_response({"ok": True})

    async def medien(request):
        # 3051: Player wie Saga ab 3051 (nur mit ?kann=...medien): "medien" je Player, "covers" {id: [r, g, b]} (PNG), "ducking"
        b = await request.json()
        att.medien = b.get("medien", att.medien)
        for i, f in (b.get("covers") or {}).items():
            att.medien_covers[i] = ("image/png", cover_png(farbe=tuple(f)))
        if "ducking" in b:
            att.zustand_extra["ducking"] = b["ducking"]
        d.jetzt_abfragen()
        return web.json_response({"ok": True})

    async def bib(request):
        # 3192: Bibliothek wie Saga: "an" (False = aelterer Server ohne die Endpunkte), "bauen" {albums, titel, ...}, "fehler" {liste|spielen|bild: [status, code]},
        # "warten" (Sekunden je Liste), "leeren" (Abrufe der Attrappe zuruecksetzen)
        b = await request.json()
        if b.get("an") is False:
            att.bib = None
        if "bauen" in b:
            att.bib_bauen(**{k: v for k, v in b["bauen"].items() if k in ("albums", "titel", "kuenstler", "playlists", "mit_ordner")})
        for k, v in (b.get("fehler") or {}).items():
            att.bib_fehler[k] = tuple(v)
        if "warten" in b:
            att.bib_warten = float(b["warten"])
        if b.get("leeren"):
            for l in (att.bib_abrufe, att.bib_suchen, att.bib_spielen, att.bib_bilder_abrufe):
                l.clear()
        return web.json_response({"ok": True, "abrufe": att.bib_abrufe, "suchen": att.bib_suchen, "spielen": att.bib_spielen,
                                  "bilder": len(att.bib_bilder_abrufe)})

    async def bruecke(request):
        # 3128: Saga-Bruecke: "an" (False = aelterer Server), "deckel", "strom" {sid, sekunden} (WAV mit bekannter Laenge) und
        # "befehl" {art, ...} wie ihn die HA-Integration ueber Saga schickt
        b = await request.json()
        if "an" in b:
            att.bruecke = bool(b["an"])
        if "deckel" in b:
            att.br_deckel = b["deckel"]
        if "strom" in b:
            att.br_strom(b["strom"]["sid"], wav(float(b["strom"].get("sekunden", 4))), typ="audio/wav")
        if "befehl" in b:
            bf = dict(b["befehl"])
            att.br_befehl(bf.pop("art"), **bf)
        return web.json_response({"ok": True})

    async def bruecke_stand(request):
        w = d.wiedergabe
        return web.json_response({"meldungen": att.br_meldungen[-30:], "gen": w.gen, "soll": w.soll, "basis": w.basis, "deckel": w.deckel,
                                  "faktor": w.faktor, "fehler": w.fehler, "sid_da": bool(w.sid), "ui": w.ui, "polls": len(att.br_polls),
                                  "strom_aufrufe": len(att.br_strom_aufrufe),
                                  "strom_ranges": [a[1] for a in att.br_strom_aufrufe], "ereignisse": w.ereignisse})

    async def duck(request):
        d.sprachkette._lokal_duck((await request.json()).get("an") is True)
        return web.json_response({"ok": True})

    ws_version = [None]

    def version_umleiten(d):
        schnappschuss = d.schnappschuss

        def schnappschuss_test():
            s = schnappschuss()
            if ws_version[0]:
                s["version"] = ws_version[0]
            return s
        d.schnappschuss = schnappschuss_test
    version_umleiten(d)

    async def neustart(request):
        # 3193: Neustart von saga-raum nachstellen - Dienst und Oberflaeche beenden, mit demselben Zustandsordner (Token,
        # einstellungen.json) neu starten. Die Seite verbindet sich danach selbst wieder (WebSocket).
        nonlocal d, ui
        await d.beenden()
        await ui.cleanup()
        rechner["cmds"].append({"cmd": "_neustart"})
        d = dienst_bauen()
        version_umleiten(d)
        ui = web.AppRunner(app_bauen(d, UI), access_log=None, shutdown_timeout=1.0)
        await ui.setup()
        await web.TCPSite(ui, "127.0.0.1", UI).start()
        d.starten()
        return web.json_response({"ok": True})

    async def schreibfehler(request):
        # 3227: einstellungen.json nicht schreibbar machen - ein Ordner an der Stelle der Zwischendatei laesst os.open scheitern
        # (auch fuer root, ohne den Dienst zu veraendern); {an: false} raeumt ihn wieder weg
        b = await request.json()
        neu = os.path.join(k.zustand_dir, "einstellungen.json.neu")
        if b.get("an"):
            os.makedirs(neu, exist_ok=True)
        elif os.path.isdir(neu):
            os.rmdir(neu)
        return web.json_response({"ok": True})

    async def version(request):
        # 3086: Update des Dienstes nachstellen (neue Version im Zustand und in der ausgelieferten index.html); "ws" meldet
        # im Zustand eine andere Version als die ausgelieferte Seite (Dienst liefert noch die alte Seite)
        b = await request.json()
        d.version = b["version"]
        ws_version[0] = b.get("ws")
        d.melden()
        return web.json_response({"ok": True})

    async def rechner_cmds(request):
        return web.json_response(rechner["cmds"])

    async def ende(request):
        stop.set()
        return web.json_response({"ok": True})

    app = web.Application()
    app.router.add_get("/status", status)
    app.router.add_post("/einloesen", einloesen)
    app.router.add_post("/erzwingen", erzwingen)
    app.router.add_post("/aufheben", aufheben)
    app.router.add_get("/wlan", wlan)
    app.router.add_post("/ende", ende)
    app.router.add_post("/rechner_ev", rechner_ev)
    app.router.add_post("/rechner_weg", rechner_weg)
    app.router.add_post("/sprache_antwort", sprache_antwort)
    app.router.add_get("/rechner_cmds", rechner_cmds)
    app.router.add_post("/zustand_extra", zustand_extra)
    app.router.add_post("/seite", seite)
    app.router.add_post("/erledigt", erledigt_setzen)
    app.router.add_post("/ha", ha)
    app.router.add_post("/medien", medien)
    app.router.add_post("/bib", bib)
    app.router.add_post("/version", version)
    app.router.add_post("/bruecke", bruecke)
    app.router.add_get("/bruecke_stand", bruecke_stand)
    app.router.add_post("/duck", duck)
    app.router.add_post("/neustart", neustart)
    app.router.add_post("/schreibfehler", schreibfehler)
    app.router.add_post("/listen", listen)
    ctl = web.AppRunner(app, access_log=None)
    await ctl.setup()
    await web.TCPSite(ctl, "127.0.0.1", CTL).start()
    d.starten()
    print(f"buehne bereit: ui {UI}, attrappe {ATT}, steuerung {CTL}", flush=True)
    try:
        await asyncio.wait_for(stop.wait(), timeout=900)
    except asyncio.TimeoutError:
        pass
    await d.beenden()
    await ui.cleanup()
    await ctl.cleanup()
    await att.stoppen()
    rechner_srv.close()
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    asyncio.run(main())
