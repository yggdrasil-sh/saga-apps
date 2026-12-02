"""Pegel des Raumdisplays beim Sitzungsstart setzen (User-Dienst saga-raum-pegel, Ticket 3011): Wiedergabe- und
Aufnahmelautstaerke (wpctl), Mikro-Boost (amixer) und Echo-Unterdrueckung (PipeWire module-echo-cancel ueber pactl).

Werte kommen aus dem Abschnitt [pegel] von /etc/saga-raum/raum.toml. Was dort nicht steht, bleibt unveraendert;
ohne Abschnitt tut der Dienst nichts. Ein ungueltiger oder nicht setzbarer Wert wird gemeldet und uebersprungen, die
anderen werden trotzdem gesetzt (Exit 1, damit der Fehler in systemctl --user status sichtbar ist)."""
import argparse
import re
import subprocess
import sys
import time
import tomllib

from saga_raum.konfig import STANDARD_KONFIG

LAUTSTAERKE_MAX = 1.5                    # wie wpctl --limit 1.5: ueber 1.0 verstaerkt PipeWire digital
ECHO_QUELLE = "saga-raum-echo-source"
ECHO_AUSGABE = "saga-raum-echo-sink"
WARTEN_S = 30                            # so lange auf die Standardgeraete von WirePlumber warten
BOOST_VERSUCHE = 5
_BOOST = re.compile(r"^[0-9]{1,3}(%|dB)?$")
_NAME = re.compile(r"^[A-Za-z0-9 _.,'()-]{1,64}$")
_KARTE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def log(msg):
    print("saga-raum-pegel: " + msg, file=sys.stderr, flush=True)


class PegelFehler(ValueError):
    pass


def _lautstaerke(d, k):
    v = d[k]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= LAUTSTAERKE_MAX:
        raise PegelFehler(f"pegel.{k}: Zahl von 0.0 bis {LAUTSTAERKE_MAX}")
    return float(v)


def lesen(pfad=STANDARD_KONFIG):
    """-> (werte, fehler). werte enthaelt nur gueltige, gesetzte Eintraege."""
    try:
        with open(pfad, "rb") as f:
            d = tomllib.load(f)
    except FileNotFoundError:
        return {}, []
    except (OSError, tomllib.TOMLDecodeError) as e:
        return {}, [f"{pfad} nicht lesbar ({type(e).__name__})"]
    p = d.get("pegel", {})
    if not isinstance(p, dict):
        return {}, ["[pegel] ist kein Abschnitt"]
    w, fehler = {}, []
    for k in ("wiedergabe", "aufnahme"):
        if k in p:
            try:
                w[k] = _lautstaerke(p, k)
            except PegelFehler as e:
                fehler.append(str(e))
    if "mikro_boost" in p:
        v = p["mikro_boost"]
        s = str(v) if isinstance(v, int) and not isinstance(v, bool) else v
        if isinstance(s, str) and _BOOST.match(s):
            w["mikro_boost"] = s
        else:
            fehler.append("pegel.mikro_boost: Zahl (Stufe), z. B. 0, oder \"0%\" bzw. \"0dB\"")
    regler = p.get("boost_regler", "Mic Boost")
    if not isinstance(regler, str) or not _NAME.match(regler):
        fehler.append("pegel.boost_regler: Name eines ALSA-Reglers (amixer scontrols)")
        w.pop("mikro_boost", None)
    else:
        w["boost_regler"] = regler
    karte = p.get("karte", 0)
    karte = str(karte) if isinstance(karte, int) and not isinstance(karte, bool) else karte
    if not isinstance(karte, str) or not _KARTE.match(karte):
        fehler.append("pegel.karte: Nummer oder Name der ALSA-Karte (aplay -l)")
        w.pop("mikro_boost", None)
    else:
        w["karte"] = karte
    if "echo_cancel" in p:
        if isinstance(p["echo_cancel"], bool):
            w["echo_cancel"] = p["echo_cancel"]
        else:
            fehler.append("pegel.echo_cancel: true oder false")
    return w, fehler


