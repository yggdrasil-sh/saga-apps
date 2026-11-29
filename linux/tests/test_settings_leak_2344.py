"""Bugs-DB 2344: der Einstellungsdialog wird nach dem Schliessen freigegeben (weakref tot nach gc) - mit jedem Oeffnen
blieb sonst ein ganzer Dialog im Speicher (Signal-Kreise ueber globale Objekte, Zeitgeber, Closures mit self)."""
import gc
import weakref

from hk_helpers import idle, pump

PAGES = ("info", "account", "backup", "push", "reach", "contacts", "chats", "settings", "calendar", "info", "account")


def _dead(ref, t=3):
    return pump(lambda: (gc.collect(), ref() is None)[1], t)


def _open_close(win, pages=PAGES):
    from hlidskjalf.settings import SettingsDialog
    d = SettingsDialog(win)
    d.present(win)
    pump(None, 0.6)
    for n in pages:
        d.show_page(n)
        pump(None, 0.2)
    d.force_close()
    pump(None, 0.2)
    return weakref.ref(d)


def _chat_setup():
    from hlidskjalf.chat import chat
    chat.refresh()
    pump(lambda: chat.status == "setup", 5)       # mit Chats: Unterseite "Chats & Geraete" kommt dazu
    idle()


def test_settings_dialog_freed_after_close(win, srv):
    _chat_setup()
    r = _open_close(win)
    assert _dead(r), "SettingsDialog nach dem Schliessen noch im Speicher"


def test_settings_dialog_freed_without_visiting_pages(win, srv):
    r = _open_close(win, ())
    assert _dead(r)


def test_settings_dialogs_do_not_pile_up(win, srv):
    _chat_setup()
    refs = [_open_close(win) for _ in range(3)]
    assert pump(lambda: (gc.collect(), all(r() is None for r in refs))[1], 3)


def _live_while_open(win, calls):
    from hlidskjalf.firststeps import first_steps
    from hlidskjalf.settings import FirstStepsGroup, SettingsDialog
    d = SettingsDialog(win)
    d.present(win)
    d.show_page("info")
    info = d.pages["info"]
    assert pump(lambda: any(isinstance(w, FirstStepsGroup) and w._h is not None for w in _walk(info)), 3)
    first_steps.emit("changed")
    assert calls                                   # offen: Gruppe folgt dem globalen Stand
    d.force_close()
    return weakref.ref(d)


def test_settings_still_live_while_open(win, srv, monkeypatch):
    """kein Verhaltenswechsel: solange der Dialog offen ist, folgen die Gruppen weiter dem globalen Stand"""
    from hlidskjalf.firststeps import first_steps
    from hlidskjalf.settings import FirstStepsGroup
    srv.first_steps = {"state": "no"}
    first_steps.reset()
    calls = []
    monkeypatch.setattr(FirstStepsGroup, "fill", lambda self: calls.append(1))
    r = _live_while_open(win, calls)
    assert _dead(r)
    calls.clear()
    first_steps.emit("changed")
    assert not calls                               # geschlossen: nichts mehr


def _walk(w):
    out, c = [w], w.get_first_child()
    while c:
        out += _walk(c)
        c = c.get_next_sibling()
    return out
