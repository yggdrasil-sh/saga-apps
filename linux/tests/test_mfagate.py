"""2786: strenge Sperre "Zweiter Faktor noetig" - 403 mfa_setup_required / WS-Close 4430 / bye mfa:
nichts loeschen (Schluessel, Zwischenspeicher), nichts wiederholen, Abgleich ruht, erneut pruefen bei Aktivierung."""
import pytest

from hk_helpers import pump, settle
from hlidskjalf import mfagate

SERVER = "https://saga.test"
GATE = {"error": "x", "code": "mfa_setup_required", "mfa_setup": True, "url": SERVER + "/security"}


# --- reine Logik -------------------------------------------------------------------------------
def test_is_gate():
    assert mfagate.is_gate(403, GATE)
    assert mfagate.is_gate(403, {"mfa_setup": True})                 # aeltere Server (2710)
    assert not mfagate.is_gate(403, {"error": "Dafuer fehlt dir die Berechtigung."})
    assert not mfagate.is_gate(401, GATE)
    assert not mfagate.is_gate(403, None)


def test_allow_list():
    for p in ("app/forget", "/app/forget", "api/version", "api/account/security", "api/account/security/options",
              "api/client/log", "https://saga.test/api/version?x=1"):
        assert mfagate.allows(p), p
    for p in ("api/notes", "app/exchange", "api/events", "api/chat/devices", "api/account"):
        assert not mfagate.allows(p), p


def test_setup_url():
    assert mfagate.setup_url(GATE, SERVER) == SERVER + "/security"
    assert mfagate.setup_url(GATE, SERVER, "anna") == SERVER + "/security?user=anna"
    assert mfagate.setup_url({"url": SERVER + "/security?a=1"}, SERVER, "a b") == SERVER + "/security?a=1&user=a%20b"
    assert mfagate.setup_url({"url": "https://evil.test/x"}, SERVER) == SERVER + "/security"    # nie auf einen fremden Server
    assert mfagate.setup_url(None, SERVER) == SERVER + "/security"


def test_gate_state():
    g = mfagate.Gate()
    assert not g.blocks("api/notes")
    assert g.set(GATE, SERVER, default="d") is True and g.set(GATE, SERVER) is False      # nur der Eintritt zaehlt
    assert g.blocks("api/notes") and not g.blocks("app/forget")
    assert g.clear() is True and g.clear() is False and not g.blocks("api/notes")


# --- Client gegen den Schein-Server ---------------------------------------------------------------
def _login(srv):
    from hlidskjalf import config
    config.set_device_token("hkd_mfa", SERVER)
    srv.devices["hkd_mfa"] = SERVER


def test_request_sets_state_and_never_repeats(srv):
    from hlidskjalf import config
    from hlidskjalf.api import MFA, APIError, client
    from hlidskjalf.store import store
    _login(srv)
    store.refresh()                                              # Zwischenspeicher gefuellt
    # Bugs-DB 3386: auch die Folgeabrufe der Auffrischung (Termine, geteilte Seiten, Geraeteschluessel, Version) abwarten -
    # idle() wartet nur auf store._refreshing; ein spaeter calendar/events-Abruf zaehlte sonst als zweite Anfrage
    settle()
    cached = store.cached("api/notes")
    assert cached is not None
    srv.mfa_gate = True
    n0 = len(srv.log)
    with pytest.raises(APIError) as ei:
        client.request("GET", "api/notes")
    assert ei.value.code == MFA and client.gate.pending and client.gate.url == SERVER + "/security?user=test"
    assert len(srv.log) == n0 + 1                                # genau eine Anfrage, keine Wiederholung
    for _i in range(3):
        with pytest.raises(APIError):
            client.request("GET", "api/tasks")
    assert len(srv.log) == n0 + 1                                # danach gar nichts mehr gesendet (Abgleich ruht)
    assert config.get_device_token(SERVER) == "hkd_mfa"          # nichts geloescht
    assert store.cached("api/notes") == cached
    assert srv.forgotten == []
    assert not store.needs_login