def ausfuehren(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        return r.returncode, r.stdout
    except (OSError, subprocess.SubprocessError) as e:
        return 127, f"{type(e).__name__}"


class Pegel:
    def __init__(self, werte, ausfuehren=ausfuehren, log=log, schlafen=time.sleep, warten_s=WARTEN_S):
        self.w = werte
        self.run = ausfuehren
        self.log = log
        self.schlafen = schlafen
        self.warten_s = warten_s
        self.fehler = 0

    def _ok(self, cmd, was):
        rc, _ = self.run(cmd)
        if rc != 0:
            self.log(f"{was} fehlgeschlagen (Exit {rc}): {' '.join(cmd)}")
            self.fehler += 1
            return False
        self.log(was)
        return True

    def _geraete_warten(self):
        """WirePlumber waehlt die Standardgeraete erst kurz nach dem Start; so lange warten (hoechstens warten_s)."""
        for i in range(max(1, int(self.warten_s))):
            rc, _ = self.run(["wpctl", "inspect", "@DEFAULT_AUDIO_SINK@"])
            if rc == 0:
                return True
            if rc == 127:
                break
            self.schlafen(1)
        self.log("keine Standardgeraete von WirePlumber (laeuft wireplumber?)")
        return False

    def lautstaerken(self):
        if "wiedergabe" not in self.w and "aufnahme" not in self.w:
            return
        if not self._geraete_warten():
            self.fehler += 1
            return
        for k, ziel in (("wiedergabe", "@DEFAULT_AUDIO_SINK@"), ("aufnahme", "@DEFAULT_AUDIO_SOURCE@")):
            if k in self.w:
                self._ok(["wpctl", "set-volume", ziel, f"{self.w[k]:.2f}"], f"{k} = {self.w[k]:.2f}")

    def boost(self):
        if "mikro_boost" not in self.w:
            return
        cmd = ["amixer", "-q", "-c", self.w["karte"], "sset", self.w["boost_regler"], self.w["mikro_boost"]]
        # Zugriff auf /dev/snd bekommt der Benutzer erst, wenn seine Sitzung aktiv ist (logind-ACL): kurz nachversuchen
        was = f"{self.w['boost_regler']} = {self.w['mikro_boost']} (Karte {self.w['karte']})"
        for _ in range(BOOST_VERSUCHE - 1):
            rc, _ = self.run(cmd)
            if rc == 0:
                self.log(was)
                return
            if rc == 127:
                break
            self.schlafen(2)
        if not self._ok(cmd, was):
            rc, aus = self.run(["amixer", "-c", self.w["karte"], "scontrols"])
            namen = [z.split("'")[1] for z in aus.splitlines() if z.count("'") >= 2] if rc == 0 else []
            boost = [n for n in namen if "boost" in n.lower()]
            if boost:
                self.log("Regler mit Boost auf dieser Karte: " + ", ".join(boost))

    def _echo_modul(self):
        rc, aus = self.run(["pactl", "list", "short", "modules"])
        if rc != 0:
            return None, False
        for z in aus.splitlines():
            t = z.split("\t")
            if len(t) >= 2 and t[1] == "module-echo-cancel" and f"source_name={ECHO_QUELLE}" in z:
                return t[0], True
        return None, True

    def echo(self):
        if "echo_cancel" not in self.w:
            return
        mid, ok = self._echo_modul()
        if not ok:
            self.log("pactl nicht nutzbar (pipewire-pulseaudio und pulseaudio-utils installiert?)")
            self.fehler += 1
            return
        if self.w["echo_cancel"]:
            if mid is None and not self._ok(["pactl", "load-module", "module-echo-cancel", "aec_method=webrtc",
                                             f"source_name={ECHO_QUELLE}", f"sink_name={ECHO_AUSGABE}"],
                                            "Echo-Unterdrueckung geladen"):
                return
            self._ok(["pactl", "set-default-source", ECHO_QUELLE], "Standard-Eingang = " + ECHO_QUELLE)
            self._ok(["pactl", "set-default-sink", ECHO_AUSGABE], "Standard-Ausgang = " + ECHO_AUSGABE)
        elif mid is not None:
            self._ok(["pactl", "unload-module", mid], "Echo-Unterdrueckung entladen")

    def setzen(self):
        # Reihenfolge: erst die echten Geraete (Lautstaerke, Boost), dann die Echo-Knoten als Standard
        self.lautstaerken()
        self.boost()
        self.echo()
        return self.fehler


def main(argv=None):
    ap = argparse.ArgumentParser(prog="saga-raum-pegel")
    ap.add_argument("--konfig", default=STANDARD_KONFIG)
    a = ap.parse_args(argv)
    werte, fehler = lesen(a.konfig)
    for f in fehler:
        log(f)
    gesetzt = {k for k in werte if k not in ("boost_regler", "karte")}
    if not gesetzt:
        log("nichts zu setzen (kein Wert in [pegel])")
        return 1 if fehler else 0
    n = Pegel(werte).setzen()
    return 1 if (n or fehler) else 0


if __name__ == "__main__":
    sys.exit(main())
