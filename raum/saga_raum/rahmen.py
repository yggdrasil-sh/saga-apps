"""Rahmen-Protokoll der Sprachkette (Unix-Sockets zwischen Audio-Helfer, Sprach-Rechner und saga-raum).

Ein Rahmen = 1 Byte Art + 4 Byte Laenge (big endian) + Nutzlast. Arten:
  J  JSON-Objekt (UTF-8) - Befehle und Ereignisse, nie Audio
  A  Mikrofon -> Rechner: PCM S16LE, 16 kHz, mono (80-ms-Bloecke)
  P  Rechner -> Helfer: PCM S16LE, mono, Rate aus dem vorigen J {"cmd": "spielen", "rate": ...}
  W  Rechner -> saga-raum: eine Aufnahme als WAV (nur Rueckfall "Spracherkennung ueber Saga", Standard aus)
  S  saga-raum -> Rechner: Stimme aus der Cloud (3172), 8 Byte Kopf (id, n: je 4 Byte big endian) + PCM S16LE mono in
     der Rate der lokalen Stimme; nur als Antwort auf {"ev": "stimme_hol", "id", "n"} des Rechners
Jede Art hat eine Hoechstlaenge; ein zu grosser oder unbekannter Rahmen beendet die Verbindung (Fehler im Protokoll).

Nur Standardbibliothek: laeuft unter dem System-Python (saga-raum, Helfer) und unter python3.13 (Rechner)."""
import json
import socket
import struct

KOPF = struct.Struct(">cI")
STIMME_KOPF = struct.Struct(">II")
STIMME_TEIL = 32 * 1024            # PCM je S-Rahmen hoechstens
MAX = {b"J": 64 * 1024, b"A": 64 * 1024, b"P": 1024 * 1024, b"W": 4 * 1024 * 1024, b"S": STIMME_TEIL + STIMME_KOPF.size}
PCM_RATE = 16000
BLOCK = 1280                       # Samples je Mikrofon-Block (80 ms)
RATEN = (16000, 22050, 24000, 44100, 48000)


class ProtokollFehler(Exception):
    pass


def packen(art, nutzlast):
    if art not in MAX:
        raise ProtokollFehler("Art")
    if len(nutzlast) > MAX[art]:
        raise ProtokollFehler("zu gross")
    return KOPF.pack(art, len(nutzlast)) + nutzlast


def json_packen(d):
    return packen(b"J", json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def stimme_packen(sid, n, pcm):
    """S-Rahmen (3172): PCM eines Satzes der Cloud-Stimme fuer Auftrag sid, Satz n."""
    return packen(b"S", STIMME_KOPF.pack(sid, n) + pcm)


def stimme_lesen(nutzlast):
    """S-Rahmen -> (sid, n, pcm)."""
    if len(nutzlast) < STIMME_KOPF.size:
        raise ProtokollFehler("S")
    sid, n = STIMME_KOPF.unpack_from(nutzlast)
    return sid, n, nutzlast[STIMME_KOPF.size:]


def json_lesen(nutzlast):
    try:
        d = json.loads(nutzlast.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ProtokollFehler("JSON") from None
    if not isinstance(d, dict):
        raise ProtokollFehler("JSON")
    return d


def _kopf(roh):
    art, n = KOPF.unpack(roh)
    if art not in MAX or n > MAX[art]:
        raise ProtokollFehler("Rahmen")
    return art, n


def _genau(sock, n):
    teile, rest = [], n
    while rest:
        b = sock.recv(min(rest, 65536))
        if not b:
            raise EOFError
        teile.append(b)
        rest -= len(b)
    return b"".join(teile)


def lesen(sock):
    """Blockierend -> (art, nutzlast). EOFError bei Verbindungsende, ProtokollFehler bei Unsinn."""
    art, n = _kopf(_genau(sock, KOPF.size))
    return art, _genau(sock, n) if n else b""


async def lesen_async(reader):
    """asyncio.StreamReader -> (art, nutzlast); EOFError bei Verbindungsende."""
    import asyncio
    try:
        art, n = _kopf(await reader.readexactly(KOPF.size))
        return art, (await reader.readexactly(n)) if n else b""
    except asyncio.IncompleteReadError:
        raise EOFError from None


def peer(sock):
    """SO_PEERCRED -> (pid, uid, gid) der Gegenseite (nur Linux)."""
    raw = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    return struct.unpack("3i", raw)


def gruppen_uids(gruppe):
    """uids aller Mitglieder einer Gruppe (Zusatzgruppe oder Hauptgruppe); unbekannte Gruppe -> leere Menge."""
    import grp
    import pwd
    try:
        g = grp.getgrnam(gruppe)
    except KeyError:
        return set()
    uids = set()
    for name in g.gr_mem:
        try:
            uids.add(pwd.getpwnam(name).pw_uid)
        except KeyError:
            pass
    for p in pwd.getpwall():
        if p.pw_gid == g.gr_gid:
            uids.add(p.pw_uid)
    return uids


def listen_fds():
    """Von systemd uebergebene Sockets (Socket-Aktivierung) -> {name: socket}. Leer ohne LISTEN_FDS."""
    import os
    if os.environ.get("LISTEN_PID") != str(os.getpid()):
        return {}
    try:
        n = int(os.environ.get("LISTEN_FDS", "0"))
    except ValueError:
        return {}
    namen = (os.environ.get("LISTEN_FDNAMES") or "").split(":")
    out = {}
    for i in range(n):
        s = socket.socket(fileno=3 + i)
        out[namen[i] if i < len(namen) and namen[i] else f"fd{i}"] = s
    for k in ("LISTEN_PID", "LISTEN_FDS", "LISTEN_FDNAMES"):
        os.environ.pop(k, None)
    return out
