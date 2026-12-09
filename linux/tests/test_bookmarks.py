"""3366: Lesezeichen in der Linux-App anlegen, bearbeiten, verschieben, loeschen - gegen den Schein-Server (echte Aufrufe,
kein lokaler Speicher). icon geht beim Bearbeiten unveraendert zurueck, nie icon_url."""
import pytest
from gi.repository import Gdk, Gtk

from hk_helpers import pump


def walk(w):
    out, c = [w], w.get_first_child()
    while c:
        out += walk(c)
        c = c.get_next_sibling()
    return out


def bm(srv, i, name, url, cat, icon="", **kw):
    e = {"id": i, "key": f"bm{i}", "own": True, "name": name, "url": url, "host": url.split("//")[-1], "icon": icon, "category": cat, **kw}
    srv.services.append(e)
    return e


def labels(w):
    return [x.get_label() for x in walk(w) if isinstance(x, Gtk.Label)]


def button(w, text):
    return next(b for b in walk(w) if isinstance(b, Gtk.Button) and isinstance(b.get_child(), Gtk.Label) and b.get_child().get_label() == text)


def calls(srv, method, frag="api/bookmarks"):
    return [x for x in srv.log if x[0] == method and frag in x[1]]


def dialog(win, item=None, cats=("Bookmarks", "Arbeit"), changed=None, clipboard=False):
    from hlidskjalf.bookmarks import BookmarkDialog
    d = BookmarkDialog(win, item, list(cats), changed or (lambda: None), clipboard)
    d.present(win)
    pump(None, 0.2)
    return d


def alert(win):
    d = win.get_visible_dialog()
    assert d is not None
    return d


def test_logik():
    from hlidskjalf import bookmarks as b
    assert b.valid_url("example.org") and b.valid_url("http://a.example:8080/x?y=1")
    assert not b.valid_url("") and not b.valid_url("ftp://a.example") and not b.valid_url("a b.example")
    assert not b.valid_url("https://javascript:alert(1)") and not b.valid_url("https://u:p@a.example")
    assert b.url_from_clipboard("  https://a.example/x \nzweite") == "https://a.example/x"
    assert b.url_from_clipboard("einfach Text") == "" and b.url_from_clipboard("a.example") == "" and b.url_from_clipboard(None) == ""
    assert b.split_icon("/files/" + "a" * 24) == ("/files/" + "a" * 24, "") and b.split_icon("paperless") == ("", "paperless")
    assert b.payload(" N ", " u ", " A   B ", " Paperless ") == {"name": "N", "url": "u", "category": "A B", "icon": "paperless"}
    assert b.bookmark_id({"own": True, "key": "bm7"}) == 7 and b.bookmark_id({"own": False, "key": "bm7"}) is None
    assert b.sniff_image(b"\x89PNG\r\n\x1a\nxx") == "png" and b.sniff_image(b"<svg></svg>") is None
    cats = b.categories_of([{"own": True, "category": "Arbeit"}, {"own": False, "category": "Dienste"}, {"own": True, "category": "Arbeit"}])
    assert cats == ["Arbeit", b.default_category()]


def test_anlegen(win, srv):
    srv.services.clear()
    seen = []
    d = dialog(win, changed=lambda: seen.append(1))
    assert not d.save_btn.get_sensitive()                          # ohne Adresse nichts
    d.url.set_text("not a url")
    assert not d.save_btn.get_sensitive()
    d.url.set_text("example.org/pfad")
    d.name.set_text("Beispiel")
    d.cat.set_selected(1)                                          # Arbeit
    assert d.save_btn.get_sensitive()
    d.save()
    assert pump(lambda: seen, 4)
    body = calls(srv, "POST")[-1][2]
    assert body == {"name": "Beispiel", "url": "example.org/pfad", "category": "Arbeit", "icon": ""}
    e = srv.services[0]
    assert e["url"] == "https://example.org/pfad" and e["category"] == "Arbeit" and e["own"]


def test_neue_kategorie(win, srv):
    srv.services.clear()
    d = dialog(win)
    d.url.set_text("https://a.example")
    d.cat.set_selected(2)                                          # "Neue Kategorie ..."
    assert d.newcat.get_visible()
    d.newcat.set_text("  Medien  ")
    d.save()
    assert pump(lambda: srv.services, 4) and srv.services[0]["category"] == "Medien"


