"""Tests fuer saga-raum gegen die Server-Attrappe (tests/attrappe.py). Ports nur 9021-9029 auf 127.0.0.1."""
import asyncio
import contextlib
import json
import os
import random
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

import aiohttp
import pytest
from aiohttp import web

from attrappe import Attrappe
from saga_raum import __main__ as hauptprogramm
from saga_raum import geheim, siegel
from saga_raum.backoff import Backoff
from saga_raum.dienst import SPERRE_DECKEL_S, TEXT_MAX, Dienst, zustand_bereinigen
from saga_raum.konfig import Einstellungen, Konfig, KonfigFehler, adresse_pruefen
from saga_raum.saga_api import Offline, SagaClient
from saga_raum.web import app_bauen

_P = int(os.environ.get("RAUM_TEST_PORT", "9021"))       # 3082: eigener Bereich je Lauf (Standard 9021-9023)
P_UI, P_ATT, P_FREMD = _P, _P + 1, _P + 2
UI = f"http://127.0.0.1:{P_UI}"


def run(coro):
    return asyncio.run(asyncio.wait_for(coro, 60))


async def warte_bis(fn, timeout=10.0, was="Bedingung"):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        if fn():
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"{was} nicht erreicht")


@contextlib.asynccontextmanager
async def umgebung(ui=False, wlan_befehl="", adresse=True, speicher_art="datei"):
    att = await Attrappe(P_ATT).starten()
    tmp = tempfile.mkdtemp(prefix="raum-test-")
    logs = []
    k = Konfig(saga_adresse=att.adresse if adresse else "", port=P_UI, zustand_dir=tmp, wlan_befehl=wlan_befehl)
    sp = geheim.Speicher(tmp, speicher_art, log=logs.append)
    d = Dienst(k, sp, Einstellungen(tmp), "raum/9.9.9-test", ssl_kontext=att.client_ssl(), log=logs.append,
               rng=random.Random(7))
    d.min_poll_s = 0.01
    d.zustand_s = 0.2
    d.offline = (0.05, 0.2)
    d.sperre_zeiten = (0.05, 0.4)
    runner = None
    if ui:
        runner = web.AppRunner(app_bauen(d, P_UI), access_log=None)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", P_UI).start()
    try:
        yield att, d, sp, tmp, logs
    finally:
        await d.beenden()
        if runner:
            await runner.cleanup()
        await att.stoppen()
        shutil.rmtree(tmp, ignore_errors=True)


def vorkoppeln(att, sp):
    """Geraet direkt anlegen (Betrieb ohne Kopplungs-Ablauf)."""
    tok = "sgr_" + "A" * 43
    att.geraete[tok] = {"id": 1, "gemeldet": True, "name": "Küchendisplay", "raum": "Küche", "besitzer": "Beispiel Person",
                        "app_version": None, "hallo": 0}
    sp.schreiben(geheim.TOKEN, tok)
    return tok


async def koppeln(att, d):
    d.starten()
    await warte_bis(lambda: att.zahl("koppeln/status") >= 2 and d.kopplung and d.kopplung.get("status") == "wartet",
                    was="wartet")
    att.einloesen()
    await warte_bis(lambda: d.ansicht() == "gekoppelt", was="gekoppelt")


# --- Symbole -------------------------------------------------------------------------------------------------------
def test_symbole_testvektor():
    pub = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
    import hashlib
    assert hashlib.sha256(siegel.SYM_PREFIX + pub + b"K7Q4MX").hexdigest() == \
        "3a10f372b4339e316525957dfae626c969aded5942337198108d685723515d75"
    assert siegel.symbole(pub, "K7Q4MX") == ["terminal", "krone", "welle", "schild"]
    assert siegel.anzeige("K7Q4MX") == "K7Q-4MX"
    assert len(siegel.MOTIV_IDS) == 36 == len(set(siegel.MOTIV_IDS))
    ui = os.path.join(os.path.dirname(siegel.__file__), "ui", "siegel")
    assert sorted(f[:-4] for f in os.listdir(ui)) == sorted(siegel.MOTIV_IDS)
    with pytest.raises(ValueError):
        siegel.symbole(pub, "K7Q-4M")          # Bindestrich gehoert nur in die Anzeige


def test_symbole_aus_eigenem_schluessel_nicht_vom_server():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            d.starten()
            await warte_bis(lambda: d.kopplung and d.kopplung.get("status") == "wartet")
            k = att.letzte_kopplung()
            eigen = d._schluessel().public_key().public_bytes_raw()
            assert k["pub"] == eigen
            ids = [s["id"] for s in d.kopplung["symbole"]]
            assert ids == siegel.symbole(eigen, k["code"])
            assert ids != ["yggdrasil", "rabe", "horn", "rune"]          # Koeder der Attrappe nicht uebernommen
            assert d.kopplung["code_anzeige"] == k["code"][:3] + "-" + k["code"][3:]
            assert d.qr_svg.startswith("<svg") and "<script" not in d.qr_svg
    run(t())


def test_qr_link_nur_zur_konfigurierten_adresse():
    """Entscheidung 02.12.: Der QR-Link zeigt immer auf die konfigurierte Saga-Adresse, nie auf einen fremden Host aus
    dem Server-Link (BASE_URL). Abweichung -> Hinweis im Log ohne Link und Code."""
    from saga_raum.dienst import _link_passt
    a = "https://saga.example:8443/sub"
    assert _link_passt("https://saga.example:8443/sub/raum/koppeln?c=K7Q4MX", a, "K7Q4MX")
    assert _link_passt("HTTPS://SAGA.example:8443/sub/raum/koppeln?c=K7Q4MX", a, "K7Q4MX")
    assert _link_passt("https://saga.example/raum/koppeln?c=K7Q4MX", "https://saga.example", "K7Q4MX")
    assert _link_passt("https://saga.example:443/raum/koppeln?c=K7Q4MX", "https://saga.example", "K7Q4MX")
    for falsch in ("https://boese.example:8443/sub/raum/koppeln?c=K7Q4MX",          # fremder Host
                   "https://saga.example:8443.boese.example/sub/raum/koppeln?c=K7Q4MX",
                   "https://saga.example:9443/sub/raum/koppeln?c=K7Q4MX",            # anderer Port
                   "https://saga.example:8443/raum/koppeln?c=K7Q4MX",                # anderer Pfad
                   "https://saga.example:8443/sub/x/raum/koppeln?c=K7Q4MX",
                   "http://saga.example:8443/sub/raum/koppeln?c=K7Q4MX",             # kein https
                   "https://nutzer@saga.example:8443/sub/raum/koppeln?c=K7Q4MX",
                   "https://saga.example:8443/sub/raum/koppeln?c=AAAAAA",            # anderer Code
                   "https://saga.example:8443/sub/raum/koppeln?c=K7Q4MX&x=1",
                   "https://saga.example:8443/sub/raum/koppeln?c=K7Q4MX#boese.example",
                   "https://saga.example:8443/sub/raum/koppeln?c=K7Q4MX ", "https://[::1/raum/koppeln?c=K7Q4MX",
                   "", 42, ["x"]):
        assert not _link_passt(falsch, a, "K7Q4MX"), falsch

    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            att.link_vorlage = "https://boese.example/raum/koppeln?c={code}"
            d.starten()
            await warte_bis(lambda: d.kopplung and d.kopplung.get("status") == "wartet")
            code = att.letzte_kopplung()["code"]
            assert d.kopplung["link"] == f"{att.adresse}/raum/koppeln?c={code}"
            assert "boese" not in d.qr_svg
            hinweis = [z for z in logs if "Kopplungs-Link" in z]
            assert hinweis and all(code not in z and "boese" not in z for z in hinweis)
            assert all("Saga-Adresse des Displays" in z and "BASE_URL" in z for z in hinweis)
        async with umgebung() as (att, d, sp, tmp, logs):             # passender Link: kein Hinweis
            d.starten()
            await warte_bis(lambda: d.kopplung and d.kopplung.get("status") == "wartet")
            assert d.kopplung["link"] == f"{att.adresse}/raum/koppeln?c={att.letzte_kopplung()['code']}"
            assert not [z for z in logs if "Kopplungs-Link" in z]
    run(t())


