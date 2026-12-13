"""Wiedergabe auf dem Display selbst: Raumdisplay als eigener Lautsprecher ueber die Saga-Bruecke (Ticket 3128, Teil von 3051).

Kette: Music Assistant -> HA-Integration "saga" -> Saga -> dieser Dienst -> Firefox-Kiosk (<audio>). Das Display spricht nur mit Saga.

Dieser Dienst
  - fragt Befehle per Long-Poll (GET /medien/befehle?nach=&epoche=, bis 25 s; Nummern fortlaufend, "nach" quittiert) und wendet sie
    der Reihe nach an: play_media, play, pause, stop, volume_set, volume_mute. Jede Antwort bringt "deckel" (Lautstaerke-Deckel der
    Ruhezeit): ein steigender Deckel kappt die laufende Lautstaerke sofort.
  - meldet den Zustand (POST /medien/meldung): bei Aenderungen (hoechstens eine je Sekunde) und alle ~10 s, solange etwas spielt.
    Die gemeldete Lautstaerke ist immer die eigentliche (Basis ohne Ducking) - sonst saehe Music Assistant das lokale Ducking als
    Aenderung des Nutzers.
  - reicht den Strom durch: Firefox bekommt nur einen zufaelligen, kurzlebigen lokalen Pfad (/strom/<kennung>); der Dienst holt den
    Strom mit seinem Token von Saga (GET /medien/strom/<id>) und gibt die Bytes weiter. Das Token und die Strom-ID von Saga erreichen
    Firefox, die Oberflaeche und das Log nie. Ein neues play_media (oder stop, Neuverbinden) macht den alten Pfad sofort ungueltig.
  - setzt das lokale Ducking um (Sprachkette.lokales_ducking): Faktor DUCK_FAKTOR auf die Lautstaerke des <audio>-Elements.

Die Oberflaeche bekommt im Schnappschuss "wiedergabe" = der Sollzustand {gen, src, soll, lautstaerke (wirksam), stumm, titel}; "gen" zaehlt
jede neue Quelle. Sie meldet ueber den lokalen WebSocket zurueck: {t: "audio", gen, e: playing|pause|waiting|ended|error|blockiert|time,
pos, dauer}.

Stream-Abriss: bei Fehler oder Ende eines Stroms ohne bekannte Laenge (Music-Assistant-Flow) verbindet der Dienst hoechstens
NEU_MAX-mal mit Wartezeit neu - nur, solange Saga den Strom noch kennt (404 raum_strom_unbekannt: nein); sonst Zustand idle mit
Fehler. Ein Strom mit bekannter Laenge, der zu Ende ist, ist einfach zu Ende.
Offline: ohne Kontakt zu Saga (weder Long-Poll noch Meldung) laenger als KONTAKT_MAX_S beendet das Display die Wiedergabe selbst.
Gesperrt, entkoppelt, getrennt: sofort Schluss.
Aeltere Server ohne diese Endpunkte (404): der Long-Poll pausiert lange mit Backoff, alles andere laeuft unveraendert."""
import asyncio
import re
import secrets
import time

import aiohttp
from aiohttp import web

from saga_raum import geheim
from saga_raum.backoff import Backoff
from saga_raum.saga_api import (EPOCHE_RX, RANGE_RX, STROM_RX, Abgelehnt, Entkoppelt, Gesperrt, NichtAngemeldet, SagaFehler,
                                ZuViele)

DUCK_FAKTOR = 0.3                   # wie Saga (raum_medien.DUCK_FAKTOR): Lautstaerke waehrend Wake Word und Antwort
LAUTSTAERKE_START = 0.4
MELDEN_MIN_S = 1.0                  # Meldungen hoechstens so oft (Saga erlaubt 120 je Minute)
MELDEN_TAKT_S = 10.0                # waehrend des Spielens alle ... s
KONTAKT_MAX_S = 60.0                # ohne Kontakt zu Saga so lange weiterspielen, dann Schluss
WACHE_S = 5.0
NEU_MAX = 2                         # Neuverbinden nach einem Abriss, bevor der Strom als beendet gilt
NEU_WARTEN_S = (1.0, 3.0)
STABIL_S = 30.0                     # so lange am Stueck gespielt: das Neuverbinden-Konto ist wieder voll
LEER_WARTEN_S = 2.0                 # kein Betrieb / kein Token: so oft wieder nachsehen
ZYKLUS_MIN_S = 0.2                  # Long-Poll nie schneller wiederholen
ALT_BACKOFF = (60.0, 3600.0)        # Server ohne die Endpunkte (404)
OFFLINE_BACKOFF = (2.0, 60.0)
SPERRE_BACKOFF = (30.0, 600.0)
BEFEHLE_MAX = 20
ENDE_TOLERANZ_S = 2.0               # Position bis zur Dauer: ab hier ist ein "ended" ein echtes Ende
TITEL_MAX = 120
AKTIV = ("playing", "paused", "buffering")


