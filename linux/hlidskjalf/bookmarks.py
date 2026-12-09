"""Lesezeichen anlegen, bearbeiten, verschieben und loeschen (Bugs-DB 3366) - wie Android und iOS.

Alles geht ueber echte Server-Aufrufe mit der Sitzung (kein lokaler Speicher): GET/POST /api/bookmarks, PATCH/DELETE
/api/bookmarks/<id>, eigenes Logo ueber POST /api/files (Feld image) und icon = /files/<id>.
Bugs-DB 3392: das gewaehlte Logo bleibt bis zum Speichern nur im Speicher (mit Vorschau) und wird erst beim Speichern
hochgeladen - "Cancel" laesst keine unbenutzte Datei im Konto (der Server hat kein DELETE fuer Dateien). Die Groesse wird
vor dem Laden geprueft (standard::size), zu grosse Dateien werden gar nicht erst gelesen.
Hinweise zum Server (saga/links.py):
- /api/app/bookmarks(/categories) gilt nur mit App-Schluessel (Bearer hk_...), die Linux-App arbeitet mit der Sitzung:
  Kategorien kommen deshalb aus GET /api/bookmarks (Reihenfolge wie auf dem Dashboard).
- Das Feld icon nimmt nur einen selfh.st-Namen ([a-z0-9-]) oder ein eigenes Logo /files/<24 hex>, kein Emoji.
  Beim Bearbeiten geht icon unveraendert zurueck, nie icon_url.
- Eine Reihenfolge (sort) wird nur beim Anlegen vergeben; es gibt keinen Endpunkt zum Umsortieren (auch nicht im Web) -
  deshalb nur Verschieben zwischen Kategorien, kein Ziehen innerhalb einer Kategorie."""
import re
from urllib.parse import urlsplit

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from .api import APIError, client
from .i18n import _
from .util import bg

LOGO_RE = re.compile(r"/files/[0-9a-f]{24}")
ICON_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
LOGO_MAX = 2 * 1024 * 1024                      # Server: eigenes Logo hoechstens 2 MB
_MAGIC = ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpeg"), (b"GIF87a", "gif"), (b"GIF89a", "gif"))


# --- reine Logik (ohne Oberflaeche, testbar) ------------------------------------------------------
def bookmark_id(item):
    """Server-ID eines eigenen Lesezeichens (key "bm<id>"), sonst None (Dienste sind nicht aenderbar)"""
    if not isinstance(item, dict) or not item.get("own"):
        return None
    k = str(item.get("key") or "")
    return int(k[2:]) if k.startswith("bm") and k[2:].isdigit() else item.get("id") if isinstance(item.get("id"), int) else None


def valid_url(u):
    """Vorpruefung wie der Server (_bm_input): http(s), Host, keine Zugangsdaten; ohne Schema wird https:// ergaenzt"""
    t = (u or "").strip()
    if not t or any(c.isspace() for c in t):
        return False
    full = t if "://" in t else "https://" + t
    try:
        p = urlsplit(full)
        p.port                                   # noqa: B018 - "https://javascript:alert(1)" -> ungueltiger Port
    except ValueError:
        return False
    host = p.hostname or ""
    return p.scheme in ("http", "https") and bool(host) and not p.username and not p.password and \
        bool(re.fullmatch(r"[a-z0-9.\-]+|[0-9a-f:.]+", host.lower()))


def url_from_clipboard(text):
    """Erste Zeile der Zwischenablage, wenn sie eine ganze Adresse mit http(s):// ist, sonst ''"""
    lines = (text or "").strip().splitlines()
    t = lines[0].strip() if lines else ""
    return t if t.lower().startswith(("http://", "https://")) and valid_url(t) else ""


def split_icon(icon):
    """(eigenes Logo oder '', Inhalt des Symbolfelds) - das Logo steht nie als Pfad im Feld"""
    icon = icon or ""
    return (icon, "") if LOGO_RE.fullmatch(icon) else ("", icon)


