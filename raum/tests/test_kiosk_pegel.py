"""Tests fuer Kiosk-Start und Pegel (Ticket 3011): Befehl und Warten von saga-raum-kiosk, Lesen von [pegel] und die
Befehle von saga-raum-pegel (mit Attrappe statt wpctl/amixer/pactl), dazu die Units. Nur 127.0.0.1, Port RAUM_TEST_PORT+8 (Standard 9029)."""
import configparser
import os
import socket

import pytest

from saga_raum import kiosk, pegel
from saga_raum.konfig import STANDARD_PORT, laden

HIER = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HIER), "data")
P_FREI = int(os.environ.get("RAUM_TEST_PORT", "9021")) + 8   # 3501: Standard 9029


def _toml(tmp_path, text):
    p = tmp_path / "raum.toml"
    p.write_text(text, encoding="utf-8")
    return str(p)


# --- Kiosk ---------------------------------------------------------------------------------------------------------

def test_kiosk_befehl_wie_handfassung():
    assert kiosk.befehl(8790) == ["cage", "-d", "--", "firefox", "--kiosk", "--private-window",
                                  "http://127.0.0.1:8790/"]


def test_kiosk_port_aus_konfig_und_standard(tmp_path):
    assert kiosk.port_lesen(_toml(tmp_path, "[oberflaeche]\nport = 8801\n")) == 8801
    assert kiosk.port_lesen(str(tmp_path / "fehlt.toml")) == STANDARD_PORT
    meldungen = []
    assert kiosk.port_lesen(_toml(tmp_path, "[oberflaeche]\nport = 80\n"), log=meldungen.append) == STANDARD_PORT
    assert meldungen and "nehme Port" in meldungen[0]


