"""Einstellungen wie in den anderen Apps (2.5): Konto · Einstellungen · Info (Versionen, Update-Hinweis, Lizenzen)."""
from gi.repository import Adw, Gdk, GLib, Gtk

from . import config
from .api import account_body, account_name, client
from .config import settings
from .i18n import _, ngettext, pgettext
from .store import store
from .util import bg, date_short, placeholder


def _clear_group(g, rows):
    for r in rows:
        g.remove(r)
    rows.clear()


def _btn(label, css=None, cb=None):
    b = Gtk.Button(label=label, valign=Gtk.Align.CENTER)
    if css:
        b.add_css_class(css)
    if cb:
        b.connect("clicked", lambda *_: cb())
    return b


class SettingsDialog(Adw.PreferencesDialog):
    """Einstellungen in drei Seiten wie in den anderen Apps (2.5): Konto · Einstellungen · Info.
    Mein Backup, Mitteilungen und Chats & Geraete sind Unterseiten (Zeile mit Pfeil). show_page(name): "account",
    "settings" (alt: "general"), "info" bzw. die Unterseiten "backup", "push", "chats"."""

    SUBPAGES = ("backup", "push", "chats", "reach", "contacts")

    def __init__(self, win):
        super().__init__(title=_("Settings"), search_enabled=False)
        self.win = win
        self.sub = None                            # gerade gezeigte Unterseite (Name) oder None
        self._navs = {}
        self.pages = {}
        self.add(self._account_page())
        self.add(self._settings_page())
        self.add(self._info_page())
        # Fokus beim Oeffnen nicht ins Adressfeld (markiert - ein Tastendruck haette die Adresse ersetzt, Testbericht 090)
        self.connect("map", lambda *_: (GLib.idle_add(self._initial_focus), GLib.timeout_add(250, self._initial_focus)))
        from .clientlog import log                 # 2.5 clientlog1: grober Ort fuer Fehler und Diagnose
        self.connect("map", lambda *_: log.overlay("settings", True))
        self.connect("unmap", lambda *_: log.overlay("settings", False))
        self._closed = self._released = False      # Bugs-DB 2344: nach dem Schliessen freigeben (_release)
        self.connect("closed", lambda *_: self._release_soon(closed=True))
        self.connect("unmap", lambda *_: self._release_soon())

    def _release_soon(self, closed=False):
        self._closed = self._closed or closed
        if self._closed and not self._released and not self.get_mapped():
            self._released = True
            GLib.idle_add(self._release)

    def _release(self):
        """Bugs-DB 2344: geschlossenen Dialog freigeben. PyGObject haelt den Python-Teil eines Widgets mit eigenen
        Attributen (Gruppe mit self.dlg) fest, solange GTK das Widget haelt (Elternteil); Pythons gc sieht diesen Weg
        nicht. So hielt jede Gruppe ueber dlg den ganzen Dialog - und jede Closure an einem eigenen Widget ebenso.
        Daher: Handler an allen eigenen Widgets trennen (util.release_handlers), dann Gruppen aus den Seiten und Seiten
        aus dem Dialog loesen - danach raeumt gc alles ab. Erst nach "closed" und unmap: dann sind die map/unmap-
        Verbindungen an globalen Objekten (store.watch, InfoPage ...) schon getrennt. Verbindungen, die solange bestehen
        wie der Dialog (Sichtbarkeit von Unterseiten), trennen die Seiten selbst bei "closed"."""
        from .util import release_handlers
        parts = [self, *self.pages.values(), *self._navs.values()]
        release_handlers(parts, skip=(self,))
        groups, stack = [], list(parts)
        while stack:
            w = stack.pop()
            if isinstance(w, Adw.PreferencesGroup) and type(w).__module__.startswith(__package__):   # eigene Klassen
                groups.append(w)
            c = w.get_first_child()
            while c is not None:
                stack.append(c)
                c = c.get_next_sibling()
        for g in groups:
            page = g.get_ancestor(Adw.PreferencesPage)
            if page is not None and g.get_parent() is not None and g.get_parent().get_ancestor(Adw.PreferencesGroup) is None:
                page.remove(g)
        for nav in self._navs.values():
            nav.get_child().set_content(None)
        for name in ("account", "settings", "info"):
            if self.pages[name].get_parent() is not None:
                self.remove(self.pages[name])
        return False

    # --- Konto ------------------------------------------------------------------------------------------------------
    def _account_page(self):
        acc = Adw.PreferencesPage(title=_("Account"), icon_name="avatar-default-symbolic")
        self.pages["account"] = acc
        g = Adw.PreferencesGroup(title=_("Server"))
        self.server = Adw.EntryRow(title=_("Address"), text=settings.server, show_apply_button=True)
        placeholder(self.server, "https://saga.example.org")
        self.server.connect("apply", self._apply_server)
        g.add(self.server)
        self.status = Adw.ActionRow(title=_("Test connection"))
        self.test_btn = _btn(_("Test"), cb=self._test)
        self.status.add_suffix(self.test_btn)
        g.add(self.status)
        acc.add(g)
        from .profile import AvatarGroup
        acc.add(AvatarGroup(self))                 # Profilbild (Server ab 2.1); sonst unsichtbar
        acc.add(DisplayNameGroup(self))            # Bughunt D01: Anzeigename (optional); LDAP/SSO: unsichtbar
        from .publish import PublicNameGroup
        acc.add(PublicNameGroup(self))             # oeffentlicher Name (Veroeffentlichen); aeltere Server: unsichtbar
        from .security import SecurityGroup
        acc.add(SecurityGroup(self))               # Anmeldung & Sicherheit (2FA, Server ab 2.1): Stand + Browser
        acc.add(AppsGroup(self))
        acc.add(ApiTokensGroup(self))              # 2.5 (api1): auflisten/widerrufen, Anlegen im Web
        from .userbackup import BackupPage         # Mein Backup (Server ab 2.3); sonst unsichtbar - als Unterseite
        self.pages["backup"] = BackupPage(self)
        gb = Adw.PreferencesGroup()
        gb.add(self._nav_row("backup", _("My backup"), "drive-harddisk-symbolic"))
        acc.add(gb)
        g3 = Adw.PreferencesGroup()
        out = Adw.ButtonRow(title=_("Sign out")) if hasattr(Adw, "ButtonRow") else Adw.ActionRow(title=_("Sign out"), activatable=True)
        out.add_css_class("destructive-action")
        out.connect("activated", lambda *_: self._logout())
        g3.add(out)
        g3.set_description(_("Removes the sign-in and the cache on this device."))
        acc.add(g3)
        return acc

    # --- Einstellungen ------------------------------------------------------------------------------------------------
    def _settings_page(self):
        page = Adw.PreferencesPage(title=_("Settings"), icon_name="emblem-system-symbolic")
        self.pages["settings"] = page
        # Allgemein
        page.add(self._language_group())
        g2 = Adw.PreferencesGroup(title=_("Appearance"))
        ch = Adw.SpinRow.new_with_range(100, 600, 10)
        ch.set_title(_("Cover image height"))
        ch.set_subtitle(_("Applies to all pages on this computer. You can also drag the image to change it."))
        ch.set_value(settings.get("cover_height", 200))
        ch.connect("notify::value", lambda r, _: settings.set("cover_height", int(r.get_value())))
        g2.add(ch)
        page.add(g2)
        # Benachrichtigungen (Glocke) + Mitteilungen (Push, Unterseite)
        from .notifications import NotificationSettingsGroup, bell_icon
        page.add(NotificationSettingsGroup(self))  # Benachrichtigungen je Art (Server ab 1.4); sonst unsichtbar
        from .agenda import DigestGroup
        page.add(DigestGroup(self))                # 2.5 (taskdue1): taegliche Zusammenfassung; sonst unsichtbar
        from .push import PushPage                 # Mitteilungen (Server ab 1.7)
        self.pages["push"] = PushPage(self)
        gn = Adw.PreferencesGroup()
        gn.add(self._nav_row("push", pgettext("settings tab", "Push"), bell_icon()))
        from .statusview import ReachPage            # 2.6 (userstatus1): Erreichbarkeit des eigenen Status; sonst unsichtbar
        self.pages["reach"] = ReachPage(self)
        self.pages["reach"].connect("notify::visible", lambda p, _p: self._want_shown(p))
        gn.add(self._nav_row("reach", _("Availability"), "user-available-symbolic"))
        page.add(gn)
        # 2.6 (contacts2, Bugs-DB 2027a-7): Adressbuch - Unterseite; aeltere Server: unsichtbar
        from .contactbook import ContactsPage
        self.pages["contacts"] = ContactsPage(self)
        gk = Adw.PreferencesGroup()
        gk.add(self._nav_row("contacts", _("Contacts"), "x-office-address-book-symbolic"))
        page.add(gk)
        # Chat: Chats & Geraete (Server ab 1.5) - Unterseite, nur wenn Chats eingerichtet sind
        from .chat import chat
        if chat.status in ("setup", "device", "ready"):
            from .chatview import ChatDevicesPage, chat_icon
            self.pages["chats"] = ChatDevicesPage(self)
            gc = Adw.PreferencesGroup(title=_("Chat"))
            # Translators: the title is markup - write "&" as "&amp;"
            gc.add(self._nav_row("chats", _("Chats &amp; devices"), chat_icon()))
            page.add(gc)
        # Dienste
        from .nextcloud import NextcloudGroup
        page.add(NextcloudGroup(self))             # Nextcloud-Dateien in Seiten (Server ab 2.3); sonst unsichtbar
        page.add(ImmichGroup(self))
        self.calendar = CalendarGroup(self)
        page.add(self.calendar)
        return page

    # --- Info -------------------------------------------------------------------------------------------------------
    def _info_page(self):
        from . import version_label
        info = InfoPage(self, version_label())
        self.pages["info"] = info
        return info

    # --- Unterseiten --------------------------------------------------------------------------------------------------
    def _nav_row(self, name, title, icon):
        r = Adw.ActionRow(title=title, activatable=True)
        r.add_prefix(Gtk.Image.new_from_icon_name(icon))
        r.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        r.connect("activated", lambda *_: self.show_page(name))
        r.hk_sub = name
        p = self.pages[name]
        r.set_visible(p.get_visible())             # Mein Backup: erst sichtbar, wenn der Server die Funktion kennt
        p.connect("notify::visible", lambda pp, _p: r.set_visible(pp.get_visible()))
        return r

    def _push_sub(self, name):
        p = self.pages[name]
        old = self._navs.get(name)
        if old is not None:                        # schon einmal gezeigt: Seite aus der alten Huelle loesen und wiederverwenden
            old.get_child().set_content(None)
        titles = {"backup": _("My backup"), "push": pgettext("settings tab", "Push"), "chats": _("Chats &amp; devices"),
                  "reach": _("Availability"), "contacts": _("Contacts")}
        tv = Adw.ToolbarView()
        tv.add_top_bar(Adw.HeaderBar())
        tv.set_content(p)
        nav = Adw.NavigationPage(title=titles[name], child=tv, tag=name)
        nav.connect("hidden", lambda *_: self.sub == name and setattr(self, "sub", None))
        self._navs[name] = nav
        self.sub = name
        self.push_subpage(nav)

    def _want_shown(self, p):
        """Unterseite, die beim Oeffnen noch unsichtbar war (laedt noch), jetzt zeigen"""
        if p.get_visible() and getattr(self, "want_page", None) is p:
            self.want_page = None
            name = next((k for k, v in self.pages.items() if v is p), None)
            if name:
                self.show_page(name)

    def show_page(self, name):
        if name == "calendar":                     # 2031 "Kalender verbinden": Einstellungen, Fokus auf "+ Verbinden"
            self.set_visible_page(self.pages["settings"])
            self.calendar.want_focus = True
            self.calendar.focus_connect()
            return
        name = {"general": "settings"}.get(name, name)
        p = self.pages.get(name)
        if p is None:
            return
        if name in self.SUBPAGES:
            self.set_visible_page(self.pages["account" if name == "backup" else "settings"])
            if not p.get_visible():
                self.want_page = p                # noch unsichtbar (z. B. "Mein Backup" laedt noch): danach zeigen
                return
            if self.sub == name:
                return
            if self.sub is not None:
                self.pop_subpage()
            self._push_sub(name)
            return
        if self.sub is not None:
            self.pop_subpage()
        self.set_visible_page(p)

    # Sprache der App (settings.json "language"; leer = Systemsprache). Gilt ab dem naechsten Start (i18n.py),
    # auch fuer Accept-Language der Anfragen an den Server.
    LANG_CODES = ("", "de", "en", "es", "ru", "th")

    def _language_group(self):
        g = Adw.PreferencesGroup(title=_("Language"))
        names = [_("Automatic"), "Deutsch", "English", "Español", "Русский", "ไทย"]   # Sprachnamen in der eigenen Sprache
        self.lang = Adw.ComboRow(title=_("App language"), model=Gtk.StringList.new(names))
        cur = settings.get("language") or ""
        self.lang.set_selected(self.LANG_CODES.index(cur) if cur in self.LANG_CODES else 0)
        self._lang_row_subtitle()
        self.lang.connect("notify::selected", self._language_changed)
        g.add(self.lang)
        return g

    def _lang_row_subtitle(self):
        from . import i18n
        want = settings.get("language") or ""
        if want != i18n.CHOSEN:
            self.lang.set_subtitle(_("Takes effect after restarting Saga"))
        else:
            self.lang.set_subtitle(_("“Automatic” follows the system language"))

    def _language_changed(self, row, _p):
        i = row.get_selected()
        code = self.LANG_CODES[i] if 0 <= i < len(self.LANG_CODES) else ""
        if code == (settings.get("language") or ""):
            return
        settings.set("language", code or None)
        self._lang_row_subtitle()
        from . import i18n
        if code == i18n.CHOSEN:                       # zurueck auf die laufende Sprache: kein Neustart noetig
            return
        d = Adw.AlertDialog(heading=_("Restart Saga to change the language"),
                            body=_("The new language is used the next time Saga starts. Unsaved changes are saved first."))
        d.add_response("later", _("Later"))
        d.add_response("restart", _("Restart now"))
        d.set_response_appearance("restart", Adw.ResponseAppearance.SUGGESTED)
        d.set_default_response("restart")
        d.set_close_response("later")

        def resp(dd, r):
            if r == "restart":
                self.force_close()
                self.win.get_application().restart()
        d.connect("response", resp)
        d.present(self)
        self.lang_dialog = d                          # fuer Tests

    def _initial_focus(self):
        foc = self.get_focus() if hasattr(self, "get_focus") else None
        if foc is not None and (foc is self.server or foc.is_ancestor(self.server)):
            self.server.select_region(-1, -1)
            if self.test_btn.get_mapped():
                self.test_btn.grab_focus()
        return False

    def _apply_server(self, row):
        u = row.get_text().strip().rstrip("/")
        if u and "://" not in u:
            u = "https://" + u
        if not config.allowed_server(u) or "." not in u and "localhost" not in u:
            self.add_toast(Adw.Toast(title=_("Please enter an https address")))
            return
        u = config.origin(u)
        if u == config.origin(settings.server):
            row.set_text(settings.server)
            return
        host = GLib.Uri.parse(u, GLib.UriFlags.NONE).get_host()
        d = Adw.AlertDialog(heading=_("Switch to {host}?").format(host=host),
                            body=_("This device is signed out of the current server, and its session, cache, recent pages and "
                                   "home page are removed from this device. Unsaved changes are saved first. Then sign in to the "
                                   "new server."))
        d.add_response("cancel", _("Cancel"))
        d.add_response("ok", _("Switch server"))
        d.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
        d.set_default_response("cancel")
        d.set_close_response("cancel")

        def resp(dd, r):
            if r != "ok":
                row.set_text(settings.server)
                return
            win = self.win
            self.close()

            def switch():
                store.switch_server(u)                    # Sitzung, Zwischenspeicher, Zuletzt, Startseite weg; beim alten abmelden
                win.login_server.set_text(u)
                store.refresh()                           # ohne Sitzung dort: Anmeldung
            win.flush_then(switch)                        # erst zum alten Server speichern (Rest bleibt dort als Entwurf)
        d.connect("response", resp)
        d.present(self)

    def _test(self):
        self.status.set_subtitle(_("Checking …"))

        def fin(j):
            n = len(j.get("events") or []) if isinstance(j, dict) else 0
            np = len(store.pages)
            self.status.set_subtitle("✓ " + _("Connected – {pages}, {events} today").format(
                pages=ngettext("{n} page", "{n} pages", np).format(n=np), events=ngettext("{n} event", "{n} events", n).format(n=n)))
        bg(client.get, store.ev_path(1), done=fin, error=lambda e: self.status.set_subtitle("✗ " + GLib.markup_escape_text(str(e))))

    def _logout(self):
        d = Adw.AlertDialog(heading=_("Sign out?"), body=_("The sign-in and the cache on this device will be removed."))
        d.add_response("cancel", _("Cancel"))
        d.add_response("ok", _("Sign out"))
        d.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)

        def resp(dd, r):
            if r == "ok":
                self.close()
                self.win._flush_all()                     # Ungespeichertes zuerst senden (sonst bleibt es als Entwurf)
                store.logout()
        d.connect("response", resp)
        d.present(self)


