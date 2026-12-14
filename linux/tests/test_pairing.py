"""Kopplung und Serverwechsel: Rueckfrage mit Zielhost, nur https, Server erst nach Erfolg, Schluessel an ihren Server gebunden."""
import os

import pytest

from hk_helpers import idle, pump

CODE = "x" * 24


def _app_requests(srv, host):
    return [x for x in srv.log if f"//{host}/" in x[1]]


def _dialog(win):
    return win.get_visible_dialog() if hasattr(win, "get_visible_dialog") else None


def test_external_pair_link_asks_first(win, srv):
    from hlidskjalf.config import settings
    win.open_link("hlidskjalf://pair?u=https://angreifer.example&c=" + CODE)
    pump(None, 0.3)
    d = _dialog(win)
    assert d is not None and d.get_heading() == "Pair with this server?" and "angreifer.example" in d.get_body()
    assert settings.server == "https://saga.test"
    assert not _app_requests(srv, "angreifer.example"), "ohne Bestaetigung darf nichts an den fremden Server gehen"
    d.force_close()                                      # wie "Abbrechen"
    pump(None, 0.2)
    assert settings.server == "https://saga.test"


def test_http_pair_link_refused(win, srv):
    win.pair_link("http://saga.example.org/app/pair?c=" + CODE)
    pump(None, 0.2)
    assert _dialog(win) is None
    assert not [x for x in srv.log if "app/pair" in x[1]]


def test_http_localhost_only_in_debug(monkeypatch):
    from hlidskjalf import config
    monkeypatch.setenv("HK_TEST", "")
    monkeypatch.delenv("HK_DEBUG", raising=False)
    assert not config.allowed_server("http://localhost:8080")
    assert config.allowed_server("https://saga.example.org")
    monkeypatch.setenv("HK_DEBUG", "1")
    assert config.allowed_server("http://localhost:8080")
    assert not config.allowed_server("http://saga.example.org")


def test_failed_pairing_keeps_server(win, srv):
    from hlidskjalf.api import client
    from hlidskjalf.config import settings
    cookies = dict(client.cookies)
    win._do_pair("https://neu.example", "bad" + CODE)
    assert pump(lambda: [x for x in srv.log if x[1] == "https://neu.example/app/pair"], 5)
    idle()
    pump(None, 0.3)
    assert settings.server == "https://saga.test"
    assert client.cookies == cookies and client.cookie_server == "https://saga.test"


def test_switch_server_after_success_binds_keys(win, srv):
    from hlidskjalf import config
    from hlidskjalf.api import client
    from hlidskjalf.store import store
    config.set_app_key("hk_GEHEIM_ECHT", "https://saga.test")
    config.set_device_token("hkd_echt", "https://saga.test")
    srv.devices["hkd_echt"] = "https://saga.test"
    store.visited(3)
    store.set_home(3)
    open(store._cache_path("api/notes/3"), "w").write("{}")
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: config.settings.server == "https://neu.example", 6)
    idle()
    assert pump(lambda: srv.forgotten, 3)
    assert store.recent == [] or 3 not in store.recent
    assert store.home_page is None
    assert not os.path.exists(store._cache_path("api/notes/3"))
    # N8: beim alten Server abgemeldet (nur dorthin ging dessen Schluessel), alte Schluessel hier geloescht
    assert srv.forgotten == [("https://saga.test", "hkd_echt")]
    assert pump(lambda: config.get_device_token("https://saga.test") is None and config.app_key("https://saga.test") == "", 3)
    assert config.app_key("https://neu.example") == "hk_key_for_neu.example"
    assert config.get_device_token("https://neu.example") == "hkd_neu.example"
    assert client.cookie_server == "https://neu.example"
    # neuer Server verlangt Erneuerung: resume geht nur dorthin und nur mit dessen Schluesseln
    srv.log.clear()
    srv.sessions["https://neu.example"] = "anders"
    try:
        client.request("GET", "api/notes")
    except Exception:  # noqa: BLE001
        pass
    sent = [x for x in srv.log if "app/resume" in x[1]]
    assert sent and all(x[1].startswith("https://neu.example/") for x in sent)
    assert all("hk_GEHEIM_ECHT" not in str(x[2]) and "hkd_echt" not in str(x[2]) for x in srv.log)


def test_resume_never_sends_other_servers_key(srv):
    from hlidskjalf import config
    from hlidskjalf.api import client
    config.set_device_token("hkd_A", "https://a.example")
    config.set_app_key("hk_A", "https://a.example")
    config.settings.server = "https://b.example"
    srv.log.clear()
    assert client.resume() == "rejected"                 # kein Schluessel fuer b -> nichts senden
    assert not srv.log


