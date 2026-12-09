"""Widget "Lesen" (Saga 2.5, bookorbit1): BookOrbit-Leseliste der betrachtenden Person - Inhalt einer Widget-Karte.
Daten kommen fertig vom Server (W.data, pagewidgets.reading_data); hier nur Anzeige. Die App spricht nie selbst mit
BookOrbit: Cover laden ueber den Saga-Server (/api/bookorbit/cover/<id>, mit der Sitzung).
Cover sind PERSOENLICH (je Konto): eigener Speicher-Zwischenspeicher, der nie auf die Platte geht und beim Leeren des
Zwischenspeichers (Abmelden, Kontowechsel, Serverwechsel; store.clear_cache) vergessen wird - nicht der gemeinsame
Datei-Zwischenspeicher der Bilder (Schluessel nur der Pfad: ein anderes Konto sahe sonst fremde Cover)."""
from collections import OrderedDict

from gi.repository import Gtk, Pango

from . import pagewidgets as pw
from .i18n import _, ngettext

COVER_W, COVER_H = 40, 60
_MEM = OrderedDict()                 # Pfad -> Decoded (hoechstens _MEM_MAX)
_MEM_MAX = 40
_gen = 0                             # wird bei forget() erhoeht: spaet eintreffende Cover des alten Kontos werden verworfen


def forget():
    """Alle Cover im Speicher vergessen (anderes Konto/anderer Server)"""
    global _gen
    _gen += 1
    _MEM.clear()


def load_cover(path, cb):
    """cb(Decoded|None) im Hauptthread. Nur gueltige Coverpfade; nie Platte, nie der gemeinsame Bilder-Zwischenspeicher."""
    if not pw.reading_cover(path):
        cb(None)
        return
    if path in _MEM:
        _MEM.move_to_end(path)
        cb(_MEM[path])
        return
    gen = _gen

    def fin(dec):
        if gen != _gen:                          # Konto/Server inzwischen gewechselt
            return
        if dec is not None:
            _MEM[path] = dec
            while len(_MEM) > _MEM_MAX:
                _MEM.popitem(last=False)
        cb(dec)

    def got(data):
        if gen != _gen:
            return
        from .images import load_local
        load_local(data, fin, max_px=240)

    from .api import client
    from .util import bg
    bg(client.fetch, path.lstrip("/"), done=got, error=lambda e: fin(None), media=True)


def _cap(t, dim=True):
    lb = Gtk.Label(label=t, xalign=0, wrap=True)
    lb.add_css_class("caption")
    if dim:
        lb.add_css_class("dim-label")
    return lb


class Cover(Gtk.Widget):
    """Festes Feld fuer ein Cover; ohne Bild (oder bei Fehler) ruhige Flaeche mit Buchsymbol"""
    __gtype_name__ = "HKReadingCover"

    def __init__(self, path, w=COVER_W, h=COVER_H):
        super().__init__(halign=Gtk.Align.START, valign=Gtk.Align.CENTER)
        self.path, self._w, self._h = path, w, h
        self.child = None
        self.state = "none"                      # none | loading | image | placeholder
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.set_size_request(w, h)
        self.add_css_class("hk-rd-cover")
        if hasattr(self, "set_accessible_role"):
            self.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
        self.connect("destroy", _cover_destroy)
        if not path:
            self._placeholder()

    def _set_child(self, c):
        if self.child is not None:
            self.child.unparent()
        self.child = c
        if c is not None:
            c.set_parent(self)

    def _placeholder(self):
        ic = Gtk.Image.new_from_icon_name("x-office-document-symbolic")
        ic.add_css_class("dim-label")
        self.state = "placeholder"
        self._set_child(ic)

    def _loaded(self, dec):
        if dec is None:
            self._placeholder()
            return
        from .images import ImageView
        v = ImageView(mode="cover", valign=50.0)
        v.set_decoded(dec)
        self.state = "image"
        self._set_child(v)

    def do_map(self):
        Gtk.Widget.do_map(self)
        if self.path and self.state == "none":
            self.state = "loading"
            load_cover(self.path, self._loaded)

    def do_measure(self, orientation, for_size):
        n = self._w if orientation == Gtk.Orientation.HORIZONTAL else self._h
        return n, n, -1, -1

    def do_size_allocate(self, w, h, baseline):
        c = self.child
        if c is None:
            return
        if self.state == "image":
            c.allocate(w, h, -1, None)
        else:
            c.measure(Gtk.Orientation.HORIZONTAL, -1)
            c.allocate(w, h, -1, None)

    def do_snapshot(self, snap):
        if self.child is not None:
            self.snapshot_child(self.child, snap)