def test_zwischenablage_vorbelegt(win, srv):
    cb = Gdk.Display.get_default().get_clipboard()
    cb.set("https://clip.example/seite\nrest")
    pump(None, 0.2)
    d = dialog(win, clipboard=True)
    assert pump(lambda: d.url.get_text() == "https://clip.example/seite", 4), d.url.get_text()
    d.close()
    cb.set("kein Link")
    pump(None, 0.2)
    d = dialog(win, clipboard=True)
    pump(None, 0.5)
    assert d.url.get_text() == ""


def test_bearbeiten_icon_zurueck_nie_icon_url(win, srv):
    logo = "/files/" + "ab12" * 6
    e = bm(srv, 5, "Alt", "https://alt.example", "Arbeit", icon=logo, icon_url="/api/bookmarks/5/logo?v=1")
    seen = []
    d = dialog(win, dict(e), changed=lambda: seen.append(1))
    assert d.logo == logo and not d.sym.get_sensitive()           # Logo nie als Pfad im Feld
    d.name.set_text("Neu")
    d.save()
    assert pump(lambda: seen, 4)
    (_m, u, body, _c) = calls(srv, "PATCH")[-1]
    assert u.endswith("/api/bookmarks/5") and body["icon"] == logo and "icon_url" not in body and body["name"] == "Neu"
    assert e["name"] == "Neu" and e["icon"] == logo


def test_logo_entfernen_und_symbolname(win, srv):
    logo = "/files/" + "cd34" * 6
    e = bm(srv, 6, "X", "https://x.example", "Arbeit", icon=logo)
    d = dialog(win, dict(e))
    d.rm_btn.emit("clicked")
    assert d.sym.get_sensitive() and not d.rm_btn.get_visible()
    d.sym.set_text("Paperless")
    d.save()
    assert pump(lambda: e["icon"] == "paperless", 4)


def test_logo_hochladen(win, srv):
    from hlidskjalf import bookmarks as b
    from hlidskjalf.util import bg
    from mockserver import _png
    srv.services.clear()
    got, bad = [], []
    bg(lambda: b.api_upload_logo(_png((10, 20, 30, 255)), "logo.png"), done=got.append, error=bad.append, media=True)
    assert pump(lambda: got or bad, 4) and not bad and got[0].startswith("/files/")
    d = dialog(win)
    d.url.set_text("https://l.example")
    d._set_logo(got[0])
    d.save()
    assert pump(lambda: srv.services, 4)
    assert srv.bm_bodies[-1]["icon"] == got[0]


def test_logo_pruefung():
    from hlidskjalf import bookmarks as b
    from hlidskjalf.api import APIError
    with pytest.raises(APIError):
        b.api_upload_logo(b"<svg/>", "x.svg")
    with pytest.raises(APIError):
        b.api_upload_logo(b"\x89PNG\r\n\x1a\n" + b"0" * (b.LOGO_MAX + 1), "gross.png")


def test_loeschen_mit_rueckfrage(win, srv):
    from hlidskjalf import bookmarks as b
    e = bm(srv, 8, "Weg", "https://weg.example", "Arbeit")
    done = []
    b.confirm_delete(win, dict(e), lambda: done.append(1))
    pump(None, 0.3)
    assert not calls(srv, "DELETE")                                # erst nach Bestaetigung
    alert(win).emit("response", "cancel")
    pump(None, 0.3)
    assert e in srv.services and not calls(srv, "DELETE") and not done
    b.confirm_delete(win, dict(e), lambda: done.append(1))
    pump(None, 0.3)
    alert(win).emit("response", "ok")
    assert pump(lambda: done, 4)
    assert e not in srv.services and calls(srv, "DELETE")


def test_dienste_menue_verschieben(win, srv):
    from hlidskjalf import bookmarks as b
    from hlidskjalf.i18n import _
    srv.services.clear()
    e1 = bm(srv, 1, "Eins", "https://eins.example", "Arbeit", icon="paperless", icon_url="/api/services/icon/paperless")
    bm(srv, 2, "Zwei", "https://zwei.example", "Privat")
    srv.services.append({"name": "Dienst", "host": "d.example", "url": "https://d.example", "category": "Dienste", "own": False, "key": "svc1"})
    win.show_root(("services",))
    sw = win.current
    assert pump(lambda: "Eins" in labels(sw), 4)
    cards = [x for x in walk(sw) if isinstance(x, Gtk.Button) and x.has_css_class("hk-card-box")]
    assert len(cards) == 3

    def secondary(btn):
        return [g for g in btn.observe_controllers() if isinstance(g, Gtk.GestureClick) and g.get_button() == 3]
    assert [bool(secondary(c)) for c in cards if c.get_tooltip_text() == "Dienst"] == [False]   # Dienste: kein Menue
    assert all(secondary(c) for c in cards if c.get_tooltip_text() in ("Eins", "Zwei"))
    pop = b.context_popover(win, next(c for c in cards if c.get_tooltip_text() == "Eins"), e1, list(srv.services), sw.hk_reload)
    pop.popup()
    pump(None, 0.3)
    texts = labels(pop)
    assert _("Edit …") in texts and _("Delete …") in texts and "Privat" in texts and "Arbeit" not in texts   # nur andere Kategorien
    assert "Dienste" not in texts                                  # Dienste sind keine Lesezeichen-Kategorie
    button(pop, "Privat").emit("clicked")
    assert pump(lambda: e1["category"] == "Privat", 4)
    body = calls(srv, "PATCH")[-1][2]
    assert body["icon"] == "paperless" and "icon_url" not in body and body["name"] == "Eins"
    assert pump(lambda: "Arbeit" not in labels(sw), 4)             # Liste neu geladen