def payload(name, url, category, icon):
    """Koerper fuer POST/PATCH /api/bookmarks (nie icon_url)"""
    return {"name": (name or "").strip()[:80], "url": (url or "").strip(), "category": re.sub(r"\s+", " ", category or "").strip()[:40],
            "icon": (icon or "").strip().lower()[:64]}


def default_category():
    return _("Bookmarks")


def categories_of(items):
    """Namen der eigenen Lesezeichen-Kategorien in Reihenfolge der Liste, die Standard-Kategorie immer dabei"""
    out = []
    for b in items or []:
        if isinstance(b, dict) and b.get("own", True) and (b.get("category") or "") and b["category"] not in out:
            out.append(b["category"])
    d = default_category()
    if d not in out:
        out.append(d)
    return out


def sniff_image(data):
    """'png'|'jpeg'|'gif'|'webp' am Inhalt, sonst None (der Server nimmt kein SVG)"""
    for m, k in _MAGIC:
        if data.startswith(m):
            return k
    return "webp" if data[:4] == b"RIFF" and data[8:12] == b"WEBP" else None


def friendly(e, adding=False):
    """Fehlertext fuer den Nutzer; 404 beim Anlegen: aelterer Server ohne Lesezeichen-Verwaltung"""
    if isinstance(e, APIError) and e.code in (404, 405) and adding:
        return _("This server cannot manage bookmarks. Please update the Saga server.")
    if isinstance(e, APIError) and e.code == 404:
        return _("This bookmark no longer exists. The list was refreshed.")
    return str(e)


# --- Server-Aufrufe (im Hintergrund aufzurufen) ---------------------------------------------------
def api_add(body):
    return client.json("POST", "api/bookmarks", body)


def api_update(bid, body):
    return client.json("PATCH", f"api/bookmarks/{int(bid)}", body)


def api_delete(bid):
    return client.json("DELETE", f"api/bookmarks/{int(bid)}")


def read_logo(f):
    """Gewaehltes Logo lesen (im Hintergrund): erst Groesse pruefen, dann laden -> (Bytes, Dateiname).
    Zu grosse Dateien werden nicht geladen; kein Rasterbild -> APIError wie beim Hochladen."""
    info = f.query_info("standard::size", Gio.FileQueryInfoFlags.NONE, None)
    if info.get_size() > LOGO_MAX:
        raise APIError(400, _("The logo is too large (at most 2 MB)."))
    _ok, data, _etag = f.load_contents(None)
    data = bytes(data)
    if len(data) > LOGO_MAX:                    # Datei inzwischen gewachsen
        raise APIError(400, _("The logo is too large (at most 2 MB)."))
    if not sniff_image(data):
        raise APIError(400, _("The logo must be a PNG, JPEG, GIF or WebP image."))
    return data, f.get_basename() or "logo"


def api_upload_logo(data, name):
    """eigenes Logo hochladen -> '/files/<id>' (Server prueft Eigentuemer, Rasterbild, 2 MB)"""
    if len(data) > LOGO_MAX:
        raise APIError(400, _("The logo is too large (at most 2 MB)."))
    if not sniff_image(data):
        raise APIError(400, _("The logo must be a PNG, JPEG, GIF or WebP image."))
    return client.upload(data, name or "logo", field="image")["url"]


def move_bookmark(item, category, done=None, error=None):
    """Lesezeichen in eine andere Kategorie: PATCH mit allen Feldern, icon wie geliefert"""
    bid = bookmark_id(item)
    body = payload(item.get("name"), item.get("url"), category, item.get("icon"))
    bg(api_update, bid, body, done=done, error=error)


