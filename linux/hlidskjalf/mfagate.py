"""Strenge Sperre bis zur Einrichtung des zweiten Faktors (Server 2.6, mfagate1, Bugs-DB 2777/2786).

Der Server antwortet dann auf fast alles mit 403 {code: "mfa_setup_required", mfa_setup: true, url} (auch auf
POST /app/resume), WebSockets schliessen mit 4430. Das ist KEIN Rechte- oder Anmeldefehler: nichts loeschen (Schluessel,
Zwischenspeicher), nichts wiederholen, Hintergrund-Abgleich ruht, die App zeigt "Zweiter Faktor noetig".
Reine Logik ohne GTK (testbar): Gate haelt den Zustand, ALLOW die Pfade, die der Server trotzdem durchlaesst."""
import threading
import urllib.parse

CODE = "mfa_setup_required"
CLOSE = 4430                     # WebSocket-Schliesscode (Push-Verbindung, Live-Bearbeiten)
BYE = "mfa"                      # Live-Kanal: bye {reason: "mfa"}

# Pfade, die waehrend der Sperre noch gesendet werden (Abmelden, Pruefen, Einrichtung, Diagnose)
ALLOW = ("app/forget", "app/resume", "api/version", "api/account/security", "api/client/log", "logout", "healthz")


def is_gate(status, data):
    """403 mit code == mfa_setup_required bzw. mfa_setup: true (aeltere Server, 2710: nur das Merkmal)"""
    if not isinstance(data, dict):
        return False
    if status == 503:                                  # 2882: auch 503 mit code (nur die Kennung, nie "mfa_setup" allein)
        return data.get("code") == CODE
    return status == 403 and (data.get("code") == CODE or data.get("mfa_setup") is True)


def _norm(path):
    p = urllib.parse.urlsplit(path).path if path.startswith(("http://", "https://")) else path
    return p.split("?", 1)[0].lstrip("/")


def allows(path):
    p = _norm(path)
    return any(p == a or p.startswith(a + "/") for a in ALLOW)


def setup_url(data, server, user=None):
    """Adresse zum Einrichten: `url` des Servers, nur wenn sie auf demselben Server liegt (sonst <server>/security);
    dazu ?user=<Anmeldename> (Spezifikation: Vorbelegung der Anmeldung im Browser)"""
    srv = (server or "").rstrip("/")
    u = data.get("url") if isinstance(data, dict) else None
    base = urllib.parse.urlsplit(srv)
    cand = urllib.parse.urlsplit(u) if isinstance(u, str) else None
    if not (cand and cand.scheme in ("http", "https") and cand.netloc and cand.scheme == base.scheme and cand.netloc == base.netloc):
        u = srv + "/security" if srv else ""
    if u and user:
        u += ("&" if "?" in u else "?") + "user=" + urllib.parse.quote(user, safe="")
    return u


class Gate:
    """Zustand "Zweiter Faktor noetig" (Hintergrund-Threads und Haupt-Thread)"""

    def __init__(self):
        self.lock = threading.Lock()
        self.pending = False
        self.error = ""
        self.url = ""

    def set(self, data, server, user=None, default=""):
        """-> True, wenn der Zustand neu eintritt"""
        err = data.get("error") if isinstance(data, dict) else ""
        with self.lock:
            new = not self.pending
            self.pending = True
            self.error = err if isinstance(err, str) and err else (self.error or default)
            self.url = setup_url(data, server, user)
            return new

    def clear(self):
        """-> True, wenn der Zustand bestand"""
        with self.lock:
            was = self.pending
            self.pending, self.error, self.url = False, "", ""
            return was

    def blocks(self, path):
        """Anfrage gar nicht erst senden (der Server wuerde 403 antworten)?"""
        return self.pending and not allows(path)
