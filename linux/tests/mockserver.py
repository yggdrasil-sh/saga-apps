"""Nachgebauter Saga-Server fuer Tests (nichts verlaesst den Rechner): ersetzt api.client._send.

    import mockserver; srv = mockserver.install()          # Standard-Daten, Server https://saga.test
    srv.delay["PATCH api/notes/1"] = 1.0                    # langsame Antwort
    srv.fail["GET api/notes"] = 0                           # 0 = nicht erreichbar, sonst HTTP-Code
    srv.log                                                 # [(methode, url, body, cookie)]
"""
import io
import json
import re
import threading
import time
import urllib.parse

import mockv2
import mockv21
import mockstatus
import mockstd
import mockcovers
import mocksiegel
import mockv25
import mockki

SERVER = "https://saga.test"


def _blocks(*texts):
    return json.dumps({"blocks": [{"id": f"b{i}", "type": "paragraph", "data": {"text": t}} for i, t in enumerate(texts)]})


def demo_blocks():
    return [
        {"id": "h1", "type": "header", "data": {"text": "Projekt &amp; Plan", "level": 1}},
        {"id": "p1", "type": "paragraph", "data": {"text": "Ein Absatz mit <b>fett</b>, <i>kursiv</i> und <a href=\"/notes#3\">Link</a>."}},
        {"id": "l1", "type": "list", "data": {"style": "checklist", "meta": {}, "items": [
            {"content": "Erledigt", "meta": {"checked": True}, "items": []},
            {"content": "Offen", "meta": {"checked": False}, "items": []}]}},
        {"id": "l2", "type": "list", "data": {"style": "unordered", "meta": {}, "items": [
            {"content": "Punkt eins", "meta": {}, "items": [{"content": "Unterpunkt", "meta": {}, "items": []}]},
            {"content": "Punkt zwei", "meta": {}, "items": []}]}},
        {"id": "q1", "type": "quote", "data": {"text": "Ein Zitat", "caption": "", "alignment": "left"}},
        {"id": "c1", "type": "callout", "data": {"emoji": "💡", "text": "Ein Hinweis"}},
        {"id": "t1", "type": "table", "data": {"withHeadings": True, "content": [["Name", "Wert"], ["A", "1"], ["B", "2"]]}},
        {"id": "col", "type": "columns", "data": {"cols": [
            {"blocks": [{"id": "cl1", "type": "paragraph", "data": {"text": "Linke Spalte"}}]},
            {"blocks": [{"id": "cr1", "type": "paragraph", "data": {"text": "Rechte Spalte"}}]}]}},
        {"id": "db1", "type": "database", "data": {"db": 10}},
        {"id": "p2", "type": "paragraph", "data": {"text": "Ende"}},
    ]


def _png(color=(30, 30, 30, 255), size=64):
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return b""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((6, 6, size - 6, size - 6), radius=12, fill=color)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