# --- Oberflaeche -----------------------------------------------------------------------------------
class BookmarkDialog(Adw.Dialog):
    """Anlegen (item None) oder Bearbeiten/Loeschen. on_changed() nach jedem erfolgreichen Speichern oder Loeschen."""

    def __init__(self, win, item, cats, on_changed, clipboard=True):
        super().__init__(content_width=460)
        self.win, self.item, self.on_changed = win, item, on_changed
        self.bid = bookmark_id(item) if item else None
        self.logo, sym = split_icon((item or {}).get("icon"))
        self.pending = None                     # (Bytes, Name): gewaehltes, noch nicht hochgeladenes Logo (3392)
        self.cats = list(cats or [default_category()])
        cur = (item or {}).get("category") or default_category()
        if cur not in self.cats:
            self.cats.append(cur)
        self.busy = False
        self.set_title(_("Edit bookmark") if item else _("Add bookmark"))
        tv = Adw.ToolbarView()
        hb = Adw.HeaderBar(show_end_title_buttons=False, show_start_title_buttons=False)
        cancel = Gtk.Button(label=_("Cancel"))
        cancel.connect("clicked", lambda *_: self.close())
        hb.pack_start(cancel)
        self.save_btn = Gtk.Button(label=_("Save") if item else _("Add"))
        self.save_btn.add_css_class("suggested-action")
        self.save_btn.connect("clicked", lambda *_: self.save())
        hb.pack_end(self.save_btn)
        tv.add_top_bar(hb)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, margin_top=12, margin_bottom=18, margin_start=18, margin_end=18)
        g = Adw.PreferencesGroup()
        self.url = Adw.EntryRow(title=_("Address"), text=(item or {}).get("url") or "")
        self.url.connect("changed", lambda *_: self._check())
        self.url.connect("entry-activated", lambda *_: self.save())
        self.name = Adw.EntryRow(title=_("Name"), text=(item or {}).get("name") or "")
        self.name.connect("entry-activated", lambda *_: self.save())
        g.add(self.url)
        g.add(self.name)
        self.cat = Adw.ComboRow(title=_("Category"), model=Gtk.StringList.new(self.cats + [_("New category …")]))
        self.cat.set_selected(self.cats.index(cur))
        self.cat.connect("notify::selected", lambda *_: self._cat_changed())
        g.add(self.cat)
        self.newcat = Adw.EntryRow(title=_("New category"), visible=False)
        g.add(self.newcat)
        page.append(g)
        g2 = Adw.PreferencesGroup(title=_("Icon"))
        self.sym = Adw.EntryRow(title=_("Icon name (optional, e.g. nextcloud)"), text=sym)
        g2.add(self.sym)
        self.logo_row = Adw.ActionRow(title=_("Logo"))
        self.preview = Gtk.Picture(content_fit=Gtk.ContentFit.CONTAIN, can_shrink=True, width_request=32, height_request=32,
                                   valign=Gtk.Align.CENTER, visible=False)
        self.logo_row.add_prefix(self.preview)
        self.up_btn = Gtk.Button(label=_("Upload logo …"), valign=Gtk.Align.CENTER)
        self.up_btn.connect("clicked", lambda *_: self._pick_logo())
        self.rm_btn = Gtk.Button(label=_("Remove"), valign=Gtk.Align.CENTER)
        self.rm_btn.connect("clicked", lambda *_: self._set_logo(""))
        self.logo_row.add_suffix(self.up_btn)
        self.logo_row.add_suffix(self.rm_btn)
        g2.add(self.logo_row)
        page.append(g2)
        self.err = Gtk.Label(xalign=0, wrap=True, visible=False)
        self.err.add_css_class("error")
        page.append(self.err)
        if item:
            self.del_btn = Gtk.Button(label=_("Delete bookmark …"), halign=Gtk.Align.START)
            self.del_btn.add_css_class("destructive-action")
            self.del_btn.connect("clicked", lambda *_: confirm_delete(win, item, on_done=self._deleted))
            page.append(self.del_btn)
        tv.set_content(Gtk.ScrolledWindow(child=page, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                          propagate_natural_height=True))
        self.set_child(tv)
        self._set_logo(self.logo)
        self._check()
        if not item and clipboard:
            self._prefill_from_clipboard()
        GLib.idle_add(lambda: (self.url.grab_focus(), False)[1])

    # Zwischenablage: nicht blockieren, nur ausfuellen, solange das Feld leer ist
    def _prefill_from_clipboard(self):
        def got(cb, res):
            try:
                text = cb.read_text_finish(res)
            except GLib.Error:
                return
            u = url_from_clipboard(text)
            if u and not self.url.get_text().strip():
                self.url.set_text(u)
        try:
            cb = Gdk.Display.get_default().get_clipboard()
            cb.read_text_async(None, got)
        except Exception:  # noqa: BLE001 - keine Zwischenablage: kein Vorschlag
            pass

    def _cat_changed(self):
        self.newcat.set_visible(self.cat.get_selected() >= len(self.cats))
        self._check()

    def category(self):
        i = self.cat.get_selected()
        return self.newcat.get_text().strip() if i >= len(self.cats) else self.cats[i]

    def _check(self):
        ok = valid_url(self.url.get_text()) and not self.busy
        self.save_btn.set_sensitive(ok)
        if self.url.get_text().strip() and not valid_url(self.url.get_text()):
            self.url.add_css_class("error")
        else:
            self.url.remove_css_class("error")

    def _set_logo(self, logo, pending=None, texture=None):
        """logo: gespeicherter Wert (/files/<id>) oder ''; pending: (Bytes, Name) eines erst beim Speichern hochzuladenden Bilds"""
        self.logo, self.pending = logo, pending
        own = bool(logo or pending)
        self.logo_row.set_subtitle(_("Own logo set") if own else _("Automatic (favicon of the site)"))
        self.preview.set_paintable(texture if pending else None)
        self.preview.set_visible(bool(pending and texture))
        self.rm_btn.set_visible(own)
        self.sym.set_sensitive(not own)

    def _error(self, e, adding=False):
        self._busy(False)
        self.err.set_label(friendly(e, adding))
        self.err.set_visible(True)

    def _busy(self, b):
        self.busy = b
        for w in (self.up_btn, self.rm_btn, self.name, self.url, self.cat, self.newcat):
            w.set_sensitive(not b)
        self.sym.set_sensitive(not b and not (self.logo or self.pending))
        self._check()

    def _pick_logo(self):
        fd = Gtk.FileDialog(title=_("Upload logo …"))
        flt = Gtk.FileFilter(name=_("Images"))
        for m in ("image/png", "image/jpeg", "image/gif", "image/webp"):
            flt.add_mime_type(m)
        ls = Gio.ListStore.new(Gtk.FileFilter)
        ls.append(flt)
        fd.set_filters(ls)

        def chosen(d, res):
            try:
                f = d.open_finish(res)
            except GLib.Error:
                return
            self.err.set_visible(False)
            self._busy(True)

            def work():
                data, name = read_logo(f)
                try:
                    tex = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
                except GLib.Error:
                    tex = None                  # kein Lader fuer das Format: ohne Vorschau, der Server prueft beim Speichern
                return data, name, tex

            def got(r):
                self._busy(False)
                self._set_logo("", (r[0], r[1]), r[2])
            bg(work, done=got, error=self._error, media=True)
        fd.open(self.win, None, chosen)

    def save(self):
        if self.busy or not valid_url(self.url.get_text()):
            return
        cat = self.category()
        if self.cat.get_selected() >= len(self.cats) and not cat:
            self._error(APIError(400, _("Please enter a name for the new category.")))
            return
        body = payload(self.name.get_text(), self.url.get_text(), cat, self.logo or ("" if self.pending else self.sym.get_text()))
        self.err.set_visible(False)
        self._busy(True)
        adding = self.bid is None
        pending, up = self.pending, {}

        def work():
            if pending:                         # 3392: erst jetzt hochladen; scheitert es, wird nichts gespeichert
                up["url"] = api_upload_logo(*pending)
                body["icon"] = up["url"]
            return api_add(body) if adding else api_update(self.bid, body)

        def fin(_r):
            self.win.toast(_("Bookmark added") if adding else _("Bookmark saved"))
            self.on_changed()
            self.close()

        def bad(e):
            if pending and "url" not in up:     # Hochladen gescheitert: Lesezeichen unberuehrt, Logo bleibt gewaehlt
                self._error(e)
                return
            if pending:                         # hochgeladen, aber nicht gespeichert: beim naechsten Versuch nicht erneut hochladen
                self._set_logo(up["url"])
            self._error(e, adding)
            if not adding and isinstance(e, APIError) and e.code == 404:
                self.on_changed()
        bg(work, done=fin, error=bad, media=bool(pending))

    def _deleted(self):
        self.on_changed()
        self.close()


