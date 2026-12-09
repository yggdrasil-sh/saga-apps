"""Widget "Lesen" (Saga 2.5, bookorbit1): Faehigkeit je Art, Logik (Daten bereinigen, Inhalte, Hinweise), Anzeige mit dem
Schein-Server (Buecher mit Cover, Ziel, Straehne, leer, ohne Verbindung/abgelaufen/nicht erreichbar, Fehler), aelterer Server
ohne Faehigkeit, persoenliche Cover (kein Platten-Zwischenspeicher, beim Kontowechsel vergessen), Bildschirmfotos
(HK_RD_SHOTS=<ordner>)."""
import io
import json
import os

import pytest
from gi.repository import Gtk

from hk_helpers import idle, pump


@pytest.fixture(autouse=True)
def _features_reset():
    """Faehigkeiten des Servers nach jedem Test vergessen (Modul-Zustand, sonst sehen ihn spaetere Testdateien)"""
    yield
    from hlidskjalf import pagewidgets as pw
    pw.FEATURES = None


def _block(show="current", **cfg):
    return {"id": "rd1", "type": "widget", "data": {"v": 1, "kind": "reading", "size": "m", "cfg": dict(show=show, **cfg)}}


def _w(data, error=None):
    return {"kind": "reading", "value": None, "max": None, "text": None, "fmt": None, "as_of": "2026-11-08T17:00:00Z",
            "error": error, "data": data}


def _books(n=3):
    return [{"id": 10 + i, "title": f"Buch {i}", "authors": ["Ida Feld", "Jo Lind", "Dritte"], "progress": 10.4 + 30 * i,
            "cover": f"/api/bookorbit/cover/{10 + i}", "format": "epub"} for i in range(n)]


def _png(color=(60, 110, 165)):
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (200, 300), color).save(out, "PNG")
    return out.getvalue()


def _setup(srv, data, show="current", with_feature=True, **cfg):
    srv.v25 = True
    srv.extra_features = ["bookorbit1"] if with_feature else []
    srv.uploads = getattr(srv, "uploads", {})
    for i in range(3):
        srv.uploads[f"/api/bookorbit/cover/{10 + i}"] = _png((60 + 50 * i, 110, 165 - 40 * i))
    srv.notes[3].update(body=json.dumps({"blocks": [{"id": "p0", "type": "paragraph", "data": {"text": "Leseliste"}},
                                                    _block(show, **cfg), {"id": "p1", "type": "paragraph", "data": {"text": "Ende"}}]}),
                        format="blocks")
    srv.widget_values["rd1"] = _w(data)


def _open(win, nid=3):
    from hlidskjalf.store import store
    store.check_version()
    pump(None, 0.3)
    store.refresh()
    idle()
    win.show_root(("page", nid))
    v = win.current
    pump(lambda: v.doc.fetched and v.kit.order, 6)
    pump(lambda: v.wvalues.state == "ok", 5)
    pump(None, 0.6)
    return v


def walk(w):
    out, c = [w], w.get_first_child()
    while c:
        out += walk(c)
        c = c.get_next_sibling()
    return out


def _card(v, bid="rd1"):
    from hlidskjalf.pwcard import WidgetCard
    return next(w for w in walk(v) if isinstance(w, WidgetCard) and w.spec.id == bid)


def _texts(card):
    return [w.get_label() for w in walk(card) if isinstance(w, Gtk.Label) and w.get_visible() and w.get_label()]


# --- Logik --------------------------------------------------------------------------------------------------
def test_feature_name_and_known():
    from hlidskjalf import pagewidgets as pw
    assert pw.KINDS2["reading"] == "bookorbit1" and pw.KINDS2["weather"] == "weather1"
    spec = pw.Spec(_block())
    pw.FEATURES = None
    assert not spec.known and not spec.stage2
    pw.FEATURES = {"weather1", "subpages1", "reading1"}                       # falscher Name zaehlt nicht
    assert not spec.known
    pw.FEATURES = {"bookorbit1"}
    assert spec.known and spec.stage2 and spec.server_value
    assert pw.needs_server([_block()])
    assert pw.kind_label("reading") == "Reading"


def test_parse_value_keeps_data_only_without_error():
    from hlidskjalf import pagewidgets as pw
    assert pw.parse_value(_w({"state": "none"}))["data"] == {"state": "none"}
    assert pw.parse_value(_w({"state": "ok"}, error="no_access"))["data"] is None
    assert pw.parse_value({"kind": "reading", "data": "x"})["data"] is None


