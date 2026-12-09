"""pytest: Linux-App mit nachgebautem Server (tests/mockserver.py) - ohne echten Server, ohne Testrechner.
Laeuft mit Xvfb und eigenem D-Bus: sh tests/run-container.sh unit  (oder: dbus-run-session xvfb-run pytest tests/)"""
import os
import shutil
import sys
import tempfile
import weakref

# Vor dem ersten Import der App: eigene Ordner (Einstellungen, Zwischenspeicher, Schluessel), nie der Schluesselbund
_HOME = tempfile.mkdtemp(prefix="hk-pytest-")
for k, sub in (("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"), ("XDG_DATA_HOME", "data")):
    os.environ[k] = os.path.join(_HOME, sub)
os.environ["HK_NO_KEYRING"] = "1"
os.environ["HK_TEST"] = "pytest"                  # eigene App-Instanz (NON_UNIQUE)
os.environ.setdefault("GSK_RENDERER", "cairo")
# Bugs-DB 2425: die Tests erwarten die englischen Quelltexte - Sprache fest wie in run-container.sh (C.UTF-8), sonst
# schlugen sie unter de_DE fehl. Vor dem Import von gi/Gtk und der App (i18n liest die Umgebung beim Import).
for k in ("LANGUAGE", "LC_MESSAGES"):
    os.environ.pop(k, None)
os.environ["LANG"] = os.environ["LC_ALL"] = "C.UTF-8"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
import pytest  # noqa: E402

import mockserver  # noqa: E402


from hk_helpers import idle, pump, track_bg  # noqa: E402

track_bg()                        # Bugs-DB 3386: settle() wartet auch auf Hintergrund-Abrufe samt Folgeabrufen


@pytest.fixture
def srv():
    """frischer Zustand + Schein-Server https://saga.test (angemeldet)"""
    from hlidskjalf import config
    from hlidskjalf.api import client
    from hlidskjalf.store import store
    idle()
    with config.settings.lock:
        config.settings.d.clear()
        config.settings._write()
    shutil.rmtree(config.DATA_DIR, ignore_errors=True)
    os.makedirs(config.DATA_DIR, mode=0o700, exist_ok=True)
    store.clear_cache()
    store._tree_base, store._tree_cursor = [], None    # Seitenbaum-Abgleich: Stand eines frueheren Tests weg
    store._set_pages([])
    store.tasks, store.done_tasks, store.events = [], [], []
    store.recent = []
    store.server_home, store.fresh = False, {}              # Fix-Runde 27.10.: E2/E4
    store.needs_login = False
    store._refresh_next = None
    store._task_deletes = {}
    store.docs = weakref.WeakSet()
    store.server_version = None
    store.merge_seen = False
    store.features = frozenset()                          # 2.5: Faehigkeiten des Servers je Test neu
    from hlidskjalf import pagewidgets as _pw
    _pw.FEATURES = None
    store.tree_seen = False
    store.fed_shared, store.fed_unreachable = [], []
    store._set_shared([])
    store.tasks_known, store.cal_accounts = False, None     # 2031: leere Zustaende erst nach dem Laden
    from hlidskjalf.firststeps import first_steps
    first_steps.reset()                                     # 2031: Erste Schritte je Test neu
    from hlidskjalf.assistant import ai
    from hlidskjalf.chat import _mem, chat
    from hlidskjalf.live import live
    from hlidskjalf.notifications import notifications
    live.reset()
    chat.clear()
    _mem.clear()
    from hlidskjalf import chatmedia
    chatmedia.clear()                             # 2801: Chat-Referenzen (REFS), Vorschaubilder, Platten-Zwischenspeicher je Test neu
    from hlidskjalf.chatview import ChatList
    ChatList.arch_open = False                    # 2801: Klassenattribut ("Archiviert" aufgeklappt) lebte ueber Tests hinweg
    notifications.reset()
    ai.status, ai.known, ai.persona_only = {}, False, None
    from hlidskjalf.clipimg import forget_immich
    forget_immich()
    from hlidskjalf.galerie import state as gallery_state
    gallery_state.set(None, None)                 # Vorlagengalerie (2.5): je Test neu fragen
    from hlidskjalf.covergallery import state as cover_state
    cover_state.clear()                           # Titelbild-Galerie (2.5): je Test neu fragen
    client.gate.clear()                                     # 2786: Sperre "Zweiter Faktor noetig" je Test neu
    store.mfa_pending, store._mfa_checking = False, False
    client.set_cookies("", {})
    s = mockserver.install()
    yield s
    live.reset()
    idle()


@pytest.fixture(scope="session", autouse=True)
def _screen_size_check():
    """Bugs-DB 2801: unter dem xvfb-run-Standard (640x480x8) schlagen ~15 Tests scheinbar grundlos fehl (Fenster gestaucht).
    Bildschirm mindestens 1400x900: tools/linux-pytest.sh oder xvfb-run -s "-screen 0 1400x900x24"."""
    import warnings
    from gi.repository import Gdk
    d = Gdk.Display.get_default()
    mons = d.get_monitors() if d is not None else None
    if mons is not None and mons.get_n_items():
        g = mons.get_item(0).get_geometry()
        if g.width < 1400 or g.height < 900:
            warnings.warn(f"Bildschirm nur {g.width}x{g.height}: Tests brauchen 1400x900 (tools/linux-pytest.sh, Bugs-DB 2801)")


@pytest.fixture(scope="session")
def app():
    from hlidskjalf.main import App
    a = App()
    a.register(None)                               # startup (CSS, Aktionen) ohne Hauptschleife
    return a


@pytest.fixture
def win(app, srv):
    from hlidskjalf.window import MainWindow
    w = MainWindow(app)
    w.present()
    pump(None, 0.3)
    idle()
    yield w
    w._close_ok = True
    # Das Fenster bleibt als Objekt leben (u. a. der 60-s-Takt haelt es), "destroy" kommt dann nie und die Live-/Store-Signale
    # blieben verbunden: ein spaeteres Fenster (z. B. test_bh2) saehe sonst Anfragen dieses alten Fensters.
    # Gleiches gilt fuer den nachgeholten Sitzungsbeginn ("hello" kurz nach dem Start: Zeitgeber nach ~10 s).
    w._live_event = lambda *a, **k: None
    w._session_started = lambda *a, **k: None
    w._session_ended = lambda *a, **k: None
    w._session_catch_up = lambda *a, **k: None
    # Bugs-DB 2239: auch die dauerhaften store-Verbindungen ("version-changed", "server-changed", Rueckgaengig) laufen sonst
    # in jedem alten Fenster weiter - nach ~50 Dateien Hunderte Seitenleisten-Neuaufbauten und Galerie-/Titelbild-/
    # Live-Proben je Test, und ein spaeter Test (test_sharedesign: Datenbank-Block in 5 s) wartet dahinter
    for n in ("_version_banner", "_gallery_probe", "_live_probe", "_server_changed", "_undo_toast", "_task_undo_toast"):
        setattr(w, n, lambda *a, **k: None)
    if hasattr(w, "sidebar"):
        w.sidebar.fill = lambda *a, **k: None
    d = w.get_visible_dialog() if hasattr(w, "get_visible_dialog") else None
    if d is not None:
        d.force_close()
    w.destroy()
    pump(None, 0.1)
