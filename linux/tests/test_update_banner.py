"""2882: Hinweis "App zu alt" - noetig = max(min_app, min_app_strict), kein Fehlalarm, Banner im Hauptfenster."""
import pytest

from hk_helpers import idle, pump
from hlidskjalf import VERSION, mfagate

SERVER = "https://saga.test"


@pytest.fixture
def st():
    from hlidskjalf.store import store
    old = (store.min_app, store.min_app_strict, store._version_at)
    yield store
    store.min_app, store.min_app_strict, store._version_at = old


def test_needed_is_maximum(st):
    st.min_app, st.min_app_strict = "1.0.0", "99.1.0"
    assert st.min_app_needed == "99.1.0" and st.app_too_old
    st.min_app, st.min_app_strict = "99.2.0", "99.1.0"
    assert st.min_app_needed == "99.2.0" and st.app_too_old
    st.min_app, st.min_app_strict = "99.9.0", "1.0.0"          # numerisch, nicht als Text: 99.10 > 99.9
    st.min_app_strict = "99.10.0"
    assert st.min_app_needed == "99.10.0"


def test_not_too_old(st):
    st.min_app, st.min_app_strict = "1.0.0", None
    assert st.min_app_needed == "1.0.0" and not st.app_too_old
    st.min_app, st.min_app_strict = "1.0.0", VERSION             # genau die eigene Version: kein Hinweis
    assert not st.app_too_old
    st.min_app = st.min_app_strict = None                        # Server meldet nichts (offline / aelterer Server)
    assert st.min_app_needed is None and not st.app_too_old


@pytest.mark.parametrize("bad", ["", "abc", "x.y.z", None, 7, "-rc.1"])
def test_unreadable_never_alarms(st, bad):
    st.min_app, st.min_app_strict = "1.0.0", bad
    assert not st.app_too_old


def test_check_version_reads_field(srv, st):
    srv.min_app_strict = "99.0.0"
    st.check_version()
    assert pump(lambda: st.min_app_strict == "99.0.0") and st.app_too_old
    srv.min_app_strict = None                                    # Feld weg (Server zurueckgesetzt): kein Hinweis mehr
    st.check_version()
    assert pump(lambda: st.min_app_strict is None) and not st.app_too_old
    srv.min_app_strict = 5                                       # falscher Typ: ignoriert
    st.check_version()
    pump(None, 0.3)
    assert st.min_app_strict is None


def test_gate_503_counts():
    gate = {"code": "mfa_setup_required"}
    assert mfagate.is_gate(503, gate) and mfagate.is_gate(403, gate)
    assert not mfagate.is_gate(503, {"mfa_setup": True}) and not mfagate.is_gate(503, None) and not mfagate.is_gate(500, gate)


def test_throttled_refetch(srv, st):
    st._version_at = None
    assert st.check_version_throttled() is True
    assert st.check_version_throttled() is False                 # innerhalb einer Minute nicht noch einmal
    st._version_at -= 61
    assert st.check_version_throttled() is True
    pump(None, 0.3)


def test_banner_visible_and_hidden(srv, win, st):
    st.min_app, st.min_app_strict = "1.0.0", "99.0.0"
    win._version_banner()
    b = win.old_banner
    assert b.get_revealed() and "99.0.0" in b.get_title() and b.get_button_label()
    st.min_app_strict = None
    win._version_banner()
    assert not b.get_revealed()


def test_banner_after_gate_fetches_version(srv, win, st):
    """Sperre tritt ein -> /api/version wird neu geholt, Hinweis erscheint statt stillem Warten"""
    from gi.repository import GLib
    from hlidskjalf.api import client
    srv.min_app_strict = "99.0.0"
    st._version_at = None
    st.min_app_strict = None
    client.on_mfa_setup = lambda: GLib.idle_add(st._mfa_setup)
    try:
        st._mfa_setup()
        assert pump(lambda: st.min_app_strict == "99.0.0")
        pump(None, 0.2)
        assert all(b.get_revealed() for b in win._old_banners)   # Hauptfenster und Sperrseite
    finally:
        st.mfa_pending = False


def test_activated_retries_version_while_gated(srv, win, st):
    """Fenster wird aktiv, Sperre gilt noch: /api/version wird (gedrosselt) erneut versucht"""
    srv.min_app_strict = "99.0.0"
    st.min_app_strict = None
    st.mfa_pending = True
    try:
        st._version_at = None                                    # erster Abruf galt als gescheitert/lange her
        win._activated()
        assert pump(lambda: st.min_app_strict == "99.0.0")
        n = len([e for e in srv.log if e[1].endswith("api/version")])
        win._activated()                                         # innerhalb einer Minute: kein weiterer Abruf
        pump(None, 0.3)
        assert len([e for e in srv.log if e[1].endswith("api/version")]) == n
    finally:
        st.mfa_pending = False