class ImmichGroup(Adw.PreferencesGroup):
    def __init__(self, dlg):
        super().__init__(title="Immich")
        self.dlg = dlg
        self.rows = []
        self.load()

    def load(self):
        from .clipimg import forget_immich
        forget_immich()                                # Chat fragt beim naechsten Anhaengen neu ("Aus Immich")
        bg(client.get, "api/settings/immich", done=self.fill, error=lambda e: None)

    def fill(self, info):
        _clear_group(self, self.rows)
        if info.get("connected"):
            host = (info.get("url") or "").replace("https://", "").replace("http://", "")
            who = _("Connected as {name}").format(name=GLib.markup_escape_text(info["name"])) if info.get("name") else _("Connected")
            r = Adw.ActionRow(title="✅ " + who, subtitle=GLib.markup_escape_text(host))
            r.add_suffix(_btn(_("Disconnect"), "destructive-action", lambda: bg(client.request, "DELETE", "api/settings/immich", done=lambda _: self.load())))
            self.add(r)
            self.rows.append(r)
            return
        self.set_description(_("In Immich, create a key with album.read, asset.read, asset.view, asset.download and user.read "
                               "under Account Settings → API Keys and paste it here."))
        url = Adw.EntryRow(title=_("Immich address"), text=info.get("suggest") or "")
        key = Adw.PasswordEntryRow(title=_("API key"))
        st = Adw.ActionRow(title=_("Connect"))

        def go():
            st.set_subtitle(_("Checking …"))
            bg(client.json, "POST", "api/settings/immich", {"url": url.get_text().strip(), "apikey": key.get_text().strip()},
               done=lambda _: self.load(), error=lambda e: st.set_subtitle(GLib.markup_escape_text(str(e))))
        st.add_suffix(_btn(_("Connect"), "suggested-action", go))
        for r in (url, key, st):
            self.add(r)
            self.rows.append(r)