def _zahl(v, lo, hi):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and lo <= v <= hi else None


def _text(v, n):
    return " ".join(v.split())[:n] if isinstance(v, str) else ""


class Wiedergabe:
    def __init__(self, dienst, log=print, rng=None):
        self.d = dienst
        self.log = log
        self.rng = rng
        # Zeiten (Tests verkuerzen sie)
        self.melden_min_s, self.melden_takt_s = MELDEN_MIN_S, MELDEN_TAKT_S
        self.kontakt_max_s, self.wache_s = KONTAKT_MAX_S, WACHE_S
        self.neu_warten_s, self.stabil_s, self.leer_warten_s = NEU_WARTEN_S, STABIL_S, LEER_WARTEN_S
        self.alt_backoff, self.offline_backoff, self.sperre_backoff = ALT_BACKOFF, OFFLINE_BACKOFF, SPERRE_BACKOFF
        self.zyklus_min_s = ZYKLUS_MIN_S
        # Befehle
        self.epoche = ""
        self.nach = 0
        self.unterstuetzt = True              # False: Saga kennt die Endpunkte nicht (404)
        self.deckel = None
        # Sollzustand
        self.gen = 0
        self.sid = ""                         # Strom-ID von Saga - nur im Dienst
        self.kennung = ""                     # lokaler Pfad /strom/<kennung> - das sieht Firefox
        self.soll = "stop"                    # play | pause | stop
        self.basis = LAUTSTAERKE_START        # eigentliche Lautstaerke 0..1 (ohne Ducking)
        self.stumm = False
        self.faktor = 1.0                     # Ducking
        self.meta = {}
        # Rueckmeldung der Oberflaeche
        self.ui = {"state": "idle", "pos": None, "dauer": None}
        self.fehler = ""
        self.strom_ok = True                  # False: Saga kennt den Strom nicht mehr
        self.neu = 0
        self.spielt_seit = None
        self.kontakt_ok = time.monotonic()
        self._verb = 0                        # laufende lokale Durchreich-Verbindung (nur die neueste darf schreiben)
        self._alt_sid = ""                    # Strom, der gerade beendet wurde (die naechste Meldung nennt ihn noch)
        self._ev = asyncio.Event()
        self._wunsch = False
        self._letzte = 0.0
        self._neu_handle = None
        self._tasks = []
        self.meldungen = []                   # Tests: gesendete Meldungen (letzte 50)
        self.ereignisse = []                  # Tests: angenommene Ereignisse der Oberflaeche (letzte 50)

    # --- Zustand fuer die Oberflaeche ----------------------------------------------------------------------------------
    def _wirksam(self):
        b = self.basis if self.deckel is None else min(self.basis, self.deckel)
        return b * self.faktor

    def schnappschuss(self):
        return {"gen": self.gen, "src": ("/strom/" + self.kennung) if self.kennung else "", "soll": self.soll,
                "lautstaerke": round(self._wirksam(), 3), "stumm": self.stumm, "titel": self.meta.get("titel", "")}

    def _geaendert(self, melden=True):
        self.d.melden()
        if melden:
            self._anstossen()

    def _anstossen(self):
        self._wunsch = True
        self._ev.set()

    # --- Lebenszyklus --------------------------------------------------------------------------------------------------
    def starten(self):
        if any(not t.done() for t in self._tasks):
            return
        self._tasks = [asyncio.ensure_future(self._befehle_lauf()), asyncio.ensure_future(self._melde_lauf()),
                       asyncio.ensure_future(self._wache())]

    async def beenden(self):
        if self._neu_handle is not None:
            self._neu_handle.cancel()
            self._neu_handle = None
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            try:
                await t
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        self._tasks = []

    # --- Haken fuer den Dienst -----------------------------------------------------------------------------------------
    def ducking(self, an):
        """Sprachkette.lokales_ducking: leiser waehrend Wake Word und Antwort. Nur das <audio>-Element wird leiser; gemeldet wird
        weiter die Basis-Lautstaerke."""
        neu = DUCK_FAKTOR if an else 1.0
        if neu != self.faktor:
            self.faktor = neu
            if self.sid:
                self.d.melden()

    def stoppen(self, grund):
        """Sofort Schluss (gesperrt, entkoppelt, getrennt, kein Kontakt): ohne Meldung - Saga ist dann nicht erreichbar oder
        entscheidet selbst."""
        if not self.sid and self.soll == "stop":
            return
        self.log(f"saga-raum: Wiedergabe beendet ({grund})")
        self._leeren()
        self.d.melden()

    def _leeren(self):
        self._alt_sid = self.sid or self._alt_sid
        self.gen += 1
        self.sid = self.kennung = ""
        self.soll = "stop"
        self.meta = {}
        self.ui = {"state": "idle", "pos": None, "dauer": None}
        self.spielt_seit = None
        self.neu = 0
        self._verb += 1                       # laufende Durchreichung endet
        if self._neu_handle is not None:
            self._neu_handle.cancel()
            self._neu_handle = None

    def _beenden(self, fehler=""):
        """Strom ist zu Ende (oder gescheitert): idle melden (mit Fehler, wenn es keiner der normalen Wege war)."""
        self._leeren()
        self.fehler = fehler
        self._geaendert()

    # --- Befehle -------------------------------------------------------------------------------------------------------
    def deckel_setzen(self, d):
        d = _zahl(d, 0, 1)
        if d == self.deckel:
            return
        self.deckel = d
        if d is not None and self.basis > d:
            self.basis = d                    # ein steigender Deckel kappt die laufende Lautstaerke sofort
            if self.sid:
                self._anstossen()
        if self.sid:
            self.d.melden()

    def anwenden(self, antwort):
        """Antwort des Long-Polls: Epoche, Deckel, dann die neuen Befehle in der Reihenfolge ihrer Nummern."""
        ep = antwort.get("epoche")
        if isinstance(ep, str) and EPOCHE_RX.fullmatch(ep) and ep != self.epoche:
            self.epoche, self.nach = ep, 0    # Saga hat neu angefangen zu zaehlen
        self.deckel_setzen(antwort.get("deckel"))
        roh = antwort.get("befehle")
        liste = [b for b in (roh if isinstance(roh, list) else [])[:BEFEHLE_MAX] if isinstance(b, dict)
                 and isinstance(b.get("n"), int) and not isinstance(b.get("n"), bool)]
        for b in sorted(liste, key=lambda x: x["n"]):
            if b["n"] <= self.nach:
                continue
            self.nach = b["n"]
            try:
                self._befehl(b)
            except Exception as ex:  # noqa: BLE001 - ein kaputter Befehl stoppt nie die Schleife
                self.log(f"saga-raum: Wiedergabebefehl nicht angewendet ({type(ex).__name__})")

    def _befehl(self, b):
        art = b.get("art")
        if art == "play_media":
            sid = b.get("strom")
            rest = _zahl(b.get("gueltig_s"), -1e9, 1e9)
            if not isinstance(sid, str) or not STROM_RX.fullmatch(sid) or (rest is not None and rest <= 0):
                return
            self._leeren()                         # zaehlt "gen" weiter: der alte lokale Pfad ist sofort ungueltig
            self.sid, self.kennung = sid, secrets.token_urlsafe(16)
            self.soll, self.strom_ok, self.fehler = "play", True, ""
            self.meta = {"titel": _text(b.get("titel"), TITEL_MAX), "kuenstler": _text(b.get("kuenstler"), TITEL_MAX),
                         "album": _text(b.get("album"), TITEL_MAX)}
            self.ui = {"state": "buffering", "pos": None, "dauer": None}
            lv = _zahl(b.get("lautstaerke"), 0, 1)
            if lv is not None:
                self.basis = lv if self.deckel is None else min(lv, self.deckel)
            self.log("saga-raum: Wiedergabe startet")
        elif art == "play":
            if self.sid:
                self.soll = "play"
        elif art == "pause":
            if self.sid:
                self.soll = "pause"
        elif art == "stop":
            if not self.sid:
                return
            self._beenden()
            return
        elif art == "volume_set":
            lv = _zahl(b.get("level"), 0, 1)
            if lv is None:
                return
            self.basis = lv if self.deckel is None else min(lv, self.deckel)
        elif art == "volume_mute":
            if not isinstance(b.get("muted"), bool):
                return
            self.stumm = b["muted"]
        else:
            return
        self._geaendert()

    async def _schlafen(self, s):
        await asyncio.sleep(max(0.0, s))

    async def _befehle_lauf(self):
        off = Backoff(*self.offline_backoff, rng=self.rng)
        sperre = Backoff(*self.sperre_backoff, rng=self.rng)
        alt = Backoff(*self.alt_backoff, rng=self.rng)
        while True:
            start = time.monotonic()
            try:
                if self.d.phase != "betrieb":
                    await self._schlafen(self.leer_warten_s)
                    continue
                try:
                    token = await asyncio.to_thread(self.d._token)
                except geheim.Unlesbar:
                    await self._schlafen(10.0)
                    continue
                if token is None:
                    await self._schlafen(self.leer_warten_s)
                    continue
                antwort = await self.d._client().medien_befehle(token, self.nach, self.epoche)
            except asyncio.CancelledError:
                raise
            except Entkoppelt:
                await self._schlafen(5.0)             # der Hauptablauf loescht das Token
                continue
            except (Gesperrt, NichtAngemeldet):
                self.stoppen("gesperrt")
                await self._schlafen(sperre.naechste())
                continue
            except ZuViele as ex:
                await self._schlafen(ex.retry_s)
                continue
            except Abgelehnt as ex:
                if ex.status in (404, 405):           # aelterer Server: Endpunkt unbekannt - lange warten, alles andere laeuft
                    if self.unterstuetzt:
                        self.log("saga-raum: Server kennt die Wiedergabe nicht - pausiert")
                    self.unterstuetzt = False
                    await self._schlafen(alt.naechste())
                else:
                    await self._schlafen(off.naechste())
                continue
            except SagaFehler:
                await self._schlafen(off.naechste())
                continue
            except Exception as ex:  # noqa: BLE001 - nie den Dienst stoppen; nur der Typ ins Journal
                self.log(f"saga-raum: Wiedergabe-Abfrage ({type(ex).__name__})")
                await self._schlafen(off.naechste())
                continue
            off.zuruecksetzen()
            sperre.zuruecksetzen()
            alt.zuruecksetzen()
            self.unterstuetzt = True
            self.kontakt_ok = time.monotonic()
            self.anwenden(antwort if isinstance(antwort, dict) else {})
            rest = self.zyklus_min_s - (time.monotonic() - start)
            if rest > 0:
                await self._schlafen(rest)

    # --- Meldungen an Saga -----------------------------------------------------------------------------------------------
    def _meldung(self):
        sid = self.sid or self._alt_sid
        state = (self.ui["state"] if self.sid else "idle")
        basis = self.basis if self.deckel is None else min(self.basis, self.deckel)
        d = {"state": state if state in ("idle", "playing", "paused", "buffering") else "idle", "volume": round(basis, 3),
             "muted": self.stumm, "fehler": self.fehler[:40]}
        if self.sid and self.ui["pos"] is not None:
            d["position"] = round(self.ui["pos"], 1)
        if self.sid and self.ui["dauer"] is not None:
            d["duration"] = round(self.ui["dauer"], 1)
        if sid:
            d["strom"] = sid
        return d

    async def _melde_lauf(self):
        fehl = Backoff(1.0, 10.0, rng=self.rng)
        while True:
            try:
                await asyncio.wait_for(self._ev.wait(), timeout=self.melden_takt_s)
            except asyncio.TimeoutError:
                if self.sid and self.ui["state"] in AKTIV:
                    self._wunsch = True              # regelmaessig, solange etwas spielt
            self._ev.clear()
            if not self._wunsch:
                continue
            gap = self.melden_min_s - (time.monotonic() - self._letzte)
            if gap > 0:
                await self._schlafen(gap)
            try:
                token = await asyncio.to_thread(self.d._token)
                if token is None or self.d.phase != "betrieb":
                    self._wunsch = False
                    continue
                self._wunsch = False
                body = self._meldung()
                await self.d._client().medien_meldung(token, body)
            except asyncio.CancelledError:
                raise
            except geheim.Unlesbar:
                continue
            except (Entkoppelt, Gesperrt, NichtAngemeldet, Abgelehnt):
                continue                              # Hauptablauf und Long-Poll behandeln das; keine Wiederholung im Kreis
            except SagaFehler:
                self._wunsch = True                   # spaeter noch einmal (ZuViele, Offline)
                await self._schlafen(fehl.naechste())
                continue
            except Exception as ex:  # noqa: BLE001
                self.log(f"saga-raum: Wiedergabe-Meldung ({type(ex).__name__})")
                self._wunsch = True
                await self._schlafen(fehl.naechste())
                continue
            fehl.zuruecksetzen()
            self._letzte = time.monotonic()
            self.kontakt_ok = self._letzte
            self.meldungen.append(body)
            del self.meldungen[:-50]
            # Nur die Meldung "idle" mit dem aktuellen Fehler loescht ihn. Eine Meldung, die vor dem Ende gebaut wurde und erst
            # danach quittiert wird, darf den Fehler nicht verschlucken (3229).
            if not self.sid and body["state"] == "idle" and body["fehler"] == self.fehler[:40]:
                self._alt_sid = ""
                self.fehler = ""

    async def _wache(self):
        """Display offline: nichts spielt still weiter. Ohne Kontakt zu Saga laenger als kontakt_max_s wird die Wiedergabe beendet
        (der Fehler geht mit der naechsten erfolgreichen Meldung raus)."""
        while True:
            await self._schlafen(self.wache_s)
            if self.sid and time.monotonic() - self.kontakt_ok > self.kontakt_max_s:
                self.log("saga-raum: Wiedergabe beendet (kein Kontakt zu Saga)")
                self._leeren()
                self.fehler = "kontakt_verloren"
                self._geaendert()

    # --- Ereignisse der Oberflaeche ----------------------------------------------------------------------------------------
    def ui_ereignis(self, m):
        """Nachricht der Oberflaeche ueber den lokalen WebSocket. Nur zur aktuellen Quelle (gen) und nur bekannte Ereignisse."""
        if not isinstance(m, dict) or m.get("t") != "audio" or not isinstance(m.get("gen"), int) or isinstance(m.get("gen"), bool) \
                or m["gen"] != self.gen or not self.sid:
            return
        e = m.get("e")
        pos, dauer = _zahl(m.get("pos"), 0, 1e7), _zahl(m.get("dauer"), 0, 1e7)
        self.ereignisse.append(e)
        del self.ereignisse[:-50]
        if pos is not None:
            self.ui["pos"] = pos
        self.ui["dauer"] = dauer
        if e == "time":
            return
        if e == "playing":
            self.ui["state"] = "playing"
            if self.spielt_seit is None:
                self.spielt_seit = time.monotonic()
            self._anstossen()
        elif e == "pause":
            if self.soll == "pause":
                self.ui["state"] = "paused"
                self._anstossen()
        elif e == "waiting":
            self.ui["state"] = "buffering"
            self._anstossen()
        elif e == "ended":
            if dauer is not None and pos is not None and pos >= dauer - ENDE_TOLERANZ_S:
                self._beenden()                       # ein Strom mit bekannter Laenge ist zu Ende
            else:
                self._abriss("stream_abgerissen")     # ein Dauerstrom (Flow) ist abgerissen
        elif e == "error":
            c = m.get("code")
            self.log(f"saga-raum: Wiedergabefehler im Browser (MediaError {c if isinstance(c, int) and 0 <= c <= 4 else '?'})")
            self._abriss("stream_abgerissen")
        elif e == "blockiert":
            self._beenden("autoplay_blockiert")

    def _abriss(self, grund):
        """Einmal (hoechstens NEU_MAX-mal) mit Wartezeit neu verbinden, solange Saga den Strom noch kennt."""
        if not self.strom_ok:
            self._beenden("strom_ungueltig")
            return
        if self.spielt_seit is not None and time.monotonic() - self.spielt_seit > self.stabil_s:
            self.neu = 0
        if self.neu >= NEU_MAX:
            self._beenden(grund)
            return
        self.neu += 1
        self.spielt_seit = None
        self.ui["state"] = "buffering"
        warten = self.neu_warten_s[min(self.neu - 1, len(self.neu_warten_s) - 1)]
        gen = self.gen
        self.kennung = ""                             # der alte lokale Pfad gilt ab jetzt nicht mehr
        self._verb += 1
        if self._neu_handle is not None:
            self._neu_handle.cancel()
        self._neu_handle = asyncio.get_running_loop().call_later(warten, self._neu_jetzt, gen)
        self._anstossen()
        self.d.melden()

    def _neu_jetzt(self, gen):
        self._neu_handle = None
        if gen != self.gen or not self.sid:
            return
        self.gen += 1
        self.kennung = secrets.token_urlsafe(16)
        self.d.melden()

    # --- Durchreichen des Stroms (nur 127.0.0.1, siehe web.py) --------------------------------------------------------------
    async def strom(self, request):
        """GET /strom/<kennung>: der aktuelle Strom von Saga. Nur die aktuelle Kennung (jede neue Quelle macht die alte ungueltig),
        nur eine Verbindung zur Zeit (die neueste gewinnt). Das Token bleibt im Dienst."""
        kennung = request.match_info.get("kennung", "")
        if not self.sid or not self.kennung or not kennung.isascii() or \
                not secrets.compare_digest(kennung.encode(), self.kennung.encode()):
            return web.Response(status=404, text="kein Strom")
        if request.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            return web.Response(status=403, text="falscher Ursprung")
        sid, kenn = self.sid, self.kennung
        rng = request.headers.get("Range", "").strip()
        rng = rng if RANGE_RX.fullmatch(rng) else ""
        self._verb += 1
        mine = self._verb
        try:
            token = await asyncio.to_thread(self.d._token)
        except geheim.Unlesbar:
            return web.Response(status=503, text="Token nicht lesbar")
        if token is None:
            return web.Response(status=409, text="nicht gekoppelt")
        try:
            async with await self.d._client().strom_oeffnen(token, sid, rng) as r:
                if r.status == 404:
                    self.strom_ok = False                 # Saga kennt den Strom nicht mehr (ersetzt, abgelaufen, gestoppt)
                    return web.Response(status=404, text="kein Strom")
                ct = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if r.status not in (200, 206) or not (ct.startswith("audio/") or ct == "application/ogg") \
                        or (r.headers.get("Content-Encoding") or "identity").strip().lower() not in ("", "identity"):
                    self.log(f"saga-raum: Strom abgelehnt (Status {r.status})")
                    return web.Response(status=502, text="Strom nicht nutzbar")
                resp = web.StreamResponse(status=r.status)
                resp.content_type = ct
                for k in ("Content-Range", "Accept-Ranges"):
                    v = r.headers.get(k)
                    if v and re.fullmatch(r"[0-9a-zA-Z /*-]{1,60}", v):
                        resp.headers[k] = v
                cl = r.headers.get("Content-Length", "")
                if cl.isdigit() and len(cl) <= 15:
                    resp.content_length = int(cl)
                resp.headers["Cache-Control"] = "no-store"
                resp.headers["X-Content-Type-Options"] = "nosniff"
                resp.headers["Cross-Origin-Resource-Policy"] = "same-origin"
                await resp.prepare(request)
                try:
                    async for teil in r.content.iter_any():
                        if self._verb != mine or self.kennung != kenn:
                            break                         # neue Quelle, stop oder neuere Verbindung
                        await resp.write(teil)
                    await resp.write_eof()
                except (aiohttp.ClientError, asyncio.TimeoutError, ConnectionError, OSError):
                    pass
                return resp
        except (SagaFehler, ValueError):
            return web.Response(status=502, text="Strom nicht erreichbar")
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError):
            return web.Response(status=502, text="Strom nicht erreichbar")
