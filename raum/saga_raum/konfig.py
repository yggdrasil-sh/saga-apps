"""Konfiguration (/etc/saga-raum/raum.toml, nur lesen) und Einstellungen aus dem Einrichtungsassistenten
(<zustand>/einstellungen.json). Steht die Saga-Adresse fest in der Konfiguration, kann der Assistent sie nicht aendern."""
import ipaddress
import json
import os
import tomllib
from dataclasses import dataclass, field
from urllib.parse import urlsplit

STANDARD_KONFIG = "/etc/saga-raum/raum.toml"
STANDARD_ZUSTAND = "/var/lib/saga-raum"
STANDARD_PORT = 8790
ADRESSE_MAX = 300
SPRACHEN = ("de", "en", "es", "ru", "th")


class KonfigFehler(ValueError):
    pass


@dataclass
class Konfig:
    saga_adresse: str = ""            # fest konfiguriert (leer: Einrichtungsassistent)
    port: int = STANDARD_PORT
    zustand_dir: str = STANDARD_ZUSTAND
    geheimnisse: str = "auto"         # auto | systemd-creds | datei
    wlan_befehl: str = ""             # Andockstelle (Ticket 13): Programm, bekommt SSID als Argument, Passwort auf stdin
    zustand_s: int = 30               # Abstand der Abfrage von /zustand
    sprache_an: bool = True           # Sprachkette (Ticket 2966): Mikrofon nur mit laufendem Sprach-Rechner und Audio-Helfer
    sprache: str = "de"               # Erkennungs- und Antwortsprache (Antwort Deutsch, wenn keine Stimme dafuer da ist)
    sprache_socket: str = "/run/saga-raum-rechner/steuer.sock"
    extra: dict = field(default_factory=dict)


def adresse_pruefen(v):
    """Eingabe des Assistenten bzw. der Konfiguration -> 'https://host[:port][/pfad]' oder KonfigFehler.
    Nur https, kein Benutzer/Passwort in der Adresse, keine Abfrage, kein Anker."""
    if not isinstance(v, str):
        raise KonfigFehler("Adresse fehlt")
    s = v.strip()
    if not s or len(s) > ADRESSE_MAX or any(ch.isspace() for ch in s):
        raise KonfigFehler("Adresse ungültig")
    if "://" not in s:
        s = "https://" + s
    try:
        u = urlsplit(s)
        port = u.port
    except ValueError as ex:
        raise KonfigFehler("Adresse ungültig") from ex
    if u.scheme.lower() != "https":
        raise KonfigFehler("Nur https-Adressen sind erlaubt")
    if not u.hostname or "@" in u.netloc:
        raise KonfigFehler("Adresse ungültig")
    if u.query or u.fragment or "?" in s or "#" in s:
        raise KonfigFehler("Adresse ohne ? und #")
    host = u.hostname.lower()
    try:
        ip = ipaddress.ip_address(host)
        host = f"[{ip}]" if ip.version == 6 else str(ip)
    except ValueError:
        if not all(part and len(part) <= 63 and all(c.isalnum() or c == "-" for c in part) for part in host.split(".")):
            raise KonfigFehler("Adresse ungültig") from None
    netloc = host + (f":{port}" if port and port != 443 else "")
    pfad = u.path.rstrip("/")
    if pfad and not all(c.isalnum() or c in "/-._~" for c in pfad):
        raise KonfigFehler("Adresse ungültig")
    return f"https://{netloc}{pfad}"


def laden(pfad=STANDARD_KONFIG):
    k = Konfig()
    if pfad and os.path.exists(pfad):
        with open(pfad, "rb") as f:
            d = tomllib.load(f)
        saga = d.get("saga", {})
        ui = d.get("oberflaeche", {})
        geh = d.get("geheimnisse", {})
        wlan = d.get("wlan", {})
        if saga.get("adresse"):
            k.saga_adresse = adresse_pruefen(saga["adresse"])
        if "port" in ui:
            p = ui["port"]
            if not isinstance(p, int) or not 1024 <= p <= 65535:
                raise KonfigFehler("oberflaeche.port ungültig")
            k.port = p
        sp = geh.get("speicher", "auto")
        if sp not in ("auto", "systemd-creds", "datei"):
            raise KonfigFehler("geheimnisse.speicher: auto, systemd-creds oder datei")
        k.geheimnisse = sp
        b = wlan.get("befehl", "")
        if b and (not isinstance(b, str) or not os.path.isabs(b)):
            raise KonfigFehler("wlan.befehl: absoluter Pfad")
        k.wlan_befehl = b or ""
        sp = d.get("sprache", {})
        if "an" in sp:
            if not isinstance(sp["an"], bool):
                raise KonfigFehler("sprache.an: true oder false")
            k.sprache_an = sp["an"]
        if "sprache" in sp:
            if sp["sprache"] not in SPRACHEN:
                raise KonfigFehler("sprache.sprache: " + ", ".join(SPRACHEN))
            k.sprache = sp["sprache"]
        if "steuer" in sp:
            if not isinstance(sp["steuer"], str) or not os.path.isabs(sp["steuer"]):
                raise KonfigFehler("sprache.steuer: absoluter Pfad")
            k.sprache_socket = sp["steuer"]
        if "zustand_dir" in d.get("dienst", {}):
            k.zustand_dir = str(d["dienst"]["zustand_dir"])
    return k


class Einstellungen:
    """Vom Assistenten gesetzte Werte (keine Geheimnisse). Datei wird atomar ersetzt.

    3227: Ist die Datei vorhanden, aber unlesbar (kaputtes JSON, kein Objekt, keine Rechte), gilt das Mikrofon als aus
    (unlesbar=True, mikro_aus=True im Speicher; das naechste Schreiben merkt es dauerhaft) - fail-closed, denn der Nutzer kann
    es ausgeschaltet haben. Fehlt die Datei ganz (erster Start, frisch eingerichtet), bleibt der Standard: Mikrofon an.
    ungespeichert: Schluessel, deren letzter Wert nur im Speicher steht (Schreiben gescheitert), bis ein Schreiben gelingt."""

    def __init__(self, zustand_dir):
        self.pfad = os.path.join(zustand_dir, "einstellungen.json")
        self.werte = {}
        self.unlesbar = False
        self.ungespeichert = set()
        try:
            with open(self.pfad, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                self.werte = d
            else:
                self.unlesbar = True
            a = self.werte.get("saga_adresse")
            if a is not None:                # von Hand veraendert oder alt: wie eine Eingabe pruefen, sonst verwerfen
                try:
                    self.werte["saga_adresse"] = adresse_pruefen(a)
                except KonfigFehler:
                    del self.werte["saga_adresse"]
        except FileNotFoundError:
            self.werte = {}
        except (OSError, ValueError):
            self.werte = {}
            self.unlesbar = True
        if self.unlesbar or ("mikro_aus" in self.werte and not isinstance(self.werte["mikro_aus"], bool)):
            self.werte["mikro_aus"] = True       # 3227: unlesbar oder unsinniger Wert -> aus (fail-closed)

    def get(self, k, default=None):
        return self.werte.get(k, default)

    def setzen(self, **kw):
        self.werte.update(kw)
        tmp = self.pfad + ".neu"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.werte, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.pfad)
        except OSError:
            self.ungespeichert.update(kw)
            raise
        self.ungespeichert.clear()               # alle Werte stehen jetzt in der Datei