# --- Kopplung ------------------------------------------------------------------------------------------------------
def test_kopplung_start_wartet_gekoppelt_hallo():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await koppeln(att, d)
            tok = att.token_aktuell()
            assert sp.lesen(geheim.TOKEN).decode() == tok
            assert att.geraete[tok]["hallo"] == 1
            assert att.geraete[tok]["app_version"] == "raum/9.9.9-test"
            assert d.konto["besitzer_name"] == "Beispiel Person"
            hallo = [a for a in att.aufrufe if a[1].endswith("/hallo")]
            assert hallo[0][2] == "Bearer " + tok
            # start/status ohne Anmeldung (kein Token unterwegs)
            assert all(a[2] == "" for a in att.aufrufe if "/koppeln/" in a[1])
            # gezaehlt wird beim Empfang in der Attrappe; d.zustand steht erst nach der Antwort (weiter() gibt nicht ab)
            await warte_bis(lambda: att.zahl("/zustand") >= 1 and d.zustand is not None)
            assert d.ansicht() == "gekoppelt"                     # Bestaetigung bleibt bis "Weiter"
            await d.weiter()
            assert d.ansicht() == "ruhe"
            assert d.zustand["listen"][0]["titel"] == "Einkauf"
    run(t())


def test_abgelehnte_signatur_einmal_wiederholen():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            d.starten()
            await warte_bis(lambda: att.zahl("koppeln/status") >= 1)
            att.lehne_ab = 1
            await warte_bis(lambda: att.lehne_ab == 0)
            att.einloesen()
            await warte_bis(lambda: d.ansicht() == "gekoppelt")
            assert att.zahl("koppeln/start") == 1                # einmal wiederholt, nicht neu gestartet
    run(t())


def test_zweimal_abgelehnt_startet_neu():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            d.starten()
            await warte_bis(lambda: att.zahl("koppeln/status") >= 1)
            att.lehne_ab = 2
            await warte_bis(lambda: att.zahl("koppeln/start") == 2, was="Neustart")
            att.einloesen()
            await warte_bis(lambda: d.ansicht() == "gekoppelt")
    run(t())


def test_verlorene_abhol_antwort_neues_token():
    """Verworfene "gekoppelt"-Antwort: zweite Abfrage -> neues Token -> uebernommen -> sofort hallo, danach kein status."""
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            d.starten()
            await warte_bis(lambda: att.zahl("koppeln/status") >= 1)
            att.verlieren.add("koppeln/status")
            att.einloesen()
            await warte_bis(lambda: d.ansicht() == "gekoppelt", was="gekoppelt nach Verlust")
            assert len(att.ausgegeben) == 2, att.ausgegeben
            t1, t2 = att.ausgegeben
            assert t1 != t2
            assert sp.lesen(geheim.TOKEN).decode() == t2           # neues Token uebernommen
            assert t1 not in att.geraete and t2 in att.geraete    # das alte gilt nicht mehr
            assert att.geraete[t2]["hallo"] == 1
            assert att.zahl("koppeln/start") == 1
            # Reihenfolge: das zweite (erfolgreiche) status ist die letzte Status-Abfrage, direkt danach hallo mit t2
            pfade = [a[1] for a in att.aufrufe]
            letzte_status = max(i for i, p in enumerate(pfade) if p.endswith("koppeln/status"))
            assert pfade[letzte_status + 1].endswith("/hallo") and att.aufrufe[letzte_status + 1][2] == "Bearer " + t2
            n = att.zahl("koppeln/status")
            await asyncio.sleep(0.3)                               # weit mehr als poll_s (0.05 s)
            assert att.zahl("koppeln/status") == n                 # nach gespeichertem Token keine Abfrage mehr
    run(t())


def test_jedes_gekoppelt_ersetzt_token_und_abfragen_seriell():
    """Zwei verworfene Antworten nacheinander: jedes gelieferte Token ersetzt das vorige; nie zwei status gleichzeitig."""
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            gleichzeitig = {"jetzt": 0, "max": 0}
            alt = att.h_status

            async def gezaehlt(request):
                gleichzeitig["jetzt"] += 1
                gleichzeitig["max"] = max(gleichzeitig["max"], gleichzeitig["jetzt"])
                try:
                    await asyncio.sleep(0.02)
                    return await alt(request)
                finally:
                    gleichzeitig["jetzt"] -= 1
            att.h_status = gezaehlt
            await att.stoppen()
            await att.starten()
            d.starten()
            await warte_bis(lambda: att.zahl("koppeln/status") >= 1)
            att.verliere_gekoppelt = 2                            # erste UND zweite "gekoppelt"-Antwort gehen verloren
            att.einloesen()
            await warte_bis(lambda: d.ansicht() == "gekoppelt", was="gekoppelt")
            assert len(att.ausgegeben) == 3
            assert sp.lesen(geheim.TOKEN).decode() == att.ausgegeben[2]
            assert list(att.geraete) == [att.ausgegeben[2]] and att.geraete[att.ausgegeben[2]]["hallo"] == 1
            assert gleichzeitig["max"] == 1
    run(t())


def test_erstes_hallo_entkoppelt_koppelt_neu_ohne_status():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            d.starten()
            await warte_bis(lambda: att.zahl("koppeln/status") >= 1)
            att.erzwingen("/hallo", 401, {"code": "raum_entkoppelt"})
            att.einloesen()
            await warte_bis(lambda: att.zahl("koppeln/start") == 2, was="neue Kopplung")
            alte_pid = list(att.koppl)[0]
            assert len(att.ausgegeben) == 1                        # kein weiteres status der alten Sitzung
            assert all(a[3].get("pid") != alte_pid for a in att.aufrufe
                       if a[1].endswith("koppeln/status") and a[4] > [x for x in att.aufrufe if x[1].endswith("/hallo")][0][4])
            assert sp.lesen(geheim.TOKEN) is None
            assert "neu koppeln" in d.hinweis
    run(t())


def test_abgeholt_ohne_rotation_startet_neu():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            d.starten()
            await warte_bis(lambda: att.zahl("koppeln/status") >= 1)
            att.erzwingen("koppeln/status", 200, {"status": "abgeholt", "challenge": "x" * 10})
            await warte_bis(lambda: att.zahl("koppeln/start") == 2)
            assert sp.lesen(geheim.TOKEN) is None
    run(t())


# --- Fehlercodes im Betrieb ----------------------------------------------------------------------------------------
def test_nur_entkoppelt_loescht_token():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            tok = vorkoppeln(att, sp)
            d.starten()
            await warte_bis(lambda: d.ansicht() == "ruhe")
            att.erzwingen("/zustand", 401, {"code": "raum_entkoppelt"})
            await warte_bis(lambda: d.phase == "koppeln", was="neue Kopplung")
            assert sp.lesen(geheim.TOKEN) is None and not sp.vorhanden(geheim.TOKEN)
            assert tok in att.geraete                               # nur lokal geloescht
            assert d.kopplung is not None
    run(t())


@pytest.mark.parametrize("status,body,code", [
    (403, {"code": "raum_gesperrt"}, "raum_gesperrt"),
    (403, {"code": "raum_konto_gesperrt"}, "raum_konto_gesperrt"),
    (403, {"code": "raum_nicht_erlaubt"}, "raum_nicht_erlaubt"),
    (401, {"code": "raum_anmeldung_fehlt"}, "anmeldung"),
    (401, {}, "anmeldung"),                                         # unbekanntes 401 (fremder Proxy)
    (401, {"code": "proxy_sagt_nein"}, "anmeldung"),
])
def test_sperre_und_unbekanntes_401_behalten_token(status, body, code):
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            tok = vorkoppeln(att, sp)
            d.starten()
            await warte_bis(lambda: d.ansicht() == "ruhe")
            att.erzwingen("/zustand", status, body, dauer=True)
            await warte_bis(lambda: d.ansicht() == "gesperrt")
            n = att.zahl("/zustand")
            await warte_bis(lambda: att.zahl("/zustand") >= n + 2, was="erneute Pruefung")
            assert d.sperre["code"] == code
            assert sp.lesen(geheim.TOKEN).decode() == tok
            assert d.phase == "betrieb"
            att.aufheben()
            await warte_bis(lambda: d.ansicht() == "ruhe", was="wieder frei")
            assert sp.lesen(geheim.TOKEN).decode() == tok
    run(t())


def test_backoff_waechst_mit_zufall():
    b = Backoff(30, 600, rng=random.Random(1))
    werte = [b.naechste() for _ in range(12)]
    grenzen = [min(600, 30 * 2 ** n) for n in range(12)]
    for w, g in zip(werte, grenzen):
        assert g / 2 <= w <= g
    assert werte[3] > werte[0] and max(werte) <= 600 and werte[-1] >= 300
    b2 = Backoff(30, 600, rng=random.Random(2))
    assert [b2.naechste() for _ in range(12)] != werte              # Zufallsanteil
    b.zuruecksetzen()
    assert b.naechste() <= 30
    assert SPERRE_DECKEL_S == 600


def test_sperre_abstaende_wachsen():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            d.starten()
            await warte_bis(lambda: d.ansicht() == "ruhe")
            att.erzwingen("/zustand", 403, {"code": "raum_gesperrt"}, dauer=True)
            n0 = att.zahl("/zustand")
            await warte_bis(lambda: att.zahl("/zustand") >= n0 + 6, timeout=15)
            zeiten = [a[4] for a in att.aufrufe if a[1].endswith("/zustand")][n0:]
            abst = [b - a for a, b in zip(zeiten, zeiten[1:])]
            assert abst[3] > abst[0], abst
            assert all(x <= 0.4 + 0.15 for x in abst), abst                # Deckel (0.4 s im Test) plus Laufzeit
    run(t())


