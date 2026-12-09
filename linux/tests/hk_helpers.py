"""Hilfen fuer die pytest-Tests (Hauptschleife pumpen, auf Schreibzugriffe warten)"""
import json
import threading
import time

from gi.repository import GLib


def pump(cond=None, timeout=6.0):
    """Hauptschleife laufen lassen, bis cond() wahr ist (oder die Zeit um ist). -> cond()"""
    ctx = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while True:
        while ctx.pending():
            ctx.iteration(False)
        if cond is not None and cond():
            return True
        if time.monotonic() > end:
            return bool(cond()) if cond is not None else True
        time.sleep(0.01)


def pump_until(cond, timeout=20.0, what=None):
    """Auf einen Zustand warten statt auf eine feste Zeit (Bugs-DB 3386/3389/3393): Hauptschleife laufen lassen, bis cond()
    wahr ist. Gruen kehrt sofort zurueck; die Frist ist nur die Notbremse und darf unter Last (zwei Gesamtlaeufe parallel)
    grosszuegig sein. Abgelaufen -> AssertionError mit what (Text oder Funktion, die den Ist-Zustand beschreibt)."""
    if pump(cond, timeout):
        return True
    raise AssertionError(f"nach {timeout} s nicht eingetreten: " + str(what() if callable(what) else what or cond))


# Laufende Hintergrundauftraege (util.bg) zaehlen: Ein Auftrag gilt erst als fertig, wenn auch sein Rueckruf im Hauptthread
# gelaufen ist - startet der Rueckruf weitere Auftraege (store.refresh -> Termine, geteilte Seiten ...), zaehlen die schon mit,
# bevor dieser abgezogen wird (idle_add-Reihenfolge: erst done/error von bg, dann das Abziehen).
_bg_lock = threading.Lock()
_bg_n = [0]


def track_bg():
    """Zaehlen einschalten (conftest, vor dem ersten Test); mehrfacher Aufruf schadet nicht"""
    from hlidskjalf import util
    for pool in (util._pool, util._media):
        if getattr(pool, "_hk_counted", False):
            continue
        orig = pool.submit

        def submit(fn, *a, _orig=orig, **k):
            def run():
                try:
                    return fn(*a, **k)
                finally:
                    GLib.idle_add(_bg_done)
            with _bg_lock:
                _bg_n[0] += 1
            return _orig(run)
        pool.submit = submit
        pool._hk_counted = True


def _bg_done():
    with _bg_lock:
        _bg_n[0] -= 1
    return False


def settle(timeout=20.0):
    """warten, bis die App ruht: keine Schreibzugriffe (idle) und keine Hintergrund-Abrufe samt Folgeabrufen mehr"""
    track_bg()
    idle()
    pump_until(lambda: _bg_n[0] == 0 and _idle_now(), timeout, lambda: f"noch {_bg_n[0]} Hintergrundauftraege")


def _idle_now():
    from hlidskjalf.util import writes_pending
    from hlidskjalf.store import store
    return writes_pending() == 0 and not store._refreshing and not any(d.saving for d in list(store.docs))


def idle():
    """warten, bis keine Schreibzugriffe mehr laufen"""
    from hlidskjalf.util import writes_pending
    from hlidskjalf.store import store
    pump(lambda: writes_pending() == 0 and not store._refreshing and not any(d.saving for d in list(store.docs)), 10)


def note_texts(srv, nid):
    try:
        return [b["data"].get("text") for b in json.loads(srv.notes[nid]["body"])["blocks"]]
    except (KeyError, ValueError):
        return None
