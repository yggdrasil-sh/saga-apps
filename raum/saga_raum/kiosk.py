"""Kiosk-Start des Raumdisplays (Unit saga-raum-kiosk.service, Ticket 3011): laeuft als Kiosk-Benutzer in einer echten
Anmeldesitzung auf tty1 (PAMName=login: logind-Sitzung, user@<uid>, PipeWire), wartet auf die lokale Oberflaeche von
saga-raum und ersetzt sich dann durch cage + Firefox im Kiosk-Modus.

Kennt kein Token und spricht nur mit 127.0.0.1. Waehrend des Wartens steht auf tty1 ein kurzer Hinweis, damit ein
schwarzer Bildschirm erklaert ist."""
import argparse
import os
import shutil
import socket
import sys
import tempfile
import time

from saga_raum.konfig import STANDARD_KONFIG, STANDARD_PORT, KonfigFehler, laden

HOST = "127.0.0.1"
HINWEIS_S = 30          # Abstand der Hinweise beim Warten
PROFIL_NAME = "saga-raum-firefox"
# 3128: Wiedergabe auf dem Display (<audio>): ohne Tipp abspielen duerfen - nur in diesem Kiosk-Profil, nicht fuer andere Firefox-Nutzer.
# Dazu das Uebliche fuer ein frisches Kiosk-Profil (keine Willkommensseite, keine Standardbrowser-Frage, keine Telemetrie).
PROFIL_PREFS = (
    ("media.autoplay.default", 0),
    ("media.autoplay.blocking_policy", 0),
    ("media.autoplay.enabled.user-gestures-needed", False),
    ("browser.shell.checkDefaultBrowser", False),
    ("browser.aboutwelcome.enabled", False),
    ("browser.startup.homepage_override.mstone", "ignore"),
    ("startup.homepage_welcome_url", ""),
    ("startup.homepage_welcome_url.additional", ""),
    ("datareporting.policy.dataSubmissionEnabled", False),
    ("datareporting.healthreport.uploadEnabled", False),
    ("toolkit.telemetry.reportingpolicy.firstRun", False),
    ("browser.tabs.warnOnClose", False),
    ("browser.sessionstore.resume_from_crash", False),
    ("browser.cache.disk.enable", False),
)


def log(msg):
    print("saga-raum-kiosk: " + msg, file=sys.stderr, flush=True)
    # zusaetzlich auf den Bildschirm (stdin ist tty1, systemd gibt es dem Kiosk-Benutzer)
    try:
        if os.isatty(0):
            os.write(0, ("saga-raum-kiosk: " + msg + "\r\n").encode())
    except OSError:
        pass


def port_lesen(pfad=STANDARD_KONFIG, log=log):
    """Port der lokalen Oberflaeche aus raum.toml. Bei kaputter Konfiguration der Standard: saga-raum startet dann
    selbst nicht, und das Warten zeigt den Grund im Journal von saga-raum."""
    try:
        return laden(pfad).port
    except (KonfigFehler, OSError, ValueError) as e:
        log(f"Konfiguration {pfad} nicht lesbar ({type(e).__name__}: {e}), nehme Port {STANDARD_PORT}")
        return STANDARD_PORT


def adresse(port):
    return f"http://{HOST}:{port}/"


def _pref(name, wert):
    v = ("true" if wert else "false") if isinstance(wert, bool) else (str(wert) if isinstance(wert, int) else '"' + str(wert) + '"')
    return f'user_pref("{name}", {v});\n'


def profil_vorbereiten(umgebung=None, log=log):
    """Eigenes, frisches Firefox-Profil fuer den Kiosk (unter $XDG_RUNTIME_DIR, sonst ein Temp-Ordner) mit user.js (PROFIL_PREFS)
    -> Pfad. Es liegt nichts Wertvolles darin (privates Fenster); ein altes wird verworfen, damit nichts Altes (auch kein Sperrzeiger
    eines abgestuerzten Firefox) stehen bleibt."""
    env = os.environ if umgebung is None else umgebung
    basis = env.get("XDG_RUNTIME_DIR") or ""
    pfad = os.path.join(basis, PROFIL_NAME) if basis and os.path.isdir(basis) else tempfile.mkdtemp(prefix=PROFIL_NAME + "-")
    shutil.rmtree(pfad, ignore_errors=True)
    os.makedirs(pfad, mode=0o700, exist_ok=True)
    with open(os.path.join(pfad, "user.js"), "w", encoding="utf-8") as f:
        f.write("// saga-raum-kiosk: wird bei jedem Start neu geschrieben\n")
        f.writelines(_pref(n, w) for n, w in PROFIL_PREFS)
    return pfad


def befehl(port, profil=None):
    """cage -d: keine Fensterdekoration; Firefox ohne Leisten, privates Fenster (keine Verlaufsdaten im Profil). Mit profil
    (3128): eigenes Kiosk-Profil (Autoplay fuer die Wiedergabe), ohne Anschluss an eine laufende Firefox-Instanz."""
    pr = ["--no-remote", "--profile", profil] if profil else []
    return ["cage", "-d", "--", "firefox", "--kiosk", "--private-window", *pr, adresse(port)]


def bereit(port, timeout=1.0):
    try:
        with socket.create_connection((HOST, port), timeout=timeout):
            return True
    except OSError:
        return False


def warten(port, max_s=0.0, schritt=0.5, log=log, bereit=bereit, jetzt=time.monotonic, schlafen=time.sleep):
    """Wartet, bis saga-raum auf 127.0.0.1:<port> annimmt. max_s 0 = ohne Ende. True, sobald bereit."""
    start = jetzt()
    letzter = None
    while True:
        if bereit(port):
            if letzter is not None:
                log(f"saga-raum ist bereit nach {jetzt() - start:.0f} s")
            return True
        t = jetzt()
        if max_s and t - start >= max_s:
            log(f"saga-raum antwortet nach {max_s:.0f} s nicht auf {HOST}:{port}")
            return False
        if letzter is None or t - letzter >= HINWEIS_S:
            log(f"warte auf saga-raum ({HOST}:{port}) - Zustand: systemctl status saga-raum")
            letzter = t
        schlafen(schritt)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="saga-raum-kiosk")
    ap.add_argument("--konfig", default=STANDARD_KONFIG)
    ap.add_argument("--max-warten", type=float, default=0.0, help="Sekunden, 0 = ohne Ende")
    ap.add_argument("--nur-befehl", action="store_true", help="nur den Befehl ausgeben (Test)")
    a = ap.parse_args(argv)
    port = port_lesen(a.konfig)
    if a.nur_befehl:
        print(" ".join(befehl(port, os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/run/user/<uid>", PROFIL_NAME))))
        return 0
    cmd = befehl(port, profil_vorbereiten())
    if not os.environ.get("XDG_RUNTIME_DIR"):
        # ohne logind-Sitzung kein PipeWire und kein Zugriff auf Bildschirm/Eingabe: Unit ohne PAMName gestartet?
        log("XDG_RUNTIME_DIR fehlt - keine Anmeldesitzung (PAMName=login in der Unit?)")
    if not warten(port, max_s=a.max_warten):
        return 1
    log("starte " + " ".join(cmd))
    try:
        os.execvp(cmd[0], cmd)
    except OSError as e:
        log(f"{cmd[0]} nicht startbar ({type(e).__name__}: {e}) - dnf install cage firefox")
        return 127


if __name__ == "__main__":
    sys.exit(main())