def confirm_delete(win, item, on_done):
    """Loeschen mit Rueckfrage (nicht rueckgaengig zu machen)"""
    name = item.get("name") or item.get("url") or ""
    d = Adw.AlertDialog(heading=_("Delete bookmark?"), body=_("“{title}” will be deleted. This cannot be undone.").format(title=name))
    d.add_response("cancel", _("Cancel"))
    d.add_response("ok", _("Delete"))
    d.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
    d.set_default_response("cancel")
    d.set_close_response("cancel")

    def resp(_d, r):
        if r != "ok":
            return
        bid = bookmark_id(item)

        def fin(_x):
            win.toast(_("Bookmark deleted"))
            on_done()

        def bad(e):
            win.toast(friendly(e))
            if isinstance(e, APIError) and e.code == 404:
                on_done()
        bg(api_delete, bid, done=fin, error=bad)
    d.connect("response", resp)
    d.present(win)


def open_dialog(win, item=None, items=None, on_changed=None, clipboard=True):
    """Dialog zeigen. items: bekannte Liste (Dienste und Lesezeichen); fehlt sie, wird GET /api/bookmarks geholt."""
    def show(lst):
        BookmarkDialog(win, item, categories_of(lst), on_changed or (lambda: None), clipboard).present(win)

    def bad(e):
        win.toast(_("This server cannot manage bookmarks. Please update the Saga server.")
                  if isinstance(e, APIError) and e.code in (404, 405) else str(e))
    if items is not None:
        show([b for b in items if isinstance(b, dict) and b.get("own")])
    else:
        bg(client.get, "api/bookmarks", done=lambda lst: show(lst if isinstance(lst, list) else []), error=bad)