def _rgba(hexs):
    c = Gdk.RGBA()
    if not c.parse(hexs or "#4184e4"):
        c.parse("#4184e4")
    return c


def _hex(c):
    return "#%02x%02x%02x" % (int(c.red * 255), int(c.green * 255), int(c.blue * 255))


class CalEntries(Gtk.Box):
    """Kalender eines Zugangs: anzeigen, Farbe, Name"""

    def __init__(self, cals):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.cals = [dict(c) for c in cals]
        for c in self.cals:
            r = Gtk.Box(spacing=8)
            # Name: Feld (aenderbar); ohne Namen vom Server der letzte Teil der Adresse als Platzhalter (sonst eine leere
            # Zeile mit Haken, Testbericht 138)
            fallback = [x for x in str(c.get("href") or "").split("/") if x][-1:] or [_("Calendar")]
            shown = c.get("name") or fallback[0]
            sw = Gtk.CheckButton(active=c.get("show", True) is not False, tooltip_text=_("Show “{name}”").format(name=shown))
            sw.update_property([Gtk.AccessibleProperty.LABEL], [_("Show “{name}”").format(name=shown)])
            sw.connect("toggled", lambda s, c=c: c.__setitem__("show", s.get_active()))
            r.append(sw)
            cb = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False), rgba=_rgba(c.get("color")))
            cb.connect("notify::rgba", lambda b, _, c=c: c.__setitem__("color", _hex(b.get_rgba())))
            r.append(cb)
            en = Gtk.Entry(text=c.get("name") or "", hexpand=True, placeholder_text=fallback[0])
            en.connect("changed", lambda e, c=c: c.__setitem__("name", e.get_text().strip()))
            r.append(en)
            if c.get("writable") is False:
                lb = Gtk.Label(label=_("read-only"))
                lb.add_css_class("dim-label")
                r.append(lb)
            self.append(r)

    def dicts(self):
        return [{"href": c.get("href"), "name": c.get("name"), "color": c.get("color") or "#4184e4", "show": c.get("show", True) is not False} for c in self.cals]


