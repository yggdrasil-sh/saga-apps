"""Start: Adw.Application (eine Instanz), hlidskjalf://-Links (Anmeldung, Seiten), Testmodus fuer Bildschirmfotos."""
import os
import sys

from . import i18n                                  # Sprache vor GTK festlegen (LANGUAGE aus den App-Einstellungen)

import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import APP_ID  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


class App(Adw.Application):
    def __init__(self):
        flags = Gio.ApplicationFlags.HANDLES_OPEN
        if os.environ.get("HK_TEST"):              # Test: eigene Instanz neben einer laufenden App
            flags |= Gio.ApplicationFlags.NON_UNIQUE
        super().__init__(application_id=APP_ID, flags=flags)
        self.win = None
        self._pending = None
        self.restart_requested = False
        GLib.set_application_name("Saga")
        # Dock-Aktionen der Desktop-Datei (statt hlidskjalf://new, das eine Webseite ohne Rueckfrage ausloesen koennte)
        self.add_main_option("new-page", 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE, "New page", None)
        self.add_main_option("new-task", 0, GLib.OptionFlags.NONE, GLib.OptionArg.NONE, "New task", None)

    def do_handle_local_options(self, options):
        d = options.end().unpack()
        act = next((a for a in ("new-page", "new-task") if d.get(a)), None)
        if act is None:
            return -1
        try:
            self.register(None)
        except GLib.Error:
            return 1
        if self.get_is_remote():                              # laeuft schon: dort ausfuehren, hier beenden
            self.activate_action(act, None)
            return 0
        self._pending = act                                   # erste Instanz: nach dem Start ausfuehren
        return -1

    def do_startup(self):
        Adw.Application.do_startup(self)
        prov = Gtk.CssProvider()
        prov.load_from_path(os.path.join(HERE, "style.css"))
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        for d in (os.path.join(HERE, "icons"), os.path.join(HERE, "..", "data", "icons")):
            if os.path.isdir(d):
                Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).add_search_path(d)
        q = Gio.SimpleAction.new("quit", None)
        q.connect("activate", lambda *_: self.win.close() if self.win else self.quit())   # close: wartet aufs Speichern
        self.add_action(q)
        self.set_accels_for_action("app.quit", ["<Control>q"])
        # Klick auf eine Mitteilung (Live-Kanal oder UnifiedPush): Seite bzw. Chat zeigen
        ou = Gio.SimpleAction.new("open-url", GLib.VariantType.new("s"))
        ou.connect("activate", lambda a, v: (self.do_activate(), self.win and self.win.open_url(v.get_string(), mark=True)))
        self.add_action(ou)
        from .calls import install_actions                    # Anrufe: Annehmen/Ablehnen aus der Desktop-Mitteilung
        install_actions(self)
        try:                                                  # UnifiedPush-Connector auf dem Sitzungs-Bus (push.py)
            from .push import up
            up.export(self)
        except Exception as e:  # noqa: BLE001
            print("hk: UnifiedPush nicht verfuegbar:", e, file=sys.stderr)
        for name, fn in (("new-page", lambda: self.win and self.win.new_page()),
                         ("new-task", lambda: self.win and self.win.open_link("hlidskjalf://new-task"))):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda *_, fn=fn: (self.do_activate(), fn()))
            self.add_action(a)

    def do_activate(self):
        if self.win is None:
            from .window import MainWindow
            try:
                self.win = MainWindow(self)
            except Exception:                             # Test: nicht haengen bleiben
                if os.environ.get("HK_TEST"):
                    import traceback
                    traceback.print_exc()
                    self.quit()
                    return
                raise
            if os.environ.get("HK_TEST"):
                GLib.timeout_add(1500, self._run_test)
            else:                                         # Update-Hinweis (Einstellungen -> Info): hoechstens alle 12 h
                from .updatecheck import hint
                GLib.timeout_add_seconds(15, lambda: (hint.app_started(), False)[1])
        self.win.present()
        if self._pending:
            act, self._pending = self._pending, None
            GLib.idle_add(lambda: (self.activate_action(act, None), False)[1])

    def restart(self):
        """Neu starten (z. B. nach dem Wechsel der Sprache): Fenster schliessen - wartet aufs Speichern -,
        danach startet main() die App neu. Bricht der Nutzer das Schliessen ab, bleibt alles wie es ist."""
        if os.environ.get("HK_TEST"):
            print("HK_TEST: Neustart angefordert (Sprache:", i18n.chosen_language() or "System", ")", flush=True)
            return
        self.restart_requested = True
        if self.win is not None:
            self.win.close()
        else:
            self.quit()

    def do_open(self, files, n, hint):
        self.do_activate()
        for f in files:
            self.win.open_link(f.get_uri())

    def _run_test(self):
        """Nur fuer Tests: HK_TEST=skript.py wird mit Zugriff auf Fenster und Store ausgefuehrt (testing.py liegt nur
        im Quellordner, nicht im RPM/Flatpak)"""
        try:
            from . import testing
        except ImportError:
            print("HK_TEST: testing.py fehlt (nur im Quellordner vorhanden)", file=sys.stderr)
            self.quit()
            return False
        testing.run(self.win, os.environ["HK_TEST"])
        return False


def main():
    if "--search-provider" in sys.argv:                  # GNOME-Suche (per D-Bus gestartet)
        from .searchprovider import Provider
        return Provider().run()
    from . import clientlog
    clientlog.install()                                  # 2.5 clientlog1: Ausnahmen/Abbrueche (gesendet nur mit Feature)
    app = App()
    if "--gapplication-service" in sys.argv:             # per D-Bus geweckt (UnifiedPush): Mitteilung zeigen, dann beenden
        app.set_inactivity_timeout(10000)
    try:
        r = app.run(sys.argv)
    except BaseException as e:                           # beendet die App: Notiz fuer den naechsten Start
        if not isinstance(e, (KeyboardInterrupt, SystemExit)):
            clientlog.note_exception(e, e.__traceback__)
        raise
    if app.restart_requested:
        argv = list(getattr(sys, "orig_argv", None) or [sys.executable] + sys.argv)
        argv = [a for a in argv if a not in ("--gapplication-service", "--new-page", "--new-task") and not a.startswith("hlidskjalf:")]
        sys.stdout.flush()
        sys.stderr.flush()
        os.execv(sys.executable, argv)              # gleiche Kommandozeile, neue Sprache (i18n liest settings.json)
    t = sys.modules.get(__package__ + ".testing") if os.environ.get("HK_TEST") else None
    if t is not None and not r:                     # Testlauf (HK_TEST): FEHLER-Zeilen der Skripte -> rc=1
        r = t.rc()
    return r


if __name__ == "__main__":
    sys.exit(main())