def context_popover(win, parent, item, items, on_changed):
    """Kontextmenue einer Kachel: Bearbeiten, Verschieben nach ..., Loeschen"""
    changed = on_changed
    pop = Gtk.Popover(has_arrow=False, halign=Gtk.Align.START)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=4, margin_bottom=4, margin_start=4, margin_end=4)

    def btn(label, cb, destructive=False):
        b = Gtk.Button(child=Gtk.Label(label=label, xalign=0), halign=Gtk.Align.FILL)
        b.add_css_class("flat")
        if destructive:
            b.add_css_class("destructive-action")
        b.connect("clicked", lambda *_: (pop.popdown(), cb()))
        box.append(b)
    btn(_("Edit …"), lambda: open_dialog(win, item, items, on_changed, clipboard=False))
    cur = item.get("category") or ""
    others = [c for c in categories_of(items) if c != cur]
    if others:
        h = Gtk.Label(label=_("Move to …"), xalign=0, margin_top=6, margin_start=10)
        h.add_css_class("dim-label")
        h.add_css_class("caption")
        box.append(h)
        for c in others:
            btn(c, lambda c=c: move_bookmark(item, c, done=lambda _r: (win.toast(_("Moved to “{category}”").format(category=c)), changed()),
                                             error=lambda e: (win.toast(friendly(e)), isinstance(e, APIError) and e.code == 404 and changed())))
    box.append(Gtk.Separator(margin_top=4, margin_bottom=4))
    btn(_("Delete …"), lambda: confirm_delete(win, item, changed), destructive=True)
    pop.set_child(box)
    pop.set_parent(parent)
    pop.connect("closed", lambda p: GLib.idle_add(lambda: (p.unparent(), False)[1]))
    return pop