class DisplayNameGroup(Adw.PreferencesGroup):
    """Bughunt D01: eigener Anzeigename - optional, sehen alle, mit denen man chattet. Nur Konten, deren Namen Saga
    selbst verwaltet (can_edit); sonst unsichtbar."""

    def __init__(self, dlg):
        super().__init__(title=_("Display name"), description=_("Optional – everyone you chat with can see it."))
        self.set_visible(False)
        self.acc = None
        self.row = Adw.EntryRow(title=_("Display name"))
        self.btn = Gtk.Button(label=_("Save"), valign=Gtk.Align.CENTER, sensitive=False)
        self.btn.connect("clicked", lambda *_: self.save())
        self.row.add_suffix(self.btn)
        self.row.connect("changed", lambda *_: self.btn.set_sensitive(bool(self.acc) and self.row.get_text().strip() != self.acc[0]))
        self.row.connect("entry-activated", lambda *_: self.save())
        self.add(self.row)
        self.st = Gtk.Label(xalign=0, wrap=True, margin_top=6)
        self.st.add_css_class("dim-label")
        self.add(self.st)
        bg(client.get, "api/account", done=self.fill, error=lambda e: None)

    def fill(self, j):
        self.acc = account_name(j)
        if not self.acc or not self.acc[1]:
            return
        self.row.set_text(self.acc[0])
        self.btn.set_sensitive(False)
        self.set_visible(True)

    def save(self):
        if not self.acc or self.row.get_text().strip() == self.acc[0]:
            return
        v = self.row.get_text().strip()
        self.btn.set_sensitive(False)
        self.st.set_label("…")

        def fin(_r):
            self.acc = (v, self.acc[1], self.acc[2])
            self.st.set_label("✓ " + _("Saved"))

        def err(e):
            self.btn.set_sensitive(True)
            self.st.set_label(str(e))
        bg(client.json, "PATCH", "api/account", account_body(v, self.acc[2]), done=fin, error=err)