def test_cookies_only_for_own_host(srv):
    from hlidskjalf.api import APIError, client
    assert client.cookie_header_for("https://saga.test/api/notes")
    assert client.cookie_header_for("https://fremd.example/x") == ""
    with pytest.raises(APIError):
        client.url("https://fremd.example/files/x.png")
    assert client.url("https://saga.test/files/x.png") == "https://saga.test/files/x.png"


def test_new_page_link_asks(win, srv):
    win.open_link("hlidskjalf://new")
    pump(None, 0.3)
    assert _dialog(win) is not None
    assert not [x for x in srv.log if x[0] == "POST" and x[1].endswith("/api/notes")]


def test_settings_server_switch_clears(win, srv):
    from hlidskjalf import config
    from hlidskjalf.store import store
    store.visited(3)
    store.switch_server("https://anders.example")
    assert config.settings.server == "https://anders.example"
    assert store.recent == [] and store.pages == []
    assert config.settings.get("expanded") is None


def test_upload_filename_sanitized(srv):
    """N6: CR/LF und Anfuehrungszeichen im Dateinamen landen nicht im Multipart-Kopf"""
    from hlidskjalf.api import client
    srv.log.clear()
    try:
        client.upload(b"x", 'a"b\r\nContent-Type: evil.png', field="file")
    except Exception:  # noqa: BLE001
        pass
    raw = next(x[2] for x in srv.log if x[1].endswith("/api/files"))
    head = raw.split(b"\r\n\r\n")[0].split(b"\r\n")
    assert len(head) == 3 and head[1].startswith(b"Content-Disposition") and b"evil.png" in head[1]


def test_same_server_pairing_asks_and_forgets_previous_account(win, srv):
    """BUG-031: angemeldet, Kopplungs-Link desselben Servers (evtl. anderes Konto): Rueckfrage; danach keine Seite,
    kein Zwischenspeicher und kein "Zuletzt" des vorigen Kontos"""
    from hlidskjalf.page import PageView
    from hlidskjalf.store import store
    win.show_root(("page", 3))
    assert pump(lambda: isinstance(win.current, PageView) and win.current.doc.fetched)
    store.visited(3)
    assert pump(lambda: os.path.exists(store._cache_path("api/notes/3")), 3)
    win.pair_link("https://saga.test/app/pair?c=" + CODE)
    pump(None, 0.3)
    d = _dialog(win)
    assert d is not None and "will be signed out" in d.get_body()
    d.emit("response", "pair")
    d.force_close()
    assert pump(lambda: [x for x in srv.log if x[1] == "https://saga.test/app/pair"], 5)
    idle()
    pump(None, 0.5)
    assert not isinstance(win.current, PageView)
    assert 3 not in (store.recent or [])
    assert not os.path.exists(store._cache_path("api/notes/3"))


# --- Ticket 3660: Kopplung wartet auf "Zulassen" im Web ------------------------------------------------------------
@pytest.fixture
def fast_poll(monkeypatch):
    """Abfrage-Takt im Test kurz (Produktion: mindestens 1 s, Server schreibt ihn vor)"""
    from hlidskjalf import api
    monkeypatch.setattr(api, "PAIR_MIN_INTERVAL", 0.05)
    return api


def _pair_posts(srv, suffix):
    return [x for x in srv.log if x[0] == "POST" and x[1] == "https://neu.example/" + suffix]


def _body(x):
    import json
    return x[2] if isinstance(x[2], dict) else json.loads(x[2])


def test_pair_waits_for_confirmation_then_signs_in(win, srv, fast_poll, monkeypatch):
    """202 -> Dialog "Bitte im Browser bestaetigen" mit Geraetename und Abbrechen -> Poll -> 200 -> wie bisher uebernommen"""
    from hlidskjalf import config
    from hlidskjalf.api import client
    monkeypatch.setattr(client, "pair_interval", lambda j: 0.05)
    srv.pair_confirm = True
    srv.pair_script = [(202, {"pending": True, "interval": 1}), (202, {"pending": True, "interval": 1}), "ok"]
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: _dialog(win) is not None, 5)
    d = _dialog(win)
    assert d.get_heading() == "Please confirm in the browser" and config.device_name() in d.get_body()
    assert d.get_response_label("cancel") == "Cancel"
    start = _body(_pair_posts(srv, "app/pair")[0])
    assert start["confirm"] is True and start["platform"] == "linux" and start["code"] == CODE
    assert pump(lambda: config.settings.server == "https://neu.example", 8)
    idle()
    assert [_body(x) for x in _pair_posts(srv, "app/pair/poll")] == [{"poll": "p" * 32}] * 3
    assert config.get_device_token("https://neu.example") == "hkd_neu.example"
    assert config.app_key("https://neu.example") == "hk_key_for_neu.example"
    assert client.cookie_server == "https://neu.example"
    assert pump(lambda: _dialog(win) is None, 3)


