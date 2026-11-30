"""2881: Die Linux-App meldet ihre echte Version (User-Agent und Kopf X-Saga-App), nicht mehr fest 1.0."""
from hlidskjalf import VERSION, api


class _Stop(Exception):
    pass


def test_constants():
    assert api.UA == "Hlidskjalf-Linux/" + VERSION
    assert api.APP_HEADER == "linux/" + VERSION
    assert VERSION and VERSION != "1.0"


def test_request_carries_version(monkeypatch):
    seen = {}

    class Fake:                                    # statt Netz: nur die gesendeten Kopfzeilen festhalten
        def open(self, req, timeout=None):
            seen.update({k.lower(): v for k, v in req.header_items()})
            raise _Stop()

    monkeypatch.setattr(api, "_opener", Fake())
    c = api.Client()
    try:
        c._send("GET", "api/version", base="https://saga.test", auth=False)
    except BaseException:                          # noqa: BLE001 - egal, wie _send den Abbruch meldet
        pass
    assert seen.get("user-agent") == api.UA
    assert seen.get("x-saga-app") == "linux/" + VERSION