def test_offline_zeigt_offline_und_kommt_zurueck():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            tok = vorkoppeln(att, sp)
            d.starten()
            await warte_bis(lambda: d.ansicht() == "ruhe")
            att.erzwingen("/zustand", 503, {}, dauer=True)
            await warte_bis(lambda: d.ansicht() == "offline")
            assert d.offline_info["naechste"] > time.time() - 1
            att.aufheben()
            await warte_bis(lambda: d.ansicht() == "ruhe")
            assert sp.lesen(geheim.TOKEN).decode() == tok
    run(t())


# --- Geheimnisse ---------------------------------------------------------------------------------------------------
def test_token_und_schluessel_dateien_0600():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            await koppeln(att, d)
            for name in ("token.geheim", "schluessel.geheim"):
                m = stat.S_IMODE(os.stat(os.path.join(tmp, name)).st_mode)
                assert m == 0o600, (name, oct(m))
            assert stat.S_IMODE(os.stat(tmp).st_mode) == 0o700 or os.stat(tmp).st_mode & 0o077 == 0
            assert not any(".neu" in f for f in os.listdir(tmp))
            text = "\n".join(logs)
            assert "sgr_" not in text and att.token_aktuell() not in text
    run(t())


FAKE_CREDS = r"""#!/bin/sh
# Attrappe von systemd-creds: --user --name=N encrypt|decrypt - -
[ "$1" = "--user" ] || exit 9
NAME=${2#--name=}
case "$3" in
  encrypt) printf 'ENC:%s:' "$NAME"; base64 -w0 ;;
  decrypt) IN=$(cat); case "$IN" in "ENC:$NAME:"*) printf '%s' "${IN#ENC:$NAME:}" | base64 -d ;; *) exit 1 ;; esac ;;
  *) exit 2 ;;
esac
"""


def test_systemd_creds_speicher_mit_attrappe():
    tmp = tempfile.mkdtemp(prefix="raum-creds-")
    try:
        fake = os.path.join(tmp, "systemd-creds")
        with open(fake, "w") as f:
            f.write(FAKE_CREDS)
        os.chmod(fake, 0o755)
        ordner = os.path.join(tmp, "zustand")
        sp = geheim.Speicher(ordner, "auto", creds_bin=fake, log=lambda m: None)
        assert sp.art == "systemd-creds"
        sp.schreiben(geheim.TOKEN, "sgr_" + "b" * 43)
        p = os.path.join(ordner, "token.cred")
        assert stat.S_IMODE(os.stat(p).st_mode) == 0o600
        with open(p, "rb") as f:
            assert b"sgr_" not in f.read()
        assert sp.lesen(geheim.TOKEN) == ("sgr_" + "b" * 43).encode()
        # an den Namen gebunden: als Schluessel umbenannt -> nicht lesbar
        shutil.copy(p, os.path.join(ordner, "schluessel.cred"))
        assert sp.lesen(geheim.SCHLUESSEL) is None
        sp.loeschen(geheim.TOKEN)
        assert sp.lesen(geheim.TOKEN) is None
        # Wechsel: vorhandene Datei aus "datei" wird gelesen und beim Schreiben ersetzt
        alt = geheim.Speicher(ordner, "datei", log=lambda m: None)
        alt.schreiben(geheim.TOKEN, "sgr_" + "c" * 43)
        assert sp.lesen(geheim.TOKEN) == ("sgr_" + "c" * 43).encode()
        sp.schreiben(geheim.TOKEN, "sgr_" + "d" * 43)
        assert not os.path.exists(os.path.join(ordner, "token.geheim"))
        # ohne systemd-creds: Datei
        assert geheim.Speicher(os.path.join(tmp, "z2"), "auto", creds_bin=os.path.join(tmp, "fehlt"), log=lambda m: None).art == "datei"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_echtes_systemd_creds_falls_vorhanden():
    if not shutil.which("systemd-creds"):
        pytest.skip("systemd-creds fehlt")
    tmp = tempfile.mkdtemp(prefix="raum-creds-echt-")
    try:
        sp = geheim.Speicher(tmp, "auto", log=lambda m: None)
        if sp.art != "systemd-creds":
            pytest.skip("systemd-creds --user hier nicht nutzbar")
        sp.schreiben(geheim.TOKEN, "sgr_" + "e" * 43)
        assert sp.lesen(geheim.TOKEN) == ("sgr_" + "e" * 43).encode()
        assert stat.S_IMODE(os.stat(os.path.join(tmp, "token.cred")).st_mode) == 0o600
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# --- Nur die konfigurierte Saga-Adresse ----------------------------------------------------------------------------
def test_adresse_pruefen():
    assert adresse_pruefen("saga.example.org") == "https://saga.example.org"
    assert adresse_pruefen(" https://Saga.Example.org:443/ ") == "https://saga.example.org"
    assert adresse_pruefen("https://saga.example.org:8443/saga/") == "https://saga.example.org:8443/saga"
    for schlecht in ("http://saga.example.org", "https://user:pw@saga.example.org", "https://saga.example.org/?x=1",
                     "https://saga.example.org/#a", "ftp://saga.example.org", "", "https://", "saga example.org",
                     "https://saga.example.org:99999", "https://sa_ga.example.org", "javascript:alert(1)"):
        with pytest.raises(KonfigFehler):
            adresse_pruefen(schlecht)


def test_client_nur_raum_api_und_keine_weiterleitung():
    async def t():
        att = await Attrappe(P_ATT).starten()
        fremd_hits = []

        async def fremd(request):
            fremd_hits.append(request.path)
            return web.json_response({"zeit": 1})
        app = web.Application()
        app.router.add_route("*", "/{x:.*}", fremd)
        fr = web.AppRunner(app, access_log=None)
        await fr.setup()
        import ssl
        ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        ctx.load_cert_chain(att.cert, att.key)
        await web.TCPSite(fr, "127.0.0.1", P_FREMD, ssl_context=ctx).start()
        c = SagaClient(att.adresse, "raum/test", ssl_kontext=att.client_ssl())
        try:
            for p in ("/api/settings/raum", "/api/raum/v1/../settings", "/api/raum/v1//x", "https://x/api/raum/v1/"):
                with pytest.raises(ValueError):
                    c.url(p)
            with pytest.raises(ValueError):
                SagaClient("http://127.0.0.1:1", "x")
            tok = vorkoppeln(att, geheim.Speicher(tempfile.mkdtemp(), "datei", log=lambda m: None))
            for st in (301, 302, 307, 308):
                att.erzwingen("/zustand", st, {}, {"Location": f"https://127.0.0.1:{P_FREMD}/api/raum/v1/zustand"})
                with pytest.raises(Offline):
                    await c.zustand(tok)
            assert fremd_hits == []
            os.environ["HTTPS_PROXY"] = f"https://127.0.0.1:{P_FREMD}"           # Umgebung wird ignoriert
            try:
                d = await c.zustand(tok)
            finally:
                del os.environ["HTTPS_PROXY"]
            assert d["zeitzone"] == "Europe/Berlin" and fremd_hits == []
            # ohne passende Zertifikatskette (System-Speicher kennt die Attrappe nicht) -> offline, nicht unsicher
            c2 = SagaClient(att.adresse, "raum/test")
            with pytest.raises(Offline):
                await c2.zustand(tok)
            await c2.schliessen()
        finally:
            await c.schliessen()
            await fr.cleanup()
            await att.stoppen()
    run(t())