def test_kiosk_nur_befehl(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    assert kiosk.main(["--konfig", _toml(tmp_path, "[oberflaeche]\nport = 8802\n"), "--nur-befehl"]) == 0
    aus = capsys.readouterr().out.strip()
    assert aus.endswith("--no-remote --profile /run/user/<uid>/saga-raum-firefox http://127.0.0.1:8802/") and "--private-window" in aus


def test_kiosk_warten_bis_bereit_mit_hinweis():
    zeit = [0.0]
    antworten = iter([False, False, False, True])
    meldungen = []
    ok = kiosk.warten(8790, bereit=lambda p: next(antworten), log=meldungen.append,
                      jetzt=lambda: zeit[0], schlafen=lambda s: zeit.__setitem__(0, zeit[0] + 20))
    assert ok
    # ein Hinweis zu Beginn, einer nach 30 s, dazu "bereit"
    assert len([m for m in meldungen if m.startswith("warte")]) == 2
    assert "bereit" in meldungen[-1]


def test_kiosk_warten_mit_grenze():
    zeit = [0.0]
    ok = kiosk.warten(8790, max_s=5, bereit=lambda p: False, log=lambda m: None,
                      jetzt=lambda: zeit[0], schlafen=lambda s: zeit.__setitem__(0, zeit[0] + 1))
    assert not ok


def test_kiosk_bereit_echter_port():
    assert not kiosk.bereit(P_FREI, timeout=0.2)
    s = socket.socket()
    s.bind(("127.0.0.1", P_FREI))
    s.listen(1)
    try:
        assert kiosk.bereit(P_FREI, timeout=0.5)
        assert kiosk.warten(P_FREI, max_s=2, log=lambda m: None)
    finally:
        s.close()


def test_kiosk_ohne_dienst_beendet_mit_grenze(tmp_path):
    assert kiosk.main(["--konfig", _toml(tmp_path, f"[oberflaeche]\nport = {P_FREI}\n"), "--max-warten", "0.3"]) == 1


# --- Pegel ---------------------------------------------------------------------------------------------------------

class Attrappe:
    def __init__(self, antworten=None):
        self.aufrufe = []
        self.antworten = antworten or {}

    def __call__(self, cmd):
        self.aufrufe.append(cmd)
        for schluessel, antwort in self.antworten.items():
            if tuple(cmd[:len(schluessel)]) == schluessel:
                return antwort(cmd) if callable(antwort) else antwort
        return 0, ""


def _pegel(werte, att):
    return pegel.Pegel(werte, ausfuehren=att, log=lambda m: None, schlafen=lambda s: None, warten_s=3)


def test_pegel_ohne_abschnitt_nichts(tmp_path):
    w, f = pegel.lesen(_toml(tmp_path, "[oberflaeche]\nport = 8790\n"))
    assert f == []
    assert {k for k in w if k not in ("boost_regler", "karte")} == set()
    att = Attrappe()
    assert _pegel(w, att).setzen() == 0
    assert att.aufrufe == []


def test_pegel_beispielkonfig_aendert_nichts():
    # die mitgelieferte raum.toml (Vorlage) darf nichts setzen
    w, f = pegel.lesen(os.path.join(DATA, "raum.toml.example"))
    assert f == []
    att = Attrappe()
    assert _pegel(w, att).setzen() == 0
    assert att.aufrufe == []
    # und saga-raum liest sie weiter ohne Fehler
    assert laden(os.path.join(DATA, "raum.toml.example")).port == 8790


def test_pegel_fehlende_datei(tmp_path):
    assert pegel.lesen(str(tmp_path / "fehlt.toml")) == ({}, [])
    assert pegel.main(["--konfig", str(tmp_path / "fehlt.toml")]) == 0


def test_pegel_alle_werte(tmp_path):
    w, f = pegel.lesen(_toml(tmp_path, '[pegel]\nwiedergabe = 0.8\naufnahme = 1\nmikro_boost = 0\n'
                                       'boost_regler = "Internal Mic Boost"\nkarte = "sofhdadsp"\necho_cancel = true\n'))
    assert f == []
    att = Attrappe({("pactl", "list"): (0, "")})
    assert _pegel(w, att).setzen() == 0
    assert ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "0.80"] in att.aufrufe
    assert ["wpctl", "set-volume", "@DEFAULT_AUDIO_SOURCE@", "1.00"] in att.aufrufe
    assert ["amixer", "-q", "-c", "sofhdadsp", "sset", "Internal Mic Boost", "0"] in att.aufrufe
    laden_cmd = [c for c in att.aufrufe if c[:2] == ["pactl", "load-module"]]
    assert laden_cmd and "source_name=" + pegel.ECHO_QUELLE in laden_cmd[0]
    assert ["pactl", "set-default-source", pegel.ECHO_QUELLE] in att.aufrufe
    assert ["pactl", "set-default-sink", pegel.ECHO_AUSGABE] in att.aufrufe
    # Reihenfolge: erst die echten Geraete, dann die Echo-Knoten als Standard
    idx = {tuple(c[:2]): i for i, c in enumerate(att.aufrufe)}
    assert idx[("wpctl", "set-volume")] < idx[("pactl", "set-default-source")]
    assert idx[("amixer", "-q")] < idx[("pactl", "load-module")]


def test_pegel_echo_schon_geladen_und_aus(tmp_path):
    zeile = f"42\tmodule-echo-cancel\taec_method=webrtc source_name={pegel.ECHO_QUELLE} sink_name={pegel.ECHO_AUSGABE}\n"
    fremd = "7\tmodule-echo-cancel\tsource_name=andere\n"
    att = Attrappe({("pactl", "list"): (0, fremd + zeile)})
    assert _pegel({"echo_cancel": True}, att).setzen() == 0
    assert not [c for c in att.aufrufe if c[:2] == ["pactl", "load-module"]]
    att = Attrappe({("pactl", "list"): (0, fremd + zeile)})
    assert _pegel({"echo_cancel": False}, att).setzen() == 0
    assert ["pactl", "unload-module", "42"] in att.aufrufe
    assert ["pactl", "unload-module", "7"] not in att.aufrufe
    # aus und nicht geladen: nichts entladen
    att = Attrappe({("pactl", "list"): (0, fremd)})
    assert _pegel({"echo_cancel": False}, att).setzen() == 0
    assert not [c for c in att.aufrufe if c[:2] == ["pactl", "unload-module"]]


def test_pegel_ungueltige_werte_werden_uebersprungen(tmp_path):
    w, f = pegel.lesen(_toml(tmp_path, '[pegel]\nwiedergabe = 3\naufnahme = true\nmikro_boost = "voll; rm"\n'
                                       'echo_cancel = "ja"\nkarte = "0; reboot"\n'))
    assert len(f) == 5
    att = Attrappe()
    assert _pegel(w, att).setzen() == 0
    assert att.aufrufe == []
    assert pegel.main(["--konfig", _toml(tmp_path, "[pegel]\nwiedergabe = -1\n")]) == 1