class MockServer:
    def __init__(self):
        self.lock = threading.Lock()
        self.log = []
        self.delay = {}          # "METHODE pfad" -> Sekunden
        self.fail = {}           # "METHODE pfad" -> HTTP-Code (0 = nicht erreichbar)
        self.sessions = {SERVER: "sess-ok"}       # Server -> gueltiges Sitzungs-Cookie
        self.devices = {}        # Geraete-Schluessel -> Server
        self.forgotten = []      # [(server, geraete-schluessel)] - /app/forget
        self.pair_confirm = False   # 3660: /app/pair antwortet 202 + poll (sonst wie ein alter Server: sofort 200)
        self.pair_expires = 90      # expires_in der 202-Antwort
        self.pair_poll_default = (202, {"pending": True, "interval": 1})   # Antwort, wenn pair_script leer ist
        self.pair_start = None      # (code, obj): feste Antwort auf /app/pair mit confirm (z. B. 426)
        self.pair_script = []       # Antworten auf /app/pair/poll der Reihe nach: (code, obj) oder "ok"; leer: 202 wartend
        self.mfa_gate = False    # 2786: strenge Sperre - alles ausser der Erlaubnisliste: 403 mfa_setup_required (auch /app/resume)
        self.users = {}          # Server -> angemeldeter Benutzername (/api/account), Standard "test"
        self.next_id = 100
        now = time.time()
        self.notes = {
            1: {"id": 1, "title": "Startseite", "format": "blocks", "body": json.dumps({"blocks": demo_blocks()}), "rev": 5,
                "parent_id": None, "icon": "📘", "updated": now, "created": now, "pinned": True},
            2: {"id": 2, "title": "Unterseite", "format": "blocks", "body": _blocks("Text der Unterseite"), "rev": 1,
                "parent_id": 1, "icon": "", "updated": now, "created": now},
            3: {"id": 3, "title": "Notizen", "format": "blocks", "body": _blocks("Erste Notiz"), "rev": 1,
                "parent_id": None, "icon": "📝", "updated": now, "created": now},
            10: {"id": 10, "title": "Aufgabenliste", "kind": "database", "format": "blocks", "body": "", "rev": 1, "parent_id": None,
                 "icon": "🗃️", "updated": now, "created": now,
                 "schema": {"props": [
                     {"id": "st", "name": "Status", "type": "select", "options": [
                         {"id": "o1", "name": "Offen", "color": "blue"}, {"id": "o2", "name": "Fertig", "color": "green"}]},
                     {"id": "dt", "name": "Datum", "type": "date"},
                     {"id": "nr", "name": "Zahl", "type": "number"},
                     {"id": "ok", "name": "Erledigt", "type": "checkbox"}],
                     "views": [{"id": "tabelle", "name": "Tabelle", "type": "table"}, {"id": "board", "name": "Board", "type": "board"}]}},
            11: {"id": 11, "title": "Zeile A", "format": "blocks", "body": _blocks("Inhalt A"), "rev": 1, "parent_id": 10,
                 "updated": now, "created": now, "props": {"st": "o1", "dt": "2026-10-14", "nr": 3}},
            12: {"id": 12, "title": "Zeile B", "format": "blocks", "body": _blocks("Inhalt B"), "rev": 1, "parent_id": 10,
                 "updated": now, "created": now, "props": {"st": "o2", "nr": 5, "ok": True}},
        }
        # Teilen + Kommentare (Server ab 1.3): share_api=False wie ein aelterer Server (404, keine Felder in der Seite).
        # Fremde Seiten (add_foreign) gehoeren z. B. "anna", ich bin "test"; meine Rolle dort steht in grants.
        self.share_api = True
        self.share_enabled = True
        self.me = "test"
        self.names = {"test": "Test", "anna": "Anna Beispiel", "bert": "Bert Beispiel", "cora": "Cora Muster"}
        self.groups = {"team": ["test", "bert"]}           # Gruppe -> Mitglieder
        self.foreign = {}        # Seiten anderer Konten: id -> Seite mit "uid" (Eigentuemer)
        # Fix-Runde 27.10. (SPEC-fix27): E2 Startseite als Kontoeinstellung (start_api=False wie ein aelterer Server),
        # E4 eben aus einer Vorlage angelegte Eintraege (fresh-Token -> Stand beim Anlegen), endgueltig verworfene IDs
        self.start_api = False
        self.start_page = None
        self.fresh_marks = {}
        self.discarded = []
        self.grants = {}         # fremde Seite -> Rolle fuer mich (vererbt ueber parent_id)
        self.shares = {}         # eigene Seite -> [{type, target, role}]
        self.comments = []       # [{id, note_id, thread_id, block_id, uid, body, created, edited, resolved_at, resolved_by}]
        self.seen = {}           # (uid, thread) -> Zeitpunkt
        self.comment_429 = False
        self.last_overwrite = None
        self.headers_log = []    # [(methode, url, zusaetzliche Kopfzeilen)]
        # 2.5 Lesezeichen-Favicons direkt vom Geraet (icon_direct): url -> (status, content_type, daten); fehlt -> nicht erreichbar
        self.sites = {}
        self.direct_log = []     # [url] der direkten Abrufe (gehen nie ueber client/_send, also ohne Sitzung)
        # Veroeffentlichen (Server ab 1.2): publish_api=False wie ein aelterer Server (404, keine Felder in der Seite)
        self.publish_api = True
        self.publish_enabled = True
        self.public_name = None
        self.taken_names = {"vergeben"}
        self.pubs = {}           # Seite -> {slug, children, indexable, profile, active, withdrawn_at, withdrawn_by}
        self.public_home = 0
        self.trash = []
        self.tasks = [{"id": 1, "text": "Einkaufen", "prio": 2, "due": time.strftime("%Y-%m-%d")},
                      {"id": 2, "text": "Bericht schreiben", "prio": 1}]
        self.done_tasks = [{"id": 3, "text": "Erledigte Aufgabe", "done": True}]
        self.bookmarks_api = True    # 3366: False = aelterer Server ohne /api/bookmarks (404)
        self.bm_bodies = []          # 3366: zuletzt gesendete Koerper von POST/PATCH /api/bookmarks
        self.services = [{"name": "Dunkles Logo", "host": "dunkel.example.org", "url": "https://dunkel.example.org", "icon": "dark",
                          "category": "Werkzeuge"},
                         {"name": "Helles Logo", "host": "hell.example.org", "url": "https://hell.example.org", "icon": "light",
                          "category": "Werkzeuge"},
                         {"name": "Ohne Symbol mit sehr langem Namen", "host": "lang.example.org", "url": "https://lang.example.org",
                          "category": "Medien"}]
        # Graph (Server ab 2.5): None = aus den Seiten gebaut, dict = feste Antwort (z. B. graphsim.demo), False = 404
        self.graph = None
        self.version = "1.0.0"      # /api/version
        self.min_app_strict = None  # 2882: /api/version "min_app_strict" (None = Feld fehlt wie bei aelteren Servern)
        # Widgets in Seiten (Server ab 2.5): widgets_api False = aelterer Server (404), "unsupported" = fremder Server ohne
        # widgets1; widget_values: feste Antworten je Block-ID (sonst einfach aus den Zeilen gerechnet)
        self.widgets_api = True
        self.widget_values = {}
        self.file_log = []                   # abgerufene Dateien (files/..., covers/..., api/fed/files/...) mit ?w=
        # Vorlagengalerie (Server ab 2.5): gallery_api True, sonst HTTP-Code fuer die Liste (404 aelterer Server, 403 abgeschaltet);
        # gallery_use_fail: HTTP-Code fuer POST .../use (mit {"error": ...}); gallery_used: [(id, body)]
        self.gallery_api = True
        self.gallery_use_fail = None
        self.gallery_used = []
        self.geocode_q = []
        self.geocode = [{"name": "Hamburg", "admin": "Hamburg", "country": "Deutschland", "lat": 53.55, "lon": 9.99},
                        {"name": "Hamm", "admin": "Nordrhein-Westfalen", "country": "Deutschland", "lat": 51.68, "lon": 7.82}]
        self.gallery = [
            {"id": "aufgaben-projekte", "v": 1, "order": 20, "category": "work", "icon": "✅", "title": "Aufgaben & Projekte",
             "desc": "Projekte mit Aufgaben, Board nach Status.", "needs": [], "zukunft": {"x": 1},
             "contents": [{"kind": "page", "title": "Aufgaben & Projekte", "icon": "✅"},
                          {"kind": "database", "title": "Projekte", "icon": "📁"}, {"kind": "database", "title": "Aufgaben", "icon": "☑️"}]},
            {"id": "mein-tag", "order": 10, "category": "personal", "icon": "☀️", "title": "Mein Tag", "desc": "Startseite mit Widgets.",
             "needs": ["calendar"], "contents": [{"kind": "page", "title": "Mein Tag", "icon": "☀️"}]},
            {"id": "leseliste", "order": 20, "category": "personal", "icon": "📚", "title": "Leseliste", "desc": "Bücher und Notizen.",
             "contents": []},
            {"id": "wiki", "order": 10, "category": "team", "icon": "📖", "title": "Team-Wiki", "desc": "Wissen fürs Team."},
            {"id": "../böse", "title": "Ungueltige ID"},
            {"id": "ohne-titel", "category": "work"},
            "kaputt",
        ]
        # Erste Schritte (2.6, Bugs-DB 2031): None = aelterer Server (404); sonst {"enabled", "state", "page", "done", "keys"}
        self.first_steps = None
        self.cal_events = None               # 2031: feste Termine (Liste) statt "Besprechung"
        self.cal_accounts = None             # 2031: verbundene Kalender (Liste) fuer api/settings/calendars
        mockv2.init(self)                    # Saga 2.0: Live, Benachrichtigungen, Chat, Push, KI, Foederation
        mockv21.init(self)                   # Saga 2.1: Profilbilder, 2FA-Stand, Anrufe
        mockki.init(self)                    # Saga 2.1: KI-Persona, KI im Chat
        mockv25.init(self)                   # Saga 2.5: Etappe 1 der Apps (Formeln, Personen, Diagramme ...)
        mockcovers.init(self)                # Saga 2.5: Titelbild-Galerie (api/covers, Standard 404)
        mocksiegel.init(self)                # Saga 2.5: Saga-Siegel (api/siegel, /siegel/...; Feature siegel1 setzt der Test)
        mockstd.init(self)                   # Saga 2.5: Chat-Standard
        mockstatus.init(self)                # Saga 2.6: eigener Status (Bugs-DB 2029)

    def _bookmarks(self, method, parts, body):
        """GET/POST /api/bookmarks, PATCH/DELETE /api/bookmarks/<id>; bookmarks_api=False: aelterer Server (404).
        Lesezeichen liegen in self.services (own=True, key bm<id>) - wie auf dem echten Server in /api/services."""
        if not self.bookmarks_api:
            return self._reply(404, {"error": "not found"})
        mine = [s for s in self.services if s.get("own")]
        if len(parts) == 2 and method == "GET":
            return self._reply(200, mine)
        b = body if isinstance(body, dict) else {}
        if len(parts) == 2 and method == "POST":
            v, err = self._bm_values(b, {})
            if err:
                return self._reply(400, {"error": err})
            self.next_id += 1
            e = {"id": self.next_id, "key": f"bm{self.next_id}", "own": True, **v}
            self.services.append(e)
            return self._reply(200, {k: e[k] for k in ("id", "key", "name", "url", "icon", "category")})
        cur = next((s for s in mine if len(parts) == 3 and parts[2].isdigit() and s["id"] == int(parts[2])), None)
        if cur is None:
            return self._reply(404, {"error": "not found"})
        if method == "DELETE":
            self.services.remove(cur)
            return self._reply(200, {"ok": True})
        if method == "PATCH":
            v, err = self._bm_values(b, cur)
            if err:
                return self._reply(400, {"error": err})
            cur.update(v)
            return self._reply(200, {k: cur[k] for k in ("id", "key", "name", "url", "icon", "category")})
        return self._reply(405, {"error": "method"})

    def _bm_values(self, b, cur):
        """wie _bm_input im Server: Adresse http(s), Symbol = selfh.st-Name oder /files/<24 hex>, nie icon_url"""
        import re
        from urllib.parse import urlparse
        name = str(b.get("name", cur.get("name", "")) or "").strip()[:80]
        url = str(b.get("url", cur.get("url", "")) or "").strip()
        icon = str(b.get("icon", cur.get("icon", "")) or "").strip().lower()[:64]
        cat = re.sub(r"\s+", " ", str(b.get("category", cur.get("category", "")) or "").strip())[:40] or "Bookmarks"
        if url and "://" not in url:
            url = "https://" + url
        pu = urlparse(url)
        if pu.scheme not in ("http", "https") or not pu.hostname:
            return None, "Bitte eine Adresse mit http:// oder https:// angeben."
        if icon and not (re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", icon) or re.fullmatch(r"/files/[0-9a-f]{24}", icon) or
                         (icon.startswith("/files/") and icon == cur.get("icon")) or
                         icon in getattr(self, "uploads", {})):
            return None, "Symbol: nur der Name aus selfh.st/icons (z. B. nextcloud)."
        self.bm_bodies.append(dict(b))
        return {"name": name or pu.netloc, "url": url, "host": pu.netloc, "icon": icon, "category": cat}, None

    def _graph(self):
        """api/graph wie saga/graph.py: eigene Seiten, Unterseiten-Kanten, Zeilen unter Datenbanken"""
        if self.graph is False:
            return self._reply(404, {"error": "not found"})
        if isinstance(self.graph, dict):
            return self._reply(200, self.graph)
        ns = self.notes
        nodes = []
        for n in ns.values():
            kind = n.get("kind") or "page"
            if kind == "page" and (ns.get(n.get("parent_id")) or {}).get("kind") == "database":
                kind = "row"
            nodes.append([n["id"], n.get("title") or "", n.get("icon") or "", kind, 1, n.get("parent_id")])
        edges = [[n["parent_id"], n["id"], "c"] for n in ns.values() if n.get("parent_id") in ns]
        return self._reply(200, {"nodes": nodes, "edges": edges, "tags": [], "truncated": False})

    def _gallery(self, method, parts, q, body):
        """api/gallery (Liste) und api/gallery/{id}/use wie saga/gallery.py (vereinfacht: legt Seite + Datenbank an)"""
        if self.gallery_api is not True:
            return self._reply(self.gallery_api, {"error": "not found" if self.gallery_api == 404 else "Vorlagengalerie abgeschaltet"})
        if parts == ["api", "gallery"] and method == "GET":
            self.gallery_lang = q.get("lang")
            return self._reply(200, {"items": self.gallery})
        if len(parts) == 3 and method == "GET":                        # Vorschau (hier nur ask_weather)
            it = next((g for g in self.gallery if isinstance(g, dict) and g.get("id") == parts[2]), None)
            if it is None:
                return self._reply(404, {"error": "not found"})
            return self._reply(200, dict(it, ask_weather=bool(it.get("ask_weather")), preview={}, databases=[]))
        if len(parts) == 4 and parts[3] == "use" and method == "POST":
            gid = parts[2]
            self.gallery_used.append((gid, dict(body)))
            if self.gallery_use_fail:
                code = self.gallery_use_fail
                return self._reply(code, {"error": {429: "Zu viele Anfragen", 400: "Unter dieser Seite geht das nicht."}.get(code, "x")})
            it = next((g for g in self.gallery if isinstance(g, dict) and g.get("id") == gid), None)
            if it is None:
                return self._reply(404, {"error": "not found"})
            par = body.get("parent_id")
            if par is not None and par not in self.notes:
                return self._reply(403, {"error": "Dafür fehlt dir die Berechtigung."})
            now = time.time()
            root = self.next_id
            db = root + 1
            self.next_id += 2
            self.notes[root] = {"id": root, "title": it.get("title") or "", "format": "blocks", "rev": 1, "parent_id": par,
                                "icon": it.get("icon") or "", "updated": now, "created": now,
                                "body": json.dumps({"blocks": [{"id": "g1", "type": "paragraph", "data": {"text": "Aus der Galerie"}},
                                                               {"id": "g2", "type": "database", "data": {"db": db}}]})}
            self.notes[db] = {"id": db, "title": "Aufgaben", "kind": "database", "format": "blocks", "body": "", "rev": 1,
                              "parent_id": root, "icon": "☑️", "updated": now, "created": now,
                              "schema": {"props": [], "views": [{"id": "tabelle", "name": "Tabelle", "type": "table"}]}}
            created = [root, db]
            if body.get("examples"):
                ex = self.next_id
                self.next_id += 1
                self.notes[ex] = {"id": ex, "title": "Beispiel", "format": "blocks", "body": _blocks("Beispiel"), "rev": 1,
                                  "parent_id": db, "updated": now, "created": now, "props": {}}
                created.append(ex)
            return self._reply(200, {"root": root, "created": created})
        return self._reply(404, {"error": "not found"})

    # --- Saga 2.0 (mockv2.py) --------------------------------------------------------------------------
    def _widgets(self, n):
        """GET api/notes/{nid}/widgets wie saga/page_widgets.py (vereinfacht): Werte der Server-Widgets der gespeicherten Seite"""
        if self.widgets_api is False:
            return self._reply(404, {"error": "not found"})
        if self.widgets_api == "unsupported":
            return self._reply(200, {"widgets": {}, "unsupported": True})
        try:
            blocks = json.loads(n.get("body") or "{}").get("blocks") or []
        except ValueError:
            blocks = []
        out = {}

        def walk(bs):
            for b in bs if isinstance(bs, list) else []:
                if not isinstance(b, dict):
                    continue
                d = b.get("data") if isinstance(b.get("data"), dict) else {}
                if b.get("type") == "widget":
                    w = self._widget_value(b.get("id"), d, n)
                    if w is not None:
                        out[b.get("id")] = w
                walk(d.get("blocks"))
                for c in d.get("cols") or []:
                    if isinstance(c, dict):
                        walk(c.get("blocks"))
        walk(blocks)
        if getattr(self, "unsupported_kinds", None):
            return self._reply(200, {"widgets": out, "unsupported_kinds": list(self.unsupported_kinds)})
        return self._reply(200, {"widgets": out})

    def _subpages_value(self, n, cfg):
        """Widget-Art subpages (2.5, subpages1): direkte Unterseiten in Baum-Reihenfolge; Bild je cfg.image aus den
        Test-Feldern sp_img (content) bzw. sp_cover (cover) der Unterseite; hoechstens subpages_limit Eintraege"""
        kids = [k for k in self.notes.values() if k.get("parent_id") == n["id"] and not k.get("archived") and not k.get("template")]
        image = cfg.get("image") if cfg.get("image") in ("content", "none") else "cover"
        lim = getattr(self, "subpages_limit", 200)
        items = [{"id": k["id"], "title": k.get("title") or "", "icon": k.get("icon") or "",
                  "img": None if image == "none" else k.get("sp_img" if image == "content" else "sp_cover"),
                  "kind": "database" if k.get("kind") == "database" else "page"} for k in kids[:lim]]
        return {"kind": "subpages", "value": len(kids), "max": None, "text": None, "fmt": None,
                "as_of": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "error": None,
                "data": {"items": items, "total": len(kids), "more": len(kids) - len(items),
                         "can_add": getattr(self, "subpages_can_add", True)}}

    def _widget_value(self, bid, d, n=None):
        kind, cfg = d.get("kind"), d.get("cfg") if isinstance(d.get("cfg"), dict) else {}
        if kind == "subpages":
            if "subpages" in getattr(self, "unsupported_kinds", ()):       # fremde Seite: Ursprungsserver ohne wsubpages1
                return None
            return dict(self.widget_values[bid]) if bid in self.widget_values else self._subpages_value(n or {"id": None}, cfg)
        if bid in self.widget_values and kind in ("weather", "habit", "upcoming", "chart", "reading"):     # 2.5 Etappe 2 (feste Antworten)
            return dict(self.widget_values[bid])
        if kind not in ("progress", "metric", "quote") or (kind == "progress" and cfg.get("src") != "db"):
            return None
        if bid in self.widget_values:
            return dict(self.widget_values[bid])
        w = {"kind": kind, "value": None, "max": None, "text": None, "fmt": None,
             "as_of": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "error": None}
        if kind == "quote" and cfg.get("src") != "db":
            items = [x for x in cfg.get("items") or [] if isinstance(x, str)]
            w["text"] = items[0] if items else None
            return w
        db = self.notes.get(cfg.get("db"))
        if db is None or db.get("kind") != "database":
            w["error"] = "gone"
            return w
        rows = [r for r in self.notes.values() if r.get("parent_id") == db["id"]]
        prop = cfg.get("prop") or ""
        if kind == "quote":
            w["text"] = rows[0].get("title") if rows else None
        elif kind == "progress":
            w["value"] = float(sum(1 for r in rows if (r.get("props") or {}).get(prop)))
            w["max"] = float(len(rows))
        else:
            vals = [(r.get("props") or {}).get(prop) for r in rows]
            nums = [float(v) for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
            agg = cfg.get("agg")
            w["fmt"] = cfg.get("fmt") if cfg.get("fmt") in ("num", "pct", "eur") else "num"
            if agg == "count":
                w["value"] = float(len(rows))
            elif agg == "sum":
                w["value"] = sum(nums)
            elif agg == "avg":
                w["value"] = sum(nums) / len(nums) if nums else None
            elif agg in ("min", "max"):
                w["value"] = (min if agg == "min" else max)(nums) if nums else None
            elif agg == "pct_checked":
                w["value"] = round(100.0 * sum(1 for v in vals if v is True) / len(rows), 1) if rows else None
                w["fmt"] = "pct"
            else:
                w["error"] = "bad_cfg"
        return w

    def push_event(self, ev, data):
        mockv2.push_event(self, ev, data)

    def chat_peer(self, uid, name=None, ready=True):
        return mockv2.chat_peer(self, uid, name, ready)

    def new_chat(self, kind, members, **kw):
        return mockv2.new_chat(self, kind, members, **kw)

    def peer_send(self, cid, uid, text, **kw):
        return mockv2.peer_send(self, cid, uid, text, **kw)

    def peer_receipt(self, cid, uid, m, **kw):
        import mockv24
        return mockv24.peer_receipt(self, cid, uid, m, **kw)

    def add_fed(self, nid, title, **kw):
        return mockv2.add_fed(self, nid, title, **kw)

    def add_notif(self, kind, **kw):
        nid = 9000 + len(self.notifs)
        it = dict({"id": nid, "kind": kind, "created": time.time(), "read": False, "actor": {"name": "Anna Beispiel", "username": "anna"},
                   "count": 1, "access": True, "note": {"id": 1, "title": "Startseite", "icon": "📘"}, "title": "Startseite",
                   "text": "", "url": "/notes#1"}, **kw)
        self.notifs.insert(0, it)
        return it

    # --- Hilfen ------------------------------------------------------------------------------------
    def _subtree(self, nid):
        """nid und alle (nicht geloeschten) Nachfahren - wie WITH RECURSIVE im Server"""
        out, stack = [], [nid]
        while stack:
            i = stack.pop()
            if i in self.notes and i not in out:
                out.append(i)
                stack.extend(x["id"] for x in self.notes.values() if x.get("parent_id") == i)
        return out

    def note_meta(self, n):
        return {k: n.get(k) for k in ("id", "title", "icon", "parent_id", "kind", "pinned", "updated", "archived", "template", "tags")}

    def _pair_ok(self, u, base, body):
        tok = "hkd_" + u.netloc
        self.devices[tok] = base
        out = {"device_token": tok, "name": "Test"}
        if (body or {}).get("app_key"):
            out["app_key"] = "hk_key_for_" + u.netloc
        return self._reply(200, out, {"Set-Cookie": [f"hk_session=sess-{u.netloc}; Path=/; HttpOnly"]})

    def _reply(self, code, obj=None, headers=None):
        body = obj if isinstance(obj, bytes) else json.dumps(obj if obj is not None else {}).encode()
        return code, body, headers or {}

    # --- Anfrage ------------------------------------------------------------------------------------
    def handle(self, method, url, data, cookie):
        u = urllib.parse.urlsplit(url)
        base = f"{u.scheme}://{u.netloc}"
        path = u.path.strip("/")
        q = dict(urllib.parse.parse_qsl(u.query))
        body = None
        if data:
            try:
                body = json.loads(data)
            except (ValueError, UnicodeDecodeError):
                body = None
        self.log.append((method, url, body if body is not None else data, cookie))
        key = f"{method} {path}"
        if key in self.delay:
            time.sleep(self.delay[key])
        if key in self.fail:
            code = self.fail[key]
            if code == 0:
                raise OSError("mock: nicht erreichbar")
            return self._reply(code, {"error": f"mock {code}"})
        if self.mfa_gate:
            from hlidskjalf import mfagate
            if path == "app/resume" or not mfagate.allows(path):      # der Server sperrt auch /app/resume
                return self._reply(403, {"error": "Zweiter Faktor noetig.", "code": "mfa_setup_required", "mfa_setup": True,
                                         "url": base + "/security"})
        if path == "app/forget":
            self.forgotten.append((base, (body or {}).get("device_token")))
        if path == "api/version":
            if self.v25:
                return self._reply(200, mockv25.version(self))
            out = {"version": self.version, "min_app": "1.0.0"}
            if self.min_app_strict is not None:
                out["min_app_strict"] = self.min_app_strict
            return self._reply(200, out)
        if path == "app/pair/poll":
            step = self.pair_script.pop(0) if self.pair_script else self.pair_poll_default
            if step != "ok":
                return self._reply(*step)
            return self._pair_ok(u, base, {"app_key": True})
        if path == "app/pair":
            if (body or {}).get("code", "").startswith("bad"):
                return self._reply(400, {"error": "Code ungueltig"})
            if self.pair_confirm and (body or {}).get("confirm"):
                if self.pair_start:
                    return self._reply(*self.pair_start)
                return self._reply(202, {"pending": True, "poll": "p" * 32, "interval": 1, "expires_in": self.pair_expires,
                                         "message": "Bitte im Browser bestaetigen"})
            return self._pair_ok(u, base, body)
        if path == "app/exchange":
            tok = "hkd_" + u.netloc
            self.devices[tok] = base
            return self._reply(200, {"device_token": tok, "name": "Test"}, {"Set-Cookie": [f"hk_session=sess-{u.netloc}; Path=/"]})
        if path == "app/resume":
            tok = (body or {}).get("device_token")
            if self.devices.get(tok) == base:
                return self._reply(200, {}, {"Set-Cookie": [f"hk_session={self.sessions.get(base, 'sess-' + u.netloc)}; Path=/"]})
            return self._reply(401, {"error": "unknown device"})
        if path in ("app/forget", "app/device"):
            return self._reply(200, {})
        # angemeldet?
        want = self.sessions.get(base)
        if not cookie or want is None or f"hk_session={want}" not in cookie:
            return self._reply(401, {"error": "unauthorized"})
        if path == "api/account":
            if self.start_api and method == "PATCH" and isinstance(body, dict) and "start_page" in body:
                sp = body["start_page"]
                if sp is not None and (not isinstance(sp, int) or isinstance(sp, bool)):
                    return self._reply(400, {"error": "ungültige Angabe"})
                if sp is not None and sp not in self.notes and not self.role_for(sp):
                    return self._reply(404, {"error": "not found"})
                self.start_page = sp
                return self._reply(200, {"ok": True, "start_page": sp})
            acc = {"username": self.users.get(base, "test"), "name": "Test"}
            if self.start_api:                                # Seite weg/ohne Zugriff -> null (wie der Server)
                sp = self.start_page
                acc["start_page"] = sp if sp is not None and (sp in self.notes or self.role_for(sp)) else None
            return mockv21.decorate(self, path, self._reply(200, acc))
        with self.lock:
            self._raw = data
            bd = body if isinstance(body, dict) else {}
            r = mockv21.handle(self, method, path, path.split("/"), q, bd, data, lambda: self._api(method, path, q, bd))
            if r is None:
                r = self._api(method, path, q, bd if isinstance(body, dict) else body)
            return mockv21.decorate(self, path, r)

    def _first_steps(self, method, body):
        """wie saga/firststeps.py (vereinfacht): GET Stand, POST yes legt die Seite an (bzw. neu an), no merkt sich das"""
        fs = self.first_steps
        if fs is None:
            return self._reply(404, {"error": "not found"})
        on = fs.get("enabled", True)
        keys = fs.get("keys") or ["avatar", "chat", "app", "page", "task"]
        page = fs.get("page") if fs.get("page") in self.notes else None
        if method == "GET":
            return self._reply(200, {"enabled": on, "ask": bool(on and fs.get("state") is None and fs.get("ask", True)),
                                     "state": fs.get("state"), "page": page if on else None,
                                     "items": [{"key": k, "done": k in (fs.get("done") or ())} for k in keys] if on else []})
        if method != "POST":
            return self._reply(405, {"error": "method"})
        ans = (body or {}).get("answer") if isinstance(body, dict) else None
        if ans not in ("yes", "no"):
            return self._reply(400, {"error": "ungültige Angabe"})
        if not on:
            return self._reply(403, {"error": "Die Einführung ist auf diesem Server abgeschaltet."})
        if ans == "no":
            fs["state"] = fs.get("state") or "no"
            return self._reply(200, {"ok": True})
        if page is None:
            page = self.next_id
            self.next_id += 1
            now = time.time()
            items = [{"content": t, "meta": {"checked": False}, "items": []} for t in
                     ("Profilbild hochladen", "Chats einrichten", "Eine App koppeln", "Eine eigene Seite anlegen", "Eine erste Aufgabe notieren")]
            self.notes[page] = {"id": page, "title": "Erste Schritte", "icon": "👋", "format": "blocks", "rev": 1, "parent_id": None,
                                "updated": now, "created": now,
                                "body": json.dumps({"blocks": [
                                    {"id": "fs0", "type": "paragraph", "data": {"text": "Willkommen bei Saga!"}},
                                    {"id": "fs1", "type": "list", "data": {"style": "checklist", "meta": {}, "items": items}}]})}
            fs["page"] = page
        fs["state"] = "yes"
        return self._reply(200, {"ok": True, "page": page})

    def _api(self, method, path, q, body):
        parts = path.split("/")
        if path == "api/first-steps":
            return self._first_steps(method, body)
        if path == "api/settings/calendars" and method == "GET" and self.cal_accounts is not None:
            return self._reply(200, {"accounts": self.cal_accounts, "allowed": []})
        r = mocksiegel.handle(self, method, path, q)
        if r is not None:
            return r
        r = mockcovers.handle(self, method, path, q)
        if r is not None:
            return r
        r = mockv25.handle(self, method, path, parts, q, body if isinstance(body, dict) else {})
        if r is not None:
            return r
        r = mockv2.handle(self, method, path, parts, q, body if isinstance(body, dict) else {}, getattr(self, "_raw", None))
        if r is not None:
            return r
        r = self._share_api(method, path, parts, q, body if isinstance(body, dict) else {})
        if r is not None:
            return r
        if path == "api/gallery" or parts[:2] == ["api", "gallery"]:
            return self._gallery(method, parts, q, body if isinstance(body, dict) else {})
        if path == "api/widgets/geocode" and method == "GET":          # (2.5) Ortssuche fuers Wetter (geocode: Code oder Liste)
            self.geocode_q.append(q.get("q"))
            if isinstance(self.geocode, int):
                return self._reply(self.geocode, {"error": "unavailable"})
            return self._reply(200, {"results": [r for r in self.geocode if q.get("q", "").lower() in r["name"].lower()],
                                     "error": None})
        if path == "api/graph" and method == "GET":
            return self._graph()
        if path == "api/notes" and method == "GET":
            if self.share_api:
                return self._reply(200, [dict(self.note_meta(n), shared=bool(self.shares.get(n["id"])),
                                              unread=any(t["unread"] for t in self._threads(n["id"], False)))
                                         for n in self.notes.values()])
            return self._reply(200, [self.note_meta(n) for n in self.notes.values()])
        if path == "api/notes" and method == "POST":
            nid = self.next_id
            self.next_id += 1
            n = {"id": nid, "title": body.get("title") or "", "format": "blocks", "body": json.dumps({"blocks": []}), "rev": 0,
                 "parent_id": body.get("parent_id"), "kind": body.get("kind"), "icon": body.get("icon") or "",
                 "updated": time.time(), "created": time.time(), "props": body.get("props") or {}}
            if n["kind"] == "database":
                n["schema"] = {"props": [], "views": [{"id": "tabelle", "name": "Table", "type": "table"}]}
            par = body.get("parent_id")
            if par in self.foreign:                            # Unterseite einer fremden Seite: gehoert deren Eigentuemer
                if self.RANK.get(self.role_for(par), 0) < self.RANK["edit"]:
                    return self._reply(403, {"error": "Dafür fehlt dir die Berechtigung."})
                n.update(uid=self.foreign[par]["uid"], updated_by=self.me, created_by=self.me)
                self.foreign[nid] = n
                return self._reply(200, {"id": nid, "updated": n["updated"]})
            self.notes[nid] = n
            return self._reply(200, {"id": nid, "updated": n["updated"]})
        if path == "api/notes/search":
            qq = (body or {}).get("q", "").lower()
            return self._reply(200, [self.note_meta(n) for n in self.notes.values() if qq in (n.get("title") or "").lower()])
        if len(parts) >= 3 and parts[:2] == ["api", "notes"] and parts[2].isdigit():
            nid = int(parts[2])
            n = self.notes.get(nid)
            if n is None:
                return self._reply(404, {"error": "not found"})
            rest = parts[3:]
            if rest == ["widgets"] and method == "GET":
                return self._widgets(n)
            if not rest and method == "GET":
                out = mockv25.decorate_note(self, nid, dict(n))
                out = mockv25.since_delta(self, nid, out, q)
                if self.publish_api:
                    st = self.pub_state(nid)
                    out.update(published=st["published"], published_via=st["published_via"], public_url=st["url"])
                if self.share_api:
                    out.update(self._share_fields(nid, n, "owner"))
                return self._reply(200, out)
            if rest == ["publish"]:
                return self._publish(method, nid, n, body or {}) if self.publish_api else self._reply(404, {"error": "not found"})
            if not rest and method == "PATCH":
                content = "body" in body or "title" in body
                mr = mockv25.merge_patch(self, nid, n, body) if content else None
                if mr is not None:
                    return mr
                if content and body.get("rev") is not None and body["rev"] != n["rev"]:
                    by = n.get("updated_by")
                    out = {"error": "conflict", "rev": n["rev"]}
                    if self.share_api:
                        out["by"] = self.names.get(by, by) if by and by != self.me else None
                    return self._reply(409, out)
                if content:
                    self.last_overwrite = bool(body.get("overwrite"))
                    n["updated_by"] = self.me
                for k in ("title", "body", "icon", "pinned", "cover", "cover_pos", "tags", "locked", "wide", "font", "small", "template", "schema"):
                    if k in body:
                        n[k] = body[k]
                if n.get("font") not in ("serif", "mono"):          # wie der Server (2.5): "default"/Unbekanntes -> null
                    n.pop("font", None)
                if "props" in body:
                    n.setdefault("props", {}).update(body["props"])
                    n["props"] = {k: v for k, v in n["props"].items() if v is not None}
                if content:
                    n["rev"] += 1
                    mockv25.keep_base(self, nid, n)
                n["updated"] = time.time()
                out = {"ok": True, "updated": n["updated"], "rev": n["rev"]}
                if content and getattr(self, "patch_extra", None):      # 2.5: z. B. synced/synced_rev (P6-6)
                    out.update(self.patch_extra)
                if "props" in body:
                    out = mockv25.patch_row(self, nid, body, out)
                return self._reply(200, out)
            if not rest and method == "DELETE":                  # wie der Server: samt Unterseiten in den Papierkorb
                ids = self._subtree(nid)
                for i in ids:
                    n2 = self.notes.pop(i)
                    if i != nid:
                        n2["_trashed_with"] = nid
                    self.trash.append(n2)
                return self._reply(200, {"deleted": len(ids), "trash": True})
            if rest == ["rows"]:
                kids = [r for r in self.notes.values() if r.get("parent_id") == nid]
                rows = [{"id": r["id"], "title": r["title"], "icon": r.get("icon") or "", "props": r.get("props") or {},
                         "updated": r["updated"], "created": r["created"]} for r in kids if not r.get("template")]
                tpls = [{"id": r["id"], "title": r["title"], "icon": r.get("icon") or ""} for r in kids if r.get("template")]
                return self._reply(200, mockv25.decorate_rows(self, nid, {"schema": n.get("schema") or {"props": []}, "rows": rows,
                                                                          "templates": tpls}))
            if rest == ["discard"] and method == "POST":
                return self._discard(nid, self.notes, body or {})
            if rest == ["backlinks"]:
                return self._reply(200, [])
            if rest == ["versions"]:
                return self._reply(200, [])
            if rest == ["duplicate"]:
                par = (body or {}).get("parent_id", n.get("parent_id"))
                if n.get("template") and par is not None and (self.notes.get(par) or {}).get("kind") == "database":
                    return self._from_template(n, par, self.notes, body or {})
                cp = dict(n, id=self.next_id, title=(n.get("title") or "") + " (Kopie)")
                self.notes[cp["id"]] = cp
                self.next_id += 1
                return self._reply(200, {"id": cp["id"]})
            if rest == ["move"]:
                n["parent_id"] = body.get("parent_id")
                return self._reply(200, {"ok": True})
            if rest == ["archive"]:                              # wie der Server: samt aktiver Unterseiten
                on = bool(body.get("archived"))
                for i in self._subtree(nid):
                    if i == nid or bool(self.notes[i].get("archived")) != on:
                        self.notes[i]["archived"] = on
                return self._reply(200, {"ok": True})
        if path == "api/tasks" and method == "GET":
            return self._reply(200, {"open": self.tasks, "done": self.done_tasks})
        if path == "api/tasks" and method == "POST":
            t = dict(body, id=self.next_id)
            self.next_id += 1
            self.tasks.append(t)
            return self._reply(200, t)
        if parts[:2] == ["api", "tasks"] and len(parts) == 3:
            tid = int(parts[2])
            if method == "DELETE":
                self.tasks = [t for t in self.tasks if t["id"] != tid]
                return self._reply(200, {"ok": True})
            for t in self.tasks:
                if t["id"] == tid:
                    t.update(body or {})
            return self._reply(200, {"ok": True})
        if path.startswith("api/calendar/events") and self.cal_events is not None:
            return self._reply(200, {"events": self.cal_events, "errors": []})
        if path.startswith("api/calendar/events"):
            return self._reply(200, {"events": [{"summary": "Besprechung", "start": time.strftime("%Y-%m-%dT10:00:00"),
                                                 "end": time.strftime("%Y-%m-%dT11:00:00"), "color": "#e01b24; } * { color: red",
                                                 "calendar": "Arbeit"}]})
        if parts[:2] == ["api", "bookmarks"]:                        # 3366: eigene Lesezeichen (wie saga/links.py)
            return self._bookmarks(method, parts, body)
        if path == "api/services":
            return self._reply(200, self.services)
        if path.startswith("api/services/favicon/"):                 # Server 2.5: automatisches Symbol (icon_url)
            return self._reply(200, _png((200, 30, 30, 255)))
        if path.startswith("api/services/icon/"):
            name = parts[-1]
            return self._reply(200, _png((25, 25, 25, 255) if name == "dark" else (240, 240, 240, 255)))
        if path == "api/trash":
            return self._reply(200, [{"id": n["id"], "title": n.get("title"), "icon": n.get("icon"), "purge_at": time.time() + 86400 * 30}
                                     for n in self.trash])
        if parts[:2] == ["api", "trash"] and len(parts) == 4 and parts[3] == "restore" and method == "POST":
            nid = int(parts[2])                                  # samt der mit ihr geloeschten Unterseiten zurueck
            back = [n for n in self.trash if n["id"] == nid or n.get("_trashed_with") == nid]
            self.trash = [n for n in self.trash if n not in back]
            for n in back:
                n.pop("_trashed_with", None)
                self.notes[n["id"]] = n
            return self._reply(200, {"ok": True}) if back else self._reply(404, {"error": "not found"})
        if parts[:2] == ["api", "trash"] and len(parts) == 3 and method == "DELETE":
            self.trash = [n for n in self.trash if n["id"] != int(parts[2])]
            return self._reply(200, {"ok": True})
        if path == "api/account/public-name":
            return self._public_name(method, body or {}) if self.publish_api else self._reply(404, {"error": "not found"})
        if path.startswith("api/settings"):
            return self._reply(200, {})
        if path.startswith(("files/", "covers/", "api/fed/files/", "api/bookorbit/cover/")):
            self.file_log.append(path + ("?w=" + q["w"] if q.get("w") else ""))
            up = getattr(self, "uploads", {}).get("/" + path.split("?")[0])
            if not up and path.startswith("covers/") and any(c.get("url") == "/" + path for c in self.covers if isinstance(c, dict)):
                up = mockcovers.image(path[7:-4], q.get("w"))           # Galerie-Bild: farbige Flaeche
            return self._reply(200, up if up else b"x" * 300000)
        return self._reply(200, {})


    # --- Veroeffentlichen (wie saga/publish.py, vereinfacht) -------------------------------------------
    NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]{1,31}")
    SLUG_RE = re.compile(r"[a-z0-9][a-z0-9_-]{1,59}")

    @staticmethod
    def slugify(s):
        s = (s or "").lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
        return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60].strip("-")

    def name_problem(self, name, check_taken=True):
        if not self.NAME_RE.fullmatch(name or ""):
            return "2–32 Zeichen: a–z, 0–9, - und _ (klein, am Anfang ein Buchstabe oder eine Ziffer)."
        if name in ("admin", "api", "saga"):
            return "Dieser Name ist reserviert."
        if check_taken and name in self.taken_names:
            return "Dieser Name ist schon vergeben."
        return None

    def pub_via(self, nid):
        name = self.public_name
        if not name:
            return None
        p = self.notes.get(nid, {}).get("parent_id")
        while p:
            x = self.pubs.get(p)
            if x and x["active"] and x["children"]:
                return {"note_id": p, "title": self.notes[p].get("title") or "Unbenannt", "url": f"{SERVER}/@{name}/{x['slug']}/{nid}"}
            p = self.notes.get(p, {}).get("parent_id")
        return None

    def pub_state(self, nid):
        name = self.public_name
        r = self.pubs.get(nid)
        active = bool(r and r["active"])
        out = {"enabled": self.publish_enabled, "name": name, "published": active, "home": False, "url": None,
               "profile_url": f"{SERVER}/@{name}" if name else None, "published_via": self.pub_via(nid),
               "withdrawn_at": None, "withdrawn_by": None}
        if r:
            out.update({k: r[k] for k in ("slug", "children", "indexable", "profile")})
            if active:
                out["url"] = f"{SERVER}/@{name}/{r['slug']}" if name else None
                out["home"] = self.public_home == nid
            else:
                out.update(withdrawn_at=r.get("withdrawn_at"), withdrawn_by=r.get("withdrawn_by"))
        else:
            out.update(slug=self.slugify(self.notes[nid].get("title")) or "unbenannt", children=False, indexable=False, profile=False)
        other = next((k for k, x in self.pubs.items() if x["profile"] and x["active"] and k != nid), None)
        out["profile_other"] = {"note_id": other, "title": self.notes[other].get("title") or "Unbenannt"} if other else None
        if not name:
            out["suggested_name"] = "test-autor"
        return out

    def _publish(self, method, nid, n, b):
        if method == "GET":
            return self._reply(200, self.pub_state(nid))
        if method == "DELETE":
            r = self.pubs.get(nid)
            if r and r["active"]:
                r.update(active=False, withdrawn_at=time.time(), withdrawn_by="user")
            return self._reply(200, dict(self.pub_state(nid), ok=True, removed=bool(r)))
        if not self.publish_enabled:
            return self._reply(403, {"error": "Veröffentlichen ist auf diesem Server abgeschaltet."})
        if n.get("template"):
            return self._reply(400, {"error": "Vorlagen können nicht veröffentlicht werden."})
        if not self.public_name:
            if b.get("name"):
                err = self.name_problem(str(b["name"]).strip().lower())
                if err:
                    return self._reply(400, {"error": err, "need_name": True})
                self.public_name = str(b["name"]).strip().lower()
            else:
                return self._reply(409, {"error": "Bitte zuerst einen öffentlichen Namen wählen.", "need_name": True,
                                         "suggested_name": "test-autor"})
        old = self.pubs.get(nid) or {"slug": None, "children": False, "indexable": False, "profile": False}
        if str(b.get("slug") or "").strip():
            slug = str(b["slug"]).strip().lower()
            if not self.SLUG_RE.fullmatch(slug):
                return self._reply(400, {"error": "Adresse: 2–60 Zeichen, a–z, 0–9, - und _ (klein)."})
            if any(x["slug"] == slug and k != nid for k, x in self.pubs.items()):
                return self._reply(409, {"error": "Diese Adresse benutzt schon eine andere deiner Seiten."})
        else:
            slug = old["slug"] or self.slugify(n.get("title")) or "unbenannt"
        fl = {k: (bool(b[k]) if k in b else old[k]) for k in ("children", "indexable", "profile")}
        replaced = None
        if fl["profile"]:
            replaced = next((k for k, x in self.pubs.items() if x["profile"] and x["active"] and k != nid), None)
            for k, x in self.pubs.items():
                if k != nid:
                    x["profile"] = False
        self.pubs[nid] = dict(fl, slug=slug, active=True, withdrawn_at=None, withdrawn_by=None)
        out = self.pub_state(nid)
        if replaced:
            out["replaced_profile"] = {"note_id": replaced, "title": self.notes[replaced].get("title") or "Unbenannt"}
        return self._reply(200, out)

    def _public_name(self, method, b):
        if method == "GET":
            n = sum(1 for x in self.pubs.values() if x["active"])
            return self._reply(200, {"name": self.public_name, "url": f"{SERVER}/@{self.public_name}" if self.public_name else None,
                                     "enabled": self.publish_enabled, "published": n, "suggested": self.public_name or "test-autor",
                                     "is_login": bool(self.public_name) and self.public_name == str(self.me).lower()})
        name = str(b.get("name") or "").strip().lower()
        err = self.name_problem(name)
        if not err and name == str(self.me).lower() and name != self.public_name:     # 2.4: nicht der Anmeldename
            err = "Bitte nicht den Anmeldenamen verwenden – der öffentliche Name ist für alle sichtbar, auch für andere Saga-Server."
        if b.get("check"):
            return self._reply(200, {"ok": not err, "available": not err, "name": name, **({"error": err} if err else {})})
        if err:
            return self._reply(409 if "vergeben" in err else 400, {"error": err})
        self.public_name = name
        return self._reply(200, {"ok": True, "name": name, "url": f"{SERVER}/@{name}"})


    # --- Teilen + Kommentare (wie saga/sharing.py und saga/comments.py, vereinfacht) -------------------------------
    RANK = {None: 0, "view": 1, "comment": 2, "edit": 3, "owner": 4}

    def add_foreign(self, nid, title, owner="anna", role=None, parent_id=None, blocks=None, **kw):
        """Seite eines anderen Kontos anlegen; role: meine Rolle (direkt freigegeben), sonst geerbt"""
        now = time.time()
        n = {"id": nid, "title": title, "format": "blocks", "rev": 1, "parent_id": parent_id, "icon": kw.pop("icon", ""),
             "updated": now, "created": now, "uid": owner, "updated_by": kw.pop("updated_by", owner),
             "body": json.dumps({"blocks": blocks if blocks is not None else [
                 {"id": f"f{nid}", "type": "paragraph", "data": {"text": f"Text von {title}"}}]})}
        n.update(kw)
        self.foreign[nid] = n
        if role:
            self.grants[nid] = role
        return n

    @staticmethod
    def _fingerprint(n):
        return json.dumps([n.get("title") or "", n.get("icon") or "", n.get("body") or "",
                           {k: v for k, v in (n.get("props") or {}).items() if v not in (None, "", [], False)}], sort_keys=True)

    def _from_template(self, tpl, parent, where, b):
        """E1/E4: Eintrag aus einer Eintrags-Vorlage - Titel leer (ausser b.title), Antwort mit fresh + placeholder"""
        nid = self.next_id
        self.next_id += 1
        now = time.time()
        n = dict(tpl, id=nid, title=str(b.get("title", "")), parent_id=parent, template=False, rev=1, updated=now, created=now,
                 props=dict(tpl.get("props") or {}), created_by=self.me)
        where[nid] = n
        tok = f"fresh-{nid}-{int(now * 1000) % 100000:05d}"
        self.fresh_marks[nid] = (tok, self.me, self._fingerprint(n))
        return self._reply(200, {"id": nid, "updated": now, "fresh": tok, "placeholder": tpl.get("title") or ""})

    def _discard(self, nid, where, b):
        """E4: POST .../discard {"fresh"} - nur mit Token, nur unveraendert; endgueltig (kein Papierkorb)"""
        m = self.fresh_marks.get(nid)
        if not m or b.get("fresh") != m[0] or m[1] != self.me or nid not in where:
            return self._reply(404, {"error": "not found"})
        if self._fingerprint(where[nid]) != m[2]:
            return self._reply(409, {"error": "Der Eintrag wurde geändert und bleibt erhalten.", "deleted": False, "reason": "changed"})
        del where[nid]
        self.fresh_marks.pop(nid, None)
        self.discarded.append(nid)
        return self._reply(200, {"deleted": True})

    def role_for(self, nid):
        """meine Rolle fuer eine Seite: eigene -> owner, fremde -> hoechste Freigabe in der Kette (oder None)"""
        if nid in self.notes:
            return "owner"
        if nid not in self.foreign or not self.share_enabled:
            return None
        r, x, guard = None, nid, 0
        while x is not None and x in self.foreign and guard < 50:
            g = self.grants.get(x)
            if self.RANK.get(g, 0) > self.RANK.get(r, 0):
                r = g
            x, guard = self.foreign[x].get("parent_id"), guard + 1
        return r

    def person(self, uid):
        if not uid or uid not in self.names:
            return {"name": "Gelöschtes Konto", "username": None, "me": False}
        return {"name": self.names[uid], "username": uid, "me": uid == self.me}

    def _counts(self, nid):
        per, unread = {}, 0
        for t in self._threads(nid, True):
            if t["resolved_at"]:
                continue
            per[t["block_id"]] = per.get(t["block_id"], 0) + 1
            unread += 1 if t["unread"] else 0
        per.pop("", None)
        return per, sum(1 for t in self._threads(nid, False)), unread

    def _share_fields(self, nid, n, role):
        per, n_open, n_unread = self._counts(nid)
        owner = n.get("uid") or self.me
        ub = n.get("updated_by")
        return {"role": role, "owner": self.person(owner), "shared": bool(self.shares.get(nid)) if role == "owner" else True,
                "comment_counts": per, "comments_open": n_open, "comments_unread": n_unread,
                "comments_resolved": sum(1 for c in self.comments if c["note_id"] == nid and c["thread_id"] is None and c["resolved_at"]),
                "updated_by": self.person(ub) if ub else None,
                "created_by": self.person(n["created_by"]) if n.get("created_by") and n.get("created_by") != owner else None}

    def _foreign_meta(self, nid, role):
        n = self.foreign[nid]
        d = self.note_meta(n)
        par = n.get("parent_id")
        root = not (par in self.foreign and self.role_for(par))
        d.update(role=role, root=root, shared=True, pinned=False, owner={"name": self.names.get(n["uid"]), "username": n["uid"], "me": False},
                 unread=any(t["unread"] for t in self._threads(nid, False)))
        if root:
            d["parent_id"] = None
        return d

    def _share_state(self, nid):
        rows = self.shares.get(nid, [])
        inh = []
        p = self.notes[nid].get("parent_id")
        while p is not None and p in self.notes:
            for s in self.shares.get(p, []):
                inh.append(dict(s, note_id=p, title=self.notes[p].get("title") or "Unbenannt",
                                name=self.names.get(s["target"], s["target"]) if s["type"] == "user" else s["target"]))
            p = self.notes[p].get("parent_id")
        out = []
        for s in rows:
            d = dict(s, name=self.names.get(s["target"], s["target"]) if s["type"] == "user" else s["target"], created=0)
            if s["type"] == "user":
                via = [{"type": "group", "name": g["target"], "role": g["role"], "note_id": nid, "title": None}
                       for g in rows if g["type"] == "group" and s["target"] in self.groups.get(g["target"], [])]
                via += [{"type": x["type"], "name": x["name"], "role": x["role"], "note_id": x["note_id"], "title": x["title"]}
                        for x in inh if x["type"] == "user" and x["target"] == s["target"]]
                via.sort(key=lambda v: -self.RANK[v["role"]])
                d.update(via=via, effective=max([s["role"]] + [v["role"] for v in via], key=lambda r: self.RANK[r]))
            else:
                d.update(members=len(self.groups.get(s["target"], [])), effective=s["role"])
            out.append(d)
        return {"enabled": self.share_enabled, "scope": False, "max": 200, "shareable": not self.notes[nid].get("archived"),
                "shares": out, "inherited": inh, "groups": sorted(g for g, m in self.groups.items() if self.me in m)}

    def _threads(self, nid, resolved):
        roots = [c for c in self.comments if c["note_id"] == nid and c["thread_id"] is None and (resolved or not c["resolved_at"])]
        blocks = set()
        n = self.notes.get(nid) or self.foreign.get(nid) or {}
        try:
            blocks = {b.get("id") for b in json.loads(n.get("body") or "{}").get("blocks", [])}
        except ValueError:
            pass
        out = []
        for r in roots:
            cms = [r] + [c for c in self.comments if c["thread_id"] == r["id"]]
            seen = self.seen.get((self.me, r["id"]), 0)
            last_other = max([c["created"] for c in cms if c["uid"] != self.me] or [0])
            out.append({"id": r["id"], "block_id": r["block_id"], "block_exists": (not r["block_id"]) or r["block_id"] in blocks,
                        "resolved_at": r["resolved_at"], "resolved_by": self.person(r["resolved_by"]) if r["resolved_by"] else None,
                        "unread": last_other > seen,
                        "comments": [{"id": c["id"], "thread_id": c["thread_id"], "block_id": c["block_id"], "author": self.person(c["uid"]),
                                      "body": c["body"], "created": c["created"], "edited": c["edited"], "mine": c["uid"] == self.me,
                                      "deleted": not c["body"]} for c in cms]})
        return out

    def add_comment(self, nid, body, uid="anna", block_id="", thread_id=None, created=None, resolved=False):
        """Kommentar von jemand anderem anlegen (Testdaten) -> id"""
        cid = self.next_id
        self.next_id += 1
        self.comments.append({"id": cid, "note_id": nid, "thread_id": thread_id, "block_id": block_id, "uid": uid, "body": body,
                              "created": created or time.time(), "edited": None, "resolved_at": time.time() if resolved else None,
                              "resolved_by": uid if resolved else None})
        return cid

    def _share_api(self, method, path, parts, q, b):
        """Endpunkte fuer Teilen/Kommentare und fremde Seiten - None: weiter im normalen Ablauf"""
        new = path in ("api/shared", "api/share/info", "api/share/targets") or (len(parts) >= 2 and parts[:2] == ["api", "comments"]) or \
            (len(parts) == 4 and parts[:2] == ["api", "notes"] and parts[3] in ("shares", "comments"))
        if path == "api/files" and method == "POST":
            self.next_id += 1
            raw = bytes(getattr(self, "_raw", None) or b"")
            i = min([x for x in (raw.find(b"\x89PNG"), raw.find(b"\xff\xd8\xff")) if x >= 0] or [-1])   # Bild wieder ausliefern
            if i >= 0:
                if not hasattr(self, "uploads"):
                    self.uploads = {}
                self.uploads[f"/files/up{self.next_id}"] = raw[i:raw.rfind(b"\r\n--")]
            return self._reply(200, {"file": {"url": f"/files/up{self.next_id}", "name": "datei"}})
        if not self.share_api:
            return self._reply(404, {"error": "not found"}) if new else None
        if path == "api/shared":
            vis = [(i, self.role_for(i)) for i in self.foreign]
            return self._reply(200, [self._foreign_meta(i, r) for i, r in vis if r])
        if path == "api/share/info":
            return self._reply(200, {"enabled": self.share_enabled, "received": sum(1 for _ in self.grants)})
        if path == "api/share/targets":
            qq = (q.get("q") or "").strip().lower()
            if len(qq) < 3:
                return self._reply(200, {"users": [], "groups": []})
            users = [{"username": u, "name": n} for u, n in self.names.items() if u != self.me and (u.startswith(qq) or qq in n.lower())]
            groups = [{"name": g} for g, m in self.groups.items() if self.me in m and qq in g]
            return self._reply(200, {"users": users, "groups": groups})
        if len(parts) >= 3 and parts[:2] == ["api", "notes"] and parts[2].isdigit():
            nid = int(parts[2])
            rest = parts[3:]
            role = self.role_for(nid)
            if nid in self.foreign:
                n = self.foreign[nid]
                if not role:
                    return self._reply(404, {"error": "not found"})
                if not rest and method == "GET":
                    out = dict(n)
                    out.pop("uid", None)
                    out.update(self._share_fields(nid, n, role))
                    out["pinned"] = False
                    if out.get("parent_id") is not None and not self.role_for(out["parent_id"]):
                        out["parent_id"] = None
                    return self._reply(200, out)
                if not rest and method == "PATCH":
                    if self.RANK[role] < self.RANK["edit"]:
                        return self._reply(403, {"error": "Dafür fehlt dir die Berechtigung."})
                    if any(k in b for k in ("pinned", "template", "locked", "parent_id")):
                        return self._reply(403, {"error": "Das darf nur der Eigentümer der Seite."})
                    content = "body" in b or "title" in b
                    if content and b.get("rev") is not None and b["rev"] != n["rev"]:
                        by = n.get("updated_by")
                        return self._reply(409, {"error": "conflict", "rev": n["rev"], "by": self.names.get(by) if by != self.me else None})
                    for k in ("title", "body", "icon", "cover", "tags", "wide", "font", "small"):
                        if k in b:
                            n[k] = b[k]
                    if n.get("font") not in ("serif", "mono"):          # wie der Server (2.5): "default"/Unbekanntes -> null
                        n.pop("font", None)
                    if content:
                        self.last_overwrite = bool(b.get("overwrite"))
                        n["rev"] += 1
                        n["updated_by"] = self.me
                    n["updated"] = time.time()
                    return self._reply(200, {"ok": True, "updated": n["updated"], "rev": n["rev"]})
                if rest == ["backlinks"]:
                    return self._reply(200, [])
                if rest == ["rows"]:
                    kids = [r for r in self.foreign.values() if r.get("parent_id") == nid]
                    rows = [{"id": r["id"], "title": r["title"], "props": r.get("props") or {}, "updated": r["updated"], "created": r["created"]}
                            for r in kids if not r.get("template")]
                    tpls = [{"id": r["id"], "title": r["title"], "icon": r.get("icon") or ""} for r in kids if r.get("template")] \
                        if self.RANK[role] >= self.RANK["edit"] else []          # E1: Vorlagen ab Bearbeiten
                    return self._reply(200, {"schema": n.get("schema") or {"props": []}, "rows": rows, "templates": tpls, "role": role})
                if rest == ["duplicate"] and method == "POST":
                    par = b.get("parent_id")
                    if not n.get("template") or par != n.get("parent_id") or self.RANK.get(self.role_for(par), 0) < self.RANK["edit"]:
                        return self._reply(403 if n.get("template") else 404, {"error": "Dafür fehlt dir die Berechtigung."})
                    return self._from_template(n, par, self.foreign, b)
                if rest == ["discard"] and method == "POST":
                    return self._discard(nid, self.foreign, b)
                if rest == ["shares"]:
                    return self._reply(404, {"error": "not found"})
            elif nid in self.notes and rest == ["rows"] and method == "GET":
                return None
            if rest == ["shares"] and nid in self.notes:
                if method == "GET":
                    return self._reply(200, self._share_state(nid))
                if method == "PUT":
                    if not self.share_enabled:
                        return self._reply(403, {"error": "Teilen ist auf diesem Server abgeschaltet."})
                    typ, tg, r = b.get("type"), str(b.get("target") or "").lower(), b.get("role")
                    if typ == "user" and tg == self.me:
                        return self._reply(400, {"error": "Mit dir selbst musst du nicht teilen."})
                    if typ == "user" and tg not in self.names:
                        return self._reply(400, {"error": "Dieses Konto gibt es nicht."})
                    lst = self.shares.setdefault(nid, [])
                    ex = next((s for s in lst if s["type"] == typ and s["target"] == tg), None)
                    if ex:
                        ex["role"] = r
                    else:
                        lst.append({"type": typ, "target": tg, "role": r})
                    return self._reply(200, self._share_state(nid))
                if method == "DELETE":
                    lst = self.shares.get(nid, [])
                    n0 = len(lst)
                    self.shares[nid] = [s for s in lst if not (s["type"] == q.get("type") and s["target"] == q.get("target"))]
                    return self._reply(200, dict(self._share_state(nid), removed=len(self.shares[nid]) < n0))
            if rest == ["comments"]:
                if not role:
                    return self._reply(404, {"error": "not found"})
                if method == "GET":
                    th = self._threads(nid, q.get("resolved") == "1")
                    nres = sum(1 for c in self.comments if c["note_id"] == nid and c["thread_id"] is None and c["resolved_at"])
                    return self._reply(200, {"role": role, "can_comment": self.RANK[role] >= 2, "is_owner": role == "owner",
                                             "threads": th, "resolved_count": nres, "max": 2000})
                if method == "POST":
                    if self.RANK[role] < self.RANK["comment"]:
                        return self._reply(403, {"error": "Dafür fehlt dir die Berechtigung."})
                    body = str(b.get("body") or "").strip()
                    if not body:
                        return self._reply(400, {"error": "Der Kommentar ist leer."})
                    if len(body) > 2000:
                        return self._reply(400, {"error": "Höchstens 2000 Zeichen."})
                    if self.comment_429:
                        return self._reply(429, {"error": "Zu viele Kommentare in kurzer Zeit – bitte kurz warten."})
                    tid = b.get("thread_id")
                    block = str(b.get("block_id") or "")
                    if tid is not None:
                        root = next((c for c in self.comments if c["id"] == tid), None)
                        if root is None:
                            return self._reply(404, {"error": "not found"})
                        tid = root["thread_id"] or root["id"]
                        block = next(c for c in self.comments if c["id"] == tid)["block_id"]
                        next(c for c in self.comments if c["id"] == tid).update(resolved_at=None, resolved_by=None)
                    cid = self.add_comment(nid, body, uid=self.me, block_id=block, thread_id=tid)
                    self.seen[(self.me, tid or cid)] = time.time() + 0.001
                    return self._reply(200, {"comment": {"id": cid}, "thread_id": tid or cid})
        if len(parts) >= 3 and parts[:2] == ["api", "comments"] and parts[2].isdigit():
            cid = int(parts[2])
            c = next((x for x in self.comments if x["id"] == cid), None)
            role = self.role_for(c["note_id"]) if c else None
            if c is None or not role:
                return self._reply(404, {"error": "not found"})
            rest = parts[3:]
            if not rest and method == "PATCH":
                if c["uid"] != self.me or self.RANK[role] < 2:
                    return self._reply(403, {"error": "Nur eigene Kommentare lassen sich bearbeiten."})
                c.update(body=str(b.get("body") or "").strip(), edited=time.time())
                return self._reply(200, {"ok": True})
            if not rest and method == "DELETE":
                if not (role == "owner" or (c["uid"] == self.me and self.RANK[role] >= 2)):
                    return self._reply(403, {"error": "Nur eigene Kommentare lassen sich löschen."})
                if c["thread_id"] is None:
                    others = [x for x in self.comments if x["thread_id"] == cid and x["uid"] != c["uid"]]
                    if others and q.get("all") != "1":
                        c["body"] = ""
                        return self._reply(200, {"ok": True, "deleted": 1, "soft": True})
                    self.comments = [x for x in self.comments if x["id"] != cid and x["thread_id"] != cid]
                else:
                    self.comments = [x for x in self.comments if x["id"] != cid]
                return self._reply(200, {"ok": True, "deleted": 1, "soft": False})
            if rest == ["resolve"]:
                if self.RANK[role] < 2:
                    return self._reply(403, {"error": "Dafür fehlt dir die Berechtigung."})
                root = next(x for x in self.comments if x["id"] == (c["thread_id"] or cid))
                on = b.get("resolved", True) is not False
                root.update(resolved_at=time.time() if on else None, resolved_by=self.me if on else None)
                return self._reply(200, {"ok": True, "thread_id": root["id"], "resolved_at": root["resolved_at"]})
            if rest == ["seen"]:
                self.seen[(self.me, c["thread_id"] or cid)] = time.time() + 0.001
                return self._reply(200, {"ok": True})
        return None