# --- Lokale Schnittstelle ------------------------------------------------------------------------------------------
def test_lokale_schnittstelle_host_und_origin():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            d.starten()
            await warte_bis(lambda: d.ansicht() == "ruhe")
            gut = {"Origin": UI, "Content-Type": "application/json"}
            async with aiohttp.ClientSession(auto_decompress=True) as s:
                async with s.get(UI + "/") as r:
                    assert r.status == 200
                    assert "default-src 'none'" in r.headers["Content-Security-Policy"]
                    assert "Access-Control-Allow-Origin" not in r.headers
                    assert r.headers["X-Frame-Options"] == "DENY"
                async with s.get(UI + "/", headers={"Host": f"localhost:{P_UI}"}) as r:
                    assert r.status == 200
                for host in ("evil.example", f"evil.example:{P_UI}", "127.0.0.1", f"127.0.0.1:{P_UI}.evil.example",
                             f"[::1]:{P_UI}", f"127.0.0.2:{P_UI}"):
                    async with s.get(UI + "/", headers={"Host": host}) as r:
                        assert r.status == 421, host
                    async with s.post(UI + "/api/weiter", data="{}", headers=dict(gut, Host=host)) as r:
                        assert r.status == 421, host
                async with s.post(UI + "/api/weiter", data="{}", headers={"Content-Type": "application/json"}) as r:
                    assert r.status == 403                                  # ohne Origin
                for o in ("http://evil.example", "null", f"http://127.0.0.1:{P_UI + 1}", f"https://127.0.0.1:{P_UI}"):
                    async with s.post(UI + "/api/weiter", data="{}", headers=dict(gut, Origin=o)) as r:
                        assert r.status == 403, o
                        assert "Access-Control-Allow-Origin" not in r.headers
                async with s.post(UI + "/api/weiter", data="{}", headers=dict(gut, **{"Content-Type": "text/plain"})) as r:
                    assert r.status == 415
                async with s.request("OPTIONS", UI + "/api/weiter", headers={"Origin": "http://evil.example",
                                                                             "Access-Control-Request-Method": "POST"}) as r:
                    assert "Access-Control-Allow-Origin" not in r.headers
                async with s.post(UI + "/api/weiter", data="{}", headers=gut) as r:
                    assert r.status == 200
                async with s.post(UI + "/api/weiter", data="{}", headers=dict(gut, Origin=f"http://localhost:{P_UI}")) as r:
                    assert r.status == 200
                with pytest.raises(aiohttp.WSServerHandshakeError):
                    await s.ws_connect(UI + "/ws", origin="http://evil.example")
                with pytest.raises(aiohttp.WSServerHandshakeError):
                    await s.ws_connect(UI + "/ws")
                ws = await s.ws_connect(UI + "/ws", origin=UI)
                msg = await ws.receive(timeout=5)
                snap = json.loads(msg.data)
                assert snap["ansicht"] == "ruhe"
                assert "sgr_" not in msg.data and "token" not in msg.data.lower()
                await ws.close()
                async with s.get(UI + "/../dienst.py") as r:
                    assert r.status == 404
                async with s.get(UI + "/siegel/krone.svg") as r:
                    assert r.status == 200 and r.content_type == "image/svg+xml"
            assert hauptprogramm.HOST == "127.0.0.1"
    run(t())


def test_das_bin_ich_nicht_trennt_und_loescht():
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            await koppeln(att, d)
            tok = att.token_aktuell()
            starts = att.zahl("koppeln/start")
            async with aiohttp.ClientSession() as s:
                async with s.post(UI + "/api/trennen", data="{}", headers={"Origin": UI, "Content-Type": "application/json"}) as r:
                    assert r.status == 200
                    assert (await r.json())["am_server"] is True
            ent = [a for a in att.aufrufe if a[1].endswith("/entkoppeln")]
            assert len(ent) == 1 and ent[0][2] == "Bearer " + tok
            assert tok not in att.geraete
            assert sp.lesen(geheim.TOKEN) is None
            await warte_bis(lambda: att.zahl("koppeln/start") == starts + 1, was="neue Kopplung")
            await warte_bis(lambda: d.ansicht() == "koppeln")
            assert d.konto is None
    run(t())


def test_trennen_offline_loescht_trotzdem():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            d.starten()
            await warte_bis(lambda: d.ansicht() == "ruhe")
            att.erzwingen("/entkoppeln", 503, {})
            st, r = await d.trennen()
            assert st == 200 and r["am_server"] is False
            assert sp.lesen(geheim.TOKEN) is None
            assert "Verbindungen › Raumdisplays" in d.hinweis
    run(t())


def test_trennen_anmeldung_fehlt_ist_nicht_am_server_getrennt():
    """401 raum_anmeldung_fehlt (z. B. Proxy entfernt den Authorization-Kopf) bestaetigt nichts am Server."""
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            d.starten()
            await warte_bis(lambda: d.ansicht() == "ruhe")
            att.erzwingen("/entkoppeln", 401, {"code": "raum_anmeldung_fehlt"})
            st, r = await d.trennen()
            assert st == 200 and r["am_server"] is False
            assert sp.lesen(geheim.TOKEN) is None
            assert "Verbindungen › Raumdisplays" in d.hinweis
    run(t())


# --- Aktionen ------------------------------------------------------------------------------------------------------
def test_aktion_fragt_zustand_sofort_und_rueckgaengig():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            d.zustand_s = 30
            d.starten()
            await warte_bis(lambda: d.ansicht() == "ruhe")
            n = att.zahl("/zustand")
            st, r = await d.abhaken(11, 101)
            assert st == 200 and r["undo"] and not r["undo"].startswith("rg_")     # Server-Token bleibt im Dienst
            await warte_bis(lambda: att.zahl("/zustand") > n, timeout=3, was="sofortige Abfrage")
            await warte_bis(lambda: [e["id"] for e in d.zustand["listen"][0]["eintraege"]] == [102, 103])
            st, _ = await d.rueckgaengig(r["undo"])
            assert st == 200
            await warte_bis(lambda: 101 in [e["id"] for e in d.zustand["listen"][0]["eintraege"]])
            st, _ = await d.rueckgaengig(r["undo"])
            assert st == 410
            st, r = await d.eintrag(11, "  Käse  für € 3 ")
            assert st == 200
            assert att.aufrufe[-1][3] == {"text": "Käse für € 3"} or any(a[3] == {"text": "Käse für € 3"} for a in att.aufrufe)
            st, _ = await d.eintrag(11, "x" * 201)
            assert st == 400
            st, _ = await d.aktion("szene")
            assert st == 404                                    # 3082: keine id aus den gelieferten aktionen
    run(t())


def test_zustand_bereinigen():
    z = zustand_bereinigen({"zeitzone": "Europe/Berlin<script>", "heute": "2026-12-02", "termine": [{"titel": "A" * 500}],
                            "listen": [{"id": "1"}, {"id": 5, "titel": "L", "eintraege": [{"id": 1, "text": "x"}, {"id": True}]}],
                            "aktionen": [{"id": "s1", "name": "Abend"}], "fremd": 1})
    assert z["zeitzone"] == "" and len(z["termine"][0]["titel"]) == 120
    assert [li["id"] for li in z["listen"]] == [5] and z["listen"][0]["eintraege"] == [{"id": 1, "text": "x"}]
    assert z["aktionen"] == [{"id": "s1", "name": "Abend", "wirkung": "", "art": "", "zustand": "", "erreichbar": False}] and "fremd" not in z
    assert z["ha_anzeigen"] == []


def test_zustand_bereinigen_ruhig():
    assert zustand_bereinigen({})["ruhig"] is False                       # aeltere Server: aus
    assert zustand_bereinigen({"ruhig": True})["ruhig"] is True
    assert zustand_bereinigen({"ruhig": "ja"})["ruhig"] is False and zustand_bereinigen({"ruhig": 1})["ruhig"] is False


def test_zustand_bereinigen_layout():
    """3027: Layout-Raster wird durchgereicht (nur Form und Groessen), aeltere Server ohne "layout" -> None (Standard)."""
    assert zustand_bereinigen({})["layout"] is None
    roh = {"version": 1, "spalten": 4, "zeilen": 3, "standard": False, "fremd": "x",
           "kacheln": [{"typ": "uhr", "x": 0, "y": 0, "w": 2, "h": 1, "extra": 1}, {"typ": "widget", "x": 2, "y": 0, "w": 2, "h": 3}]}
    assert zustand_bereinigen({"layout": roh})["layout"] == {
        "version": 1, "spalten": 4, "zeilen": 3, "standard": False,
        "kacheln": [{"typ": "uhr", "x": 0, "y": 0, "w": 2, "h": 1}, {"typ": "widget", "x": 2, "y": 0, "w": 2, "h": 3}]}
    for kaputt in ("x", [], {"spalten": 4, "zeilen": 3}, {"spalten": "4", "zeilen": 3, "kacheln": []},
                   {"spalten": 4, "zeilen": 3, "kacheln": [{"typ": "uhr", "x": True, "y": 0, "w": 1, "h": 1}]},
                   {"spalten": 4, "zeilen": 3, "kacheln": [{"typ": "<b>", "x": 0, "y": 0, "w": 1, "h": 1}]},
                   {"spalten": 4, "zeilen": 3, "kacheln": [{"typ": "uhr", "x": 0, "y": 0, "w": 0, "h": 1}]}):
        assert zustand_bereinigen({"layout": kaputt})["layout"] is None, kaputt


