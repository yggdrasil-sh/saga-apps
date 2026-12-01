"""saga-raum starten: python3 -m saga_raum [--konfig /etc/saga-raum/raum.toml]"""
import argparse
import asyncio
import os
import signal
import sys

from aiohttp import web

from saga_raum import version_label
from saga_raum.dienst import Dienst
from saga_raum.geheim import Speicher
from saga_raum.konfig import STANDARD_KONFIG, Einstellungen, KonfigFehler, laden
from saga_raum.web import app_bauen

HOST = "127.0.0.1"          # nie an andere Adressen binden


def log(msg):
    print(msg, flush=True)


async def betreiben(k, ssl_kontext=None, stop=None, bereit=None):
    os.makedirs(k.zustand_dir, mode=0o700, exist_ok=True)
    speicher = Speicher(k.zustand_dir, k.geheimnisse, log=log)
    dienst = Dienst(k, speicher, Einstellungen(k.zustand_dir), "raum/" + version_label(), ssl_kontext=ssl_kontext, log=log)
    runner = web.AppRunner(app_bauen(dienst, k.port), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, HOST, k.port).start()
    log(f"saga-raum {version_label()}: Oberflaeche auf http://{HOST}:{k.port}")
    stop = stop or asyncio.Event()
    abbruch = []

    def abgebrochen():                    # Ablauf unerwartet beendet: Dienst mit Fehler beenden, systemd startet neu
        abbruch.append(True)
        stop.set()
    dienst.bei_abbruch = abgebrochen
    dienst.starten()
    if bereit is not None:
        bereit(dienst)
    try:
        await stop.wait()
    finally:
        await dienst.beenden()
        await runner.cleanup()
    return 1 if abbruch else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="saga-raum")
    ap.add_argument("--konfig", default=STANDARD_KONFIG)
    ap.add_argument("--version", action="store_true")
    a = ap.parse_args(argv)
    if a.version:
        print(version_label())
        return 0
    try:
        k = laden(a.konfig)
    except (KonfigFehler, OSError, ValueError) as ex:
        log(f"saga-raum: Konfiguration {a.konfig}: {ex}")
        return 2

    async def lauf():
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for s in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(s, stop.set)
        return await betreiben(k, stop=stop)
    return asyncio.run(lauf())


if __name__ == "__main__":
    sys.exit(main())
