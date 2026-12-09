"""Eingabeart erkennen (Touch / Maus) ohne Gdk.Event-Uebergabe an Python.

Frueher: Gtk.EventControllerLegacy + get_current_event(). Unter PyGObject 3.46 (z. B. AlmaLinux 10)
kann das Signal "event" seine GdkEvent-Unterklassen nicht uebersetzen (TypeError bei jeder Bewegung,
g_value-Assertion in Gio.Application.run). Darum getrennte Controller, die nur das Geraet abfragen
(get_current_event_device ist ein normales GObject).
"""
from gi.repository import Gdk, Gtk

TOUCH_CLASS = "hk-touch"
_MICE = (Gdk.InputSource.MOUSE, Gdk.InputSource.TOUCHPAD, Gdk.InputSource.TRACKPOINT)


def _device_source(c):
    try:
        dev = c.get_current_event_device()
    except Exception:
        return None
    return dev.get_source() if dev is not None else None


def attach(widget, css_class=TOUCH_CLASS):
    """Haengt Controller an widget: Touch setzt css_class, echte Mausbewegung/-klick nimmt sie weg."""
    def touched(c, *_a):
        if not widget.has_css_class(css_class):
            widget.add_css_class(css_class)

    def mouse(c, *_a):
        if widget.has_css_class(css_class) and _device_source(c) in _MICE:
            widget.remove_css_class(css_class)

    # Touch: Beruehrungen melden sich als Klick-Geste (touch_only); Capture, ohne die Folge zu beanspruchen
    tg = Gtk.GestureClick(touch_only=True, button=0)
    tg.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    tg.connect("pressed", touched)
    widget.add_controller(tg)
    # Maus: Bewegung und Klick, nur Zeigergeraete mit Maus-Quelle (kein von Touch erzeugter Zeiger)
    mc = Gtk.EventControllerMotion()
    mc.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    mc.connect("motion", mouse)
    widget.add_controller(mc)
    def click(c, *_a):
        # Unter X11 meldet Touch das Geraet "Virtual core pointer" (Quelle MOUSE): Touch-Sequenzen hier
        # ueberspringen, sonst nimmt dieser Klick hk-touch beim Tippen wieder weg (sonst nur durch die
        # Controller-Reihenfolge verdeckt). Eine Sequenz gibt es nur bei Touch.
        try:
            if c.get_current_sequence() is not None:
                return
        except Exception:      # Boxed-Rueckgabe nicht uebersetzbar (aeltere PyGObject): wie bisher, Reihenfolge schuetzt
            pass
        mouse(c)

    cg = Gtk.GestureClick(button=0)
    cg.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    cg.connect("pressed", click)
    widget.add_controller(cg)
    return tg, mc, cg