def test_resume_403_keeps_device_key(srv):
    from hlidskjalf import config
    from hlidskjalf.api import client
    _login(srv)
    srv.mfa_gate = True
    assert client.resume() == "mfa"
    assert config.get_device_token(SERVER) == "hkd_mfa" and client.gate.pending
    assert len([e for e in srv.log if e[1].endswith("app/resume")]) == 1


def test_401_then_resume_403_no_login_no_delete(srv):
    """Sitzung abgelaufen (401), /app/resume antwortet mit der Sperre: weder Anmeldung noch Schluessel loeschen"""
    from hlidskjalf import config
    from hlidskjalf.api import MFA, APIError, client
    _login(srv)
    asked = []
    old_cb = client.on_need_login
    client.on_need_login = lambda: asked.append(1)
    srv.sessions[SERVER] = "anderes-cookie"                      # Cookie passt nicht mehr -> 401
    real = srv.handle

    def handle(method, url, data, cookie):
        if url.endswith("app/resume"):
            srv.mfa_gate = True
        return real(method, url, data, cookie)
    srv.handle = handle
    try:
        with pytest.raises(APIError) as ei:
            client.request("GET", "api/notes")
    finally:
        srv.handle = real
        client.on_need_login = old_cb
    assert ei.value.code == MFA and not asked
    assert config.get_device_token(SERVER) == "hkd_mfa"


def test_recheck_still_blocked_then_ok(srv):
    from hlidskjalf.api import client
    _login(srv)
    srv.mfa_gate = True
    assert client.resume() == "mfa"
    assert client.mfa_recheck() == "mfa" and client.gate.pending
    srv.mfa_gate = False                                          # im Browser eingerichtet
    assert client.mfa_recheck() == "ok" and not client.gate.pending


def test_forget_allowed_while_blocked(srv):
    from hlidskjalf import config
    from hlidskjalf.api import client
    _login(srv)
    srv.mfa_gate = True
    client.resume()
    client.forget()
    assert srv.forgotten and not client.gate.pending and not config.get_device_token(SERVER)


def test_store_signals_and_recheck(srv):
    from hlidskjalf.api import APIError, client
    from hlidskjalf.store import store
    _login(srv)
    from gi.repository import GLib
    client.on_mfa_setup = lambda: GLib.idle_add(store._mfa_setup)     # test_delta legt einen zweiten Store an (nimmt den Rueckruf)
    seen = []
    h1 = store.connect("mfa-setup", lambda *_: seen.append("setup"))
    h2 = store.connect("mfa-cleared", lambda *_: seen.append("cleared"))
    try:
        srv.mfa_gate = True
        with pytest.raises(APIError):
            client.request("GET", "api/notes")
        assert pump(lambda: store.mfa_pending)
        assert seen == ["setup"]
        store.mfa_recheck()
        pump(lambda: not store._mfa_checking)
        assert store.mfa_pending and seen == ["setup"]           # noch offen: Zustand bleibt
        srv.mfa_gate = False
        store.mfa_recheck()
        assert pump(lambda: not store.mfa_pending)
        assert seen == ["setup", "cleared"] and not client.gate.pending
    finally:
        store.disconnect(h1)
        store.disconnect(h2)
        store.mfa_pending = False


def test_collab_close_4430_no_reconnect():
    from hlidskjalf import collab
    called = []
    c = collab.Connection(lambda: "wss://saga.test/api/collab", lambda: {}, on_mfa=lambda: called.append(1))
    c.gen = 1
    c._closed(1, 4430, True)
    assert c.off and called == [1] and not c._timer and c.ws is None
    c.ensure()
    assert c.ws is None                                           # kein neuer Aufbau


def test_live_bye_mfa(srv):
    from hlidskjalf.api import client
    from hlidskjalf.live import live
    assert live._bye("mfa") >= 0
    assert client.gate.pending
    client.gate.clear()
