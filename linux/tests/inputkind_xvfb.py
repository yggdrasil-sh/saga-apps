# labor: Vergleich alt/neu unter PyGObject 3.46, kein pytest (Dateiname ohne test_-Praefix, wird nicht eingesammelt)
"""Eigenstaendiger Laborversuch (ohne App): Eingabeart-Erkennung unter Xvfb mit xdotool.
   Aufruf: cd linux && xvfb-run -a python3 tests/inputkind_xvfb.py [alt|neu]   (xdotool oder INPUT=xtest mit python-xlib)
   alt = frueherer Legacy-Controller (zeigt unter PyGObject 3.46 den TypeError), neu = hlidskjalf.inputkind.
   Echte Touch-Ereignisse lassen sich unter X11 nur mit einem Testgeraet erzeugen; hier wird nur geprueft, dass
   Maus-Bewegung/-Klick weder Traceback noch Assertion erzeugt und die Klasse hk-touch wegnimmt.
   Bei "neu" endet das Skript mit Exit-Code 1, wenn hk-touch noch gesetzt ist oder keine Bewegung ankam."""
import os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk, Gdk
print("PyGObject", gi.__version__, "GTK", Gtk.get_major_version(), Gtk.get_minor_version(), Gtk.get_micro_version())
modus = sys.argv[1] if len(sys.argv) > 1 else "neu"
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
rc = [0]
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
    if os.environ.get("INPUT") == "xtest":
        w.set_decorated(False)
    w.present()
    def move():
        cmds = [["mousemove", "50", "50"], ["mousemove", "120", "100"], ["click", "1"], ["mousemove", "200", "150"]]
        if os.environ.get("INPUT") == "xtest":    # Fensterlage unbekannt: Raster ueberfahren, dazwischen klicken
            cmds = [["mousemove", str(x), str(y)] for y in (60, 150, 250, 350) for x in range(20, 700, 60)] + [["click", "1"]]
        for cmd in cmds:
            (xt_cmd(cmd) if os.environ.get("INPUT") == "xtest" else subprocess.run(["xdotool"] + cmd, check=False)); time.sleep(0.05)
        return False
    def fin():
        sd = Gdk.Display.get_default().get_default_seat()
        print("Debug: mapped", w.get_surface().get_mapped(), "caps", sd.get_capabilities(), "active", w.is_active(), "size", w.get_width(), w.get_height())
        print("angekommen (Kontrolle):", zaehl)
        print("hk-touch nach Mausbewegung:", w.has_css_class("hk-touch"), "(neu: False erwartet)")
        if modus != "alt" and (w.has_css_class("hk-touch") or zaehl["motion"] == 0):
            print("FEHLER: hk-touch noch gesetzt oder keine Bewegung angekommen")
            rc[0] = 1
        a.quit(); return False
    GLib.timeout_add(1200, move); GLib.timeout_add(4000, fin)
app.connect("activate", act)
app.run([])
sys.exit(rc[0])
