"""Eigenstaendiger Test (ohne App): Eingabeart-Erkennung unter Xvfb mit xdotool.
   Aufruf X11:     cd linux && xvfb-run -a python3 tests/inputkind_xvfb.py [alt|neu]   (xdotool)
   Aufruf Wayland: dbus-run-session -- mutter --headless --no-x11 --virtual-monitor 1000x700 --wayland-display w &
                   WAYLAND_DISPLAY=w GDK_BACKEND=wayland INPUT=rd python3 tests/inputkind_xvfb.py [alt|neu]
                   (Mauseingabe ueber die Mutter-RemoteDesktop-Schnittstelle, D-Bus-Sitzung wie mutter)
   alt = frueherer Legacy-Controller (zeigt unter PyGObject 3.46 den TypeError), neu = hlidskjalf.inputkind.
   Touch wird ueber add_css_class simuliert nicht - Touch laesst sich unter X11 nur mit Testgeraet pruefen;
   hier: Maus-Bewegung/-Klick erzeugt weder Traceback noch Assertion und nimmt die Klasse weg."""
import os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gio, GLib, Gtk, Gdk
print("PyGObject", gi.__version__, "GTK", Gtk.get_major_version(), Gtk.get_minor_version(), Gtk.get_micro_version())
modus = sys.argv[1] if len(sys.argv) > 1 else "neu"
rd = None
def rd_start():
    global rd
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    mgr = Gio.DBusProxy.new_sync(bus, 0, None, "org.gnome.Mutter.RemoteDesktop", "/org/gnome/Mutter/RemoteDesktop", "org.gnome.Mutter.RemoteDesktop", None)
    path = mgr.call_sync("CreateSession", None, 0, 5000, None).unpack()[0]
    rd = Gio.DBusProxy.new_sync(bus, 0, None, "org.gnome.Mutter.RemoteDesktop", path, "org.gnome.Mutter.RemoteDesktop.Session", None)
    rd.call_sync("Start", None, 0, 5000, None)
def xt_cmd(cmd):
    # Eingabe ueber XTEST (python-xlib), wo kein xdotool vorhanden ist (AlmaLinux 10: Xwayland unter mutter)
    from Xlib import display, X
    from Xlib.ext import xtest
    d = display.Display()
    if cmd[0] == "mousemove":
        xtest.fake_input(d, X.MotionNotify, x=int(cmd[1]), y=int(cmd[2]))
    else:
        xtest.fake_input(d, X.ButtonPress, 1); xtest.fake_input(d, X.ButtonRelease, 1)
    d.sync(); d.close()
def rd_cmd(cmd):
    try:
        _rd_cmd(cmd)
    except Exception as e:
        print("RD-Fehler:", e)
def _rd_cmd(cmd):
    if cmd[0] == "mousemove":
        dx, dy = (int(cmd[1]) % 40) + 5, (int(cmd[2]) % 40) + 5
        rd.call_sync("NotifyPointerMotionRelative", GLib.Variant("(dd)", (float(dx), float(dy))), 0, 5000, None)
    else:
        for st in (True, False):
            rd.call_sync("NotifyPointerButton", GLib.Variant("(ib)", (272, st)), 0, 5000, None)
app = Gtk.Application(application_id="io.example.inputkind")
def act(a):
    w = Gtk.ApplicationWindow(application=a, default_width=400, default_height=300)
    w.set_child(Gtk.Entry())
    if modus == "alt":
        def ik(c, ev=None):
            ev = ev or c.get_current_event()
            if ev is None:
                return False
            if ev.get_event_type() == Gdk.EventType.MOTION_NOTIFY and w.has_css_class("hk-touch"):
                w.remove_css_class("hk-touch")
            return False
        lg = Gtk.EventControllerLegacy(); lg.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        lg.connect("event", ik); w.add_controller(lg)
    else:
        from hlidskjalf import inputkind
        inputkind.attach(w)
    w.add_css_class("hk-touch")
    zaehl = {"motion": 0, "press": 0}
    zm = Gtk.EventControllerMotion(); zm.connect("motion", lambda *_: zaehl.__setitem__("motion", zaehl["motion"] + 1)); w.add_controller(zm)
    zc = Gtk.GestureClick(button=0); zc.connect("pressed", lambda *_: zaehl.__setitem__("press", zaehl["press"] + 1)); w.add_controller(zc)
    if os.environ.get("INPUT") == "rd":
        w.fullscreen()
        rd_start()
    if os.environ.get("INPUT") == "xtest":
        w.set_decorated(False)
    w.present()
    def move():
        cmds = [["mousemove", "50", "50"], ["mousemove", "120", "100"], ["click", "1"], ["mousemove", "200", "150"]]
        if os.environ.get("INPUT") == "xtest":    # Fensterlage unbekannt: Raster ueberfahren, dazwischen klicken
            cmds = [["mousemove", str(x), str(y)] for y in (60, 150, 250, 350) for x in range(20, 700, 60)] + [["click", "1"]]
        for cmd in cmds:
            (xt_cmd(cmd) if os.environ.get("INPUT") == "xtest" else rd_cmd(cmd) if rd else subprocess.run(["xdotool"] + cmd, check=False)); time.sleep(0.05)
        return False
    def fin():
        sd = Gdk.Display.get_default().get_default_seat()
        print("Debug: mapped", w.get_surface().get_mapped(), "caps", sd.get_capabilities(), "active", w.is_active(), "size", w.get_width(), w.get_height())
        print("angekommen (Kontrolle):", zaehl)
        print("hk-touch nach Mausbewegung:", w.has_css_class("hk-touch"), "(neu: False erwartet)")
        a.quit(); return False
    GLib.timeout_add(1200, move); GLib.timeout_add(4000, fin)
app.connect("activate", act)
app.run([])