class CalendarGroup(Adw.PreferencesGroup):
    def __init__(self, dlg):
        super().__init__(title=_("Calendar"), description=_("Connect external calendars (CalDAV) such as mailcow or Nextcloud. "
                                                                     "Tip: in mailcow, create a separate app password just for “DAV”."))
        self.dlg = dlg
        self.rows = []
        self.allowed = []
        self.connect_btn = None
        self.want_focus = False
        self.load()

    def load(self):
        bg(client.get, "api/settings/calendars", done=self.fill, error=lambda e: None)

    def fill(self, j):
        _clear_group(self, self.rows)
        self.allowed = j.get("allowed") or []
        accs = j.get("accounts") or []
        if not accs:
            r = Adw.ActionRow(title=_("No calendar connected yet."))
            self._add(r)
        for a in accs:
            self._add(self._account(a))
        add = Adw.ActionRow(title=_("Connect calendar"))
        self.connect_btn = _btn("+ " + _("Connect"), cb=lambda: self._new())
        add.add_suffix(self.connect_btn)
        self._add(add)
        store.set_cal_accounts(len(accs))         # 2031: Heute/Termine zeigen ohne Kalender "Kalender verbinden"
        self.focus_connect()

    def focus_connect(self):
        """nach "Kalender verbinden" (leerer Zustand): Knopf fokussieren - die Seite rollt dorthin"""
        if self.want_focus and self.connect_btn is not None:
            self.want_focus = False
            b = self.connect_btn
            GLib.idle_add(lambda: (b.grab_focus(), False)[1])

    def _add(self, w):
        self.add(w)
        self.rows.append(w)

    def _account(self, a):
        aid = a.get("id")
        host = GLib.Uri.parse(a.get("base_url") or "https://x", GLib.UriFlags.NONE).get_host() if a.get("base_url") else ""
        ex = Adw.ExpanderRow(title=GLib.markup_escape_text(a.get("label") or a.get("username") or _("Calendar")),
                             subtitle=GLib.markup_escape_text(f"{a.get('username') or ''} · {host} · ") + _("password saved") + " ✓")
        ce = CalEntries(a.get("calendars") or [])
        holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=8, margin_bottom=8, margin_start=12, margin_end=12)
        holder.append(ce)
        st = Gtk.Label(xalign=0, wrap=True)
        st.add_css_class("dim-label")
        bar = Gtk.Box(spacing=6)

        def run(method, path, body, msg):
            st.set_label("…")
            bg(client.json, method, path, body, done=lambda _: (st.set_label(msg), store.emit("events-changed")), error=lambda e: st.set_label(str(e)))
        bar.append(_btn(_("Save selection"), cb=lambda: run("PATCH", f"api/settings/calendars/{aid}", {"calendars": ce.dicts()}, "✓ " + _("Saved"))))

        def reread():
            st.set_label("…")

            def fin(d):
                found = d.get("calendars") or []
                by = {c["href"]: c for c in ce.cals}
                merged = [by.get(f["href"]) or dict(f, show=False) for f in found]
                a["calendars"] = merged
                self.fill_again()
                st.set_label(ngettext("{n} calendar – remember to save the selection.", "{n} calendars – remember to save the selection.",
                                      len(found)).format(n=len(found)))
            bg(client.json, "POST", "api/settings/calendars/test", {"id": aid}, done=fin, error=lambda e: st.set_label(str(e)))
        bar.append(_btn(_("Rescan"), cb=reread))
        pw = Gtk.PasswordEntry(placeholder_text=_("New app password"), show_peek_icon=True, hexpand=True)
        bar.append(_btn(_("Remove"), "destructive-action", lambda: self._remove(aid)))
        holder.append(bar)
        pr = Gtk.Box(spacing=6)
        pr.append(pw)
        pr.append(_btn(_("Check & save password"), cb=lambda: run("PATCH", f"api/settings/calendars/{aid}", {"password": pw.get_text()},
                                                                    "✓ " + _("New password saved"))))
        holder.append(pr)
        holder.append(st)
        ex.add_row(holder)
        return ex

    def fill_again(self):
        self.load()

    def _remove(self, aid):
        d = Adw.AlertDialog(heading=_("Remove calendar account?"), body=_("The events in the calendar itself are kept."))
        d.add_response("cancel", _("Cancel"))
        d.add_response("ok", _("Remove"))
        d.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
        d.connect("response", lambda dd, r: r == "ok" and bg(client.request, "DELETE", f"api/settings/calendars/{aid}", done=lambda _: self.load()))
        d.present(self.dlg)

    def _new(self):
        NewCalendar(self).present(self.dlg)


class NewCalendar(Adw.Dialog):
    def __init__(self, group):
        super().__init__(title=_("Connect calendar"), content_width=480, content_height=600)
        self.group = group
        tv = Adw.ToolbarView()
        tv.add_top_bar(Adw.HeaderBar())
        page = Adw.PreferencesPage()
        g = Adw.PreferencesGroup()
        kinds = [("mailcow", "mailcow (SOGo)"), ("nextcloud", "Nextcloud"), ("other", _("Other CalDAV address"))]
        self.kind = Adw.ComboRow(title=_("Provider"), model=Gtk.StringList.new([k[1] for k in kinds]))
        allowed = group.allowed
        mc = next((a for a in allowed if a.startswith("mail.")), "mail.example.org")   # Vorgabe aus den erlaubten Servern
        self.url = Adw.EntryRow(title=_("CalDAV address"), text=f"https://{mc}/SOGo/dav/")

        def kind_changed(r, _):
            k = kinds[r.get_selected()][0]
            nc = next((a for a in allowed if not a.startswith("mail.")), "HOST")
            self.url.set_text(f"https://{mc}/SOGo/dav/" if k == "mailcow" else f"https://{nc}/remote.php/dav/" if k == "nextcloud" else "https://")
        self.kind.connect("notify::selected", kind_changed)
        self.user = Adw.EntryRow(title=_("User (e.g. name@example.org)"))
        self.pw = Adw.PasswordEntryRow(title=_("App password"))
        self.label = Adw.EntryRow(title=_("Label (optional, e.g. “Personal”)"))
        for r in (self.kind, self.url, self.user, self.pw, self.label):
            g.add(r)
        g.set_description(_("Allowed servers: {list}").format(list=GLib.markup_escape_text(", ".join(allowed)) if allowed else "–"))
        page.add(g)
        g2 = Adw.PreferencesGroup()
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.msg = Gtk.Label(xalign=0, wrap=True)
        tb = Gtk.Button(label=_("Test connection"), halign=Gtk.Align.START)
        tb.connect("clicked", lambda *_: self._test())
        self.box.append(tb)
        self.box.append(self.msg)
        self.cal_holder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.box.append(self.cal_holder)
        g2.add(self.box)
        page.add(g2)
        tv.set_content(page)
        self.set_child(tv)
        self.entries = None

    def _test(self):
        self.msg.set_label(_("Connecting …"))

        def fin(d):
            cals = d.get("calendars") or []
            self.msg.set_label("✓ " + ngettext("Connected – {n} calendar found. Select and save:",
                                                "Connected – {n} calendars found. Select and save:", len(cals)).format(n=len(cals)))
            while (c := self.cal_holder.get_first_child()):
                self.cal_holder.remove(c)
            self.entries = CalEntries(cals)
            self.cal_holder.append(self.entries)
            sv = Gtk.Button(label=_("Connect & save"), halign=Gtk.Align.START)
            sv.add_css_class("suggested-action")
            sv.connect("clicked", lambda *_: self._save())
            self.cal_holder.append(sv)
        bg(client.json, "POST", "api/settings/calendars/test", {"base_url": self.url.get_text().strip(), "username": self.user.get_text().strip(),
                                                               "password": self.pw.get_text()}, done=fin, error=lambda e: self.msg.set_label(str(e)))

    def _save(self):
        b = {"base_url": self.url.get_text().strip(), "username": self.user.get_text().strip(), "password": self.pw.get_text(),
             "label": self.label.get_text().strip(), "calendars": self.entries.dicts() if self.entries else []}

        def fin(_):
            store.emit("events-changed")
            store.load_today()
            self.group.load()
            self.close()
        bg(client.json, "POST", "api/settings/calendars", b, done=fin, error=lambda e: self.msg.set_label(str(e)))