def test_reading_data_cleans_types():
    from hlidskjalf import pagewidgets as pw
    r = pw.reading_data({"state": "ok", "show": "current", "stale": True, "more": 2, "books": [
        {"id": 1, "title": "A &amp; B", "authors": ["X", "", 5, "Y", "Z"], "progress": 42.5, "cover": "/api/bookorbit/cover/1"},
        {"id": 2, "title": 7, "authors": "x", "progress": 250, "cover": "https://evil.example/c.png"},
        {"id": 3, "progress": -4, "cover": "/api/bookorbit/cover/../x"},
        {"id": True}, {"title": "ohne id"}, "kaputt"]})
    b = r["books"]
    assert [x["id"] for x in b] == [1, 2, 3] and r["more"] == 2 and r["stale"] is True
    assert b[0]["title"] == "A & B" and b[0]["authors"] == ["X", "Y"] and b[0]["percent"] == 43 and b[0]["cover"]
    assert b[1]["title"] == "" and b[1]["authors"] == [] and b[1]["progress"] == 100.0 and b[1]["cover"] is None   # nie fremde Adressen
    assert b[2]["progress"] == 0.0 and b[2]["cover"] is None
    # unbekannter/fehlender Zustand -> nicht erreichbar; stale nur bei ok
    assert pw.reading_data({"state": "wild"})["state"] == "unavailable"
    assert pw.reading_data(None)["state"] == "unavailable"
    assert pw.reading_data({"state": "none", "stale": True})["stale"] is False
    g = pw.reading_data({"state": "ok", "show": "goal", "goal": {"goal": 0, "done": 3, "year": 2026}})["goal"]
    assert g == {"goal": None, "done": 3, "year": 2026}
    s = pw.reading_data({"state": "ok", "show": "streak", "streak": {"current": 4, "longest": 9, "last7": [True, False, 1, True] + [True] * 9}})
    assert s["streak"]["last7"] == [True, False, False, True, True, True, True] and s["streak"]["days_read"] == 5


def test_reading_content_and_hints():
    from hlidskjalf import pagewidgets as pw
    rc = lambda d: pw.reading_content(pw.reading_data(d))
    assert rc({"state": "none"}) == ("hint", "none") and rc({"state": "expired"}) == ("hint", "expired")
    assert rc({"state": "ok", "books": []}) == ("nobooks",)
    assert rc({"state": "ok", "show": "goal"}) == ("nogoal",) and rc({"state": "ok", "show": "streak"}) == ("nostreak",)
    assert rc({"state": "ok", "books": _books(2), "more": 1})[0] == "books"
    assert len({pw.reading_hint(s) for s in ("none", "expired", "unavailable")}) == 3
    assert pw.reading_goal_text({"goal": 12, "done": 3, "year": 2026}) == "Reading goal 2026: 3 of 12 books"
    assert "no reading goal" in pw.reading_goal_text({"goal": None, "done": 3, "year": None})


# --- Anzeige ------------------------------------------------------------------------------------------------
def test_books_with_covers(win, srv):
    from hlidskjalf.pwreading import Cover
    _setup(srv, {"state": "ok", "show": "current", "books": _books(3), "more": 1})
    v = _open(win)
    card = _card(v)
    t = _texts(card)
    assert "Buch 0" in t and "Buch 2" in t and "Ida Feld, Jo Lind" in t and "10 %" in t and "1 more" in t, t
    assert not any("Dritte" in x for x in t)                                   # hoechstens zwei Namen
    covers = [w for w in walk(card) if isinstance(w, Cover)]
    assert len(covers) == 3
    assert pump(lambda: all(c.state == "image" for c in covers), 5), [c.state for c in covers]
    assert any("api/bookorbit/cover/10" in p for p in srv.file_log)           # ueber den Saga-Server
    assert not any(p.startswith("http") for p in srv.file_log)


def test_limit_and_more(win, srv):
    _setup(srv, {"state": "ok", "show": "current", "books": _books(3), "more": 0}, limit=2)
    v = _open(win)
    t = _texts(_card(v))
    assert "Buch 1" in t and "Buch 2" not in t and "1 more" in t, t


def test_missing_cover_and_failed_cover(win, srv):
    from hlidskjalf.pwreading import Cover
    b = _books(2)
    b[0]["cover"] = None
    _setup(srv, {"state": "ok", "show": "current", "books": b})
    srv.uploads["/api/bookorbit/cover/11"] = b"kein bild"
    v = _open(win)
    covers = [w for w in walk(_card(v)) if isinstance(w, Cover)]
    assert pump(lambda: all(c.state == "placeholder" for c in covers), 5), [c.state for c in covers]