def test_darstellung_wird_gemerkt_und_beim_start_sofort_geliefert():
    """3039: Theme und "Bewegung reduzieren" ueberleben den Neustart (einstellungen.json), die Oberflaeche bekommt sie vor
    dem ersten /zustand - im Schnappschuss und schon im ersten HTML (kein kurzes Hell); Entkoppeln vergisst sie."""
    async def t():
        async with umgebung(ui=True) as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            assert d.darstellung() == {"theme": "", "ruhig": False}
            att.zustand_extra = {"theme": "sayuri", "ruhig": True}
            d.starten()
            await warte_bis(lambda: d.zustand is not None, was="zustand")
            assert d.darstellung() == {"theme": "sayuri", "ruhig": True}
            assert d.schnappschuss()["darstellung"] == {"theme": "sayuri", "ruhig": True}
            # frischer Dienst (Neustart), noch ohne /zustand: Wert aus der Datei
            d2 = Dienst(d.k, sp, Einstellungen(tmp), "raum/9.9.9-test", ssl_kontext=att.client_ssl(), log=logs.append)
            assert d2.zustand is None and d2.darstellung() == {"theme": "sayuri", "ruhig": True}
            assert d2.schnappschuss()["darstellung"] == {"theme": "sayuri", "ruhig": True}
            r2 = web.AppRunner(app_bauen(d2, P_UI + 7), access_log=None)
            await r2.setup()
            await web.TCPSite(r2, "127.0.0.1", P_UI + 7).start()
            try:
                async with aiohttp.ClientSession() as cs:
                    async with cs.get(f"http://127.0.0.1:{P_UI + 7}/") as r:
                        html = await r.text()
                assert '<html lang="de" data-theme="sayuri" data-ruhig>' in html
            finally:
                await r2.cleanup()
            # Hell steht als leerer Wert: kein Attribut
            att.zustand_extra = {"theme": "hell"}
            d.jetzt_abfragen()
            await warte_bis(lambda: d.darstellung() == {"theme": "", "ruhig": False}, was="hell")
            assert Einstellungen(tmp).get("theme") == "" and Einstellungen(tmp).get("ruhig") is False
            async with aiohttp.ClientSession() as cs:
                async with cs.get(UI + "/") as r:
                    assert '<html lang="de">' in await r.text()
            # Entkoppeln: gemerktes Theme weg
            att.zustand_extra = {"theme": "saga", "ruhig": True}
            d.jetzt_abfragen()
            await warte_bis(lambda: d.darstellung()["theme"] == "saga", was="saga")
            await d.trennen()
            assert Einstellungen(tmp).get("theme") == "" and Einstellungen(tmp).get("ruhig") is False
            assert d.darstellung() == {"theme": "", "ruhig": False}
    run(t())


def test_zustand_bereinigen_checklisten_seite():
    """3044: Checklisten-Seite mit Rubriken; Gruppen nur mit Eintraegen der flachen Liste, Rest ohne Titel am Ende;
    Datenbank-Listen ohne gruppen; bis 20 Listen (10 Datenbanken + 10 Seiten)."""
    seite = {"id": 7, "art": "seite", "titel": "Einkauf", "bearbeiten": True,
             "eintraege": [{"id": 1, "text": "Äpfel"}, {"id": 2, "text": "Brot"}, {"id": 3, "text": "Neu"}],
             "gruppen": [{"titel": "Obst & Gemüse", "eintraege": [{"id": 1, "text": "anders"}, {"id": 99, "text": "fremd"}]},
                         {"titel": "B" * 300, "eintraege": [{"id": 2}, {"id": 1}]}, {"titel": "leer", "eintraege": []},
                         "kaputt", {"titel": "x", "eintraege": "kaputt"}]}
    z = zustand_bereinigen({"listen": [seite, {"id": 5, "titel": "DB", "eintraege": [{"id": 1, "text": "x"}], "gruppen": [{"titel": "t"}]}]
                           + [{"id": 100 + i, "titel": str(i)} for i in range(30)]})
    s, db = z["listen"][0], z["listen"][1]
    assert s["art"] == "seite" and s["eintraege"] == seite["eintraege"]
    assert s["gruppen"] == [{"titel": "Obst & Gemüse", "eintraege": [{"id": 1, "text": "Äpfel"}]},
                            {"titel": "B" * 120, "eintraege": [{"id": 2, "text": "Brot"}]},
                            {"titel": "", "eintraege": [{"id": 3, "text": "Neu"}]}]
    assert "gruppen" not in db and "art" not in db
    assert len(z["listen"]) == 20


def test_checklisten_seite_abhaken_und_rueckgaengig():
    """3044: Abhaken auf einer Checklisten-Seite laeuft ueber dieselben Wege (Ganzzahl-IDs), die Gruppen folgen."""
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            e = [{"id": 201, "text": "Bananen"}, {"id": 202, "text": "Baguette"}]
            att.listen.append({"id": 21, "art": "seite", "titel": "Zettel", "icon": "", "bearbeiten": True, "mehr": False,
                               "eintraege": e, "gruppen": [{"titel": "Obst", "eintraege": [e[0]]}, {"titel": "Backwaren", "eintraege": [e[1]]}]})
            d.starten()
            await warte_bis(lambda: d.ansicht() == "ruhe" and d.zustand is not None and len(d.zustand["listen"]) == 2)
            assert [g["titel"] for g in d.zustand["listen"][1]["gruppen"]] == ["Obst", "Backwaren"]
            st, r = await d.abhaken(21, 202)
            assert st == 200 and r["undo"]
            await warte_bis(lambda: [g["titel"] for g in d.zustand["listen"][1]["gruppen"]] == ["Obst"])
            st, _ = await d.rueckgaengig(r["undo"])
            assert st == 200
            await warte_bis(lambda: [g["titel"] for g in d.zustand["listen"][1]["gruppen"]] == ["Obst", "Backwaren"])
            st, r = await d.eintrag(21, "Milch")
            assert st == 200
            await warte_bis(lambda: d.zustand["listen"][1]["gruppen"][-1] == {"titel": "", "eintraege": [r_eintrag(att, "Milch")]})
    run(t())


def test_zustand_bereinigen_erledigte_punkte():
    """3044 (Nachtrag): erledigt nur bei Seiten, Restzeit -> bis (Uhr dieses Geraets), begrenzt und geprueft; rubriken_folge;
    aeltere Server ohne die Felder -> leer; abgehakte Punkte kommen nie in eintraege."""
    seite = {"id": 7, "art": "seite", "titel": "Einkauf", "bearbeiten": True, "eintraege": [{"id": 1, "text": "Brot"}],
             "erledigt": [{"id": 2, "text": "Milch", "rubrik": "Kühlregal", "rest_s": 100}, {"id": 3, "text": "x", "rest_s": 0},
                          {"id": 4, "text": "y", "rest_s": "5"}, {"id": 5, "text": "z", "rest_s": True}, {"text": "ohne id", "rest_s": 5},
                          {"id": 6, "text": "A" * 500, "rubrik": "R" * 300, "rest_s": 5}, "kaputt", {"id": 8, "rest_s": 10 ** 9}],
             "rubriken_folge": ["Obst", 5, "Kühlregal"]}
    db = {"id": 5, "titel": "DB", "eintraege": [], "erledigt": [{"id": 2, "text": "q", "rest_s": 10}], "rubriken_folge": ["x"]}
    vor = time.time()
    z = zustand_bereinigen({"listen": [seite, db, {"id": 9, "art": "seite", "titel": "Alt", "eintraege": []}]})
    s, d, alt = z["listen"]
    assert [e["id"] for e in s["erledigt"]] == [2, 6]
    assert s["erledigt"][0]["rubrik"] == "Kühlregal" and 99 <= s["erledigt"][0]["bis"] - vor <= 102
    assert len(s["erledigt"][1]["text"]) == TEXT_MAX and len(s["erledigt"][1]["rubrik"]) == 120
    assert s["rubriken_folge"] == ["Obst", "Kühlregal"] and [e["id"] for e in s["eintraege"]] == [1]
    assert "erledigt" not in d and "rubriken_folge" not in d
    assert alt["erledigt"] == [] and alt["rubriken_folge"] == []
    viele = {"id": 7, "art": "seite", "eintraege": [], "erledigt": [{"id": i + 1, "rest_s": 5} for i in range(100)]}
    assert len(zustand_bereinigen({"listen": [viele]})["listen"][0]["erledigt"]) == 30


def test_erledigt_bis_bleibt_stabil():
    """bis eines abgehakten Punkts wackelt nicht mit jeder Abfrage (jetzt + rest_s schwankt um Bruchteile einer Sekunde; die
    Oberflaeche baut sonst bei jeder Abfrage neu auf, im Pergament-Theme mit Einblend-Animation). Neu abgehakt (deutlich
    andere Restzeit) -> neues bis; andere Liste mit gleicher Punkt-id -> eigenes bis."""
    def bis(rest, lid=7, pid=2):
        z = zustand_bereinigen({"listen": [{"id": lid, "art": "seite", "titel": "E", "eintraege": [],
                                            "erledigt": [{"id": pid, "text": "Eier", "rest_s": rest}]}]})
        return z["listen"][0]["erledigt"][0]["bis"]
    b1 = bis(3600.0)
    time.sleep(0.3)
    assert bis(3599.4) == b1 and bis(3600.9) == b1                 # Ruckeln je Abfrage: gleich
    assert bis(1800.0) != b1                                       # wieder auf- und neu abgehakt: neues Ende
    assert abs(bis(3600.0, lid=8) - (time.time() + 3600)) < 2       # andere Liste, gleiche Punkt-id: eigener Eintrag
    assert bis(1800.2) == bis(1800.0)


