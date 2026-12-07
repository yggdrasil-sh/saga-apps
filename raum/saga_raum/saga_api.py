"""HTTPS-Client fuer die Raum-API (/api/raum/v1/...) - nur zur konfigurierten Saga-Adresse.

- System-Zertifikatsspeicher (ssl.create_default_context), keine Proxys aus der Umgebung, keine Cookies.
- Keine Weiterleitungen: jede 3xx-Antwort ist ein Fehler (so kann auch kein anderer Host erreicht werden).
- Antworten hoechstens ANTWORT_MAX Byte. Tokens und Inhalte erscheinen nie in Logs.

Fehler (Entscheidung zu Bugs-DB 2957 / Ticket 2965):
  Entkoppelt      401 raum_entkoppelt - der EINZIGE Fall, in dem das Display sein Token loescht
  NichtAngemeldet 401 raum_anmeldung_fehlt oder ein 401 ohne bekannten Code (fremder Proxy) - Token bleibt
  Gesperrt        403 raum_gesperrt / raum_konto_gesperrt / raum_nicht_erlaubt - Token bleibt
  ZuViele         429 (Retry-After)
  Offline         Netz, TLS, Zeitueberschreitung, 5xx, Weiterleitung, unlesbare Antwort
  HaFehler        502 raum_ha_fehler (Knopf einer HA-Aktion, 3082) - Unterart von Offline, "error" ist der ehrliche Satz
  Abgelehnt       sonstige 4xx (z. B. raum_koppeln_abgelehnt bei status, raum_entzogen beim Abhaken)"""
import asyncio
import json
import re
import ssl
import urllib.parse

import aiohttp

ANTWORT_MAX = 2 * 1024 * 1024
TIMEOUT_S = 15
SPRACHE_TIMEOUT_S = 50          # Server: hoechstens 45 s je Anfrage
HOEREN_TIMEOUT_S = 40
BASIS = "/api/raum/v1/"
KANN = ("nachlesen", "player")  # 3053/3128: was diese Oberflaeche kann (Karten, Display-Aktion player); aeltere Server ignorieren das Feld
# 3082: /zustand?kann=ha - Saga (ab 2962) liefert dann "aktionen" und "ha_anzeigen"; aeltere Server ignorieren unbekannte
# Query-Parameter (FastAPI) und liefern die Listen leer wie bisher
# 3051: "medien" - die Kachel "Jetzt laeuft": Saga liefert dann "medien" (Player dieses Displays) und laesst die Medien-Knoepfe und
# Player-Anzeigen aus "aktionen"/"ha_anzeigen" weg; aeltere Server kennen es nicht und liefern wie bisher
# 3172: "stimme" - Saga liefert dann "stimme" {anbieter, raten} (Cloud-Stimme je Display); aeltere Server ignorieren es
# 3192: "bibliothek" - Saga nennt je Player, ob er eine Bibliothek hat (Playlists, Alben, Kuenstler, Titel); aeltere Server ignorieren es
KANN_ZUSTAND = ("ha", "medien", "stimme", "bibliothek")
COVER_MAX = 1024 * 1024 + 64 * 1024     # Saga liefert hoechstens 1 MiB
COVER_TYPEN = {"image/png", "image/jpeg", "image/webp", "image/gif"}
DUCKING_TIMEOUT_S = 3
CODE_HA_FEHLER = "raum_ha_fehler"
CODE_ENTKOPPELT = "raum_entkoppelt"
CODE_ANMELDUNG_FEHLT = "raum_anmeldung_fehlt"
CODES_GESPERRT = ("raum_gesperrt", "raum_konto_gesperrt", "raum_nicht_erlaubt")
CODE_KOPPELN_ABGELEHNT = "raum_koppeln_abgelehnt"


