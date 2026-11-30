"""Ticket 2750: Formel/Rollup mit rowdep: nach eigener Bearbeitung die Zeilen neu laden (andere Zeilen aendern sich)."""
from hlidskjalf import database
from hlidskjalf import dbvalues as dv
from hlidskjalf.database import DBModel
from hlidskjalf.store import store


def _model(rowdep):
    m = DBModel(4711)
    f = {"id": "verbrauch", "type": "formula", "rtype": "number"}
    if rowdep is not None:
        f["rowdep"] = rowdep
    m.props = [{"id": "stand", "type": "number"}, f]
    m.rows = [{"id": 1, "props": {"stand": 10}}, {"id": 2, "props": {"stand": 15}}]
    return m


def _run(monkeypatch, m, ans):
    loads = []
    monkeypatch.setattr(m, "load", lambda: loads.append(1))
    monkeypatch.setattr(store, "drop_cache", lambda p: None)
    monkeypatch.setattr(store, "emit", lambda *a, **k: None)
    monkeypatch.setattr(store, "run", lambda method, path, body=None, **kw: kw["done"](ans))
    m.set(1, "stand", 12)
    m.set(2, "stand", 16)                                # schnelle Folge: gebuendelt EIN Neuladen
    m._rowdep_soon.flush()
    return loads


def test_has_rowdep():
    assert dv.has_rowdep([{"type": "formula", "rowdep": True}])
    assert not dv.has_rowdep([{"type": "formula", "rowdep": False}, {"type": "number", "rowdep": True}, {"type": "formula"}])
    assert not dv.has_rowdep(None)


def test_set_reloads_with_rowdep(monkeypatch):
    m = _model(True)
    assert _run(monkeypatch, m, {"calc": {"verbrauch": 2}}) == [1]
    assert m.rows[0]["props"]["verbrauch"] == 2          # eigene Zeile sofort aus calc


def test_set_no_reload_without_rowdep(monkeypatch):
    assert _run(monkeypatch, _model(None), {"calc": {"verbrauch": 2}}) == []
    assert _run(monkeypatch, _model(False), {"calc": {"verbrauch": 2}}) == []


def test_load_keeps_newer_answer(monkeypatch):
    """2750: Zwei Ladevorgaenge kurz nacheinander - kommt die aeltere Antwort zuletzt, bleibt die neuere stehen."""
    m = _model(True)
    calls = []
    monkeypatch.setattr(database, "bg", lambda fn, *a, done=None, error=None: calls.append(done))
    monkeypatch.setattr(database, "lane_busy", lambda key: False)
    monkeypatch.setattr(store, "cached", lambda p: None)
    m.loaded = True
    m.load()
    m.load()
    schema = {"props": m.props}
    calls[1]({"schema": schema, "rows": [{"id": 1, "props": {"stand": 12, "verbrauch": 2}}]})
    calls[0]({"schema": schema, "rows": [{"id": 1, "props": {"stand": 10}}]})
    assert m.rows[0]["props"] == {"stand": 12, "verbrauch": 2}
    m.load()                                             # spaeteres Laden gilt wieder
    calls[2]({"schema": schema, "rows": [{"id": 1, "props": {"stand": 13}}]})
    assert m.rows[0]["props"] == {"stand": 13}