class _Headers:
    def __init__(self, h):
        self.h = h

    def get_all(self, k):
        v = self.h.get(k)
        return v if isinstance(v, list) else ([v] if v else None)


def install(server=SERVER, logged_in=True):
    """Schein-Server einsetzen und (optional) angemeldet starten. Gibt den MockServer zurueck."""
    from hlidskjalf import api, config
    from hlidskjalf.api import client
    srv = MockServer()

    def send(method, path, data=None, ctype=None, timeout=20, auth=True, **kw):
        url = client.url(path, kw["base"]) if kw.get("base") else client.url(path)
        jar = kw.get("jar")
        cookie = None
        if kw.get("headers"):
            srv.headers_log.append((method, url, dict(kw["headers"])))
        if auth:
            cookie = client.cookie_header_for(url, jar) if hasattr(client, "cookie_header_for") else client._cookie_header()
        try:
            code, body, headers = srv.handle(method, url, data, cookie)
        except OSError as e:
            raise api.APIError(0, str(e)) from e
        if headers:
            hh = _Headers(headers)
            if hasattr(client, "take_cookies_for"):
                client.take_cookies_for(url, hh, jar)
            else:
                client._take_cookies(hh)
        return code, body

    client._send = send
    send.mock = srv

    def media_send(method, url, data, headers, timeout):
        import mockvideo
        try:
            return mockvideo.media(srv, method, url, data, headers)
        except OSError as e:
            raise api.APIError(0, str(e)) from e
    client._media_send = media_send

    from hlidskjalf import favicon

    def direct_get(url, timeout=favicon.TIMEOUT, max_bytes=favicon.MAX_BYTES):
        srv.direct_log.append(url)
        if url not in srv.sites:
            return 0, None, None, None
        code, ctype, data = srv.sites[url]
        return code, ctype, len(data or b""), (data or b"")[:max_bytes + 1]
    favicon._get = direct_get
    favicon.forget_memory()
    client._open_stream = lambda method, url, data, headers, timeout: mockv2.open_stream(srv, method, url, data, headers)
    if logged_in:
        config.settings.server = server
        if hasattr(client, "set_cookies"):
            client.set_cookies(server, {"hk_session": srv.sessions[server]})
        else:
            client.cookies = {"hk_session": srv.sessions[server]}
    return srv