def test_pair_ui_stays_responsive_while_waiting(win, srv, fast_poll, monkeypatch):
    """Die Hauptschleife wird nicht blockiert: waehrend eine langsame Antwort aussteht, laufen Zeitgeber weiter"""
    from hlidskjalf.api import client
    monkeypatch.setattr(client, "pair_interval", lambda j: 0.05)
    srv.pair_confirm = True
    srv.delay["POST app/pair/poll"] = 0.6          # jede Abfrage dauert 0,6 s
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: _dialog(win) is not None, 5)
    ticks = []
    from gi.repository import GLib
    GLib.timeout_add(20, lambda: ticks.append(1) or True)
    pump(lambda: _pair_posts(srv, "app/pair/poll"), 5)       # Abfrage ist unterwegs (dauert 0,6 s)
    n0 = len(ticks)
    pump(None, 0.5)
    assert len(ticks) - n0 >= 15, "Hauptschleife stand still, waehrend die Abfrage lief"
    win._pair_cancel()


@pytest.mark.parametrize("code,err", [(403, "Im Browser abgelehnt."), (409, "Zwei Geraete haben den Code gescannt."),
                                      (410, "Code abgelaufen.")])
def test_pair_poll_end_states_show_server_text(win, srv, fast_poll, monkeypatch, code, err):
    from hlidskjalf.api import client
    from hlidskjalf.config import settings
    monkeypatch.setattr(client, "pair_interval", lambda j: 0.05)
    srv.pair_confirm = True
    srv.pair_script = [(202, {"pending": True, "interval": 1}), (code, {"error": err})]
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: win.login_msg.get_label() == err, 8), win.login_msg.get_label()
    assert pump(lambda: _dialog(win) is None, 3)
    n = len(_pair_posts(srv, "app/pair/poll"))
    pump(None, 0.4)
    assert len(_pair_posts(srv, "app/pair/poll")) == n, "nach dem Ende darf nicht weiter abgefragt werden"
    assert settings.server == "https://saga.test"


def test_pair_426_shows_error_text(win, srv):
    from hlidskjalf.config import settings
    srv.pair_confirm = True
    srv.pair_start = (426, {"error": "Diese App-Version kann die Kopplung noch nicht bestaetigen lassen.", "upgrade": True})
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: win.login_msg.get_label().startswith("Diese App-Version"), 5), win.login_msg.get_label()
    assert _dialog(win) is None and not _pair_posts(srv, "app/pair/poll")
    assert settings.server == "https://saga.test"


def test_pair_cancel_stops_polling(win, srv, fast_poll, monkeypatch):
    from hlidskjalf.api import client
    from hlidskjalf.config import settings
    monkeypatch.setattr(client, "pair_interval", lambda j: 0.05)
    srv.pair_confirm = True
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: _dialog(win) is not None, 5)
    assert pump(lambda: _pair_posts(srv, "app/pair/poll"), 5)
    _dialog(win).emit("response", "cancel")                  # Knopf "Abbrechen"
    pump(None, 0.2)
    n = len(_pair_posts(srv, "app/pair/poll"))
    pump(None, 0.5)
    assert len(_pair_posts(srv, "app/pair/poll")) == n
    assert win._pair_job is None and settings.server == "https://saga.test"


def test_pair_window_close_stops_polling(win, srv, fast_poll, monkeypatch):
    from hlidskjalf.api import client
    monkeypatch.setattr(client, "pair_interval", lambda j: 0.05)
    srv.pair_confirm = True
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: _pair_posts(srv, "app/pair/poll"), 5)
    win.emit("destroy")
    pump(None, 0.2)
    n = len(_pair_posts(srv, "app/pair/poll"))
    pump(None, 0.5)
    assert len(_pair_posts(srv, "app/pair/poll")) == n


def test_pair_deadline_from_expires_in_then_no_more_polls(win, srv, fast_poll, monkeypatch):
    """Frist = expires_in der 202-Antwort; danach Meldung, Dialog zu und kein Poll mehr"""
    from hlidskjalf.api import client
    monkeypatch.setattr(client, "pair_interval", lambda j: 0.05)
    srv.pair_confirm = True
    srv.pair_expires = 0.4
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: "timed out" in win.login_msg.get_label(), 5), win.login_msg.get_label()
    assert pump(lambda: _dialog(win) is None, 3)
    n = len(_pair_posts(srv, "app/pair/poll"))
    assert n >= 2
    pump(None, 0.5)
    assert len(_pair_posts(srv, "app/pair/poll")) == n, "nach Fristende kein Poll mehr"