def test_checklisten_seite_erledigt_und_wieder_aufhaken():
    """3044 (Nachtrag): abgehakter Punkt steht danach unter erledigt (nicht in eintraege/gruppen); oeffnen macht ihn wieder offen."""
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            e = [{"id": 201, "text": "Bananen"}, {"id": 202, "text": "Baguette"}]
            att.listen.append({"id": 21, "art": "seite", "titel": "Zettel", "icon": "", "bearbeiten": True, "mehr": False,
                               "eintraege": e, "gruppen": [{"titel": "Obst", "eintraege": [e[0]]}, {"titel": "Backwaren", "eintraege": [e[1]]}]})
            d.starten()
            await warte_bis(lambda: d.ansicht() == "ruhe" and d.zustand is not None and len(d.zustand["listen"]) == 2)
            st, r = await d.abhaken(21, 202)
            assert st == 200
            await warte_bis(lambda: [x["id"] for x in d.zustand["listen"][1]["erledigt"]] == [202])
            x = d.zustand["listen"][1]
            assert [g["titel"] for g in x["gruppen"]] == ["Obst"] and [i["id"] for i in x["eintraege"]] == [201]
            assert x["erledigt"][0]["rubrik"] == "Backwaren" and 3590 <= x["erledigt"][0]["bis"] - time.time() <= 3601
            assert (await d.oeffnen(21, 999))[0] != 200 and (await d.oeffnen("x", 1))[0] == 400
            st, _ = await d.oeffnen(21, 202)
            assert st == 200
            await warte_bis(lambda: d.zustand["listen"][1]["erledigt"] == [])
            assert [g["titel"] for g in d.zustand["listen"][1]["gruppen"]] == ["Obst", "Backwaren"]
    run(t())


def r_eintrag(att, text):
    li = next(x for x in att.listen if x["id"] == 21)
    return next(x for x in li["eintraege"] if x["text"] == text)


# --- Einrichtung und WLAN-Andockstelle -----------------------------------------------------------------------------
def test_einrichtung_setzt_adresse_und_koppelt():
    async def t():
        async with umgebung(adresse=False) as (att, d, sp, tmp, logs):
            d.starten()
            await warte_bis(lambda: d.ansicht() == "einrichten")
            st, r = await d.einrichten("http://127.0.0.1:%d" % P_ATT)
            assert st == 400
            st, r = await d.einrichten("127.0.0.1:%d" % P_ATT)
            assert st == 200 and r["adresse"] == att.adresse
            await warte_bis(lambda: d.ansicht() == "koppeln" and att.zahl("koppeln/start") == 1)
            with open(os.path.join(tmp, "einstellungen.json")) as f:
                assert json.load(f)["saga_adresse"] == att.adresse
            att.einloesen()
            await warte_bis(lambda: d.ansicht() == "gekoppelt")
            st, _ = await d.einrichten("saga.example.org")
            assert st == 409                                       # gekoppelt: erst trennen
    run(t())


def test_wlan_befehl_bekommt_passwort_auf_stdin():
    tmp = tempfile.mkdtemp(prefix="raum-wlan-")
    try:
        aus = os.path.join(tmp, "aus")
        skript = os.path.join(tmp, "wlan")
        with open(skript, "w") as f:
            f.write(f"#!/bin/sh\nprintf '%s' \"$1\" > {aus}.ssid\ncat > {aus}.pw\n")
        os.chmod(skript, 0o755)
        pw = "Pä$ß wört€§°!\"{}\\`'"

        async def t():
            async with umgebung(wlan_befehl=skript) as (att, d, sp, tmp2, logs):
                st, r = await d.wlan("Heimnetz", pw)
                assert st == 200, r
                assert pw not in "\n".join(logs)
                st, _ = await d.wlan("x" * 33, pw)
                assert st == 400
        run(t())
        with open(aus + ".pw", "rb") as f:
            assert f.read() == pw.encode("utf-8")
        with open(aus + ".ssid") as f:
            assert f.read() == "Heimnetz"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_programm_version_und_konfig(tmp_path):
    k = tmp_path / "raum.toml"
    k.write_text('[saga]\nadresse = "saga.example.org"\n[oberflaeche]\nport = 9029\n[geheimnisse]\nspeicher = "datei"\n')
    from saga_raum.konfig import laden
    c = laden(str(k))
    assert c.saga_adresse == "https://saga.example.org" and c.port == 9029 and c.geheimnisse == "datei"
    k.write_text('[geheimnisse]\nspeicher = "klartext"\n')
    with pytest.raises(KonfigFehler):
        laden(str(k))
    r = subprocess.run([sys.executable, "-m", "saga_raum", "--version"], capture_output=True, text=True,
                       cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert r.returncode == 0 and r.stdout.strip()


def test_beispielkonfiguration_ohne_echte_adressen():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "raum.toml.example")
    from saga_raum.konfig import laden
    with open(p) as f:
        text = f.read()
    ips = [m.group(0) for m in re.finditer(r"\b\d{1,3}(\.\d{1,3}){3}\b", text)]
    assert all(ip.startswith("127.") for ip in ips) and "example" in text      # nur Loopback, keine echten Adressen
    laden(p)


# --- Pruefung (rev10): grosse Antworten, unlesbares Token, Absturz des Ablaufs ------------------------------------
def test_grosse_antwort_vollstaendig_gelesen():
    """Antworten ueber mehrere TLS-Records (z. B. /zustand mit vielen Listen) muessen ganz gelesen werden - sonst gilt
    eine gueltige Antwort als unlesbar und das Display zeigt dauerhaft "offline"."""
    async def t():
        att = await Attrappe(P_ATT).starten()
        api = SagaClient(att.adresse, "raum/9.9.9-test", ssl_kontext=att.client_ssl())
        try:
            tok = "sgr_" + "G" * 43
            att.geraete[tok] = {"id": 1, "gemeldet": True, "name": "x", "raum": "", "besitzer": "Beispiel Person",
                                "app_version": None, "hallo": 0}
            att.listen = [{"id": i, "titel": f"Liste {i}", "icon": "", "bearbeiten": True, "mehr": False,
                           "eintraege": [{"id": 1000 * i + j, "text": "ä" * 200} for j in range(50)]} for i in range(1, 11)]
            for _ in range(3):
                z = await api.zustand(tok)
                assert sum(len(li["eintraege"]) for li in z["listen"]) == 500
            att.listen = [{"id": 1, "titel": "gross", "eintraege": [{"id": 1, "text": "x" * (3 * 1024 * 1024)}]}]
            with pytest.raises(Offline):
                await api.zustand(tok)
        finally:
            await api.schliessen()
            await att.stoppen()
    run(t())


def test_unlesbares_token_startet_keine_neue_kopplung():
    """Liegt ein Token vor, ist aber gerade nicht entschluesselbar (TPM/systemd-creds beim Start noch nicht bereit),
    darf das Display nicht neu koppeln (das wuerde das Token ersetzen) - es wartet und liest spaeter erneut."""
    async def t():
        tmp = tempfile.mkdtemp(prefix="raum-unlesbar-")
        sperre = os.path.join(tmp, "kaputt")
        fake = os.path.join(tmp, "systemd-creds")
        with open(fake, "w") as f:
            f.write(FAKE_CREDS.replace("  decrypt) ", f"  decrypt) [ -e {sperre} ] && exit 1; ", 1))
        os.chmod(fake, 0o755)
        att = await Attrappe(P_ATT).starten()
        d = None
        try:
            ordner = os.path.join(tmp, "zustand")
            sp = geheim.Speicher(ordner, "systemd-creds", creds_bin=fake, log=lambda m: None)
            tok = vorkoppeln(att, sp)
            open(sperre, "w").close()
            k = Konfig(saga_adresse=att.adresse, port=P_UI, zustand_dir=ordner)
            d = Dienst(k, sp, Einstellungen(ordner), "raum/9.9.9-test", ssl_kontext=att.client_ssl(), log=lambda m: None,
                       rng=random.Random(1))
            d.zustand_s = 0.2
            d.starten()
            await asyncio.sleep(0.5)
            assert att.zahl("koppeln/start") == 0 and d.phase != "koppeln"
            assert sp.vorhanden(geheim.TOKEN)
            os.unlink(sperre)
            d.jetzt_abfragen()
            await warte_bis(lambda: d.ansicht() == "ruhe", was="ruhe mit wieder lesbarem Token")
            assert att.zahl("koppeln/start") == 0 and d._token() == tok
        finally:
            if d is not None:
                await d.beenden()
            await att.stoppen()
            shutil.rmtree(tmp, ignore_errors=True)
    run(t())