_MID_RX = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
# 3128: Wiedergabe auf dem Display selbst (Saga-Bruecke): Befehle per Long-Poll, Zustandsmeldung, Strom ueber Saga
BEFEHLE_TIMEOUT_S = 40          # Server haelt den Long-Poll hoechstens 25 s
MELDUNG_TIMEOUT_S = 6
STROM_LESE_S = 35               # Leerlauf im Strom: Saga beendet nach 30 s ohne Daten selbst
STROM_RX = re.compile(r"[A-Za-z0-9_-]{16,64}")
EPOCHE_RX = re.compile(r"[0-9a-f]{1,16}")
RANGE_RX = re.compile(r"bytes=\d{1,15}-\d{0,15}")
# 3172: Cloud-Stimme ueber Saga (POST /stimme). Die Frist bis zum ersten Ton (1,5 s) setzt der Sprach-Rechner durch und
# bricht dann ab; hier nur grosszuegige Grenzen gegen Haenger (Saga: erstes Byte nach 5-10 s, gesamt 30 s)
STIMME_TIMEOUT_S = 35
STIMME_LESE_S = 12
STIMME_MAX = 10 * 1024 * 1024
STIMME_STUECK = 32 * 1024
STIMME_GRUENDE = ("aus", "kein_schluessel", "anfrage", "kontingent", "zu_viele", "schluessel", "anbieter", "zeit",
                  "stimme_unbekannt")          # 3172b: ElevenLabs kennt die eingestellte Stimme nicht


def _mid(mid):
    """Kennung eines Players (aus /zustand): nur harmlose Zeichen, nie ein Pfad."""
    if not isinstance(mid, str) or not _MID_RX.fullmatch(mid):
        raise ValueError("ungueltige Kennung")
    return mid


class SagaFehler(Exception):
    def __init__(self, status=0, code="", daten=None, text=""):
        super().__init__(f"{type(self).__name__} {status} {code}".strip())
        self.status, self.code, self.daten, self.text = status, code, daten or {}, text


class Offline(SagaFehler):
    pass


class Entkoppelt(SagaFehler):
    pass


class NichtAngemeldet(SagaFehler):
    pass


class Gesperrt(SagaFehler):
    pass


class ZuViele(SagaFehler):
    def __init__(self, *a, retry_s=60, **kw):
        super().__init__(*a, **kw)
        self.retry_s = retry_s


class Abgelehnt(SagaFehler):
    pass


class HaFehler(Offline):
    """502 raum_ha_fehler: Home Assistant hat die Aktion nicht ausgefuehrt. Fuer alle anderen Wege bleibt es Offline."""


class StimmeFehler(SagaFehler):
    """3172: Synthese ueber Saga nicht moeglich. grund ist ein kurzer Rueckfall-Grund fuer Rechner und Journal (nie Text)."""

    def __init__(self, status, grund):
        super().__init__(status, grund)
        self.grund = grund


def stimme_grund(status, d):
    """Antwort von POST /stimme (kein 200) -> Rueckfall-Grund. Saga: {"fehler": ...}; Fehler der Display-Anmeldung kommen
    als {error, code} (401/403); ein Server ohne den Endpunkt antwortet 404."""
    f = d.get("fehler") if isinstance(d, dict) else None
    if not isinstance(f, str) and isinstance(d, dict) and isinstance(d.get("detail"), dict):
        f = d["detail"].get("fehler")
    if f in STIMME_GRUENDE:
        return f
    return {404: "alt", 401: "anmeldung", 403: "anmeldung", 429: "zu_viele", 400: "anfrage", 0: "offline"}.get(status, "fehler")


def _l16_passt(typ, rate):
    """Content-Type audio/L16 (ohne WAV-Kopf), mono, in der angefragten Rate (fehlende Parameter: ok)."""
    teile = [t.strip().lower() for t in (typ or "").split(";")]
    if teile[0] != "audio/l16":
        return False
    for t in teile[1:]:
        k, _, v = t.partition("=")
        if (k == "rate" and v != str(rate)) or (k == "channels" and v != "1"):
            return False
    return True