def test_pair_deadline_default_90s_without_expires_in(win, srv, monkeypatch):
    from hlidskjalf.api import client
    assert client.pair_wait({"pending": True}) == 90.0
    assert client.pair_wait({"expires_in": 45}) == 45.0
    assert client.pair_wait({"expires_in": "x"}) == 90.0


def test_pair_focus_loss_keeps_polling(win, srv, fast_poll, monkeypatch):
    """Fenster verliert den Fokus (Zulassen im Browser am selben Rechner): Polling laeuft weiter"""
    from hlidskjalf.api import client
    monkeypatch.setattr(client, "pair_interval", lambda j: 0.05)
    srv.pair_confirm = True
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: _pair_posts(srv, "app/pair/poll"), 5)
    win.notify("is-active")
    n = len(_pair_posts(srv, "app/pair/poll"))
    pump(None, 0.5)
    assert len(_pair_posts(srv, "app/pair/poll")) > n
    win._pair_cancel()


def test_pair_old_server_immediate_200_unchanged(win, srv):
    """Alter Server antwortet sofort 200 mit Token: kein Dialog, keine Abfrage"""
    from hlidskjalf import config
    srv.pair_confirm = False
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: config.settings.server == "https://neu.example", 6)
    idle()
    assert not _pair_posts(srv, "app/pair/poll") and _dialog(win) is None
    assert config.get_device_token("https://neu.example") == "hkd_neu.example"


def test_pair_blocking_helper_follows_poll(srv, fast_poll):
    """api.pair (ohne Oberflaeche) wartet ueber pair_poll bis zur Anmeldung"""
    from hlidskjalf.api import APIError, client
    srv.pair_confirm = True
    srv.pair_script = [(202, {"pending": True, "interval": 1}), "ok"]
    j, jar = client.pair(CODE, "https://neu.example", True)
    assert j["device_token"] == "hkd_neu.example" and jar
    srv.pair_script = [(403, {"error": "Im Browser abgelehnt."})]
    with pytest.raises(APIError) as e:
        client.pair(CODE, "https://neu.example", True)
    assert e.value.code == 403 and str(e.value) == "Im Browser abgelehnt."


def _fast(monkeypatch):
    from hlidskjalf.api import client
    monkeypatch.setattr(client, "pair_interval", lambda j: 0.05)


def test_pair_429_pending_then_200_signs_in(win, srv, fast_poll, monkeypatch):
    from hlidskjalf import config
    _fast(monkeypatch)
    srv.pair_confirm = True
    srv.pair_script = [(429, {"pending": True, "interval": 1}), (429, {"pending": True}), "ok"]
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: config.settings.server == "https://neu.example", 8)
    idle()
    assert len(_pair_posts(srv, "app/pair/poll")) == 3


@pytest.mark.parametrize("code", [500, 502, 503, 504, 429])
def test_pair_5xx_then_200_signs_in(win, srv, fast_poll, monkeypatch, code):
    from hlidskjalf import config
    _fast(monkeypatch)
    srv.pair_confirm = True
    srv.pair_script = [(code, {"error": "kurz weg"}), (code, {"error": "kurz weg"}), "ok"]
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: config.settings.server == "https://neu.example", 8)
    idle()
    assert config.get_device_token("https://neu.example") == "hkd_neu.example"


def test_pair_503_until_deadline_times_out_no_more_polls(win, srv, fast_poll, monkeypatch):
    _fast(monkeypatch)
    srv.pair_confirm = True
    srv.pair_expires = 0.4
    srv.pair_poll_default = (503, {"error": "Dienst startet neu"})
    win._do_pair("https://neu.example", CODE)
    assert pump(lambda: "timed out" in win.login_msg.get_label(), 5), win.login_msg.get_label()
    assert pump(lambda: _dialog(win) is None, 3)
    n = len(_pair_posts(srv, "app/pair/poll"))
    assert n >= 2
    pump(None, 0.5)
    assert len(_pair_posts(srv, "app/pair/poll")) == n


def test_pair_blocking_helper_bridges_503_and_429(srv, fast_poll):
    from hlidskjalf.api import client
    srv.pair_confirm = True
    srv.pair_script = [(503, {"error": "x"}), (429, {"pending": True}), "ok"]
    j, jar = client.pair(CODE, "https://neu.example", True)
    assert j["device_token"] == "hkd_neu.example"
    srv.pair_expires = 0.3
    srv.pair_poll_default = (503, {"error": "x"})
    from hlidskjalf.api import APIError
    with pytest.raises(APIError) as e:
        client.pair(CODE, "https://neu.example", True)
    assert "timed out" in str(e.value)