def test_befehlspalette_und_leerer_hinweis(win, srv):
    from hlidskjalf.i18n import _
    assert any(t == _("Add bookmark …") for _i, t, _f in win.palette_actions())
    srv.services.clear()
    win.show_root(("services",))
    sw = win.current
    msg = _("No services or bookmarks yet. Use “Add bookmark …” to add the first one.")
    assert pump(lambda: msg in labels(sw), 4)
    assert "web interface" not in msg
    win.add_bookmark()
    assert pump(lambda: win.get_visible_dialog() is not None, 4)


def test_alter_server(win, srv):
    from hlidskjalf import bookmarks as b
    from hlidskjalf.api import APIError
    srv.bookmarks_api = False
    toasts = []
    win.toast = toasts.append
    b.open_dialog(win)
    assert pump(lambda: toasts, 4)
    assert "update the Saga server" in toasts[0]
    d = dialog(win)
    d.url.set_text("https://a.example")
    d.save()
    assert pump(lambda: d.err.get_visible(), 4)
    assert "update the Saga server" in d.err.get_label()
    assert b.friendly(APIError(404), adding=False) != b.friendly(APIError(404), adding=True)


def _foto(win, pfad):
    w, h = win.get_width(), win.get_height()
    sn = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(win).snapshot(sn, w, h)
    tex = win.get_native().get_renderer().render_texture(sn.to_node(), None)
    assert tex.save_to_png(pfad)


def test_bildschirmfotos(win, srv):
    """nur mit HK_SHOT_DIR: Bildschirmfotos (Dienste mit Kontextmenue, Dialog Anlegen, Dialog Bearbeiten)"""
    import os
    out = os.environ.get("HK_SHOT_DIR")
    if not out:
        pytest.skip("HK_SHOT_DIR nicht gesetzt")
    os.makedirs(out, exist_ok=True)
    from hlidskjalf import bookmarks as b
    srv.services.clear()
    logo = "/files/" + "ab12" * 6
    bm(srv, 1, "Wiki", "https://wiki.example.org", "Lesezeichen")
    e2 = bm(srv, 2, "Nachrichten", "https://news.example.org", "Lesezeichen", icon="paperless")
    bm(srv, 3, "Projekt", "https://projekt.example.org", "Arbeit", icon=logo)
    srv.services.append({"name": "Dateien", "host": "dateien.example.org", "url": "https://dateien.example.org", "category": "Dienste",
                         "own": False, "key": "svc1"})
    win.set_default_size(1100, 700)
    win.show_root(("services",))
    pump(lambda: "Wiki" in labels(win.current), 4)
    pump(None, 0.8)
    cards = [x for x in walk(win.current) if isinstance(x, Gtk.Button) and x.has_css_class("hk-card-box")]
    pop = b.context_popover(win, next(c for c in cards if c.get_tooltip_text() == "Nachrichten"), e2, list(srv.services), win.current.hk_reload)
    pop.popup()
    pump(None, 0.6)
    _foto(win, os.path.join(out, "linux-3366-kontextmenue.png"))
    pop.popdown()
    pump(None, 0.4)
    d = dialog(win, cats=b.categories_of(srv.services))
    d.url.set_text("https://neu.example.org/seite")
    d.name.set_text("Neue Seite")
    pump(None, 0.5)
    _foto(win, os.path.join(out, "linux-3366-anlegen.png"))
    d.close()
    pump(None, 0.4)
    d = dialog(win, dict(srv.services[2]), cats=b.categories_of(srv.services))
    pump(None, 0.5)
    _foto(win, os.path.join(out, "linux-3366-bearbeiten.png"))