def einordnen(status, d, retry_after=None):
    """HTTP-Status + JSON -> Ausnahme (oder None bei 2xx)."""
    if 200 <= status < 300:
        return None
    code = d.get("code") if isinstance(d, dict) and isinstance(d.get("code"), str) else ""
    text = d.get("error") if isinstance(d, dict) and isinstance(d.get("error"), str) else ""
    if status == 401:
        if code == CODE_ENTKOPPELT:
            return Entkoppelt(status, code, d, text)
        if code == CODE_KOPPELN_ABGELEHNT:
            return Abgelehnt(status, code, d, text)
        return NichtAngemeldet(status, code, d, text)          # raum_anmeldung_fehlt und unbekannte 401
    if status == 403 and code in CODES_GESPERRT:
        return Gesperrt(status, code, d, text)
    if status == 429:
        try:
            r = int(retry_after) if retry_after is not None else int(d.get("retry_s", 60))
        except (TypeError, ValueError):
            r = 60
        return ZuViele(status, code, d, text, retry_s=max(1, min(r, 3600)))
    if status == 502 and code == CODE_HA_FEHLER:
        return HaFehler(status, code, d, text)
    if status >= 500 or 300 <= status < 400:
        return Offline(status, code, d, text)
    return Abgelehnt(status, code, d, text)