def test_absturz_des_ablaufs_beendet_den_dienst():
    """Bricht der Ablauf unerwartet ab (z. B. Schluessel nicht speicherbar), endet der Dienst mit Fehler, damit systemd
    ihn neu startet - statt mit eingefrorener Oberflaeche weiterzulaufen."""
    async def t():
        att = await Attrappe(P_ATT).starten()
        tmp = tempfile.mkdtemp(prefix="raum-absturz-")
        try:
            k = Konfig(saga_adresse=att.adresse, port=P_UI, zustand_dir=os.path.join(tmp, "z"), geheimnisse="datei")

            def kaputt(name, daten):
                raise OSError("kein Platz")

            def bereit(d):
                d.speicher.schreiben = kaputt
            rc = await asyncio.wait_for(hauptprogramm.betreiben(k, ssl_kontext=att.client_ssl(), bereit=bereit), 10)
            assert rc == 1
        finally:
            await att.stoppen()
            shutil.rmtree(tmp, ignore_errors=True)
    run(t())


def test_geheimnis_schreiben_sichert_das_verzeichnis(monkeypatch):
    tmp = tempfile.mkdtemp(prefix="raum-fsync-")
    try:
        gesichert = []
        echt_fsync = os.fsync
        dirfds = []
        echt_open = os.open

        def open_(pfad, flags, *a, **kw):
            fd = echt_open(pfad, flags, *a, **kw)
            if os.path.isdir(pfad):
                dirfds.append(fd)
            return fd

        def fsync_(fd):
            if fd in dirfds:
                gesichert.append(fd)
            return echt_fsync(fd)
        monkeypatch.setattr(os, "open", open_)
        monkeypatch.setattr(os, "fsync", fsync_)
        sp = geheim.Speicher(os.path.join(tmp, "z"), "datei", log=lambda m: None)
        sp.schreiben(geheim.TOKEN, "sgr_" + "e" * 43)
        assert gesichert, "Verzeichnis wurde nicht mit fsync gesichert"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_langsames_systemd_creds_blockiert_die_event_loop_nicht():
    async def t():
        tmp = tempfile.mkdtemp(prefix="raum-langsam-")
        fake = os.path.join(tmp, "systemd-creds")
        with open(fake, "w") as f:
            f.write(FAKE_CREDS.replace("  decrypt) ", "  decrypt) sleep 1; ", 1))
        os.chmod(fake, 0o755)
        att = await Attrappe(P_ATT).starten()
        d = None
        try:
            ordner = os.path.join(tmp, "zustand")
            sp = geheim.Speicher(ordner, "systemd-creds", creds_bin=fake, log=lambda m: None)
            vorkoppeln(att, sp)
            k = Konfig(saga_adresse=att.adresse, port=P_UI, zustand_dir=ordner)
            d = Dienst(k, sp, Einstellungen(ordner), "raum/9.9.9-test", ssl_kontext=att.client_ssl(), log=lambda m: None,
                       rng=random.Random(1))
            d.zustand_s = 0.2
            d.starten()
            loop = asyncio.get_running_loop()
            groesste, letzte = 0.0, loop.time()
            ende = letzte + 1.2
            while loop.time() < ende:
                await asyncio.sleep(0.02)
                jetzt = loop.time()
                groesste, letzte = max(groesste, jetzt - letzte), jetzt
            assert groesste < 0.5, f"Event-Loop stand {groesste:.2f} s"
            await warte_bis(lambda: d.ansicht() == "ruhe", was="ruhe nach langsamem Entschluesseln")
        finally:
            if d is not None:
                await d.beenden()
            await att.stoppen()
            shutil.rmtree(tmp, ignore_errors=True)
    run(t())


# --- Nacharbeiten 10b (Bugs-DB 3001) -------------------------------------------------------------------------------
def test_abbruch_waehrend_token_speichern_wartet_auf_den_thread():
    """Wird der Task waehrend des Schreibens abgebrochen, ist der Thread danach fertig - das Token wird nicht erst nach
    dem Abbruch gesetzt. Der Zwischenspeicher gilt danach als ungelesen (kein falscher Stand)."""
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            ereignisse = []
            echt = sp.schreiben

            def langsam(name, daten):
                time.sleep(0.4)
                echt(name, daten)
                ereignisse.append("geschrieben")
            sp.schreiben = langsam
            task = asyncio.ensure_future(d._token_speichern("sgr_" + "S" * 43))
            await asyncio.sleep(0.1)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert ereignisse == ["geschrieben"]                  # Thread war beim Abbruch-Ende fertig
            assert d._tok is None
            assert sp.lesen(geheim.TOKEN) == ("sgr_" + "S" * 43).encode()
    run(t())


def test_token_loeschen_nur_loeschen_im_thread_rest_in_der_schleife():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            import threading
            vorkoppeln(att, sp)
            threads = []
            echt = sp.loeschen

            def loeschen(name):
                threads.append(threading.current_thread())
                echt(name)
            sp.loeschen = loeschen
            d.konto, d.zustand, d.hinweis = {"name": "x"}, {"heute": "x"}, ""
            d._undo["a"] = ("rg_x", time.time() + 60)
            d.sperre, d.offline_info, d.bestaetigung_bis = {"code": "x"}, {"seit": 1}, 5.0
            main = threading.current_thread()
            await d._token_loeschen()
            assert len(threads) == 1 and threads[0] is not main
            assert d.konto is None and d.zustand is None and d.sperre is None and d.offline_info is None
            assert d.bestaetigung_bis == 0.0 and not d._undo and d._tok == ""
            assert not sp.vorhanden(geheim.TOKEN)
    run(t())


def test_unlesbares_token_in_aktionen_ist_503_statt_500():
    async def t():
        async with umgebung(adresse=False) as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            sp.lesen = lambda name: None                          # liegt vor, ist aber nicht lesbar
            d.phase = "betrieb"
            assert (await d.abhaken(1, 1))[0] == 503
            assert (await d.eintrag(1, "Milch"))[0] == 503
            st, body = await d.einrichten("saga.example")
            assert st == 503 and "nicht lesbar" in body["fehler"]
            assert (await d.adresse_aendern())[0] == 503
            assert (await d.trennen())[0] == 503
        # ueber HTTP: JSON-Fehler statt Traceback
        async with umgebung(ui=True, adresse=False) as (att, d, sp, tmp, logs):
            vorkoppeln(att, sp)
            sp.lesen = lambda name: None
            async with aiohttp.ClientSession() as s:
                async with s.post(UI + "/api/einrichtung", json={"adresse": "saga.example"},
                                  headers={"Origin": UI}) as r:
                    assert r.status == 503
            assert not [z for z in logs if "Traceback" in z]
    run(t())


def test_dauerhaft_unlesbares_token_waechst_im_abstand_und_zeigt_hinweis():
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            tok = vorkoppeln(att, sp)
            echt = sp.lesen
            sp.lesen = lambda name: None
            d.unlesbar_zeiten = (0.05, 0.4)
            d.starten()
            await warte_bis(lambda: d.start_hinweis, was="Hinweis in der Startansicht")
            assert d.ansicht() == "start" and d.schnappschuss()["start_hinweis"] == d.start_hinweis
            assert "nicht lesbar" in d.start_hinweis and tok not in d.start_hinweis
            zeilen = [z for z in logs if "Token gerade nicht lesbar" in z]
            assert len(zeilen) >= 3 and all(tok not in z for z in zeilen)
            assert att.zahl("koppeln/start") == 0
            sp.lesen = echt                                       # wieder lesbar
            d.jetzt_abfragen()
            await warte_bis(lambda: d.ansicht() == "ruhe", was="ruhe nach Lesen")
            assert d.start_hinweis == ""
    run(t())


def test_standardabstand_unlesbar_wird_gross():
    from saga_raum.dienst import UNLESBAR_BASIS_S, UNLESBAR_DECKEL_S
    b = Backoff(UNLESBAR_BASIS_S, UNLESBAR_DECKEL_S, rng=random.Random(3))
    zeiten = [b.naechste() for _ in range(8)]
    assert UNLESBAR_DECKEL_S >= 600 and max(zeiten) > 300 and sum(zeiten[:3]) > 60