def test_goal_and_streak_and_empty(win, srv):
    _setup(srv, {"state": "ok", "show": "goal", "goal": {"goal": 12, "done": 3, "year": 2026}}, show="goal")
    v = _open(win)
    t = _texts(_card(v))
    assert "3 / 12" in t and "Reading goal 2026: 3 of 12 books" in t, t
    srv.widget_values["rd1"] = _w({"state": "ok", "show": "goal", "goal": None})
    v.window_active()
    assert pump(lambda: any("No reading goal" in x for x in _texts(_card(v))), 4)
    srv.widget_values["rd1"] = _w({"state": "ok", "show": "streak", "streak": {"current": 4, "longest": 9,
                                                                               "last7": [True, False, True, True, True, True, True]}})
    v.window_active()
    assert pump(lambda: "4 days" in _texts(_card(v)), 4), _texts(_card(v))
    assert any("longest streak: 9 days" in x for x in _texts(_card(v)))
    srv.widget_values["rd1"] = _w({"state": "ok", "show": "current", "books": []})
    v.window_active()
    assert pump(lambda: "No book at the moment" in _texts(_card(v)), 4)


@pytest.mark.parametrize("state", ["none", "expired", "unavailable"])
def test_connection_states_show_hint(win, srv, state):
    from hlidskjalf import pagewidgets as pw
    _setup(srv, {"state": state, "show": "current"})
    v = _open(win)
    assert pw.reading_hint(state) in _texts(_card(v))
    assert not [w for w in walk(_card(v)) if isinstance(w, Gtk.Button)]        # die App hat keine BookOrbit-Einstellungen


def test_error_widget(win, srv):
    from hlidskjalf import pagewidgets as pw
    _setup(srv, {"state": "ok"})
    srv.widget_values["rd1"] = _w(None, error="no_access")                     # z. B. Seite einer anderen Saga-Instanz
    v = _open(win)
    assert pw.error_text("no_access") in _texts(_card(v))


def test_old_server_without_capability_shows_hint(win, srv):
    from hlidskjalf import pagewidgets as pw
    _setup(srv, {"state": "ok", "books": _books(1)}, with_feature=False)
    v = _open(win)
    card = _card(v)
    assert card.shown["notice"] == "Widget – a newer app version is needed" and card.shown["notice"] in _texts(card)
    assert not [w for w in walk(card) if w.__class__.__name__ == "HKReadingCover"]
    assert "Buch 0" not in _texts(card)


def test_covers_are_personal_not_on_disk_and_forgotten(win, srv):
    from hlidskjalf import config, pwreading
    from hlidskjalf.store import store
    _setup(srv, {"state": "ok", "show": "current", "books": _books(2)})
    v = _open(win)
    assert pump(lambda: len(pwreading._MEM) == 2, 5)
    disk = os.path.join(config.CACHE_DIR, "files")
    assert not [f for f in os.listdir(disk) if "bookorbit" in f]                # nie im gemeinsamen Platten-Zwischenspeicher
    from hlidskjalf import images
    assert not [k for k in images._MEM if "bookorbit" in k]
    store.clear_cache()                                                         # Abmelden/Kontowechsel
    assert not pwreading._MEM
    # spaet eintreffendes Cover des alten Kontos wird verworfen
    got = []
    pwreading.load_cover("/api/bookorbit/cover/10", got.append)
    pwreading.forget()
    pump(None, 1.0)
    assert not got and not pwreading._MEM
    pwreading.load_cover("https://evil.example/x.png", got.append)               # fremde Adresse: sofort None, kein Abruf
    assert got == [None]


def test_shots(win, srv):
    out = os.environ.get("HK_RD_SHOTS")
    if not out:
        return
    from gi.repository import Adw
    from hlidskjalf.testing import shot
    srv.v25 = True
    _setup(srv, {"state": "ok", "show": "current", "books": _books(3), "more": 2})
    srv.notes[3]["body"] = json.dumps({"blocks": [
        {"id": "p0", "type": "paragraph", "data": {"text": "Leseliste"}}, _block("current"),
        dict(_block("goal"), id="rd2"), dict(_block("streak"), id="rd3"), dict(_block("current"), id="rd4"),
        {"id": "p1", "type": "paragraph", "data": {"text": "Ende"}}]})
    srv.widget_values["rd2"] = _w({"state": "ok", "show": "goal", "goal": {"goal": 12, "done": 3, "year": 2026}})
    srv.widget_values["rd3"] = _w({"state": "ok", "show": "streak", "streak": {"current": 4, "longest": 9,
                                                                               "last7": [True, False, True, True, True, True, True]}})
    srv.widget_values["rd4"] = _w({"state": "none", "show": "current"})
    win.set_default_size(1300, 1100)
    for scheme, name in ((Adw.ColorScheme.FORCE_LIGHT, "hell"), (Adw.ColorScheme.FORCE_DARK, "dunkel")):
        Adw.StyleManager.get_default().set_color_scheme(scheme)
        v = _open(win)
        pump(None, 1.2)
        shot(win, os.path.join(out, f"lesen-{name}.png"))
    Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.DEFAULT)