class SagaClient:
    def __init__(self, adresse, version, ssl_kontext=None, timeout_s=TIMEOUT_S):
        if not adresse.startswith("https://"):
            raise ValueError("nur https")
        self.adresse = adresse.rstrip("/")
        self.version = version
        self._ssl = ssl_kontext or ssl.create_default_context()
        self._timeout = aiohttp.ClientTimeout(total=timeout_s, connect=min(10, timeout_s))
        self._session = None

    async def _sitzung(self):
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(
                connector=aiohttp.TCPConnector(ssl=self._ssl, limit=8),
                timeout=self._timeout, trust_env=False, cookie_jar=aiohttp.DummyCookieJar(),
                headers={"User-Agent": f"saga-raum/{self.version}", "Accept": "application/json"})
        return self._session

    async def schliessen(self):
        if self._session is not None and not self._session.closed:
            await self._session.close()

    def url(self, pfad):
        if not pfad.startswith(BASIS) or ".." in pfad or "//" in pfad:
            raise ValueError("Pfad ausserhalb der Raum-API")
        return self.adresse + pfad

    async def anfrage(self, methode, pfad, body=None, token=None, timeout_s=None, roh=None, roh_typ=None):
        """-> dict (2xx) oder SagaFehler. roh/roh_typ: Koerper als Bytes (z. B. audio/wav) statt JSON."""
        url = self.url(pfad)
        headers = {}
        if token:
            headers["Authorization"] = "Bearer " + token
        kw = {"headers": headers, "allow_redirects": False}
        if timeout_s is not None:
            kw["timeout"] = aiohttp.ClientTimeout(total=timeout_s, connect=min(10, timeout_s))
        if roh is not None:
            kw["data"] = roh
            headers["Content-Type"] = roh_typ or "application/octet-stream"
        elif body is not None:
            kw["data"] = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        s = await self._sitzung()
        try:
            async with s.request(methode, url, **kw) as r:
                # read(n) liefert nur, was gerade gepuffert ist: bis zum Ende (oder ueber die Grenze) weiterlesen
                roh = bytearray()
                while len(roh) <= ANTWORT_MAX:
                    teil = await r.content.read(ANTWORT_MAX + 1 - len(roh))
                    if not teil:
                        break
                    roh += teil
                status, retry = r.status, r.headers.get("Retry-After")
        except (aiohttp.ClientError, asyncio.TimeoutError, ssl.SSLError, OSError) as ex:
            raise Offline(0, type(ex).__name__) from None
        if len(roh) > ANTWORT_MAX:
            raise Offline(status, "zu_gross")
        try:
            d = json.loads(bytes(roh).decode("utf-8")) if roh else {}
        except (UnicodeDecodeError, ValueError):
            d = None
        if 200 <= status < 300 and not isinstance(d, dict):
            raise Offline(status, "unlesbar")
        fehler = einordnen(status, d if isinstance(d, dict) else {}, retry)
        if fehler is not None:
            raise fehler
        return d

    # --- Endpunkte ------------------------------------------------------------------------------------------------
    async def koppeln_start(self, pubkey_b64):
        return await self.anfrage("POST", BASIS + "koppeln/start", {"pubkey": pubkey_b64, "app_version": self.version})

    async def koppeln_status(self, pid, geheimnis, challenge, signatur_b64):
        return await self.anfrage("POST", BASIS + "koppeln/status", {"pid": pid, "abhol_geheimnis": geheimnis,
                                                                    "challenge": challenge, "signatur": signatur_b64})

    async def hallo(self, token, wach=None):
        """Lebenszeichen mit App-Version; 3188: dazu die Wake-Word-Modelle des Rechners ({"wachwoerter": [{id, name}],
        "wachwort": id}), sobald er sie gemeldet hat. Aeltere Server lesen nur app_version."""
        body = {"app_version": self.version}
        if wach:
            body.update(wach)
        return await self.anfrage("POST", BASIS + "hallo", body, token)

    async def zustand(self, token):
        return await self.anfrage("GET", BASIS + "zustand?kann=" + ",".join(KANN_ZUSTAND), None, token)

    async def entkoppeln(self, token):
        return await self.anfrage("POST", BASIS + "entkoppeln", {}, token)

    async def abhaken(self, token, liste, eintrag):
        return await self.anfrage("POST", BASIS + f"liste/{int(liste)}/abhaken", {"eintrag": int(eintrag)}, token)

    async def oeffnen(self, token, liste, eintrag):
        return await self.anfrage("POST", BASIS + f"liste/{int(liste)}/oeffnen", {"eintrag": int(eintrag)}, token)

    async def eintrag(self, token, liste, text):
        return await self.anfrage("POST", BASIS + f"liste/{int(liste)}/eintrag", {"text": text}, token)

    async def rueckgaengig(self, token, rg):
        return await self.anfrage("POST", BASIS + "rueckgaengig", {"token": rg}, token)

    async def ha_aktion(self, token, aid):
        """3082: Knopf einer freigegebenen HA-Aktion -> {ok, aktion, sagen, rueckgaengig, gueltig}."""
        return await self.anfrage("POST", BASIS + "ha/aktion", {"id": aid}, token)

    # --- Medien (3051) -----------------------------------------------------------------------------------------------
    async def medien_befehl(self, token, mid, befehl, daten=None):
        """POST /medien/{id}/befehl {befehl, ...} -> {ok}; Saga prueft Freigabe und supported_features erneut. daten (3128): sek, an,
        modus bzw. wert der Befehle spulen, zufall, wiederholen, lautstaerke (der Dienst hat sie schon geprueft)."""
        return await self.anfrage("POST", BASIS + f"medien/{_mid(mid)}/befehl", dict(daten or {}, befehl=befehl), token)

    async def medien_cover(self, token, mid, v):
        """GET /medien/{id}/cover?v= -> (typ, bytes) oder SagaFehler. Nur Bildtypen aus COVER_TYPEN, hoechstens COVER_MAX Byte,
        keine Weiterleitung (wie alle Aufrufe hier)."""
        return await self._bild(self.url(BASIS + f"medien/{_mid(mid)}/cover") + "?v=" + urllib.parse.quote(str(v)[:20], safe=""), token)

    async def _bild(self, url, token):
        s = await self._sitzung()
        try:
            async with s.get(url, headers={"Authorization": "Bearer " + token, "Accept": "image/*"}, allow_redirects=False) as r:
                roh = bytearray()
                while len(roh) <= COVER_MAX:
                    teil = await r.content.read(COVER_MAX + 1 - len(roh))
                    if not teil:
                        break
                    roh += teil
                status, typ, retry = r.status, (r.headers.get("Content-Type") or "").split(";")[0].strip().lower(), r.headers.get("Retry-After")
        except (aiohttp.ClientError, asyncio.TimeoutError, ssl.SSLError, OSError) as ex:
            raise Offline(0, type(ex).__name__) from None
        if 200 <= status < 300:
            if len(roh) > COVER_MAX or typ not in COVER_TYPEN or not roh:
                raise Offline(status, "kein_bild")
            return typ, bytes(roh)
        try:
            d = json.loads(bytes(roh).decode("utf-8")) if roh else {}
        except (UnicodeDecodeError, ValueError):
            d = {}
        raise einordnen(status, d if isinstance(d, dict) else {}, retry) or Offline(status, "unbekannt")

    # --- Bibliothek (3192) ---------------------------------------------------------------------------------------------
    async def bibliothek(self, token, mid, k=None):
        """GET /medien/{id}/bibliothek[?k=] -> {ordner} (ohne k) bzw. {titel, art, eintraege, gekappt}; k ist eine Kennung aus einer
        frueheren Antwort (16 Hex, der Dienst hat sie schon geprueft)."""
        pfad = BASIS + f"medien/{_mid(mid)}/bibliothek" + ("?k=" + urllib.parse.quote(str(k), safe="") if k else "")
        return await self.anfrage("GET", pfad, None, token)

    async def bibliothek_suche(self, token, mid, q):
        return await self.anfrage("GET", BASIS + f"medien/{_mid(mid)}/bibliothek/suche?q=" + urllib.parse.quote(str(q), safe=""), None, token)

    async def bibliothek_spielen(self, token, mid, k, enqueue):
        """POST /medien/{id}/bibliothek/spielen {k, enqueue: play|next} -> {ok}"""
        return await self.anfrage("POST", BASIS + f"medien/{_mid(mid)}/bibliothek/spielen", {"k": k, "enqueue": enqueue}, token)

    async def bibliothek_bild(self, token, mid, k):
        """GET /medien/{id}/bibliothek/bild?k= -> (typ, bytes) oder SagaFehler (wie medien_cover)."""
        return await self._bild(self.url(BASIS + f"medien/{_mid(mid)}/bibliothek/bild") + "?k=" + urllib.parse.quote(str(k)[:20], safe=""), token)

    async def ducking(self, token, an):
        """POST /ducking {an} - Wake Word bzw. Ende der Antwort; Saga antwortet sofort, die Frist ist kurz."""
        return await self.anfrage("POST", BASIS + "ducking", {"an": bool(an)}, token, timeout_s=DUCKING_TIMEOUT_S)

    # --- Wiedergabe auf dem Display (3128) ----------------------------------------------------------------------------
    async def medien_befehle(self, token, nach, epoche):
        """GET /medien/befehle?nach=&epoche= (Long-Poll, bis 25 s) -> {epoche, befehle, deckel, jetzt}. Aeltere Server kennen
        den Pfad nicht: 404 -> Abgelehnt."""
        e = epoche if isinstance(epoche, str) and EPOCHE_RX.fullmatch(epoche) else ""
        q = f"nach={max(0, int(nach))}" + (f"&epoche={e}" if e else "")
        return await self.anfrage("GET", BASIS + "medien/befehle?" + q, None, token, timeout_s=BEFEHLE_TIMEOUT_S)

    async def medien_meldung(self, token, d):
        """POST /medien/meldung {state, position, duration, volume, muted, fehler, strom} -> {ok}."""
        return await self.anfrage("POST", BASIS + "medien/meldung", d, token, timeout_s=MELDUNG_TIMEOUT_S)

    async def strom_oeffnen(self, token, sid, rng=None):
        """GET /medien/strom/<id> -> offene aiohttp-Antwort (Aufrufer: "async with"; Status, Kopf und Koerper prueft er selbst).
        Das Token geht nur in diesen Kopf zu Saga - nie in eine Adresse, die jemand anderes sieht. Keine Weiterleitung."""
        if not isinstance(sid, str) or not STROM_RX.fullmatch(sid):
            raise ValueError("ungueltige Strom-ID")
        h = {"Authorization": "Bearer " + token, "Accept": "audio/*"}
        if rng and RANGE_RX.fullmatch(rng):
            h["Range"] = rng
        s = await self._sitzung()
        return s.get(self.url(BASIS + "medien/strom/" + sid), headers=h, allow_redirects=False,
                     timeout=aiohttp.ClientTimeout(total=None, connect=10, sock_read=STROM_LESE_S))

    # --- Cloud-Stimme (3172) ------------------------------------------------------------------------------------------
    async def stimme(self, token, text, rate):
        """POST /stimme {text, rate} -> asynchroner Iterator ueber PCM-Stuecke (S16LE mono, rate) oder StimmeFehler.
        Bricht der Aufrufer ab (aclose, Task abgebrochen), schliesst die Verbindung - Saga beendet dann den Abruf beim
        Anbieter. Ein Fehler nach dem ersten Stueck -> StimmeFehler "abbruch"; ein sauber, aber kuerzer beendeter Strom
        ist nicht erkennbar und endet normal."""
        h = {"Authorization": "Bearer " + token, "Content-Type": "application/json", "Accept": "audio/L16"}
        body = json.dumps({"text": text, "rate": int(rate)}).encode("utf-8")
        to = aiohttp.ClientTimeout(total=STIMME_TIMEOUT_S, connect=5, sock_read=STIMME_LESE_S)
        menge = 0
        s = await self._sitzung()
        try:
            async with s.post(self.url(BASIS + "stimme"), data=body, headers=h, allow_redirects=False, timeout=to) as r:
                if r.status != 200:
                    roh = await r.content.read(64 * 1024)
                    try:
                        d = json.loads(roh.decode("utf-8")) if roh else {}
                    except (UnicodeDecodeError, ValueError):
                        d = {}
                    raise StimmeFehler(r.status, stimme_grund(r.status, d if isinstance(d, dict) else {}))
                if not _l16_passt(r.headers.get("Content-Type"), rate):
                    raise StimmeFehler(r.status, "format")
                while True:
                    teil = await r.content.read(STIMME_STUECK)
                    if not teil:
                        break
                    menge += len(teil)
                    if menge > STIMME_MAX:
                        raise StimmeFehler(200, "zu_gross")
                    yield teil
        except (aiohttp.ClientError, asyncio.TimeoutError, ssl.SSLError, OSError):
            raise StimmeFehler(0, "abbruch" if menge else "offline") from None

    # --- Sprache (Ticket 2966) --------------------------------------------------------------------------------------
    async def sprache(self, token, text, sprache=None, gespraech=None):
        """POST /sprache {text, kann, sprache?, gespraech?} -> {sagen, sprache, karten, client_actions, weiter_zuhoeren,
        gespraech}. Der Server rechnet bis 45 s (Modell mit Werkzeugen) - eigene, laengere Frist."""
        body = {"text": text, "kann": list(KANN)}
        if sprache:
            body["sprache"] = sprache
        if gespraech:
            body["gespraech"] = gespraech
        return await self.anfrage("POST", BASIS + "sprache", body, token, timeout_s=SPRACHE_TIMEOUT_S)

    async def hoeren_status(self, token):
        return await self.anfrage("GET", BASIS + "hoeren", None, token)

    async def hoeren(self, token, wav, sprache):
        """Rueckfall: Aufnahme (WAV, nur im Arbeitsspeicher) -> {text, dur, lang, cut}."""
        lang = sprache if sprache in ("de", "en", "es", "ru", "th") else "de"
        return await self.anfrage("POST", BASIS + "hoeren?lang=" + lang, None, token, timeout_s=HOEREN_TIMEOUT_S,
                                  roh=wav, roh_typ="audio/wav")