def test_ordner_sichern_fehler_laesst_speichern_nicht_scheitern(monkeypatch):
    """Dateisystem ohne fsync fuer Verzeichnisse (EINVAL): Token wird trotzdem gespeichert, die andere Form entfernt."""
    tmp = tempfile.mkdtemp(prefix="raum-fsyncfehler-")
    try:
        ordner = os.path.join(tmp, "z")
        sp = geheim.Speicher(ordner, "datei", log=lambda m: None)
        with open(os.path.join(ordner, "token.cred"), "wb") as f:
            f.write(b"alt")
        dirfds = []
        echt_open, echt_fsync = os.open, os.fsync

        def open_(pfad, flags, *a, **kw):
            fd = echt_open(pfad, flags, *a, **kw)
            if os.path.isdir(pfad):
                dirfds.append(fd)
            return fd

        def fsync_(fd):
            if fd in dirfds:
                raise OSError(22, "EINVAL")
            return echt_fsync(fd)
        monkeypatch.setattr(os, "open", open_)
        monkeypatch.setattr(os, "fsync", fsync_)
        sp.schreiben(geheim.TOKEN, "sgr_" + "f" * 43)
        assert dirfds
        monkeypatch.undo()
        assert sp.lesen(geheim.TOKEN) == ("sgr_" + "f" * 43).encode()
        assert not os.path.exists(os.path.join(ordner, "token.cred"))
        # auch os.open auf das Verzeichnis scheitert: kein Fehler
        monkeypatch.setattr(os, "open", lambda p, f, *a, **kw: (_ for _ in ()).throw(OSError(13, "x")) if os.path.isdir(p)
                            else echt_open(p, f, *a, **kw))
        sp.schreiben(geheim.TOKEN, "sgr_" + "g" * 43)
        monkeypatch.undo()
        assert sp.lesen(geheim.TOKEN) == ("sgr_" + "g" * 43).encode()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_link_vergleich_idn_und_punycode_gleich():
    from saga_raum.dienst import _link_passt
    uni, puny = "https://bücher.example", "https://xn--bcher-kva.example"
    assert _link_passt("https://xn--bcher-kva.example/raum/koppeln?c=K7Q4MX", uni, "K7Q4MX")
    assert _link_passt("https://bücher.example/raum/koppeln?c=K7Q4MX", puny, "K7Q4MX")
    assert _link_passt("https://xn--bcher-kva.example:8443/sub/raum/koppeln?c=K7Q4MX", "https://bücher.example:8443/sub", "K7Q4MX")
    assert not _link_passt("https://xn--bcher-kvb.example/raum/koppeln?c=K7Q4MX", uni, "K7Q4MX")
    assert not _link_passt("https://xn--bcher-kva.example:8443/raum/koppeln?c=K7Q4MX", uni, "K7Q4MX")


def test_einstellungen_pruefen_gespeicherte_adresse_beim_laden():
    tmp = tempfile.mkdtemp(prefix="raum-einst-")
    try:
        pfad = os.path.join(tmp, "einstellungen.json")
        for roh, soll in (('{"saga_adresse": "http://x.example"}', None), ('{"saga_adresse": "https://u@x.example"}', None),
                          ('{"saga_adresse": 5}', None), ('{"saga_adresse": "HTTPS://Saga.Example/"}', "https://saga.example"),
                          ('{"anderes": 1}', None)):
            with open(pfad, "w") as f:
                f.write(roh)
            assert Einstellungen(tmp).get("saga_adresse") == soll, roh
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_paralleles_token_lesen_waehrend_loeschen_und_speichern():
    """Pruefung 3001: Waehrend _token_weg/_token_speichern im Thread laufen, darf ein paralleles _token() (Sprachkette,
    Aktion der Oberflaeche) nicht die Datei mitten im Wechsel lesen und danach einen veralteten Stand setzen - sonst
    stuende ein eben geloeschtes Token wieder im Arbeitsspeicher."""
    async def t():
        async with umgebung() as (att, d, sp, tmp, logs):
            tok = vorkoppeln(att, sp)
            assert await asyncio.to_thread(d._token) == tok
            echt_lesen, echt_loeschen, echt_schreiben = sp.lesen, sp.loeschen, sp.schreiben

            def lesen(name):                                      # wie systemd-creds: Datei gelesen, Entschluesseln dauert
                r = echt_lesen(name)
                time.sleep(0.4)
                return r

            def loeschen(name):
                time.sleep(0.2)
                echt_loeschen(name)
            sp.lesen, sp.loeschen = lesen, loeschen
            weg = asyncio.ensure_future(d._token_weg())
            await asyncio.sleep(0.05)
            leser = asyncio.ensure_future(asyncio.to_thread(d._token))
            await weg
            await leser
            assert not sp.vorhanden(geheim.TOKEN)
            assert d._tok == "" and await asyncio.to_thread(d._token) is None

            def schreiben(name, daten):
                time.sleep(0.2)
                echt_schreiben(name, daten)
            sp.schreiben = schreiben
            neu = "sgr_" + "N" * 43
            speichern = asyncio.ensure_future(d._token_speichern(neu))
            await asyncio.sleep(0.05)
            leser = asyncio.ensure_future(asyncio.to_thread(d._token))
            await speichern
            assert await leser is None                            # vor dem Ende des Schreibens: noch kein Token
            assert d._tok == neu and await asyncio.to_thread(d._token) == neu
    run(t())


def test_einstellungen_gueltige_adressen_bleiben_beim_laden():
    """Pruefung 3001: Was der Assistent gespeichert hat, uebersteht das erneute Pruefen beim Laden unveraendert."""
    tmp = tempfile.mkdtemp(prefix="raum-einst-")
    try:
        pfad = os.path.join(tmp, "einstellungen.json")
        for a in ("https://saga.example", "https://saga.example:8443", "https://saga.example/unter/pfad",
                  "https://192.0.2.10", "https://192.0.2.10:8443", "https://[2001:db8::1]:8443", "https://bücher.example",
                  "https://xn--bcher-kva.example"):
            assert adresse_pruefen(a) == a, a
            with open(pfad, "w", encoding="utf-8") as f:
                json.dump({"saga_adresse": a, "anderes": 1}, f, ensure_ascii=False)
            e = Einstellungen(tmp)
            assert e.get("saga_adresse") == a and e.get("anderes") == 1, a
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_einstellungen_unlesbar_mikro_aus_fehlend_standard():
    """3227: einstellungen.json fehlt -> Standard (Mikrofon an, nichts unlesbar). Vorhanden, aber unlesbar (kaputtes JSON, kein
    Objekt, kein UTF-8, leer, ein Ordner) -> mikro_aus (fail-closed), das naechste Schreiben merkt es dauerhaft. Unsinniger Wert
    fuer mikro_aus -> aus. Scheitert das Schreiben, steht der Schluessel in ungespeichert, bis ein Schreiben gelingt."""
    tmp = tempfile.mkdtemp(prefix="raum-einst-")
    try:
        pfad = os.path.join(tmp, "einstellungen.json")
        e = Einstellungen(tmp)
        assert not e.unlesbar and e.get("mikro_aus") is None and e.werte == {}
        for roh in (b'{"mikro_aus": true, "theme": "dun', b"[1, 2]", b'"aus"', b"\xff\xfe{}", b""):
            with open(pfad, "wb") as f:
                f.write(roh)
            e = Einstellungen(tmp)
            assert e.unlesbar and e.get("mikro_aus") is True, roh
        os.remove(pfad)
        os.mkdir(pfad)
        e = Einstellungen(tmp)
        assert e.unlesbar and e.get("mikro_aus") is True
        os.rmdir(pfad)
        for wert, soll in (("nein", True), (0, True), (None, True), (False, False), (True, True)):
            with open(pfad, "w", encoding="utf-8") as f:
                json.dump({"mikro_aus": wert, "theme": "dunkel"}, f)
            e = Einstellungen(tmp)
            assert not e.unlesbar and e.get("mikro_aus") is soll and e.get("theme") == "dunkel", wert
        with open(pfad, "wb") as f:
            f.write(b"{kaputt")
        e = Einstellungen(tmp)
        e.setzen(theme="hell")                                    # anderes Schreiben: aus bleibt jetzt auch nach Neustart
        with open(pfad, encoding="utf-8") as f:
            assert json.load(f) == {"mikro_aus": True, "theme": "hell"}
        assert not Einstellungen(tmp).unlesbar and Einstellungen(tmp).get("mikro_aus") is True
        os.mkdir(pfad + ".neu")                                   # Schreiben scheitert (auch fuer root)
        with pytest.raises(OSError):
            e.setzen(mikro_aus=False)
        assert e.get("mikro_aus") is False and e.ungespeichert == {"mikro_aus"}
        with pytest.raises(OSError):
            e.setzen(player_aus=True)
        assert e.ungespeichert == {"mikro_aus", "player_aus"}
        os.rmdir(pfad + ".neu")
        e.setzen(theme="dunkel")
        assert e.ungespeichert == set()
        with open(pfad, encoding="utf-8") as f:
            assert json.load(f) == {"mikro_aus": False, "theme": "dunkel", "player_aus": True}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