def _cover_destroy(c, *_):
    # wie pwsubpages._thumb_destroy: Kinder ueber GTK loesen, Python-Feld nur am lebenden Wrapper (frischer Wrapper im
    # Abbau hat kein "child" -> sonst AttributeError im Signal und das Kind bliebe haengen)
    ch = c.get_first_child()
    while ch is not None:
        nxt = ch.get_next_sibling()
        ch.unparent()
        ch = nxt
    if getattr(c, "child", None) is not None:
        c.child = None


def _book_row(b):
    row = Gtk.Box(spacing=10)
    row.add_css_class("hk-rd-book")
    row.append(Cover(b["cover"]))
    col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
    t = Gtk.Label(label=b["title"] or _("Untitled"), xalign=0, wrap=True, lines=2, ellipsize=Pango.EllipsizeMode.END)
    t.add_css_class("heading")
    col.append(t)
    if b["authors"]:
        a = Gtk.Label(label=", ".join(b["authors"]), xalign=0, ellipsize=Pango.EllipsizeMode.END)
        a.add_css_class("caption")
        a.add_css_class("dim-label")
        col.append(a)
    pr = Gtk.Box(spacing=6)
    bar = Gtk.ProgressBar(fraction=b["progress"] / 100, hexpand=True, valign=Gtk.Align.CENTER)
    bar.add_css_class("hk-rd-bar")
    pr.append(bar)
    pr.append(_cap(f"{b['percent']} %"))
    col.append(pr)
    row.append(col)
    row.set_tooltip_text(", ".join(x for x in [b["title"] or _("Untitled")] + b["authors"] if x))
    row.hk_book = b
    return row


def reading_box(spec, data):
    """spec: pagewidgets.Spec (Anzahl der Buecher: cfg.limit 1..5), data: W.data"""
    r = pw.reading_data(data)
    c = pw.reading_content(r)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    box.add_css_class("hk-rd")
    box.hk_reading = r
    k = c[0]
    if k == "hint":
        h = Gtk.Label(label=pw.reading_hint(c[1]), xalign=0, wrap=True)
        h.add_css_class("dim-label")
        h.add_css_class("hk-rd-hint")
        box.append(h)
        return box
    if k == "books":
        lim = spec.cfg.get("limit") if spec is not None and isinstance(spec.cfg, dict) else None
        lim = lim if isinstance(lim, int) and not isinstance(lim, bool) and 1 <= lim <= 5 else 3
        shown = c[1][:lim]
        for b in shown:
            box.append(_book_row(b))
        rest = c[2] + len(c[1]) - len(shown)
        if rest > 0:
            box.append(_cap(_("{n} more").format(n=rest)))
    elif k == "nobooks":
        box.append(_cap(_("No book at the moment")))
    elif k == "nogoal":
        box.append(_cap(_("No reading goal available")))
    elif k == "nostreak":
        box.append(_cap(_("No reading streak available")))
    elif k == "goal":
        g = c[1]
        big = Gtk.Label(label=f"{g['done']} / {g['goal']}" if g["goal"] else str(g["done"]), xalign=0)
        big.add_css_class("title-1")
        box.append(big)
        if g["goal"]:
            bar = Gtk.ProgressBar(fraction=min(1.0, g["done"] / g["goal"]))
            bar.add_css_class("hk-rd-bar")
            box.append(bar)
        box.append(_cap(pw.reading_goal_text(g)))
    elif k == "streak":
        s = c[1]
        big = Gtk.Label(label=ngettext("{n} day", "{n} days", s["current"]).format(n=s["current"]), xalign=0)
        big.add_css_class("title-1")
        box.append(big)
        if s["last7"]:
            dots = Gtk.Box(spacing=4)
            for on in s["last7"]:
                d = Gtk.Box(width_request=12, height_request=12)
                d.add_css_class("hk-rd-dot")
                if on:
                    d.add_css_class("hk-on")
                dots.append(d)
            dots.set_tooltip_text(ngettext("Last 7 days: read on {n} day", "Last 7 days: read on {n} days",
                                           s["days_read"]).format(n=s["days_read"]))
            box.append(dots)
        box.append(_cap(ngettext("Read in a row · longest streak: {n} day", "Read in a row · longest streak: {n} days",
                                 s["longest"]).format(n=s["longest"])))
    if r["stale"]:
        st = _cap(_("Status from earlier"))
        st.add_css_class("hk-rd-stale")
        box.append(st)
    return box
