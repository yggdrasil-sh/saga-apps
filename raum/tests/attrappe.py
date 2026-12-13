"""Server-Attrappe fuer die Tests von saga-raum: bildet die Raum-API des Saga-Servers nach (saga/raum_koppeln.py,
saga/raum.py, saga/raum_daten.py, Spezifikation v1) - mit echter Ed25519-Pruefung, Herausforderungen und dem Vertrag der
Token-Rotation. Steuerung fuer Tests: einloesen(), erzwingen(), verlieren, lehne_ab, aufrufe.

Nur fuer Tests (HTTPS mit selbst erzeugtem Zertifikat auf 127.0.0.1)."""
import asyncio
import base64
import datetime
import hashlib
import ipaddress
import os
import secrets
import ssl
import struct
import tempfile
import time
import zlib

from aiohttp import web
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.x509.oid import NameOID

ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
SIG_PREFIX = "saga-raum-koppeln|v1|"
BODY = web.RequestKey("body", dict)


def _png(n, farbe):
    """Einfarbiges PNG (n x n) - nur fuer die Bilder der Bibliothek-Tests."""
    zeile = b"\x00" + bytes(farbe) * n

    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(zeile * n)) + chunk(b"IEND", b"")


def zertifikat(ordner):
    """Selbst signiertes Zertifikat fuer 127.0.0.1 -> (cert_pfad, key_pfad)."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "saga-attrappe")])
    jetzt = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(jetzt - datetime.timedelta(minutes=5))
            .not_valid_after(jetzt + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                                                        x509.DNSName("localhost")]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    cp, kp = os.path.join(ordner, "cert.pem"), os.path.join(ordner, "key.pem")
    with open(cp, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(kp, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return cp, kp


def b64(v, n):
    try:
        s = v.replace("-", "+").replace("_", "/")
        raw = base64.b64decode(s + "=" * (-len(s) % 4), validate=True)
    except Exception:  # noqa: BLE001
        return None
    return raw if len(raw) == n else None


class Attrappe:
    def __init__(self, port, poll_s=0.05, ttl=600):
        self.port = port
        self.poll_s, self.ttl = poll_s, ttl
        self.adresse = f"https://127.0.0.1:{port}"
        self.link_vorlage = None          # z. B. "https://fremd.example/raum/koppeln?c={code}" (falsches BASE_URL)
        self.koppl = {}          # pid -> dict
        self.geraete = {}        # token -> dict(id, hallo, name, raum, besitzer)
        self.aufrufe = []        # (methode, pfad, auth, body, zeit)
        self.ausgegeben = []     # alle ausgelieferten Tokens (Reihenfolge)
        self.erzwungen = {}      # pfad-endung -> [(status, json, headers)]  (pro Aufruf eins; Liste leer -> normal)
        self.dauerhaft = {}      # pfad-endung -> (status, json, headers) bis aufgehoben
        self.verlieren = set()   # pfad-endungen: Anfrage verarbeiten, Antwort verwerfen (einmal)
        self.verliere_gekoppelt = 0   # so viele "gekoppelt"-Antworten verarbeiten, aber verwerfen
        self.lehne_ab = 0        # so viele status-Anfragen mit 401 raum_koppeln_abgelehnt beantworten
        self.listen = [{"id": 11, "titel": "Einkauf", "icon": "🛒", "bearbeiten": True, "mehr": False,
                        "eintraege": [{"id": 101, "text": "Milch"}, {"id": 102, "text": "Brot"}, {"id": 103, "text": "Äpfel"}]}]
        self.termine = []
        self.zustand_extra = {}           # 3018: z. B. {"sprache": "th", "assistent": "Marin"} (leer = aelterer Server)
        self.undo = {}
        self.code_fest = None
        # Home Assistant (3082): wie Saga ab 2962 - Listen nur mit ?kann=ha; kennt_kann=False spielt einen aelteren Server
        self.ha_aktionen = []             # [{id, name, wirkung, art, zustand, erreichbar}] (3086: art/zustand/erreichbar neu)
        self.ha_anzeigen = []             # [{id, name, zustand, einheit, erreichbar, art}]
        self.kennt_kann = True
        self.zustand_kann = []            # Query "kann" je /zustand (Tests pruefen die Anmeldung)
        self.ha_ausgeloest = []           # ids von POST /ha/aktion
        self.ha_warten = 0.0              # so lange braucht "Home Assistant" je Knopf (Sperre im Browser-Test)
        self.ha_gegen = {}                # id -> id der freigegebenen Gegen-Aktion (dann gibt es ein Rueckgaengig-Token)
        self.ha_erwartet = {}             # 3086: id -> "zustand_erwartet" der Antwort (fehlt = aelterer Server)
        self.ha_schaltet = {}             # 3086: id -> neuer Zustand, den "HA" nach dem Knopf meldet (fehlt = unveraendert)
        self.ha_schaltet_s = 0.0          # 3086: ... erst nach so vielen Sekunden (bis dahin meldet /zustand den alten)
        # Jetzt laeuft (3051): wie Saga ab 3051 - "medien" nur mit "medien" in ?kann=...; Befehle und Cover je id
        self.medien = []                  # [{id, name, erreichbar, zustand, titel, ..., funktionen, cover}] (leer = nichts freigegeben)
        self.medien_befehle = []          # (id, befehl) von POST /medien/{id}/befehl
        self.medien_befehle_daten = []    # 3128: dieselben Befehle mit allen Feldern (sek, an, modus, wert)
        self.medien_covers = {}           # id -> (content-type, bytes) fuer GET /medien/{id}/cover
        self.medien_cover_abrufe = []     # (id, v)
        # Bibliothek (3192): None = aelterer Server (die Endpunkte gibt es nicht: 404 wie FastAPI); sonst bib_bauen()
        self.bib = None
        self.bib_abrufe = []              # (id, k oder None) je GET .../bibliothek
        self.bib_suchen = []              # (id, q)
        self.bib_spielen = []             # (id, k, enqueue)
        self.bib_bilder_abrufe = []       # (id, k)
        self.bib_fehler = {}              # "spielen" | "liste" | "bild" -> (Status, Code): der naechste Aufruf scheitert so (einmal)
        self.bib_warten = 0.0             # so lange braucht "Saga" je Liste (Sekunden)
        # Wiedergabe auf dem Display (3128): Bruecke wie saga/raum_bruecke.py - bruecke=False spielt einen aelteren Server (404)
        self.bruecke = False
        self.br_epoche = "ab12cd34"
        self.br_poll_s = 0.5              # so lange haelt der Long-Poll ohne Befehl (Saga: 25 s)
        self.br_befehle = []              # [{n, art, ...}] noch nicht quittiert
        self.br_seq = 0
        self.br_deckel = None
        self.br_meldungen = []            # Bodies von POST /medien/meldung
        self.br_meldung_warten = 0.0      # so lange haengt die Antwort auf POST /medien/meldung (Meldung "in der Luft", 3229)
        self.br_polls = []                # (nach, epoche) je GET /medien/befehle
        self.br_stroeme = {}              # sid -> {typ, daten, endlos, status, kopf, chunk_s}
        self.br_strom_aufrufe = []        # (sid, Range, Authorization)
        self.br_strom_offen = 0           # gerade offene Strom-Verbindungen
        self.br_ev = asyncio.Event()
        self.ducking = []                 # an/aus je POST /ducking (Reihenfolge)
        self.ducking_warten = 0.0         # so lange haengt "Saga" bei /ducking (der Wake-Word-Weg darf nicht warten)
        # Sprache (Ticket 2966): naechste Antworten von /sprache (Liste; leer -> Standardantwort), Freigabe /hoeren
        self.sprache_antworten = []
        self.sprache_anfragen = []        # Bodies von /sprache (Tests pruefen gespraech und sprache)
        self.hoeren_status = {"an": False, "verfuegbar": True, "grund": None, "ziel_neu": False, "formate": [],
                              "max_s": 60, "max_bytes": 2097152, "sprachen": ["de", "en", "es", "ru", "th"]}
        self.hoeren_status_n = 0          # 3046: Zahl der GET /hoeren
        self.hoeren_text = "wie spät ist es"
        self.hoeren_bodies = []           # (content_type, laenge, lang)
        # Cloud-Stimme (3172): "stimme" in /zustand nur mit ?kann=stimme; POST /stimme wie saga (None = aelterer Server, 404)
        self.stimme_zustand = None        # z. B. {"anbieter": "elevenlabs", "raten": [16000, 22050, 24000, 44100]}
        self.stimme = None                # {"pcm": bytes, "stueck": 4096, "stueck_s": 0.0, "erst_s": 0.0, "status": 200,
                                          #  "fehler": "kontingent", "typ": "audio/L16; rate={rate}; channels=1"}
        self.stimme_anfragen = []         # (body, Authorization)
        self.stimme_abgebrochen = 0       # Client hat waehrend des Stroms getrennt
        self._tmp = tempfile.mkdtemp(prefix="attrappe-")
        self.cert, self.key = zertifikat(self._tmp)
        self._runner = None

    # --- Steuerung -----------------------------------------------------------------------------------------------
    def client_ssl(self):
        return ssl.create_default_context(cafile=self.cert)

    def letzte_kopplung(self):
        return list(self.koppl.values())[-1] if self.koppl else None

    def einloesen(self, besitzer="Beispiel Person", name="Küchendisplay", raum="Küche"):
        k = self.letzte_kopplung()
        k.update(eingeloest=time.time(), besitzer=besitzer, name=name, raum=raum)
        return k

    def erzwingen(self, endung, status, d=None, headers=None, dauer=False):
        if dauer:
            self.dauerhaft[endung] = (status, d or {}, headers or {})
        else:
            self.erzwungen.setdefault(endung, []).append((status, d or {}, headers or {}))

    def aufheben(self):
        self.erzwungen.clear()
        self.dauerhaft.clear()

    def zahl(self, endung):
        return sum(1 for a in self.aufrufe if a[1].endswith(endung))

    def token_aktuell(self):
        return next(iter(self.geraete), None)

    # --- Server --------------------------------------------------------------------------------------------------
    async def starten(self):
        app = web.Application(middlewares=[self._mw])
        r = app.router
        r.add_post("/api/raum/v1/koppeln/start", self.h_start)
        r.add_post("/api/raum/v1/koppeln/status", self.h_status)
        r.add_post("/api/raum/v1/hallo", self.h_hallo)
        r.add_get("/api/raum/v1/zustand", self.h_zustand)
        r.add_post("/api/raum/v1/entkoppeln", self.h_entkoppeln)
        r.add_post("/api/raum/v1/liste/{lid}/abhaken", self.h_abhaken)
        r.add_post("/api/raum/v1/liste/{lid}/oeffnen", self.h_oeffnen)
        r.add_post("/api/raum/v1/liste/{lid}/eintrag", self.h_eintrag)
        r.add_post("/api/raum/v1/rueckgaengig", self.h_rueckgaengig)
        r.add_post("/api/raum/v1/ha/aktion", self.h_ha_aktion)
        r.add_get("/api/raum/v1/medien/befehle", self.h_br_befehle)
        r.add_post("/api/raum/v1/medien/meldung", self.h_br_meldung)
        r.add_get("/api/raum/v1/medien/strom/{sid}", self.h_br_strom)
        r.add_post("/api/raum/v1/medien/{mid}/befehl", self.h_medien_befehl)
        r.add_get("/api/raum/v1/medien/{mid}/cover", self.h_medien_cover)
        r.add_get("/api/raum/v1/medien/{mid}/bibliothek", self.h_bib)
        r.add_get("/api/raum/v1/medien/{mid}/bibliothek/suche", self.h_bib_suche)
        r.add_post("/api/raum/v1/medien/{mid}/bibliothek/spielen", self.h_bib_spielen)
        r.add_get("/api/raum/v1/medien/{mid}/bibliothek/bild", self.h_bib_bild)
        r.add_post("/api/raum/v1/ducking", self.h_ducking)
        r.add_post("/api/raum/v1/sprache", self.h_sprache)
        r.add_post("/api/raum/v1/stimme", self.h_stimme)
        r.add_get("/api/raum/v1/hoeren", self.h_hoeren_status)
        r.add_post("/api/raum/v1/hoeren", self.h_hoeren)
        ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        ctx.load_cert_chain(self.cert, self.key)
        self._runner = web.AppRunner(app, access_log=None)
        await self._runner.setup()
        await web.TCPSite(self._runner, "127.0.0.1", self.port, ssl_context=ctx).start()
        return self

    async def stoppen(self):
        if self._runner:
            await self._runner.cleanup()
            self._runner = None

    @web.middleware
    async def _mw(self, request, handler):
        body = None
        if request.method == "POST" and request.content_type == "application/json":
            try:
                body = await request.json()
            except Exception:  # noqa: BLE001
                body = None
        request[BODY] = body if isinstance(body, dict) else {}
        self.aufrufe.append((request.method, request.path, request.headers.get("Authorization", ""), request[BODY],
                             time.monotonic()))
        for endung, (st, d, h) in list(self.dauerhaft.items()):
            if request.path.endswith(endung):
                return web.json_response(d, status=st, headers=h)
        for endung, liste in self.erzwungen.items():
            if request.path.endswith(endung) and liste:
                st, d, h = liste.pop(0)
                return web.json_response(d, status=st, headers=h)
        resp = await handler(request)
        for endung in list(self.verlieren):
            if request.path.endswith(endung) and getattr(resp, "_verlierbar", True):
                self.verlieren.discard(endung)
                request.transport.close()           # verarbeitet, aber die Antwort kommt nie an
                raise web.HTTPInternalServerError()
        return resp

    def _geraet(self, request):
        h = request.headers.get("Authorization", "")
        if not h.startswith("Bearer sgr_"):
            return None, web.json_response({"error": "Anmeldung fehlt", "code": "raum_anmeldung_fehlt"}, status=401)
        g = self.geraete.get(h[7:])
        if g is None:
            return None, web.json_response({"error": "nicht gekoppelt", "code": "raum_entkoppelt"}, status=401)
        if g.get("gesperrt"):
            return None, web.json_response({"error": "gesperrt", "code": "raum_gesperrt"}, status=403)
        return g, None

    async def h_start(self, request):
        b = request[BODY]
        pub = b64(b.get("pubkey") or "", 32)
        if pub is None:
            return web.json_response({"error": "ungueltig", "code": "raum_anfrage_ungueltig"}, status=400)
        pid, geheim, ch = secrets.token_urlsafe(18), secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        code = self.code_fest or "".join(secrets.choice(ALPHABET) for _ in range(6))
        self.koppl[pid] = {"pid": pid, "pub": pub, "geheim": geheim, "challenge": ch, "code": code, "eingeloest": None,
                           "abgeholt": None, "token": None, "app_version": b.get("app_version"), "expires": time.time() + self.ttl}
        return web.json_response({"pid": pid, "code": code, "code_anzeige": code[:3] + "-" + code[3:],
                                  "link": (self.link_vorlage.format(code=code) if self.link_vorlage
                                           else f"{self.adresse}/raum/koppeln?c={code}"), "abhol_geheimnis": geheim, "challenge": ch,
                                  "expires_in": self.ttl, "expires_at": time.time() + self.ttl, "poll_s": self.poll_s,
                                  # Koeder: start liefert keine Symbole - ein Client, der diese uebernaehme, faellt auf
                                  "symbole": ["yggdrasil", "rabe", "horn", "rune"]})

    def _abgelehnt(self, ch=None):
        return web.json_response({"error": "abgelehnt", "code": "raum_koppeln_abgelehnt",
                                  "challenge": ch or secrets.token_urlsafe(24)}, status=401)

    async def h_status(self, request):
        b = request[BODY]
        k = self.koppl.get(b.get("pid"))
        if not k or b.get("abhol_geheimnis") != k["geheim"]:
            return self._abgelehnt()
        alt = k["challenge"]
        good = b.get("challenge") == alt
        if good:
            sig = b64(b.get("signatur") or "", 64)
            try:
                Ed25519PublicKey.from_public_bytes(k["pub"]).verify(sig or b"", (SIG_PREFIX + k["pid"] + "|" + alt).encode())
            except (InvalidSignature, ValueError):
                good = False
        else:
            return self._abgelehnt(alt)                   # alte Herausforderung: aktuelle zurueck (wie der Server)
        k["challenge"] = neu = secrets.token_urlsafe(24)
        if not good or self.lehne_ab > 0:
            self.lehne_ab = max(0, self.lehne_ab - 1)
            return self._abgelehnt(neu)
        if k["eingeloest"] is None:
            return web.json_response({"status": "wartet", "challenge": neu, "expires_in": 500, "poll_s": self.poll_s})
        alt_token = k["token"]
        if alt_token is not None and self.geraete.get(alt_token, {}).get("gemeldet"):
            return web.json_response({"status": "abgeholt", "challenge": neu})
        # Token-Rotation (Vertrag): solange sich das Geraet nie gemeldet hat, liefert jedes status ein NEUES Token
        if alt_token is not None:
            self.geraete.pop(alt_token, None)
        tok = "sgr_" + secrets.token_urlsafe(32)
        k["token"] = tok
        self.ausgegeben.append(tok)
        k["abgeholt"] = time.time()
        self.geraete[tok] = {"id": 1, "gemeldet": False, "name": k["name"], "raum": k["raum"], "besitzer": k["besitzer"],
                             "app_version": None, "hallo": 0}
        if self.verliere_gekoppelt > 0:
            self.verliere_gekoppelt -= 1
            request.transport.close()
            raise web.HTTPInternalServerError()
        return web.json_response({"status": "gekoppelt", "token": tok, "besitzer_name": k["besitzer"], "name": k["name"],
                                  "raum": k["raum"], "challenge": neu})

    async def h_hallo(self, request):
        g, err = self._geraet(request)
        if err:
            return err
        g["gemeldet"] = True
        g["hallo"] += 1
        g["app_version"] = request[BODY].get("app_version")
        g["hallo_daten"] = {k: v for k, v in request[BODY].items() if k != "app_version"}     # 3188: z. B. wachwoerter
        return web.json_response({"name": g["name"], "raum": g["raum"], "besitzer_name": g["besitzer"]})

    async def h_zustand(self, request):
        g, err = self._geraet(request)
        if err:
            return err
        g["gemeldet"] = True
        heute = datetime.date.today().isoformat()
        self.zustand_kann.append(request.query.get("kann"))
        ha = self.kennt_kann and "ha" in (request.query.get("kann") or "").split(",")
        medien = {"medien": self.medien} if self.kennt_kann and "medien" in (request.query.get("kann") or "").split(",") else {}
        if self.kennt_kann and self.stimme_zustand is not None and "stimme" in (request.query.get("kann") or "").split(","):
            medien["stimme"] = self.stimme_zustand
        return web.json_response({"zeit": time.time(), "zeitzone": "Europe/Berlin", "heute": heute, "termine": self.termine,
                                  "termine_mehr": False, "kalender": [], "listen": self._listen_jetzt(),
                                  "ha_anzeigen": self.ha_anzeigen if ha else [], "aktionen": self.ha_aktionen if ha else [],
                                  **medien, **self.zustand_extra})

    # --- Bruecke (3128) ------------------------------------------------------------------------------------------
    def br_befehl(self, art, **kw):
        """Befehl fuer das Display einreihen (wie die HA-Integration ueber Saga) -> Nummer."""
        self.br_seq += 1
        self.br_befehle.append(dict({"gueltig_s": 60}, **kw, n=self.br_seq, art=art))
        self.br_ev.set()
        return self.br_seq

    def br_strom(self, sid, daten=b"", typ="audio/mpeg", endlos=False, status=200, kopf=None, chunk_s=0.0):
        self.br_stroeme[sid] = {"typ": typ, "daten": daten, "endlos": endlos, "status": status, "kopf": kopf or {}, "chunk_s": chunk_s}

    def _br_alt(self):
        return web.json_response({"detail": "Not Found"}, status=404)

    async def h_br_befehle(self, request):
        if not self.bruecke:
            return self._br_alt()
        g, err = self._geraet(request)
        if err:
            return err
        nach = int(request.query.get("nach", "0") or 0)
        ep = request.query.get("epoche", "")
        self.br_polls.append((nach, ep))
        if ep != self.br_epoche:
            nach = 0
        ende = time.monotonic() + self.br_poll_s
        while True:
            self.br_ev.clear()
            self.br_befehle = [b for b in self.br_befehle if b["n"] > nach or b["n"] > self.br_seq]
            neu = [b for b in self.br_befehle if b["n"] > nach]
            if neu or time.monotonic() >= ende:
                break
            try:
                await asyncio.wait_for(self.br_ev.wait(), max(0.01, ende - time.monotonic()))
            except asyncio.TimeoutError:
                pass
        return web.json_response({"epoche": self.br_epoche, "befehle": neu, "deckel": self.br_deckel, "jetzt": time.time()})

    async def h_br_meldung(self, request):
        if not self.bruecke:
            return self._br_alt()
        g, err = self._geraet(request)
        if err:
            return err
        self.br_meldungen.append(request[BODY])
        if self.br_meldung_warten:
            await asyncio.sleep(self.br_meldung_warten)
        return web.json_response({"ok": True})

    async def h_br_strom(self, request):
        if not self.bruecke:
            return self._br_alt()
        g, err = self._geraet(request)
        if err:
            return err
        sid = request.match_info["sid"]
        self.br_strom_aufrufe.append((sid, request.headers.get("Range"), request.headers.get("Authorization", "")))
        s = self.br_stroeme.get(sid)
        if s is None:
            return web.json_response({"error": "not found", "code": "raum_strom_unbekannt"}, status=404)
        if s["status"] != 200:
            return web.json_response({"error": "x", "code": "raum_strom_typ"}, status=s["status"])
        resp = web.StreamResponse(status=206 if request.headers.get("Range") and s["kopf"].get("Content-Range") else 200)
        resp.content_type = s["typ"]
        for k, v in s["kopf"].items():
            resp.headers[k] = v
        if not s["endlos"]:
            resp.content_length = len(s["daten"])
        await resp.prepare(request)
        self.br_strom_offen += 1
        try:
            if s["endlos"]:
                while True:
                    await resp.write(s["daten"])
                    await asyncio.sleep(s["chunk_s"] or 0.02)
            for i in range(0, len(s["daten"]), 4096):
                await resp.write(s["daten"][i:i + 4096])
                if s["chunk_s"]:
                    await asyncio.sleep(s["chunk_s"])
            await resp.write_eof()
        except (ConnectionError, asyncio.CancelledError):
            raise
        finally:
            self.br_strom_offen -= 1
        return resp

    async def h_medien_befehl(self, request):
        """Wie saga/raum_medien.befehl: nur ein Player dieses Displays, nur ein Befehl aus "funktionen" - oder (3128) ein Stell-Befehl
        (spulen, zufall, wiederholen, lautstaerke) mit Wert, nur wenn "kann" ihn nennt -, sonst 404/409; ungueltige Werte 400. Die
        Lautstaerke wird bei gesetztem "deckel" gekappt (gedeckelt). Der Player uebernimmt den neuen Wert (wie HA es melden wuerde)."""
        g, err = self._geraet(request)
        if err:
            return err
        m = next((x for x in self.medien if x["id"] == request.match_info["mid"]), None)
        b = request[BODY].get("befehl")
        if m is None:
            return web.json_response({"error": "not found", "code": "raum_nicht_gefunden"}, status=404)
        if b in ("spulen", "zufall", "wiederholen", "lautstaerke"):
            body = request[BODY]
            if b not in (m.get("kann") or []):
                return web.json_response({"error": "Das kann dieser Player nicht.", "code": "raum_medien_nicht_unterstuetzt"}, status=409)
            zahl = lambda v, hi: isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= hi  # noqa: E731
            gut = {"spulen": zahl(body.get("sek"), 1e7), "zufall": isinstance(body.get("an"), bool),
                   "wiederholen": body.get("modus") in ("aus", "alle", "titel"), "lautstaerke": zahl(body.get("wert"), 1)}[b]
            if not gut:
                return web.json_response({"error": "ungueltig", "code": "raum_anfrage"}, status=400)
            self.medien_befehle.append((m["id"], b))
            self.medien_befehle_daten.append(dict(body, id=m["id"]))
            out = {"ok": True}
            if b == "spulen":
                m["position"] = min(float(body["sek"]), m.get("dauer") or 0)
            elif b == "zufall":
                m["zufall"] = body["an"]
            elif b == "wiederholen":
                m["wiederholen"] = body["modus"]
            else:
                wert = float(body["wert"])
                if isinstance(m.get("deckel"), (int, float)) and wert > m["deckel"]:
                    wert, out["gedeckelt"] = m["deckel"], True
                m["lautstaerke"] = wert
                out["lautstaerke"] = wert
            return web.json_response(out)
        if b not in m["funktionen"]:
            return web.json_response({"error": "Das kann dieser Player nicht.", "code": "raum_medien_nicht_unterstuetzt"}, status=409)
        self.medien_befehle.append((m["id"], b))
        return web.json_response({"ok": True})

    async def h_medien_cover(self, request):
        g, err = self._geraet(request)
        if err:
            return err
        mid = request.match_info["mid"]
        self.medien_cover_abrufe.append((mid, request.query.get("v")))
        if mid not in self.medien_covers:
            return web.json_response({"error": "Kein Bild.", "code": "raum_kein_cover"}, status=404)
        typ, roh = self.medien_covers[mid]
        return web.Response(body=roh, content_type=typ)

    # --- Bibliothek (3192): wie saga/raum_bibliothek.py ------------------------------------------------------------------
    @staticmethod
    def _k(*teile):
        return hashlib.sha256("|".join(map(str, teile)).encode()).hexdigest()[:16]

    def bib_bauen(self, albums=122, titel=500, kuenstler=33, playlists=11, mit_ordner=("playlists", "albums", "artists", "tracks")):
        """Eine Bibliothek wie die des Betreibers (122 Alben, 500 Titel, 33 Kuenstler, 11 Playlists); Namen erfunden."""
        k = self._k
        e = lambda kk, t, art, unter="", sp=True, auf=False, bild=True: {"k": kk, "titel": t, "unter": unter, "art": art, "spielbar": sp,  # noqa: E731
                                                                          "oeffnen": auf, "bild": bild}
        listen, namen = {}, {"playlists": "Playlists", "albums": "Alben", "artists": "Künstler", "tracks": "Titel"}
        pl = [e(k("pl", i), f"Playlist {i + 1:02d}", "playlist", "Playlist", auf=True, bild=i % 3 != 2) for i in range(playlists)]
        al = [e(k("al", i), f"Album {i + 1:03d}", "album", f"Künstler {i % kuenstler + 1:02d}", auf=True, bild=i % 7 != 3) for i in range(albums)]
        ku = [e(k("ku", i), f"Künstler {i + 1:02d}", "artist", "Künstler", sp=True, auf=True, bild=i % 2 == 0) for i in range(kuenstler)]
        ti = [e(k("ti", i), f"Titel {i + 1:03d}", "track", f"Künstler {i % kuenstler + 1:02d}", bild=False) for i in range(titel)]
        listen[k("ordner", "playlists")] = ("Playlists", "ordner", pl, False)
        listen[k("ordner", "albums")] = ("Alben", "ordner", al, False)
        listen[k("ordner", "artists")] = ("Künstler", "ordner", ku, False)
        listen[k("ordner", "tracks")] = ("Titel", "ordner", ti, titel >= 500)
        for i in range(playlists):
            listen[k("pl", i)] = (f"Playlist {i + 1:02d}", "playlist", [e(k("pt", i, j), f"Playlist {i + 1:02d} Lied {j + 1}", "track", "Gemischt", bild=False) for j in range(6)], False)
        for i in range(albums):
            listen[k("al", i)] = (f"Album {i + 1:03d}", "album", [e(k("at", i, j), f"Album {i + 1:03d} Titel {j + 1}", "track", f"Künstler {i % kuenstler + 1:02d}", bild=False) for j in range(8)], False)
        for i in range(kuenstler):
            listen[k("ku", i)] = (f"Künstler {i + 1:02d}", "artist", [x for x in al if x["unter"] == f"Künstler {i + 1:02d}"], False)
        self.bib = {"ordner": [{"k": k("ordner", n), "art": n, "titel": namen[n]} for n in mit_ordner], "listen": listen,
                    "alle": pl + al + ku + ti}
        self.bib_ks = {x["k"]: x for l in listen.values() for x in l[2]}
        for n in mit_ordner:
            self.bib_ks[k("ordner", n)] = {"k": k("ordner", n), "spielbar": False}

    def _bib_pruefen(self, request, art):
        g, err = self._geraet(request)
        if err:
            return err
        if self.bib is None:                                      # aelterer Server: die Route gibt es nicht
            return web.json_response({"detail": "Not Found"}, status=404)
        m = next((x for x in self.medien if x["id"] == request.match_info["mid"]), None)
        if m is None:
            return web.json_response({"error": "not found", "code": "raum_nicht_gefunden"}, status=404)
        if not m.get("bibliothek"):
            return web.json_response({"error": "keine Bibliothek", "code": "raum_keine_bibliothek"}, status=404)
        f = self.bib_fehler.pop(art, None)
        if f:
            return web.json_response({"error": "Fehler (Test)", "code": f[1]}, status=f[0])
        return None

    async def h_bib(self, request):
        err = self._bib_pruefen(request, "liste")
        if err:
            return err
        mid, k = request.match_info["mid"], request.query.get("k")
        self.bib_abrufe.append((mid, k))
        if self.bib_warten:
            await asyncio.sleep(self.bib_warten)
        if k is None:
            return web.json_response({"ordner": self.bib["ordner"]})
        if k not in self.bib["listen"]:
            return web.json_response({"error": "Diesen Eintrag gibt es nicht mehr.", "code": "raum_bibliothek_unbekannt"}, status=403)
        titel, art, eintraege, gekappt = self.bib["listen"][k]
        return web.json_response({"titel": titel, "art": art, "eintraege": eintraege, "gekappt": gekappt})

    async def h_bib_suche(self, request):
        err = self._bib_pruefen(request, "liste")
        if err:
            return err
        q = request.query.get("q", "").strip()
        self.bib_suchen.append((request.match_info["mid"], q))
        if len(q) < 2:
            return web.json_response({"error": "ungueltig", "code": "raum_anfrage"}, status=400)
        treffer = [x for x in self.bib["alle"] if q.lower() in x["titel"].lower() or q.lower() in x["unter"].lower()]
        return web.json_response({"eintraege": treffer[:60], "gekappt": len(treffer) > 60})

    async def h_bib_spielen(self, request):
        err = self._bib_pruefen(request, "spielen")
        if err:
            return err
        b = request[BODY]
        x = self.bib_ks.get(b.get("k"))
        if x is None:
            return web.json_response({"error": "Diesen Eintrag gibt es nicht mehr.", "code": "raum_bibliothek_unbekannt"}, status=403)
        if not x.get("spielbar") or b.get("enqueue") not in ("play", "next"):
            return web.json_response({"error": "ungueltig", "code": "raum_anfrage"}, status=400)
        self.bib_spielen.append((request.match_info["mid"], b["k"], b["enqueue"]))
        return web.json_response({"ok": True})

    async def h_bib_bild(self, request):
        err = self._bib_pruefen(request, "bild")
        if err:
            return err
        k = request.query.get("k", "")
        self.bib_bilder_abrufe.append((request.match_info["mid"], k))
        x = self.bib_ks.get(k)
        if x is None:
            return web.json_response({"error": "unbekannt", "code": "raum_bibliothek_unbekannt"}, status=403)
        if not x.get("bild"):
            return web.json_response({"error": "Kein Bild.", "code": "raum_kein_cover"}, status=404)
        h = hashlib.sha256(k.encode()).digest()
        return web.Response(body=_png(64, (60 + h[0] % 160, 60 + h[1] % 160, 60 + h[2] % 160)), content_type="image/png")

    async def h_ducking(self, request):
        g, err = self._geraet(request)
        if err:
            return err
        if self.ducking_warten:
            await asyncio.sleep(self.ducking_warten)
        self.ducking.append(request[BODY].get("an"))
        return web.json_response({"ok": True, "aktiv": True})

    async def h_ha_aktion(self, request):
        """Wie saga/raum_ha_display.knopf: nur eine freigegebene id dieses Displays, sonst 404 raum_nicht_gefunden."""
        g, err = self._geraet(request)
        if err:
            return err
        aid = request[BODY].get("id")
        x = next((a for a in self.ha_aktionen if isinstance(aid, str) and a["id"] == aid), None)
        if x is None:
            return web.json_response({"error": "not found", "code": "raum_nicht_gefunden"}, status=404)
        self.ha_ausgeloest.append(aid)
        if self.ha_warten:
            await asyncio.sleep(self.ha_warten)
        if aid in self.ha_schaltet:
            if self.ha_schaltet_s:
                asyncio.get_running_loop().call_later(self.ha_schaltet_s, x.__setitem__, "zustand", self.ha_schaltet[aid])
            else:
                x["zustand"] = self.ha_schaltet[aid]
        tok = None
        if self.ha_gegen.get(aid):                # wie raum_ki.ha_ausfuehren: Token nur mit freigegebener Gegen-Aktion
            tok = "rg_" + secrets.token_urlsafe(18)
            self.undo[tok] = ("ha", self.ha_gegen[aid], None)
        d = {"ok": True, "aktion": x["name"], "sagen": x["name"] + " ist erledigt.", "rueckgaengig": tok, "gueltig": 60 if tok else None}
        if aid in self.ha_erwartet:
            d["zustand_erwartet"] = self.ha_erwartet[aid]
        return web.json_response(d)

    async def h_entkoppeln(self, request):
        h = request.headers.get("Authorization", "")
        tok = h[7:] if h.startswith("Bearer ") else ""
        if tok not in self.geraete:
            return web.json_response({"code": "raum_entkoppelt" if tok.startswith("sgr_") else "raum_anmeldung_fehlt"}, status=401)
        del self.geraete[tok]
        return web.json_response({"ok": True})

    def _listen_jetzt(self):
        """3044: erledigte Punkte mit "ende" (Zeitpunkt) liefern die Restzeit rest_s zum Abfragezeitpunkt, wie der Server."""
        out = []
        for li in self.listen:
            if any("ende" in e for e in li.get("erledigt", [])):
                li = dict(li, erledigt=[dict({k: v for k, v in e.items() if k != "ende"}, rest_s=e["ende"] - time.time())
                                        if "ende" in e else e for e in li["erledigt"] if "ende" not in e or e["ende"] > time.time()])
            out.append(li)
        return out

    def _liste(self, lid):
        return next((x for x in self.listen if x["id"] == lid), None)

    async def h_abhaken(self, request):
        g, err = self._geraet(request)
        if err:
            return err
        li = self._liste(int(request.match_info["lid"]))
        rid = request[BODY].get("eintrag")
        e = next((x for x in li["eintraege"] if x["id"] == rid), None) if li else None
        if e is None:
            return web.json_response({"error": "nicht gefunden", "code": "raum_nicht_gefunden"}, status=404)
        li["eintraege"].remove(e)
        if li.get("art") == "seite":              # 3044: abgehakter Punkt bleibt als "erledigt" mit Restzeit (nie in eintraege)
            rub = next((g["titel"] for g in li.get("gruppen", []) if e["id"] in [x["id"] for x in g["eintraege"]]), "")
            li.setdefault("erledigt", []).append({"id": e["id"], "text": e["text"], "rubrik": rub, "rest_s": 3600})
        tok = "rg_" + secrets.token_urlsafe(18)
        self.undo[tok] = ("abhaken", li, e)
        return web.json_response({"ok": True, "rueckgaengig": tok, "gueltig": 60})

    async def h_oeffnen(self, request):
        g, err = self._geraet(request)
        if err:
            return err
        li = self._liste(int(request.match_info["lid"]))
        rid = request[BODY].get("eintrag")
        x = next((x for x in li.get("erledigt", []) if x["id"] == rid), None) if li else None
        if x is None:
            return web.json_response({"error": "nicht gefunden", "code": "raum_konflikt"}, status=409)
        li["erledigt"].remove(x)
        li["eintraege"].append({"id": x["id"], "text": x["text"]})
        return web.json_response({"ok": True, "schon_offen": False})

    async def h_eintrag(self, request):
        g, err = self._geraet(request)
        if err:
            return err
        li = self._liste(int(request.match_info["lid"]))
        e = {"id": 200 + len(self.aufrufe), "text": request[BODY].get("text")}
        li["eintraege"].append(e)
        tok = "rg_" + secrets.token_urlsafe(18)
        self.undo[tok] = ("eintrag", li, e)
        return web.json_response({"ok": True, "eintrag": e, "rueckgaengig": tok, "gueltig": 60})

    async def h_rueckgaengig(self, request):
        g, err = self._geraet(request)
        if err:
            return err
        u = self.undo.pop(request[BODY].get("token"), None)
        if u is None:
            return web.json_response({"error": "abgelaufen", "code": "raum_rueckgaengig_abgelaufen"}, status=410)
        art, li, e = u
        if art == "ha":                           # wie raum_ki._ha_zurueck: die Gegen-Aktion, wenn sie noch freigegeben ist
            x = next((a for a in self.ha_aktionen if a["id"] == li), None)
            if x is None:
                return web.json_response({"error": "Rückgängig ist nicht mehr möglich.", "code": "raum_rueckgaengig_abgelaufen"},
                                         status=410)
            self.ha_ausgeloest.append(li)
            return web.json_response({"ok": True, "wirkung": "ha", "aktion": x["name"]})
        if art == "abhaken":
            li["erledigt"] = [x for x in li.get("erledigt", []) if x["id"] != e["id"]]
            li["eintraege"].append(e)
            return web.json_response({"ok": True, "wirkung": "wieder_offen"})
        li["eintraege"].remove(e)
        return web.json_response({"ok": True, "wirkung": "entfernt"})

    # --- Sprache (Ticket 2966) --------------------------------------------------------------------------------------
    async def h_stimme(self, request):
        """3172: wie saga POST /api/raum/v1/stimme - PCM (audio/L16) in Stuecken, wahlweise langsam oder mit Fehler."""
        if self.stimme is None:
            return web.json_response({"detail": "Not Found"}, status=404)
        g, err = self._geraet(request)
        if err:
            return err
        self.stimme_anfragen.append((request[BODY], request.headers.get("Authorization", "")))
        st = self.stimme
        if st.get("erst_s"):
            await asyncio.sleep(st["erst_s"])
        if st.get("status", 200) != 200:
            return web.json_response({"fehler": st.get("fehler", "anbieter")}, status=st["status"])
        rate = request[BODY].get("rate")
        resp = web.StreamResponse(status=200)
        resp.headers["Content-Type"] = st.get("typ", "audio/L16; rate={rate}; channels=1").format(rate=rate)
        await resp.prepare(request)
        try:
            daten, n = st.get("pcm", b""), st.get("stueck", 4096)
            for i in range(0, len(daten), n):
                await resp.write(daten[i:i + n])
                if st.get("stueck_s"):
                    await asyncio.sleep(st["stueck_s"])
            await resp.write_eof()
        except (ConnectionError, asyncio.CancelledError):
            self.stimme_abgebrochen += 1
            raise
        return resp

    async def h_sprache(self, request):
        g, err = self._geraet(request)
        if err:
            return err
        g["gemeldet"] = True
        b = request[BODY]
        self.sprache_anfragen.append(dict(b))
        if self.sprache_antworten:
            a = self.sprache_antworten.pop(0)
            if callable(a):
                a = a(self, b)
            st, d, h = a if isinstance(a, tuple) else (200, a, {})
            return web.json_response(d, status=st, headers=h)
        return web.json_response({"sagen": "Es ist zwölf Uhr.", "sprache": b.get("sprache") or "de", "karten": [],
                                  "client_actions": [], "weiter_zuhoeren": False, "gespraech": "gs_" + secrets.token_urlsafe(8)})

    def karte_eintrag(self, text, lid=11):
        """Wie raum_ki.w_liste_hinzufuegen: legt den Eintrag an und liefert die Karte mit Rueckgaengig-Token."""
        li = self._liste(lid)
        e = {"id": 300 + len(li["eintraege"]), "text": text}
        li["eintraege"].append(e)
        tok = "rg_" + secrets.token_urlsafe(18)
        self.undo[tok] = ("eintrag", li, e)
        return {"art": "eintrag", "liste": {"id": lid, "titel": li["titel"]}, "eintrag": e, "rueckgaengig": tok, "gueltig": 60}

    async def h_hoeren_status(self, request):
        g, err = self._geraet(request)
        if err:
            return err
        self.hoeren_status_n += 1
        return web.json_response(self.hoeren_status)

    async def h_hoeren(self, request):
        g, err = self._geraet(request)
        if err:
            return err
        roh = await request.read()
        self.hoeren_bodies.append((request.content_type, len(roh), request.query.get("lang")))
        if not self.hoeren_status.get("an"):
            return web.json_response({"error": "aus", "code": "raum_hoeren_aus"}, status=403)
        return web.json_response({"text": self.hoeren_text, "dur": 1.0, "lang": request.query.get("lang"), "cut": False})