def test_pegel_kaputte_datei(tmp_path):
    w, f = pegel.lesen(_toml(tmp_path, "[pegel\n"))
    assert w == {} and f


def test_pegel_fehler_zaehlen_rest_wird_gesetzt():
    att = Attrappe({("amixer", "-q"): (1, ""), ("amixer", "-c"): (0, "Simple mixer control 'Mic Boost',0\n"
                                                                     "Simple mixer control 'Capture',0\n")})
    meldungen = []
    p = pegel.Pegel({"mikro_boost": "0", "boost_regler": "Front Mic Boost", "karte": "0", "wiedergabe": 0.5},
                    ausfuehren=att, log=meldungen.append, schlafen=lambda s: None, warten_s=3)
    assert p.setzen() == 1
    assert ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "0.50"] in att.aufrufe
    assert len([c for c in att.aufrufe if c[:2] == ["amixer", "-q"]]) == pegel.BOOST_VERSUCHE
    assert any("Mic Boost" in m and "Regler mit Boost" in m for m in meldungen)


def test_pegel_boost_nach_versuch_erfolgreich():
    antworten = iter([1, 1, 0])
    att = Attrappe({("amixer", "-q"): lambda c: (next(antworten), "")})
    assert _pegel({"mikro_boost": "0", "boost_regler": "Mic Boost", "karte": "0"}, att).setzen() == 0
    assert len(att.aufrufe) == 3


def test_pegel_wartet_auf_wireplumber():
    antworten = iter([1, 1, 0])
    att = Attrappe({("wpctl", "inspect"): lambda c: (next(antworten), "")})
    assert _pegel({"aufnahme": 0.9}, att).setzen() == 0
    assert ["wpctl", "set-volume", "@DEFAULT_AUDIO_SOURCE@", "0.90"] in att.aufrufe
    # WirePlumber kommt nicht: Lautstaerke wird nicht gesetzt, Fehler gemeldet
    att = Attrappe({("wpctl", "inspect"): (1, "")})
    assert _pegel({"aufnahme": 0.9}, att).setzen() == 1
    assert not [c for c in att.aufrufe if c[:2] == ["wpctl", "set-volume"]]


def test_pegel_ohne_pactl():
    att = Attrappe({("pactl",): (127, "FileNotFoundError")})
    assert _pegel({"echo_cancel": True}, att).setzen() == 1


# --- Units ---------------------------------------------------------------------------------------------------------

def _unit(name):
    c = configparser.ConfigParser(strict=False, interpolation=None)
    c.optionxform = str
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        c.read_file(f)
    return c


def test_kiosk_unit_belegt_tty1_mit_sitzung():
    u = _unit("saga-raum-kiosk.service")
    s = u["Service"]
    assert s["PAMName"] == "login" and s["TTYPath"] == "/dev/tty1" and s["User"] == "raum"
    assert s["StandardInput"].startswith("tty")
    assert s["ExecStart"] == "/usr/libexec/saga-raum/saga-raum-kiosk"
    konflikte = set(u["Unit"]["Conflicts"].split())
    assert {"getty@tty1.service", "autovt@tty1.service", "kmsconvt@tty1.service"} <= konflikte
    assert "getty@tty1.service" in u["Unit"]["OnFailure"]


def test_saga_raum_unit_bleibt_gehaertet():
    s = _unit("saga-raum.service")["Service"]
    for k, v in (("PrivateDevices", "yes"), ("ProtectHome", "yes"), ("MemoryDenyWriteExecute", "yes"),
                 ("NoNewPrivileges", "yes"), ("User", "saga-raum")):
        assert s[k] == v


def test_pegel_unit_ist_oneshot_ohne_netz():
    s = _unit("saga-raum-pegel.service")["Service"]
    assert s["Type"] == "oneshot" and s["PrivateNetwork"] == "yes" and s["RestrictAddressFamilies"] == "AF_UNIX"
    assert s["ExecStart"] == "/usr/libexec/saga-raum/saga-raum-pegel"


@pytest.mark.parametrize("name", ["saga-raum-kiosk", "saga-raum-pegel"])
def test_starter_zeigen_auf_modul(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        text = f.read()
    assert "from saga_raum.%s import main" % name.split("-")[-1] in text
