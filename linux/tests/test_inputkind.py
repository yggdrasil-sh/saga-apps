"""inputkind.attach(): Controller-Aufbau (kein Touch-Geraet noetig)."""
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk  # noqa: E402

from hlidskjalf import inputkind  # noqa: E402


def test_attach_drei_controller_capture_touch_only_zuerst():
    w = Gtk.Window()
    tg, mc, cg = inputkind.attach(w)
    assert all(c.get_propagation_phase() == Gtk.PropagationPhase.CAPTURE for c in (tg, mc, cg))
    assert tg.get_touch_only() is True and cg.get_touch_only() is False
    assert isinstance(mc, Gtk.EventControllerMotion)
    n = w.observe_controllers().get_n_items()
    assert n >= 3
    # ohne laufende Ereignisse: keine Sequenz, keine Klasse
    assert cg.get_current_sequence() is None
    assert not w.has_css_class(inputkind.TOUCH_CLASS)