class ApiTokensGroup(Adw.PreferencesGroup):
    """2.5 (api1): API-Tokens nur auflisten und widerrufen - Anlegen im Web (Einstellungen -> API). Unsichtbar ohne api1."""

    def __init__(self, dlg):
        super().__init__(title=_("API tokens"), description=_("For scripts and integrations (/api/v1, MCP). Create new tokens on the web."))
        self.dlg = dlg
        self.rows = []
        self.set_visible(False)
        from .store import store
        if store.has("api1"):
            self.load()

    def load(self):
        bg(client.get, "api/account/api-tokens", done=self.fill, error=lambda e: None)

    def fill(self, d):
        _clear_group(self, self.rows)
        d = d if isinstance(d, dict) else {}
        toks = [x for x in d.get("tokens") or [] if isinstance(x, dict) and not x.get("revoked")]
        if not toks:
            r = Adw.ActionRow(title=_("No API tokens"))
            self.add(r)
            self.rows.append(r)
        for t in toks:
            sub = [str(t.get("prefix") or "") + "…"]
            if t.get("expired"):
                sub.append(_("expired"))
            elif t.get("expires"):
                sub.append(_("valid until {date}").format(date=date_short(t["expires"])))
            if t.get("last_used"):
                sub.append(_("last used {date}").format(date=date_short(t["last_used"])))
            r = Adw.ActionRow(title=GLib.markup_escape_text(t.get("name") or ""), subtitle=GLib.markup_escape_text(" · ".join(sub)))
            b = _btn(_("Revoke"), "destructive-action", lambda t=t: self._revoke(t))
            r.add_suffix(b)
            r.hk_revoke = b
            self.add(r)
            self.rows.append(r)
        self.set_visible(bool(d.get("enabled", True)) or bool(toks))

    def _revoke(self, t):
        dlg = Adw.AlertDialog(heading=_("Revoke token?"),
                              body=_("“{name}” stops working immediately. Webhooks created with it are turned off.").format(name=t.get("name") or ""))
        dlg.add_response("cancel", _("Cancel"))
        dlg.add_response("revoke", _("Revoke"))
        dlg.set_response_appearance("revoke", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.connect("response", lambda d, r: r == "revoke" and bg(client.json, "DELETE", f"api/account/api-tokens/{t['id']}", None,
                                                                    done=lambda _r: self.load(), error=lambda e: self.load()))
        dlg.present(self.dlg)
        return dlg


class AppsGroup(Adw.PreferencesGroup):
    """Eine Liste: angemeldete Geraete (mit ihrem Widget-/Teilen-Schluessel); von Hand erzeugte Schluessel eingeklappt."""

    def __init__(self, dlg):
        # Translators: the title is markup - write "&" as "&amp;"
        super().__init__(title=_("Apps &amp; devices"),
                         description=_("Signed-in apps stay signed in. Each one has a small key for widgets, sharing and "
                                       "shortcuts. Lost a device? Sign it out and both are gone."))
        self.dlg = dlg
        self.rows = []
        self.fresh = None
        self.load()

    def load(self):
        bg(client.get, "api/settings/apps", done=self.fill, error=lambda e: None)

    def fill(self, d):
        _clear_group(self, self.rows)
        d = d or {}
        devs, keys = d.get("devices") or [], d.get("keys") or []
        if not devs:
            self._add(Adw.ActionRow(title=_("No app signed in.")))
        for k in devs:
            sub = _("signed in {date} · last used {last}").format(date=date_short(k.get("created")), last=date_short(k.get("last_used")))
            if k.get("key"):
                sub += " · " + _("with widget key")
            r = Adw.ActionRow(title=GLib.markup_escape_text(k.get("name") or ""), subtitle=sub)
            r.add_suffix(_btn(_("Sign out"), "destructive-action", lambda k=k: self._drop(k)))
            self._add(r)
        more = Adw.ExpanderRow(title=_("More keys") + (f" ({len(keys)})" if keys else ""),
                               subtitle=_("Created manually, e.g. for shortcuts or scripts"))
        more.set_expanded(bool(self.fresh))
        if not keys:
            more.add_row(Adw.ActionRow(title=_("None.")))
        for k in keys:
            used = _("last used {date}").format(date=date_short(k["last_used"])) if k.get("last_used") else _("never used")
            r = Adw.ActionRow(title=GLib.markup_escape_text(k.get("name") or ""),
                              subtitle=GLib.markup_escape_text(f"{k.get('prefix') or ''}… · ") + _("created {date}").format(date=date_short(k.get("created"))) + f" · {used}")
            r.add_suffix(_btn(_("Revoke"), "destructive-action", lambda k=k: self._revoke(k)))
            more.add_row(r)
        name = Adw.EntryRow(title=_("Name, e.g. “Shortcuts”"), show_apply_button=True)

        def create(row):
            def fin(d):
                self.fresh = d
                self.load()
            bg(client.json, "POST", "api/settings/tokens", {"name": row.get_text().strip()}, done=fin, error=lambda e: None)
        name.connect("apply", create)
        more.add_row(name)
        if self.fresh:
            f = self.fresh
            r = Adw.ActionRow(title="🔑 " + _("New key for “{name}” – visible only now!").format(name=GLib.markup_escape_text(f.get("name") or "")),
                              subtitle=f.get("token"))
            r.set_subtitle_selectable(True)
            r.add_suffix(_btn(_("Copy"), cb=lambda: self.dlg.win.copy_text(f.get("token"))))
            more.add_row(r)
            self.fresh = None
        self._add(more)

    def _add(self, w):
        self.add(w)
        self.rows.append(w)

    def _ask(self, heading, body, label, cb):
        d = Adw.AlertDialog(heading=heading, body=body)
        d.add_response("cancel", _("Cancel"))
        d.add_response("ok", label)
        d.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
        d.connect("response", lambda dd, r: r == "ok" and cb())
        d.present(self.dlg)

    def _revoke(self, k):
        self._ask(_("Revoke key?"), _("Whoever uses it can no longer save anything."), _("Revoke"),
                  lambda: bg(client.request, "DELETE", f"api/settings/tokens/{k['id']}", done=lambda _: self.load()))

    def _drop(self, k):
        self._ask(_("Sign out this device?"), _("The app has to sign in again; widget and sharing lose access."), _("Sign out"),
                  lambda: bg(client.request, "DELETE", f"api/settings/devices/{k['id']}", done=lambda _: self.load()))


class InfoPage(Adw.PreferencesPage):
    """Einstellungen -> Info: Versionen, Kanal, Update-Hinweis (updatecheck.py), Lizenzen"""

    def __init__(self, dlg, label):
        super().__init__(title=_("Info"), icon_name="help-about-symbolic")
        from . import updatehint as U
        from .updatecheck import hint
        self.dlg, self.hint = dlg, hint
        g = Adw.PreferencesGroup(title=_("Versions"))
        self.app_row = Adw.ActionRow(title=_("App"), subtitle=GLib.markup_escape_text("Saga " + label))
        self.srv_row = Adw.ActionRow(title=_("Server"), subtitle=f"Saga {GLib.markup_escape_text(store.server_version)}" if store.server_version else "–")
        ch = U.channel(hint.label) if hint.label else None
        self.ch_row = Adw.ActionRow(title=_("Channel"),
                                    subtitle={"testing": _("Test version"), "stable": _("Stable")}.get(ch, _("Own build")))
        for r in (self.app_row, self.srv_row, self.ch_row):
            r.add_css_class("property")
            r.set_subtitle_selectable(True)
            g.add(r)
        if store.app_too_old:
            old = Adw.ActionRow(title=_("This app is older than the server expects (version {version} or later). Please update the app.")
                                .format(version=GLib.markup_escape_text(str(store.min_app_needed))))
            old.set_title_lines(0)
            old.add_css_class("warning")
            old.add_prefix(Gtk.Image.new_from_icon_name("dialog-warning-symbolic"))
            g.add(old)
        self.add(g)
        # Updates: Schalter, Statuszeile, eine Schaltflaeche
        gu = Adw.PreferencesGroup(title=_("Updates"))
        gu.set_description(_("You'll be notified of every new version – test version or release. Until the stable line there is only one channel.")
                           if ch else _("Own build: no update check."))
        self.sw = Adw.SwitchRow(title=_("Notify about new versions"), active=hint.enabled)
        self.sw.connect("notify::active", lambda r, _p: hint.set_enabled(r.get_active()))
        gu.add(self.sw)
        self.st_row = Adw.ActionRow()
        self.st_icon = Gtk.Image()
        self.st_row.add_prefix(self.st_icon)
        self.btn = Gtk.Button(valign=Gtk.Align.CENTER)
        self.btn.connect("clicked", lambda *_: self._clicked())
        self.st_row.add_suffix(self.btn)
        gu.add(self.st_row)
        self.dev = ch is None                      # Entwickler-Build: keine Pruefung, nur der Hinweis unter der Gruppe
        self.add(gu)
        self.first = FirstStepsGroup(dlg)          # 2.6 (2031): Erste Schritte wieder abrufen; ohne Angebot unsichtbar
        self.add(self.first)
        self.diag = DiagnoseGroup(dlg)             # 2.5 clientlog1: "Diagnose senden"
        self.add(self.diag)
        gl = Adw.PreferencesGroup(title=_("Licenses"))
        gl.set_description(_("Saga is free software under the GNU AGPL 3.0. Chat encryption uses libsodium (ISC license) via PyNaCl "
                             "(Apache License 2.0)."))
        from . import collab
        if collab.available():                     # 2.5: Live mitschreiben
            gl.set_description(gl.get_description() + "\n" + _(
                "Live editing uses pycrdt and anyio (MIT license)."))
        ab = Adw.ActionRow(title=_("About Saga"), activatable=True)
        ab.add_suffix(Gtk.Image.new_from_icon_name("go-next-symbolic"))
        ab.connect("activated", lambda *_: dlg.win.about(dlg))
        gl.add(ab)
        self.add(gl)
        self._h = 0
        self.connect("map", lambda *_: self._mapped())
        self.connect("unmap", lambda *_: self._unmapped())
        self.refresh()

    def _mapped(self):
        self.diag.refresh()
        self.first.attach()
        self.first.load()
        if not self._h:
            self._h = self.hint.connect("changed", lambda *_: self.refresh())
        self.refresh()
        self.hint.info_opened()

    def _unmapped(self):
        self.first.detach()
        if self._h:
            self.hint.disconnect(self._h)
            self._h = 0

    def refresh(self):
        h = self.hint
        if self.sw.get_active() != h.enabled:
            self.sw.set_active(h.enabled)
        self.st_row.set_visible(h.enabled and not self.dev)
        kind, ver = h.status()
        icon, title = {
            "available": ("software-update-available-symbolic", _("Saga {version} is available").format(version=GLib.markup_escape_text(ver or ""))),
            "uptodate": ("emblem-ok-symbolic", _("You have the latest version.")),
            "failed": ("dialog-warning-symbolic", _("Check failed")),
        }.get(kind, ("software-update-available-symbolic", _("Not checked yet")))
        self.st_icon.set_from_icon_name(icon)
        self.st_row.set_title(title)
        from .util import date_time_text
        self.st_row.set_subtitle(_("Last checked: {when}").format(when=date_time_text(h.checked)) if h.checked else "")
        for c in ("suggested-action", "pill"):
            self.btn.remove_css_class(c)
        state = h.button()
        self.btn_state = state
        if state == "checking":
            self.btn.set_label(_("Checking …"))
            self.btn.set_sensitive(False)
        elif state == "update":
            self.btn.set_label(pgettext("button", "Update"))
            self.btn.add_css_class("suggested-action")
            self.btn.set_sensitive(True)
        else:
            self.btn.set_label(_("Check for updates"))
            self.btn.set_sensitive(True)

    def _clicked(self):
        from . import updatehint as U
        h = self.hint
        st = h.button()
        if st == "update":
            u = U.action(h.available)
            if u:
                self.dlg.win.open_uri(u)            # Release-Seite im Browser (Flatpak/RPM: dort die passende Datei)
        elif st == "check":
            h.check(manual=True)


class FirstStepsGroup(Adw.PreferencesGroup):
    """Einstellungen -> Info -> Erste Schritte (2.6, Bugs-DB 2031): Stand der Seite + "Erste Schritte oeffnen" bzw. ohne
    Seite "Erste Schritte anlegen" (beides POST yes - legt die Seite an bzw. neu an - und oeffnet sie). Unsichtbar, wenn
    der Server das Angebot nicht kennt (aelterer Server) oder der Admin es abgeschaltet hat."""

    def __init__(self, dlg):
        super().__init__(title=_("First steps"))
        from .firststeps import first_steps
        self.dlg, self.fs = dlg, first_steps
        self.row = Adw.ActionRow()
        self.row.set_title_lines(0)
        self.btn = Gtk.Button(valign=Gtk.Align.CENTER)
        self.btn.connect("clicked", lambda *_: self.open())
        self.row.add_suffix(self.btn)
        self.row.set_activatable_widget(self.btn)
        self.add(self.row)
        self.busy = False
        # Stand nur verfolgen, solange die Seite Info sichtbar ist (InfoPage map/unmap; die Gruppe selbst ist ohne Stand
        # unsichtbar und bekaeme kein map) - eine dauerhafte Verbindung am globalen first_steps hielte den
        # Einstellungsdialog nach dem Schliessen fest (wie store.watch)
        self._h = None
        self.fill()
        self.load()

    def attach(self):
        if self._h is None:
            self._h = self.fs.connect("changed", lambda *_: self.fill())
        self.fill()

    def detach(self):
        if self._h is not None:
            self.fs.disconnect(self._h)
            self._h = None

    def load(self):
        """beim Oeffnen: vorhandenen Stand zeigen, sonst bzw. nach einer Minute neu abrufen (gedrosselt)"""
        self.fs.check(force=self.fs.st is None and self.fs.supported is None)

    def fill(self):
        from .firststeps import progress
        st = self.fs.st
        on = bool(st and st.get("enabled"))
        self.set_visible(on)
        if not on:
            return
        if st.get("page"):
            n, total = progress(st)
            self.row.set_title(GLib.markup_escape_text(_("Your “First steps” page: {n} of {all} done.").format(n=n, all=total)))
            self.btn.set_label(_("Open first steps"))
        else:
            self.row.set_title(GLib.markup_escape_text(_("A page with a short checklist to get started – Saga ticks off what you have done.")))
            self.btn.set_label(_("Create first steps"))
        self.btn.set_sensitive(not self.busy)

    def open(self):
        if self.busy:
            return
        self.busy = True
        self.btn.set_sensitive(False)
        win = self.dlg.win

        def fin(r):
            self.busy = False
            self.fill()
            pid = r.get("page")
            if pid:
                self.dlg.close()
                win.open_first_steps_page(pid)

        def err(e):
            self.busy = False
            self.fill()
            msg = GLib.markup_escape_text(str(e))
            if hasattr(self.dlg, "add_toast"):
                self.dlg.add_toast(Adw.Toast(title=msg))
            else:
                win.toast(str(e))
        self.fs.answer(True, done=fin, error=err)


class DiagnoseGroup(Adw.PreferencesGroup):
    """Einstellungen -> Info -> Hilfe: "Diagnose senden" (2.5, nur wenn der Server clientlog1 meldet). Schickt die letzten
    Ereignisse (Ringpuffer, ohne Inhalte) und optional einen Freitext; zeigt die Kennung D-XXXXX zum Kopieren."""

    def __init__(self, dlg):
        super().__init__(title=_("Help"))
        self.dlg = dlg
        self.note = Adw.EntryRow(title=_("What happened? (optional)"))
        self.note.connect("changed", self._limit)
        self.add(self.note)
        self.send_row = Adw.ActionRow(title=_("Send diagnostics"))
        self.btn = Gtk.Button(label=_("Send"), valign=Gtk.Align.CENTER)
        self.btn.connect("clicked", lambda *_: self.send())
        self.send_row.add_suffix(self.btn)
        self.send_row.set_activatable_widget(self.btn)
        self.add(self.send_row)
        self.res = Adw.ActionRow()
        self.res.set_title_lines(0)
        self.res.add_css_class("property")
        self.res.set_subtitle_selectable(True)
        self.copy = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER, tooltip_text=_("Copy ID"))
        self.copy.add_css_class("flat")
        self.copy.update_property([Gtk.AccessibleProperty.LABEL], [_("Copy ID")])
        self.copy.connect("clicked", lambda *_: self._copy())
        self.res.add_suffix(self.copy)
        self.res.set_visible(False)
        self.add(self.res)
        self.busy, self.sent_id = False, None
        self.refresh()

    @staticmethod
    def available():
        from .clientlog import FEATURE
        return store.has(FEATURE)

    def refresh(self):
        on = self.available()
        self.set_description(_("Sends the latest events of this app (errors, status codes, view changes – without contents, "
                               "titles or names) to your Saga server. Your text above reaches the admin as you write it.")
                             if on else _("This server does not accept diagnostics (Saga server 2.5 or later, can be turned off by the admin)."))
        self.note.set_sensitive(on and not self.busy)
        self.btn.set_sensitive(on and not self.busy)
        self.send_row.set_sensitive(on)

    def _limit(self, row):
        from .clientlog import NOTE_MAX
        t = row.get_text()
        if len(t) > NOTE_MAX:
            row.set_text(t[:NOTE_MAX])
            row.set_position(-1)

    def send(self):
        if self.busy or not self.available():
            return
        from .clientlog import log
        self.busy = True
        self.btn.set_label(_("Sending …"))
        self.refresh()
        log.send_diag(self.note.get_text(), self._done)

    def _done(self, kind, val):
        self.busy = False
        self.btn.set_label(_("Send"))
        self.sent_id = val if kind == "sent" else None
        self.copy.set_visible(kind == "sent")
        for c in ("success", "warning", "error"):
            self.res.remove_css_class(c)
        if kind == "sent":
            self.res.set_title(_("Sent. Give the admin this ID:"))
            self.res.set_subtitle(val)
            self.note.set_text("")
        elif kind == "off":
            self.res.set_title(_("This server does not accept diagnostics (Saga server 2.5 or later, can be turned off by the admin)."))
            self.res.set_subtitle("")
            self.res.add_css_class("warning")
        elif kind == "too_many":
            self.res.set_title(_("Too many diagnostics – please try again later."))
            self.res.set_subtitle("")
            self.res.add_css_class("warning")
        else:
            self.res.set_title(_("Diagnostics not sent: {error}").format(error=GLib.markup_escape_text(val or "–")))
            self.res.set_subtitle("")
            self.res.add_css_class("error")
        self.res.set_visible(True)
        self.refresh()

    def _copy(self):
        if not self.sent_id:
            return
        Gdk.Display.get_default().get_clipboard().set(self.sent_id)
        if hasattr(self.dlg, "add_toast"):
            self.dlg.add_toast(Adw.Toast(title=_("Copied")))
