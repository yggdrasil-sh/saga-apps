"""Chats mit Ende-zu-Ende-Verschluesselung (Server 1.5) - Zustand und Ablaeufe, ohne Oberflaeche (chatview.py).

Diese App = ein Chat-Geraet. Private Schluessel (Geraet + Identitaet + Backup) liegen NUR im Schluesselbund
(Secret Service, libsecret) - nie im Klartext auf der Platte, nie beim Server. Ohne Schluesselbund (z. B. Tests) nur im
Speicher, solange die App laeuft. Kryptografie ausschliesslich in chatcrypto.py (PyNaCl/libsodium).

Vertrauen (TOFU): der Identitaetsschluessel jedes Gegenuebers wird beim ersten Mal gemerkt (nicht geheim, Datei im
Datenordner); aendert er sich, warnt der Chat ("Sicherheitsnummer geaendert") und Senden wartet auf "Verstanden".

Chats ueber Servergrenzen (Server 2.3, docs/APP-API-FED.md): Chat-Objekt mit v == 2, Format saga-chat/v2 (gebunden an den
foederierten Handle '~x@host' und chat_ref). Schluessel holt die App ueber den EIGENEN Server (GET /api/chat/v2/keys), prueft
Zertifikate und signierte Geraete-Liste selbst und wendet TOFU je Handle an (eigene Datei chat-trust2.json, getrennt von v1).
Lokale Chats bleiben v1 - unveraendert."""
import json
import os
import re
import threading
import time
import urllib.parse

from gi.repository import GLib, GObject

from . import APP_ID, aichat, chatfiles, chatmedia, chatvideo, config
from . import chatcrypto as C
from . import chatstatus as S
from .api import APIError, client, no_real_name
from .i18n import _, pgettext
from .util import Debounce, bg

RETENTIONS = [0, 3600, 86400, 604800, 2592000, 7776000, 31536000]
NOTE_RX = re.compile(r"\[\[note:(\d+)\]\]")


def retention_label(s):
    return {0: _("Off"), 3600: _("1 hour"), 86400: _("1 day"), 604800: _("7 days"), 2592000: _("30 days"),
            7776000: _("90 days"), 31536000: _("1 year")}.get(s, str(s))


# Chat-Personensuche ohne Treffer: name@server, @name@server oder E-Mail -> Hinweis statt "Keine Treffer" (Personen anderer,
# verbundener Server findet die Suche ueber den Anzeigenamen; wie im Web: static/chat.js fedAddr/fedHint)
FED_RX = re.compile(r"@?[^@\s]+@[^@\s]+[.:][^@\s]+")
FED_GUIDE = {
    "de": "https://github.com/yggdrasil-sh/saga/blob/main/docs/ANLEITUNG.md#mit-anderen-saga-instanzen-teilen-f%C3%B6deration",
    "es": "https://github.com/yggdrasil-sh/saga/blob/main/docs/es/GUIA.md#compartir-con-otras-instancias-de-saga-federaci%C3%B3n",
    "en": "https://github.com/yggdrasil-sh/saga/blob/main/docs/en/GUIDE.md#sharing-with-other-saga-instances-federation",
}


def fed_address(q):
    """name@host, @name@host, vorname.name@firma.de (Server-Teil mit Punkt oder Doppelpunkt/Port)"""
    return bool(FED_RX.fullmatch((q or "").strip()))


def fed_hint_show(q, hits):
    """Hinweis nur ohne lokale Treffer (die haben Vorrang) und ab 3 Zeichen"""
    return hits == 0 and len((q or "").strip()) >= 3 and fed_address(q)


def fed_guide_url(lang):
    """Anleitung, Abschnitt Foederation: de/es eigene Anleitung, sonst englisch"""
    return FED_GUIDE.get((lang or "")[:2].lower(), FED_GUIDE["en"])


def fed_hint_texts():
    return (_("Find people on other connected Saga servers by their display name or name@server (not by email address).")
            + " " + _("Find people on this server by name or username, not by email address."), _("Guide: federation"))


def is_fed(c):
    """Krypto saga-chat/v2 (an Handles gebunden)? Chats ueber Servergrenzen (Server 2.3, v 2) und - Server 2.5 - Chats der
    Stufe 3 (v 3), auch rein lokal. Fuer die Oberflaeche "anderer Server" (Herkunft, Heim) zaehlt is_remote."""
    return isinstance(c, dict) and c.get("v") in (2, 3)


def is_remote(c):
    """Chat wirklich ueber Servergrenzen (v 2): Herkunft, Heim, Nachrichtenanfragen - nicht bei lokalen Chats der Stufe 3"""
    return isinstance(c, dict) and c.get("v") == 2


def is_v3(c):
    return isinstance(c, dict) and c.get("v") == 3


# --- Chat-Grundlagen (2.5): Reaktionen, Bearbeiten, Sprachnachrichten -------------------------------------------------
QUICK = ("👍", "❤️", "😂", "😮", "😢", "🙏")       # Schnellleiste (wie Web, SagaEmoji.QUICK)
REACT_DEBOUNCE_MS = 500


def x3_ok(c):
    """Funktionen der Chat-Grundlagen in diesem Chat? Nur, wenn der Server x3_ok meldet (Format v2, angenommen, nicht
    schreibgeschuetzt, alle Server koennen chat3) - Nachrichtenanfragen und schreibgeschuetzte Chats nie"""
    return is_fed(c) and c.get("x3_ok") is True and not c.get("request") and not c.get("readonly")


def x3_limits(me):
    lim = (me or {}).get("x3_limits")
    lim = lim if isinstance(lim, dict) else {}
    out = {"edit_window": C.EDIT_WINDOW, "edit_max": C.EDIT_MAX, "voice_max_s": 900, "voice_kbps": 24, "voice_max_bytes": 4 << 20}
    for k in out:
        v = lim.get(k)
        if isinstance(v, int) and not isinstance(v, bool) and v > 0:
            out[k] = v
    return out


def has_feature(me, name):
    f = (me or {}).get("features")
    return isinstance(f, list) and name in f


def can_react(c, m):
    """Reaktion auf diese Nachricht: x3_ok, lesbar und echt (Schluessel K bekannt), kein Anruf, keine Systemzeile, zugestellt"""
    return x3_ok(c) and isinstance(m, dict) and bool(m.get("_k")) and m.get("state") == "ok" and not m.get("fstate") \
        and bool(m.get("sender_handle"))


def can_edit(c, m, now=None, lim=None):
    """Bearbeiten: nur eigene Textnachrichten (bzw. Bildunterschrift), keine KI-Antwort, keine Sprachnachricht, im Fenster
    (24 h ab dem Original) und hoechstens edit_max-mal"""
    lim = lim or x3_limits(None)
    if not x3_ok(c) or not isinstance(m, dict) or m.get("state") != "ok" or not m.get("mine") or m.get("fstate"):
        return False
    if not m.get("sender_handle") or m.get("sender_handle") != (c or {}).get("my_handle") or m.get("ai_mark") or m.get("ai_state"):
        return False
    if not (m.get("text") or "").strip() or any(isinstance(f, dict) and f.get("voice") for f in m.get("files") or []):
        return False
    now = time.time() if now is None else now
    return now - float(m.get("created") or 0) < lim["edit_window"] and int(m.get("edit_n") or 0) < lim["edit_max"]


def rx_groups(rx, my_handle):
    """Reaktionen [{by, e, ts}] -> [(emoji, [handles], eigene dabei?)] in der Reihenfolge der ersten Reaktion"""
    groups, order = {}, []
    for x in sorted(rx or [], key=lambda r: r.get("ts") or 0):
        e = x.get("e")
        if not e:
            continue
        if e not in groups:
            groups[e] = []
            order.append(e)
        groups[e].append(x.get("by"))
    return [(e, groups[e], my_handle in groups[e]) for e in order]


def voice_file(m):
    """Sprachnachricht einer Nachricht (Anhang mit voice: true) oder None"""
    return next((f for f in (m or {}).get("files") or [] if isinstance(f, dict) and f.get("voice")), None)


# --- Zustellstand eigener Nachrichten (2.3) -------------------------------------------------------------------------------
# Ist das Heim des Chats ein anderer Server, legt der eigene Server die Nachricht erst als 'pending' an und meldet sie sofort
# (chat.message) - die App laedt sie mit ⏳. Bestaetigt das Heim gleich (synchron), melden Server bis 2.3.0 das nicht mehr als
# Ereignis. Daher: (1) Antwort von POST ohne "pending" = zugestellt, auch fuer eine erst danach geladene Kopie; (2) Abgleich:
# solange eigene Nachrichten warten und der Chat offen ist, ihren Stand beim Nachladen und alle 15 s beim Server nachsehen -
# so heilen auch schon haengende Nachrichten von selbst (wie Android FedDelivery).
FED_CHECK_EVERY_S = 15


def fed_state(current, server, from_server, confirmed):
    """Neuer Zustand einer geladenen Nachricht. server: Stand laut Server (nur wenn from_server); confirmed: per POST bestaetigt"""
    s = (server if server in ("pending", "failed") else None) if from_server else current
    if s == "pending" and current != "pending":             # nie zurueck auf "wird zugestellt" (aelterer Stand)
        s = current
    return None if s == "pending" and confirmed else s


def fed_oldest_pending(msgs):
    """Aelteste noch wartende eigene Nachricht (seq) - Abgleich ab dort; None = nichts wartet"""
    seqs = [m.get("seq") or 0 for m in msgs or [] if m.get("mine") and m.get("fstate") == "pending"]
    return min(seqs) if seqs else None


def fed_check_due(msgs, last, now):
    """Abgleich jetzt? (es wartet etwas und der letzte liegt lange genug zurueck)"""
    return fed_oldest_pending(msgs) is not None and now - (last or 0) >= FED_CHECK_EVERY_S


def fed_gone(msgs, server, more, max_seq):
    """Wartende eigene Nachrichten, die der Server im abgeglichenen Bereich nicht mehr hat (z. B. vom Heim mit "Empfaenger
    geaendert" abgewiesen und unter neuer Kennung gesendet) -> Kennungen zum Entfernen. Bereich: ab der aeltesten wartenden
    bis zur letzten gelieferten (more) bzw. bis zum Ende."""
    return {m["id"] for m in msgs or [] if m.get("mine") and m.get("fstate") == "pending" and m.get("id") not in server
            and (not more or (m.get("seq") or 0) <= max_seq)}


def fed_apply(msgs, server, confirmed):
    """Stand bekannter Nachrichten aus einer Serverliste (id -> fstate) und per POST bestaetigten Kennungen uebernehmen
    (aendert die Eintraege) -> True, wenn sich etwas geaendert hat"""
    hit = False
    for m in msgs or []:
        if not m.get("fstate") and m.get("id") not in server:
            continue
        n = fed_state(m.get("fstate"), server.get(m.get("id")), m.get("id") in server, m.get("id") in confirmed)
        if n != m.get("fstate"):
            m["fstate"] = n
            hit = True
    return hit


def fed_take_fseq(msgs, known):
    """(2.4, N3) Position fseq eigener Nachrichten in v2-Chats nachtragen: aus der POST-Antwort, dem Live-Ereignis
    chat.message bzw. einer frischen Serverliste (known: id -> fseq). Eine schon geladene Kopie (zuerst ohne fseq, etwa
    waehrend sie zugestellt wurde) bekam sie sonst nie - die Lesebestaetigung ordnet aber ueber fseq zu, ✓✓ blieb aus
    (wie Android ChatSession). Aendert die Eintraege -> True, wenn sich etwas geaendert hat"""
    hit = False
    for m in msgs or []:
        n = known.get(m.get("id")) if isinstance(m, dict) else None
        if isinstance(n, int) and not isinstance(n, bool) and n > 0 and m.get("fseq") != n:
            m["fseq"] = n
            hit = True
    return hit


def remote_label(u):
    """Treffer der Adressbuch-Suche: fertiger Text "Name · host" (bei gleichen Namen mit Zusatz vom Server)"""
    u = u if isinstance(u, dict) else {}
    return str(u.get("label") or ((u.get("name") or "?") + (" · " + u["host"] if u.get("host") else "")))


def _host_of(handle):
    h = handle if isinstance(handle, str) else ""
    return h.split("@", 1)[1] if "@" in h else ""


def sys_who(x, my_handle, acc=False):
    """Person in einer Systemzeile (2.3): Name mit Herkunft "(host)", wenn sie auf einem anderen Server ist; ich selbst
    als "dich" (acc=True, "… hat dich hinzugefuegt")"""
    if not isinstance(x, dict):
        return ""
    if acc and x.get("handle") and x.get("handle") == my_handle:
        return pgettext("object", "you")
    mine = _host_of(my_handle)
    host = _host_of(x.get("handle")) or str(x.get("host") or "")    # Herkunft aus dem Handle (nicht aus freiem Text)
    return str(x.get("name") or "?") + (f" ({host})" if host and host != mine else "")


def sys_text(k, my_handle):
    """Text einer Systemzeile (kind 'sys', Klartext-Metadaten vom Heim, docs/APP-API-FED.md 9): KI an/aus, Mitglieder
    hinzugefuegt/entfernt/verlassen (Herkunft immer), Seiten-Chat jetzt ueber Servergrenzen"""
    k = k if isinstance(k, dict) else {}
    typ = k.get("type")
    if typ == "ai":
        who = _("You") if k.get("by") and k.get("by") == my_handle else str(k.get("name") or "?")
        return (_("{name} turned on the AI in this chat.") if k.get("on") else _("{name} turned off the AI in this chat.")).format(name=who)
    if typ == "fed":
        t = _("From now on with people on other Saga servers (end-to-end encrypted).")
        return t + (" " + _("The AI is now off here.") if k.get("ai_off") else "")
    if typ == "crypto":                                   # (2.5) Umstellung auf Stufe 3 (ohne Namen)
        t = _("This chat is now bound to the stable Saga addresses (new encryption level).")
        return t + (" " + _("Please compare the safety numbers again – they're shown differently now.") if k.get("verify") else "")
    if typ == "admin":                                    # (2.5, Gruppeninfo) Admin vergeben/entzogen
        return admin_sys_text(k, my_handle)
    if typ == "perm":                                     # (2.5, groupinfo2) Gruppenrechte geaendert
        from .chatstd import perm_sys_text
        return perm_sys_text(k, my_handle)
    if typ == "members":
        by = k.get("by") if isinstance(k.get("by"), dict) else None
        added = [x for x in k.get("added") or [] if isinstance(x, dict)]
        removed = [x for x in k.get("removed") or [] if isinstance(x, dict)]
        me_by = bool(by and by.get("handle") and by.get("handle") == my_handle)
        by_name = sys_who(by, my_handle) if by and not me_by else ""
        out = []
        if added:
            names = ", ".join(sys_who(x, my_handle, acc=bool(by)) for x in added)
            out.append(_("You added {names}.").format(names=names) if me_by else
                       _("{by} added {names}.").format(by=by_name, names=names) if by else
                       _("{names} joined.").format(names=names))
        if removed:
            plain = ", ".join(sys_who(x, my_handle) for x in removed)
            left = by is not None and len(removed) == 1 and removed[0].get("handle") and removed[0].get("handle") == by.get("handle")
            if k.get("reason") == "disconnected":
                out.append(_("{names} is no longer here – the connection to that Saga server was removed.").format(names=plain))
            elif k.get("reason") == "gone":
                out.append(_("{names} is no longer here (account deleted).").format(names=plain))
            elif left:
                out.append(_("You left the group.") if me_by else _("{names} left the group.").format(names=sys_who(removed[0], my_handle)))
            elif me_by:
                out.append(_("You removed {names}.").format(names=", ".join(sys_who(x, my_handle, acc=True) for x in removed)))
            elif by:
                out.append(_("{by} removed {names}.").format(by=by_name, names=", ".join(sys_who(x, my_handle, acc=True) for x in removed)))
            else:
                out.append(_("{names} is no longer here.").format(names=plain))
        return " ".join(out) or _("Notice")
    return _("Notice")


def admin_sys_text(k, my_handle):
    """Systemzeile {type:'admin', target, on, by} (wie Web sysText): "{by} hat {name} zum Admin gemacht." bzw. "... die
    Admin-Rolle entzogen."; by == target: "... ist jetzt Admin." / "... ist kein Admin mehr."; ohne by ohne Urheber"""
    tg = k.get("target") if isinstance(k.get("target"), dict) else None
    by = k.get("by") if isinstance(k.get("by"), dict) else None
    on = bool(k.get("on"))
    me_by = bool(by and by.get("handle") and by.get("handle") == my_handle)
    if by and tg and by.get("handle") and by.get("handle") == tg.get("handle"):
        if me_by:
            return _("You are now an admin.") if on else _("You are no longer an admin.")
        name = sys_who(by, my_handle)
        return (_("{name} is now an admin.") if on else _("{name} is no longer an admin.")).format(name=name)
    if not tg:
        return _("Notice")
    if me_by:
        return (_("You made {name} an admin.") if on else _("You removed {name} as admin.")).format(
            name=sys_who(tg, my_handle, acc=True))
    if by:
        return (_("{by} made {name} an admin.") if on else _("{by} removed {name} as admin.")).format(
            by=sys_who(by, my_handle), name=sys_who(tg, my_handle, acc=True))
    return (_("{name} is now an admin.") if on else _("{name} is no longer an admin.")).format(name=sys_who(tg, my_handle))


# --- Gruppeninfo (2.5, chatadm1) und Kontakte (2.5, contacts1) - docs/APP-API-CHAT.md 6 und 7 ---------------------------
def server_has(feature):
    """Server meldet die Faehigkeit in /api/version -> features (aeltere Server: nie)"""
    from .store import store
    return store.has(feature)


def gi_rights(c):
    """Rechte in der Gruppeninfo -> {manage, admin, rename}. Nur freie Gruppen; Server ohne can_*-Felder (vor chatadm1):
    manage = ich bin Admin, admin = nie, rename = jedes Mitglied (wie bisher)"""
    c = c if isinstance(c, dict) else {}
    if c.get("kind") != "free":
        return {"manage": False, "admin": False, "rename": False}
    old_admin = c.get("role") == "admin"
    manage = c.get("can_manage") if isinstance(c.get("can_manage"), bool) else old_admin
    admin = c.get("can_admin") is True
    rename = c.get("can_rename") if isinstance(c.get("can_rename"), bool) else True
    return {"manage": bool(manage), "admin": bool(admin and manage), "rename": bool(rename)}


def gi_mine(c, m):
    return bool(isinstance(m, dict) and (m.get("me") or (m.get("handle") and m.get("handle") == (c or {}).get("my_handle"))))


def gi_handle(m):
    """Handle eines Mitglieds '~x@host' bzw. '~x' (ref bei Chats v1) - nie der Anmeldename"""
    m = m if isinstance(m, dict) else {}
    h = m.get("handle") if isinstance(m.get("handle"), str) else ""
    if not h and isinstance(m.get("ref"), str) and m["ref"].startswith("~"):
        h = m["ref"]
    return h[1:] if h.startswith("@") else h


def gi_members(c):
    """Mitglieder sortiert: ich zuerst, dann Admins, dann nach Name"""
    c = c if isinstance(c, dict) else {}
    ms = [m for m in c.get("members") or [] if isinstance(m, dict)]
    return sorted(ms, key=lambda m: (not gi_mine(c, m), not m.get("admin"), str(m.get("name") or "").lower()))


def gi_sub(c, m):
    """Unterzeile eines Mitglieds: Handle (eigener Server ohne '@host'), bei Personen anderer Server "auf host · ~x";
    sonst sub vom Server. Nie der Anmeldename anderer"""
    mine_host = _host_of((c or {}).get("my_handle"))
    hh = gi_handle(m)
    sub = (hh.split("@", 1)[0] if "@" in hh and hh.split("@", 1)[1] == mine_host else hh) if hh else str(m.get("sub") or "")
    host = m.get("host")
    if m.get("handle") and host and host != mine_host and is_remote(c):
        sub = _("on {host}").format(host=host) + (" · " + hh.split("@", 1)[0] if hh else "")
    return sub


def gi_actions(c, m):
    """Menue je Mitglied -> Liste der Aktionen: 'admin_on' | 'admin_off' | 'remove' (ohne Sicherheitsnummer)"""
    r = gi_rights(c)
    out = []
    mine = gi_mine(c, m)
    if r["admin"] and (not mine or m.get("admin")):
        out.append("admin_off" if m.get("admin") else "admin_on")
    if r["manage"] and not mine and m.get("username"):
        out.append("remove")
    return out


def contact_item(k):
    """Eintrag von GET /api/chat/contacts -> Zeile {ref, name, sub, avatar, remote, host, gone} (wie Web contactItem)"""
    k = k if isinstance(k, dict) else {}
    remote = bool(k.get("remote"))
    host = k.get("host") or k.get("sub") or ""
    if k.get("gone"):
        sub = _("Server {host} not connected").format(host=host) if remote else _("Account no longer active")
    elif remote:
        sub = _("Person on {host}").format(host=host)
    else:
        sub = " · ".join(x for x in (str(k.get("sub") or ""), "" if k.get("ready", True) else _("hasn't set up chats yet")) if x)
    return {"ref": k.get("ref"), "name": str(k.get("name") or "?"), "sub": sub, "avatar": k.get("avatar"), "remote": remote,
            "host": host if remote else None, "gone": bool(k.get("gone")), "last_at": k.get("last_at") or 0,
            "contact_id": contact_id_of(k)}


def contact_id_of(k):
    """(2.6, contacts2) Eintrag im Adressbuch (GET /api/chat/contacts bzw. Kontakt-Treffer von people) -> int oder None"""
    v = (k or {}).get("contact_id") if isinstance(k, dict) else None
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else None


def contacts_sorted(lst):
    """gueltige Kontakte, zuletzt zuerst (der Server sortiert schon so - zur Sicherheit stabil nachsortiert)"""
    ks = [k for k in lst or [] if isinstance(k, dict) and isinstance(k.get("ref"), str) and k["ref"]]
    return sorted(ks, key=lambda k: -(k.get("last_at") or 0) if isinstance(k.get("last_at"), (int, float)) else 0)


def contact_keep_for(c):
    """Filter fuer "Mitglied hinzufuegen": nicht schon dabei, fremde nur in Chats im Format v2/v3 (wie Web)"""
    mem = [m for m in (c or {}).get("members") or [] if isinstance(m, dict)]

    def keep(k):
        ref = k.get("ref")
        if any(ref in (m.get("ref"), m.get("handle"), m.get("username")) for m in mem):
            return False
        return not k.get("remote") or is_fed(c)
    return keep


def chat_home_hint(c):
    """Gruppe/Seiten-Chat ueber Servergrenzen (2.3): wo der Chat liegt (Heim) - "" fuer andere Chats"""
    if not is_remote(c) or (c or {}).get("kind") == "dm":
        return ""
    if c.get("home_self"):
        return _("This chat is on this server; people on other Saga servers take part through their server.")
    return _("This chat is on {host}. Members are changed there (through this server).").format(host=c.get("home") or "?")


def fmt_recovery(rk):
    n = C.norm_recovery(rk) or ""
    return "-".join(n[i:i + 4] for i in range(0, len(n), 4))


def recovery_lines(rk):
    """Anzeige: zwei Zeilen zu je 4 Gruppen - nie mitten in einer Gruppe umbrechen"""
    g = fmt_recovery(rk).split("-")
    return "-".join(g[:4]) + ("\n" + "-".join(g[4:]) if len(g) > 4 else "")


class ChatError(Exception):
    """Fehler mit fertigem Text fuer die Oberflaeche"""

    def __init__(self, msg, code=None, data=None):
        super().__init__(msg)
        self.code, self.data = code, data


class SafetyChanged(ChatError):
    def __init__(self, uid, name):
        super().__init__(_("{name}'s safety number has changed – check it first or choose “Got it”.").format(name=name))
        self.uid, self.name = uid, name


class FedNotDelivered(ChatError):
    """v2: das Heim des Chats hat die Nachricht abgewiesen (409 mit Text, z. B. gesperrt)"""


# --- Schluessel im Schluesselbund ---------------------------------------------------------------------------------
_SCHEMA = None
_mem = {}                       # ohne Schluesselbund: nur im Speicher
_klock = threading.Lock()


_kr = {"ok": None}              # Secret Service erreichbar? None = noch nicht geprueft, False = Schluessel nur im Speicher


def _secret():
    """libsecret, wenn der Schluesselbund-Dienst wirklich erreichbar ist (nicht nur die Typelib da ist), sonst None
    (Schluessel nur im Speicher, wie ohne Schluesselbund). Die erste Pruefung ist ein D-Bus-Aufruf - nur im Hintergrund."""
    global _SCHEMA
    if not config.Secret or _kr["ok"] is False:
        return None
    S = config.Secret
    if _SCHEMA is None:
        _SCHEMA = S.Schema.new(APP_ID + ".Chat", S.SchemaFlags.NONE,
                               {"server": S.SchemaAttributeType.STRING, "uid": S.SchemaAttributeType.STRING})
    if _kr["ok"] is None:
        try:
            S.password_lookup_sync(_SCHEMA, {"server": "-", "uid": "-"}, None)
            _kr["ok"] = True
        except GLib.Error:
            _kr["ok"] = False                             # kein Dienst (Fenstermanager ohne Schluesselbund ...)
            return None
    return S


def keys_persistent():
    """Bleiben die Chat-Schluessel ueber einen Neustart? Nein ohne Typelib und wenn der Dienst nicht erreichbar war
    bzw. das Speichern scheiterte (BUG-028) - dann zeigt die Oberflaeche den Schluesselbund-Hinweis."""
    return bool(config.Secret) and _kr["ok"] is not False


def _kattrs(server, uid):
    return {"server": config.origin(server) or server, "uid": uid}


def load_keys(server, uid):
    """-> {device:{id, enc_pk, enc_sk, sign_pk, sign_sk}, ident_pk, ident_sk, backup_pk, backup_sk} (Bytes) oder None"""
    raw = None
    S = _secret()
    if S is not None:
        try:
            raw = S.password_lookup_sync(_SCHEMA, _kattrs(server, uid), None)
        except GLib.Error:
            raw = None
    if not raw:
        with _klock:
            raw = _mem.get((config.origin(server), uid))
    if not raw:
        return None
    try:
        d = json.loads(raw)
        dv = d["device"]
        out = {"device": {"id": dv["id"], "enc_pk": C.unb64(dv["enc_pk"], 32), "enc_sk": C.unb64(dv["enc_sk"], 32),
                          "sign_pk": C.unb64(dv["sign_pk"], 32), "sign_sk": C.unb64(dv["sign_sk"], 64)}}
        out.update(C.parse_plain(json.dumps({"ident_sk": d["ident_sk"], "backup_sk": d["backup_sk"]})))
        return out
    except (ValueError, KeyError, TypeError, C.CryptoError):
        return None


def save_keys(server, uid, k):
    dv = k["device"]
    raw = json.dumps({"v": 1, "device": {"id": dv["id"], "enc_pk": C.b64(dv["enc_pk"]), "enc_sk": C.b64(dv["enc_sk"]),
                                         "sign_pk": C.b64(dv["sign_pk"]), "sign_sk": C.b64(dv["sign_sk"])},
                      "ident_sk": C.b64(k["ident_sk"]), "backup_sk": C.b64(k["backup_sk"])})
    S = _secret()
    if S is not None:
        try:
            if S.password_store_sync(_SCHEMA, _kattrs(server, uid), S.COLLECTION_DEFAULT, _("Saga – chat keys of this device"), raw, None):
                return True
        except GLib.Error:
            pass
        # Nicht abbrechen: der Server kennt Identitaet bzw. Geraet schon - ohne Schluessel waeren sie verloren (BUG-028).
        # Wie ohne Schluesselbund: im Speicher behalten, die Oberflaeche zeigt den Hinweis (keys_persistent()).
        _kr["ok"] = False
    with _klock:
        _mem[(config.origin(server), uid)] = raw
    return False


def delete_keys(server, uid):
    S = _secret()
    if S is not None:
        try:
            S.password_clear_sync(_SCHEMA, _kattrs(server, uid), None)
        except GLib.Error:
            pass
    with _klock:
        _mem.pop((config.origin(server), uid), None)


# --- Vertrauen (TOFU) ---------------------------------------------------------------------------------------------
TRUST_FILE = os.path.join(config.DATA_DIR, "chat-trust.json")
_tlock = threading.Lock()


def _trust_all():
    try:
        with open(TRUST_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _tkey(me):
    return f"{config.origin(config.settings.server)}|{me}"


def trust_get(me, uid):
    with _tlock:
        return dict((_trust_all().get(_tkey(me)) or {}).get(uid) or {})


def trust_set(me, uid, **kw):
    with _tlock:
        d = _trust_all()
        mine = d.setdefault(_tkey(me), {})
        e = mine.setdefault(uid, {})
        e.update(kw)
        try:
            config.atomic_write(TRUST_FILE, json.dumps(d))
        except OSError:
            pass
        return dict(e)


def trust_check(me, uid, ident_pub):
    """Identitaetsschluessel eines Gegenuebers pruefen/merken -> 'new' | 'same' | 'changed' (noch nicht bestaetigt)"""
    if not ident_pub or uid == me:
        return "same"
    t = trust_get(me, uid)
    if not t.get("ident_pub"):
        trust_set(me, uid, ident_pub=ident_pub, verified=False)
        return "new"
    if t["ident_pub"] == ident_pub:
        return "same"
    if t.get("pending") != ident_pub:
        trust_set(me, uid, pending=ident_pub)
    return "changed"


def trust_accept(me, uid):
    """"Verstanden": neuen Schluessel uebernehmen (nicht mehr ueberprueft)"""
    t = trust_get(me, uid)
    if t.get("pending"):
        trust_set(me, uid, ident_pub=t["pending"], pending=None, verified=False)


def trust_verified(me, uid, ident_pub):
    trust_set(me, uid, ident_pub=ident_pub, pending=None, verified=True)


# --- Vertrauen v2 (Chats ueber Servergrenzen): je Handle {ident, verified, changed?, old?, dver} ------------------------
TRUST2_FILE = os.path.join(config.DATA_DIR, "chat-trust2.json")


def _trust2_all():
    try:
        with open(TRUST2_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def trust2_get(me, handle):
    with _tlock:
        e = (_trust2_all().get(_tkey(me)) or {}).get(handle)
        return dict(e) if isinstance(e, dict) else None


def trust2_set(me, handle, entry):
    with _tlock:
        d = _trust2_all()
        d.setdefault(_tkey(me), {})[handle] = dict(entry)
        try:
            config.atomic_write(TRUST2_FILE, json.dumps(d))
        except OSError:
            pass


# --- Vertrauens-Uebernahme v1 -> v2 (2.5, Stufe 3) ---------------------------------------------------------------------
# In Chats v1 liefert ein 2.5-Server Clients der Stufe 3 members[].handle. Die App merkt sich Handle -> Benutzername
# (chat-h2u.json, nicht geheim) - nach der Umstellung stehen dort nur noch Handles. Beim ersten Kontakt per Handle (noch kein
# trust2-Eintrag) wird das v1-Vertrauen trust:<benutzer> uebernommen, aber NUR bei gleichem Identitaetsschluessel
# (chatcrypto.tofu_migrate): ein Server, der eine falsche Zuordnung unterschiebt, scheitert am Vergleich.
H2U_FILE = os.path.join(config.DATA_DIR, "chat-h2u.json")


def _h2u_all():
    try:
        with open(H2U_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def h2u_get(me, handle):
    with _tlock:
        u = (_h2u_all().get(_tkey(me)) or {}).get(handle)
        return u if isinstance(u, str) and u else None


def h2u_note(me, chats):
    """Handle -> Benutzername aus Chats v1 (nicht Stufe 3, nicht ueber Servergrenzen) merken. -> Anzahl neuer Eintraege"""
    add = {}
    for c in chats or []:
        if not isinstance(c, dict) or is_fed(c):
            continue
        for m in c.get("members") or []:
            if not isinstance(m, dict) or m.get("me"):
                continue
            h, u = m.get("handle"), m.get("username")
            if isinstance(h, str) and isinstance(u, str) and u and u != h and not u.startswith("~") \
                    and re.fullmatch(C.HANDLE_RX, h) and u != me:
                add[h] = u
    if not add:
        return 0
    with _tlock:
        d = _h2u_all()
        mine = d.setdefault(_tkey(me), {})
        new = {h: u for h, u in add.items() if mine.get(h) != u}
        if not new:
            return 0
        mine.update(new)
        try:
            config.atomic_write(H2U_FILE, json.dumps(d))
        except OSError:
            pass
        return len(new)


def trust_v1_entry(me, uid):
    """v1-Vertrauen im Format der Vektoren ({ident, verified, changed?, old?}) oder None. Ein noch nicht bestaetigter
    Wechsel (pending) zaehlt als geaendert: neuer Schluessel = ident, alter = old."""
    if not uid:
        return None
    t = trust_get(me, uid)
    if not t.get("ident_pub"):
        return None
    if t.get("pending"):
        return {"ident": t["pending"], "verified": False, "changed": True, "old": t["ident_pub"]}
    return {"ident": t["ident_pub"], "verified": bool(t.get("verified")), "changed": False}


def tofu_for(me, handle, ident, ver):
    """TOFU je Handle mit Uebernahme aus v1 -> (ergebnis, eintrag | None, bisheriger Eintrag)"""
    st = trust2_get(me, handle)
    if st is None:
        v1 = trust_v1_entry(me, h2u_get(me, handle))
        if v1 is not None:
            res, store = C.tofu_migrate(v1, ident, ver)
            if store is not None:
                store["migrated"] = True              # Hinweis "Neue Darstellung, gleicher Schluessel" (Sicherheitsnummer)
            return res, store, None
    res, store = C.tofu_v2(st, ident, ver)
    return res, store, st


# --- Zustand -----------------------------------------------------------------------------------------------------
class ChatState(GObject.Object):
    """status: 'unknown' | 'off' (Server ohne Chats/abgeschaltet) | 'nocrypto' (PyNaCl fehlt) | 'setup' (noch nicht
    eingerichtet) | 'device' (eingerichtet, aber dieses Geraet hat keine Schluessel) | 'ready'"""
    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),              # Status, Liste, Ungelesen
        "messages": (GObject.SignalFlags.RUN_FIRST, None, (int,)),          # Nachrichten eines Chats geaendert
        "chat-changed": (GObject.SignalFlags.RUN_FIRST, None, (int,)),      # Details eines Chats (Mitglieder, Name ...)
        "typing": (GObject.SignalFlags.RUN_FIRST, None, (int,)),
        "link-request": (GObject.SignalFlags.RUN_FIRST, None, (object,)),   # anderes Geraet moechte Schluessel
        "link-done": (GObject.SignalFlags.RUN_FIRST, None, (str,)),         # Kopplung (dieses neue Geraet): approved|expired|gone
        "ai-pending": (GObject.SignalFlags.RUN_FIRST, None, (int,)),        # KI-Antwort in einem Chat laeuft/geaendert/fertig
        # Chat geloescht/geleert (2.1): (chat, wie, Name) - wie: "removed" (fuer alle weg) | "hidden" (Direkt-Chat fuer mich
        # geloescht) | "cleared" (Verlauf geleert, Chat bleibt); Name: wer es getan hat ("" = ich bzw. unbekannt)
        "chat-gone": (GObject.SignalFlags.RUN_FIRST, None, (int, str, str)),
        "receipts": (GObject.SignalFlags.RUN_FIRST, None, (int,)),          # (2.4) Gelesen-Bestaetigungen eines Chats
        "contacts": (GObject.SignalFlags.RUN_FIRST, None, ()),              # (2.5) Kontakte geaendert (anderes Geraet)
        "reactions": (GObject.SignalFlags.RUN_FIRST, None, (int,)),         # (2.5) Reaktionen in einem Chat geaendert
        "presence": (GObject.SignalFlags.RUN_FIRST, None, ()),              # (2.4) Online-Status geaendert
        "blocks": (GObject.SignalFlags.RUN_FIRST, None, ()),                # (2.5) Sperrliste geaendert
        "group-avatar": (GObject.SignalFlags.RUN_FIRST, None, (int,)),      # (2.5) Gruppenbild eines Chats geladen
    }

    def __init__(self):
        super().__init__()
        self._pres_src = {}        # (2.4) sichtbare Ansichten -> fn() -> [Benutzername] (Abo des Online-Status)
        self._pres_timer = 0
        self._pres_retry = 0
        self._rc_timer = {}
        self.clear()
        self._list_soon = Debounce(400, self.load_chats)
        self._pres_soon = Debounce(400, self.presence_sync)

    def clear(self):
        self.status = "unknown"
        self.me = None
        # Zaehler laufen ueber clear() hinweg weiter (Bugs-DB 3411): ein auf 0 zurueckgesetzter Zaehler koennte mit dem Stand einer
        # alten Abfrage zusammenfallen
        self._privacy_gen = getattr(self, "_privacy_gen", 0)  # zaehlt lokale Aenderungen des Datenschutz-Stands (Bugs-DB 3400)
        self._epoch = getattr(self, "_epoch", 0) + 1      # neue Sitzung/neues Konto: Antworten aus der alten sind veraltet (Bugs-DB 3411)
        self.keys = None
        self.chats = []
        self._chats_at = 0.0       # letzte geladene Chat-Liste (monotonic)
        self.unread = 0
        self.cache = {}            # chat-id -> {"msgs": [...], "more", "last_seq", "loaded", "rc": recipients}
        self.fed_confirmed = set()  # (2.3) eigene Nachrichten, die das Heim schon bei POST bestaetigt hat
        self.fed_fseq = {}          # (2.4) id -> fseq eigener Nachrichten aus der POST-Antwort (Gelesen-Haken)
        self.typing = {}           # chat-id -> {uid: (name, bis)}
        self.notes = {}            # Seiten-Titel fuer [[note:ID]]: id -> {title, icon} | None (kein Zugriff)
        self.open_chat = None      # gerade angezeigter Chat (Gelesen-Markierung, keine Zaehler-Erhoehung)
        self.limits = {}
        self.link_wait = None      # neues Geraet: {"id", "device", "code", "expires"}
        self.server = config.settings.server
        self._seen_links = set()
        for p in list((getattr(self, "ai_pending", None) or {}).values()):
            if p.get("stream"):
                p["stream"].cancel()
        self.ai_pending = {}       # chat-id -> {"text", "stream", "q_msg"}: laufende Frage an die KI (2.1)
        self.my_handle = None      # eigener foederierter Handle (2.3), sobald bekannt
        self.fk = {}               # Handle -> {"keys": gepruefte Schluessel | None, "trust", "stale", "stored"} (2.3)
        self.requests = 0          # Nachrichtenanfragen (2.3)
        self.hidden_count = 0      # (2.5, chathide1) ausgeblendete Gruppen-/Seiten-Chats
        # (2.4) Gelesen-Bestaetigungen und Online-Status
        self.rcpts = {}            # chat-id -> {von: {"n", "id", "ts"}} (geprueft, je Person das groesste n)
        self.rc_sent = {}          # chat-id -> zuletzt bestaetigte Position
        self.rc_at = {}            # chat-id -> monotonic der letzten gesendeten Bestaetigung
        for src in list(self._rc_timer.values()):
            GLib.source_remove(src)
        self._rc_timer = {}
        self.pres = {}             # Benutzername/Prinzipal -> {"online", "last"}
        self.ustat = {}            # (2.6, userstatus1) Benutzername/Prinzipal -> eigener Status {s, until?, text?}
        self._ustat_at = {}        # Benutzername -> monotonic des letzten chat.status (gewinnt gegen aeltere Abo-Antworten)
        self._pres_users = []      # gerade abonniert
        self._pres_at = 0.0
        self._pres_run = False
        self._pres_again = False
        self._pres_miss = 0
        self._pres_stop()

    # --- Grundlagen ---------------------------------------------------------------------------------------------
    @property
    def uid(self):
        return (self.me or {}).get("uid") or config.account()

    @property
    def ready(self):
        return self.status == "ready" and self.keys is not None

    @property
    def device_id(self):
        return self.keys["device"]["id"] if self.keys else ""

    AVAILABLE_STATES = ("setup", "device", "ready", "nocrypto")

    def _remember_available(self, srv):
        """Merken, ob dieser Server Chats hat - offline (Status noch unbekannt) bleibt "Chats" dann in der Seitenleiste
        (BUG-113)"""
        o = config.origin(srv) or srv
        seen = [x for x in config.settings.get("chat_servers") or [] if isinstance(x, str)]
        if self.status in self.AVAILABLE_STATES and o not in seen:
            config.settings.set("chat_servers", seen + [o])
        elif self.status == "off" and o in seen:
            config.settings.set("chat_servers", [x for x in seen if x != o])

    @property
    def shown(self):
        """"Chats" anzeigen: Status bekannt und Chats moeglich, oder noch unbekannt (offline) und frueher verfuegbar"""
        if self.status in self.AVAILABLE_STATES:
            return True
        srv = config.settings.server
        return self.status == "unknown" and bool(srv) and (config.origin(srv) or srv) in (config.settings.get("chat_servers") or [])

    def reset(self):
        """anderer Server / abgemeldet"""
        self.clear()
        chatmedia.clear()
        chatvideo.clear()
        self.emit("changed")

    def refresh(self, done=None):
        """GET /api/chat/me -> Status (und lokale Schluessel pruefen)"""
        if not C.AVAILABLE:
            self.status = "nocrypto"
            self.emit("changed")
            return
        srv = config.settings.server
        epoch = self._epoch                               # Sitzung beim Start (3411): Abmelden/Anmelden auf demselben Server aendert sie
        gen = self._privacy_gen                           # Stand beim Start: aendert er sich unterwegs, ist "privacy" der Antwort veraltet

        def work():
            _secret()                                     # Schluesselbund-Dienst pruefen (D-Bus, nur im Hintergrund)
            uid = config.account(srv)
            keys = load_keys(srv, uid) if uid else None
            q = f"?device={keys['device']['id']}" if keys else ""
            me = client.get("api/chat/me" + q)
            uid2 = (me or {}).get("uid")
            if uid2 and uid2 != uid:
                keys = load_keys(srv, uid2)
            return me, keys

        def fin(r):
            me, keys = r
            if srv != config.settings.server or epoch != self._epoch:
                return
            self.server = srv
            keep = self.me.get("privacy") if gen != self._privacy_gen and isinstance(self.me, dict) else None
            self.me = me if isinstance(me, dict) else {}
            if keep is not None:                          # eigene Aenderung / Live-Ereignis kam waehrend des Abrufs: neuer als die Antwort
                self.me["privacy"] = keep
            self.limits = self.me.get("limits") or {}
            ident = self.me.get("identity")
            mine = {d["id"]: d for d in self.me.get("devices") or [] if isinstance(d, dict) and d.get("id")}
            if not self.me.get("enabled", True):
                self.status = "off"
            elif not ident:
                self.status = "setup"
                self.keys = None
            elif keys and keys["ident_pk"] == C.unb64(ident.get("ident_pub") or "", None) \
                    and keys["device"]["id"] in mine and not mine[keys["device"]["id"]].get("revoked"):
                self.keys = keys
                self.status = "ready"
            else:
                if keys:                                  # entfernt oder neu begonnen: alte Schluessel weg
                    delete_keys(srv, self.uid)
                self.keys = None
                self.status = "device"
            self._remember_available(srv)
            self.emit("changed")
            if self.status == "ready":
                self.load_chats()
                self._pres_soon()                         # (2.4) Online-Status der sichtbaren Personen (Server kann es?)
                if self.me.get("links"):
                    self.check_links()
                self.fed_certs_soon()
                from .calls import calls
                calls.report_caps()                       # (2.4) Gruppenanrufe: "multi" fuer dieses Geraet (N5)
            if done:
                done()

        def err(e):
            if isinstance(e, APIError) and e.code == 404:
                self.status = "off"
                self.emit("changed")
            if done:
                done()
        bg(work, done=fin, error=err)

    # --- Einrichtung ---------------------------------------------------------------------------------------------
    def setup(self, rk, password=None, reset=False, code=None):
        """Hintergrund: neue Identitaet + dieses Geraet anmelden (reset = neu beginnen; Bestaetigung mit Passwort oder -
        Server ab 2.1 - mit dem 6-stelligen Code der Authenticator-App). -> Schluessel"""
        uid = self.uid
        ident, dev = C.identity(), C.device()
        body = {"ident_pub": C.b64(ident["ident_pk"]), "backup_pub": C.b64(ident["backup_pk"]),
                "backup_sig": C.b64(C.sign(C.backup_msg(uid, ident["backup_pk"]), ident["ident_sk"])),
                "bundle": C.seal_bundle(uid, rk, ident),
                "device": C.device_api(uid, ident["ident_sk"], dev, config.device_name())}
        if reset:
            body["reset"] = True
            if password:
                body["password"] = password
            elif code:
                body["code"] = code
        try:
            client.json("PUT", "api/chat/identity", body)
        except APIError as e:
            raise ChatError(str(e), e.code, e.data) from e
        k = dict(ident, device=dev)
        save_keys(config.settings.server, uid, k)
        return k

    def adopt_keys(self, k):
        """Haupt-Thread: Schluessel uebernommen -> bereit"""
        self.keys = k
        self.status = "ready"
        old, self.cache = list(self.cache), {}
        self.emit("changed")
        for cid in old:                                   # offene Unterhaltungen neu zeichnen: keine alten, mit den
            self.emit("messages", cid)                    # vorigen Schluesseln entschluesselten Nachrichten (BUG-116)
        if self.open_chat in old:
            self.load_messages(self.open_chat)            # mit den neuen Schluesseln (aeltere: nicht entschluesselbar)
        self.refresh()

    def unlock(self, rk):
        """Hintergrund: Wiederherstellungsschluessel -> Buendel oeffnen, dieses Geraet selbst signiert anmelden"""
        uid = self.uid
        ident = (self.me or {}).get("identity") or {}
        if not C.norm_recovery(rk):
            raise ChatError(_("A recovery key has 32 characters (A–Z, 2–7)."))
        try:
            k = C.open_bundle(uid, rk, ident.get("bundle"))
        except C.CryptoError as e:
            if e.args and e.args[0] in ("kdf", "bundle"):           # Buendel ausserhalb der Grenzen bzw. kaputt
                raise ChatError(_("Unknown key format.")) from e
            raise ChatError(_("This key doesn't match.")) from e
        if C.b64(k["ident_pk"]) != ident.get("ident_pub"):
            raise ChatError(_("This key doesn't match."))
        dev = C.device()
        try:
            client.json("POST", "api/chat/devices", C.device_api(uid, k["ident_sk"], dev, config.device_name()))
        except APIError as e:
            raise ChatError(str(e), e.code) from e
        k["device"] = dev
        save_keys(config.settings.server, uid, k)
        return k

    def link_start(self):
        """Hintergrund: neues Geraet bittet ein vorhandenes um die Schluessel -> {id, code, expires}"""
        uid = self.uid
        dev = C.device()
        try:
            j = client.json("POST", "api/chat/link", {"id": dev["id"], "name": config.device_name(), "enc_pub": C.b64(dev["enc_pk"]),
                                                      "sign_pub": C.b64(dev["sign_pk"])})
        except APIError as e:
            raise ChatError(str(e), e.code) from e
        return {"id": j["id"], "device": dev, "code": C.link_code(uid, dev["id"], dev["enc_pk"], dev["sign_pk"]),
                "expires": j.get("expires")}

    def link_poll(self, lw):
        """Hintergrund: Stand der Kopplung -> ('pending'|'expired'|'gone', None) oder ('approved', Schluessel)"""
        j = client.get(f"api/chat/link/{urllib.parse.quote(lw['id'])}")
        st = (j or {}).get("state") or "gone"
        if st != "approved":
            return st, None
        dev = lw["device"]
        try:
            plain = C.unseal(j.get("sealed"), dev["enc_pk"], dev["enc_sk"]).decode()
            k = C.parse_plain(plain)
        except (C.CryptoError, UnicodeDecodeError) as e:
            raise ChatError(_("The transferred keys don't match your account.")) from e
        ident = (self.me or {}).get("identity") or {}
        if C.b64(k["ident_pk"]) != ident.get("ident_pub"):
            raise ChatError(_("The transferred keys don't match your account."))
        k["device"] = dev
        save_keys(config.settings.server, self.uid, k)
        return "approved", k

    def link_cancel(self, lw):
        if lw:
            bg(client.request, "DELETE", f"api/chat/link/{urllib.parse.quote(lw['id'])}", error=lambda e: None)

    # --- vorhandenes Geraet: Kopplungsanfragen ------------------------------------------------------------------
    def check_links(self):
        if not self.ready:
            return

        def fin(j):
            for ln in (j or {}).get("links") or []:
                if isinstance(ln, dict) and ln.get("id") not in self._seen_links:
                    self._seen_links.add(ln["id"])
                    self.emit("link-request", ln)
        bg(client.get, "api/chat/link", done=fin, error=lambda e: None)

    def link_code_for(self, ln):
        try:
            return C.link_code(self.uid, ln["device_id"], C.unb64(ln["enc_pub"], 32), C.unb64(ln["sign_pub"], 32))
        except (C.CryptoError, KeyError, TypeError):
            return None

    def link_approve(self, ln):
        """Hintergrund: Zertifikat fuer das neue Geraet + Buendel versiegelt an dessen Schluessel"""
        k = self.keys
        dev = {"id": ln["device_id"], "enc_pk": C.unb64(ln["enc_pub"], 32), "sign_pk": C.unb64(ln["sign_pub"], 32)}
        body = {"sig": C.device_cert(self.uid, k["ident_sk"], dev),
                "sealed": C.seal(C.bundle_plain(k["ident_sk"], k["backup_sk"]).encode(), dev["enc_pk"])}
        client.json("POST", f"api/chat/link/{urllib.parse.quote(ln['id'])}", body)

    LINK_AGAIN_S = 60

    def link_later(self, ln):
        """Kopplungsanfrage ohne Entscheidung geschlossen: nicht als gesehen merken, spaeter erneut fragen"""
        self._seen_links.discard(ln.get("id"))

        def again():
            if self.ready:
                self.check_links()
            return False
        GLib.timeout_add_seconds(self.LINK_AGAIN_S, again)

    def link_decline(self, ln):
        bg(client.request, "DELETE", f"api/chat/link/{urllib.parse.quote(ln['id'])}", error=lambda e: None)

    # --- Geraete und Wiederherstellungsschluessel ----------------------------------------------------------------
    def new_recovery(self, rk):
        """Hintergrund: neues Buendel mit neuem Schluessel (Schluessel und Nachrichten bleiben gleich)"""
        k = self.keys
        bundle = C.seal_bundle(self.uid, rk, k)
        client.json("PUT", "api/chat/bundle", {"bundle": bundle, "sig": C.bundle_update_sig(self.uid, bundle, k["ident_sk"])})

    def remove_device(self, did, done=None, error=None):
        def fin(_r):
            if did == self.device_id:
                self.forget_local()
            else:
                self.refresh()
            if done:
                done()
        bg(client.request, "DELETE", f"api/chat/devices/{urllib.parse.quote(did)}", done=fin, error=error)

    def forget_local(self):
        from . import chatdrafts
        delete_keys(config.settings.server, self.uid)
        chatdrafts.clear_account()                        # (2.5) Entwuerfe gehoeren zu den Schluesseln dieses Geraets
        chatmedia.clear()
        chatvideo.clear()
        self.keys = None
        self.cache = {}
        self.chats = []
        self.status = "device" if (self.me or {}).get("identity") else "setup"
        self.emit("changed")
        self.refresh()

    # --- Liste -------------------------------------------------------------------------------------------------------
    def load_chats(self, done=None):
        if not self.ready:
            if done:
                done()
            return

        def fin(j):
            j = j if isinstance(j, dict) else {}
            before = {c.get("id") for c in self.chats}
            self.chats = [c for c in j.get("chats") or [] if isinstance(c, dict)]
            for c in self.chats:
                self._note_ref(c)
            h2u_note(self.uid, self.chats)                 # (2.5) Handle -> Benutzername fuer die Vertrauens-Uebernahme
            self._free_titles(self.chats)
            self._grp_info(self.chats)
            self.hidden_count = int(j.get("hidden_count") or 0)
            self.unread = int(j.get("unread") or 0)
            self.requests = int(j.get("requests") or 0)
            self._chats_at = time.monotonic()
            self._sync_cleared(before)
            self.emit("changed")
            self._pres_check()
            if done:
                done()

        def err(e):
            if done:
                done()
        bg(client.get, f"api/chats?device={self.device_id}", done=fin, error=err)

    def _sync_cleared(self, before):
        """Nach dem Laden der Liste (2.1): verpasste Loeschungen nachholen - Grenze cleared_seq ueber dem Zwischenspeicher
        -> bis dorthin leeren; frueher gelistete Chats, die fehlen (fuer alle geloescht, Direkt-Chat fuer mich geloescht,
        Gruppe verlassen) -> lokale Daten weg (nicht beim gerade offenen Chat: der meldet sich selbst per 404/Live)"""
        now = {c.get("id") for c in self.chats}
        for c in self.chats:
            cs = c.get("cleared_seq")
            cc = self.cache.get(c.get("id"))
            if isinstance(cs, int) and cs > 0 and cc is not None and int(cc.get("floor") or 0) < cs \
                    and any((m.get("seq") or 0) <= cs for m in cc.get("msgs") or []):
                self.purge(c["id"], upto=cs)
        for cid in before - now:
            if isinstance(cid, int) and cid in self.cache and cid != self.open_chat:
                self.purge(cid, drop=True)

    def revalidate(self, age=60):
        """Chat-Liste neu laden, wenn sie aelter als age Sekunden ist - Profilbilder (Adresse mit Version) und Namen der
        Gegenueber aendern sich ohne Live-Ereignis"""
        if self.ready and time.monotonic() - getattr(self, "_chats_at", 0) > age:
            self._chats_at = time.monotonic()             # nicht mehrfach gleichzeitig
            self.load_chats()

    def load_unread(self):
        """nur die Zahl fuer die Seitenleiste (auch ohne Schluessel auf diesem Geraet)"""
        def fin(j):
            if isinstance(j, dict) and "unread" in j:
                n = int(j.get("unread") or 0)
                if j.get("enabled") is False:
                    self.status = "off"
                if n != self.unread:
                    self.unread = n
                    self.emit("changed")
        bg(client.get, "api/chats/unread", done=fin, error=lambda e: None)

    def chat(self, cid):
        return next((c for c in self.chats if c.get("id") == cid), None)

    @staticmethod
    def _note_ref(c):
        """v2: chat_ref fuer die Anhaenge merken (AD saga-chat/v2/file)"""
        if is_fed(c) and isinstance(c.get("ref"), str) and isinstance(c.get("id"), int):
            chatmedia.REFS[c["id"]] = c["ref"]
            if c.get("my_handle") and not ChatState._handle_ok(c["my_handle"]):
                c["my_handle"] = None

    @staticmethod
    def _handle_ok(h):
        return isinstance(h, str) and re.fullmatch(C.HANDLE_RX, h) is not None

    def _title_of(self, cid, tm):
        try:
            body, ok = self._open(cid, tm, tm.get("device"), tm.get("ident_pub"))
            return (body or {}).get("title") if isinstance(body, dict) and body.get("type") == "title" else None
        except C.CryptoError:
            return None

    def _ctl_of(self, cid, tm):
        """Steuer-Nachricht v1 (title/desc/avatar) oeffnen - nur mit gueltiger Signatur -> Inhalt | None"""
        try:
            body, ok = self._open(cid, tm, tm.get("device"), tm.get("ident_pub"))
        except (C.CryptoError, KeyError, TypeError, ValueError):
            return None
        return body if ok and isinstance(body, dict) else None

    def _ctl_v2(self, ch, tm):
        """Steuer-Nachricht v2 (2.5 Stufe 3/ueber Servergrenzen): Signatur v2 mit selbst geprueftem Geraet -> Inhalt | None"""
        f = self.fk.get(tm.get("sender_handle") or "")
        k = self.keys
        if not k or not f or not f.get("keys") or f.get("trust") == "reject":
            return None
        ref = ch.get("ref") or ""
        d = next((x for x in f["keys"]["devices"] if x.get("id") == tm.get("sender_device")), None)
        try:
            if d is None or not C.sig_ok_v2(ref, tm, C.unb64(d["sign_pub"], 32)):
                return None
            if tm.get("key_for") == "backup":
                body = C.decrypt_v2(ref, tm, k["backup_pk"], k["backup_sk"])
            else:
                body = C.decrypt_v2(ref, tm, k["device"]["enc_pk"], k["device"]["enc_sk"])
        except (C.CryptoError, KeyError, TypeError, ValueError):
            return None
        return body if isinstance(body, dict) else None

    def _grp_info(self, chats):
        """(2.5, groupinfo2) Beschreibung und Gruppenbild freier Gruppen aus desc_msg/avatar_msg (verschluesselte Steuer-
        Nachrichten, Signatur geprueft) -> c["_desc"], c["_avf"] (Anhang-Eintrag | None)"""
        if not server_has("groupinfo2"):
            return
        from .chatstd import DESC_MAX
        need = []
        for c in chats:
            if c.get("kind") != "free":
                continue
            for key, typ in (("desc_msg", "desc"), ("avatar_msg", "avatar")):
                tm = c.get(key)
                if not isinstance(tm, dict):
                    c.pop("_desc" if typ == "desc" else "_avf", None)
                    continue
                if is_fed(c) and tm.get("sender_handle"):
                    if tm["sender_handle"] not in self.fk and self._handle_ok(tm["sender_handle"]):
                        need.append(tm["sender_handle"])
                        continue
                    body = self._ctl_v2(c, tm)
                else:
                    body = self._ctl_of(c["id"], tm)
                if not body or body.get("type") != typ:
                    continue
                if typ == "desc":
                    c["_desc"] = str(body.get("desc") or "")[:DESC_MAX]
                else:
                    f = body.get("file")
                    c["_avf"] = f if isinstance(f, dict) and f.get("id") and f.get("k") else None
        if need:
            def fin(_r):
                hit = [c for c in self.chats if c.get("kind") == "free" and any(
                    isinstance(c.get(k), dict) and c[k].get("sender_handle") in need for k in ("desc_msg", "avatar_msg"))]
                if hit:
                    self._grp_info(hit)
                    for c in hit:
                        self.emit("chat-changed", c["id"])
                    self.emit("changed")
            bg(self.fed_keys, list(set(need)), done=fin, error=lambda e: None)

    def _title_v2(self, ch, tm):
        """Name einer Gruppe ueber Servergrenzen (2.3): v2-Nachricht kind 'title' - Absender-Geraet aus den selbst
        geprueften Schluesseln (TOFU nicht 'reject'), Signatur v2 an chat_ref, dann entschluesseln. -> Name | None"""
        f = self.fk.get(tm.get("sender_handle") or "")
        k = self.keys
        if not k or not f or not f.get("keys") or f.get("trust") == "reject":
            return None
        ref = ch.get("ref") or ""
        d = next((x for x in f["keys"]["devices"] if x.get("id") == tm.get("sender_device")), None)
        try:
            if d is None or not C.sig_ok_v2(ref, tm, C.unb64(d["sign_pub"], 32)):
                return None
            if tm.get("key_for") == "backup":
                body = C.decrypt_v2(ref, tm, k["backup_pk"], k["backup_sk"])
            else:
                body = C.decrypt_v2(ref, tm, k["device"]["enc_pk"], k["device"]["enc_sk"])
        except (C.CryptoError, KeyError, TypeError, ValueError):
            return None
        if isinstance(body, dict) and body.get("type") == "title":
            return str(body.get("title") or "")[:100] or None
        return None

    def _free_titles(self, chats):
        """Namen freier Gruppen: v1 wie bisher; v2 (2.3) mit den Schluesseln der absendenden Person - fehlen sie noch,
        im Hintergrund holen und danach anzeigen (bis dahin die Mitgliederliste)"""
        need = []
        for c in chats:
            tm = c.get("title_msg")
            if c.get("kind") != "free" or not isinstance(tm, dict):
                continue
            if not is_fed(c) or not tm.get("sender_handle"):
                c["_title"] = self._title_of(c["id"], tm)
                continue
            t = self._title_v2(c, tm)
            if t:
                c["_title"] = t
            elif tm["sender_handle"] not in self.fk and self._handle_ok(tm["sender_handle"]):
                need.append(tm["sender_handle"])
        if not need:
            return

        def fin(_r):
            hit = False
            for c in self.chats:
                tm = c.get("title_msg")
                if c.get("kind") == "free" and is_fed(c) and isinstance(tm, dict) and tm.get("sender_handle") in need:
                    t = self._title_v2(c, tm)
                    if t and t != c.get("_title"):
                        c["_title"] = t
                        hit = True
                        self.emit("chat-changed", c.get("id"))
            if hit:
                self.emit("changed")
        bg(self.fed_keys, need, done=fin, error=lambda e: None)

    def title(self, c):
        """Anzeigename: Direkt = Gegenueber, Gruppe = Gruppenname, Seite = Titel, freie Gruppe = entschluesselter Name
        bzw. die Namen der Mitglieder"""
        if not c:
            return ""
        if c.get("kind") == "free":
            t = c.get("_title")
            if t:
                return t
            names = [m.get("name") or m.get("username") for m in c.get("members") or [] if not m.get("me")]
            return ", ".join(names[:4]) + (" …" if len(names) > 4 else "") if names else _("Group")
        return c.get("name") or (_("Page") if c.get("kind") == "page" else _("Chat"))

    def kind_label(self, c):
        return {"dm": _("Direct chat"), "group": _("Group chat"), "free": _("Custom group"), "page": _("Page chat")}.get(
            (c or {}).get("kind"), _("Chat"))

    def peer(self, c):
        p = (c or {}).get("peer")
        return p if isinstance(p, dict) else None

    # --- Nachrichten --------------------------------------------------------------------------------------------------
    def _open(self, cid, m, dev, ident_pub):
        """-> (inhalt, echt?) ; CryptoError wenn nicht entschluesselbar"""
        k = self.keys
        if not k:
            raise C.CryptoError("no keys")
        if m.get("key_for") == "backup":
            body = C.decrypt(cid, m, k["backup_pk"], k["backup_sk"])
        else:
            body = C.decrypt(cid, m, k["device"]["enc_pk"], k["device"]["enc_sk"])
        sender = (m.get("sender") or {}).get("username") or ""
        ok = isinstance(dev, dict) and dev.get("uid", sender) == sender and bool(ident_pub) and \
            C.device_ok(sender, ident_pub, dict(dev, id=m.get("sender_device"))) and C.sig_ok(cid, m, dev.get("sign_pub"))
        return body, ok

    def _decode(self, cid, m, devices, idents, ch=None):
        sender = m.get("sender") if isinstance(m.get("sender"), dict) else None
        uname = (sender or {}).get("username") or ""
        out = {"seq": m.get("seq"), "id": m.get("id"), "sender": sender, "mine": uname == self.uid and bool(uname),
               "ts": m.get("ts"), "created": m.get("created"), "expires_at": m.get("expires_at"), "reply_to": m.get("reply_to"),
               "sender_device": m.get("sender_device"), "body": None, "state": "ok", "text": "", "files": [], "notes": []}
        fed = is_fed(ch)
        if fed:                                           # 2.3: Reihenfolge des Heims, Zustellstand
            out["fseq"] = m.get("fseq")
            out["sender_handle"] = m.get("sender_handle")
            out["fstate"] = m.get("fstate") if m.get("fstate") in ("pending", "failed") else None
        if m.get("kind") == "call":                       # Anruf-Eintrag (2.1): Klartext-Metadaten vom Server, nichts zu pruefen
            from .calls import parse_entry
            k = parse_entry(m)
            out["state"], out["call"] = ("call", k) if k else ("undecryptable", None)
            if k and fed and out["mine"]:                 # v2: Anrufer steht als Prinzipal drin - eigener Anruf = ich
                k["from"] = self.uid
            return out
        if m.get("kind") == "tomb":                       # (2.5, moddel1) von einem Admin geloescht: nur Grabstein
            out["state"], out["by_admin"] = "tomb", True
            return out
        if m.get("kind") == "sys":                        # Systemzeile (2.3): Klartext-Metadaten vom Heim
            try:
                d = json.loads(m.get("body_ct") or "")
            except (TypeError, ValueError):
                d = None
            out["state"], out["sys"] = "sys", d if isinstance(d, dict) else {}
            return out
        if fed and m.get("sender_handle"):
            return self._decode_v2(ch, m, out)
        # v1 - auch in umgestellten Seiten-Chats (2.3): Nachrichten ohne sender_handle stammen aus der Zeit davor
        # (chat_id, Absender sender.username, Geraete aus devices/idents der Antwort)
        dev = (devices or {}).get(m.get("sender_device"))
        ident_pub = (idents or {}).get(uname)
        try:
            body, ok = self._open(cid, m, dev, ident_pub)
        except (C.CryptoError, KeyError, TypeError, ValueError):
            out["state"] = "undecryptable"
            return out
        if not isinstance(body, dict):
            out["state"] = "undecryptable"
            return out
        out["body"] = body
        out["state"] = "ok" if ok else "unverified"
        out["ai_state"] = aichat.check_reply(body, m.get("ai"))     # KI-Antwort (2.1): nur mit passendem Beleg "ok"
        if out["ai_state"]:
            out["ai_by"] = (m.get("ai") or {}).get("by") if isinstance(m.get("ai"), dict) else None
        out["text"] = str(body.get("text") or "")[:20000]
        # Anhaenge v1 haben immer die Chat-ID als AD - auch in einem spaeter umgestellten Chat (2.3 Seiten-Chats, 2.5 Stufe 3)
        out["files"] = [dict(f, _ad=1) for f in body.get("files") or [] if isinstance(f, dict) and f.get("id")][:10]
        out["notes"] = [int(x) for x in body.get("notes") or [] if isinstance(x, int) or (isinstance(x, str) and x.isdigit())]
        if uname and ident_pub and not out["mine"]:
            trust_check(self.uid, uname, ident_pub)
        return out

    def _decode_v2(self, ch, m, out):
        """v2: Schluessel oeffnen (Geraet, sonst Backup), entschluesseln mit chat_ref; echt nur, wenn das Absender-Geraet in
        den selbst geprueften Schluessen des Absender-Handles steht (TOFU nicht 'reject') und die Signatur v2 stimmt"""
        ref = ch.get("ref") or ""
        body, ok, key = self._open_v2(ref, m)
        if body is None:
            out["state"] = "undecryptable"
            return out
        out["_k"] = key                                   # (2.5) Nachrichtenschluessel: Reaktionen (abgeleiteter Schluessel)
        out["ai_mark"] = bool(m.get("ai"))
        if m.get("sender_handle") and ch.get("my_handle") and m.get("sender_handle") == ch.get("my_handle"):
            out["mine"] = True
        snd = out.get("sender") or {}
        # D01: Name vom Server kann schon der lesbare Ersatz sein (api.readable_names) - dann wie bisher den Namen aus dem Chat
        if not out["mine"] and no_real_name(snd.get("name"), m.get("sender_handle"), snd.get("host") if isinstance(snd.get("host"), str) else None):
            mem = next((x for x in ch.get("members") or [] if isinstance(x, dict) and x.get("handle") == m.get("sender_handle")), None)
            if mem and mem.get("name"):                   # Anzeigename aus dem Chat (nie den Handle zeigen)
                out["sender"] = dict(snd, name=mem["name"], avatar=snd.get("avatar") or mem.get("avatar"))
        out["body"] = body
        out["state"] = "ok" if ok else "unverified"
        out["ai_state"] = aichat.check_reply(body, m.get("ai"))     # v2: ai = mitsignierter Hash des Antworttexts
        out["text"] = str(body.get("text") or "")[:20000]
        out["files"] = [x for x in body.get("files") or [] if isinstance(x, dict) and x.get("id")][:10]
        out["notes"] = [int(x) for x in body.get("notes") or [] if isinstance(x, int) or (isinstance(x, str) and x.isdigit())]
        self._apply_edit(ch, m, out)
        out["rx_raw"] = [x for x in m.get("rx") or [] if isinstance(x, dict)][:200]
        out["rx"] = self._open_rx(ch, out, out["rx_raw"]) if out["rx_raw"] else []
        return out

    def _open_v2(self, ref, m):
        """v2-Nachricht oeffnen: Schluessel (Geraet, sonst Backup), Inhalt mit chat_ref; echt nur, wenn das Absender-Geraet in
        den selbst geprueften Schluesseln des Absender-Handles steht (TOFU nicht 'reject') und die Signatur v2 stimmt.
        -> (inhalt | None, echt?, K | None)"""
        k = self.keys
        try:
            if not k:
                raise C.CryptoError("no keys")
            if m.get("key_for") == "backup":
                key = C.unseal(m["key"], k["backup_pk"], k["backup_sk"])
            else:
                key = C.unseal(m["key"], k["device"]["enc_pk"], k["device"]["enc_sk"])
            body = C.decrypt_body_v2(ref, m, key)
        except (C.CryptoError, KeyError, TypeError, ValueError):
            return None, False, None
        if not isinstance(body, dict):
            return None, False, None
        f = self.fk.get(m.get("sender_handle") or "")
        ok = False
        if f and f.get("keys") and f.get("trust") != "reject":
            d = next((x for x in f["keys"]["devices"] if x.get("id") == m.get("sender_device")), None)
            try:
                ok = d is not None and C.sig_ok_v2(ref, m, C.unb64(d["sign_pub"], 32))
            except C.CryptoError:
                ok = False
        return body, ok, key

    def _apply_edit(self, ch, m, out):
        """(2.5) Bearbeitung am Original (GET .../messages: edit, edited_at, edit_n): entschluesseln, Signatur und Regeln
        pruefen (gleicher Absender, edit_of, keine KI-Antwort, Fenster) - nur dann den neuesten Text zeigen"""
        out["edit_n"] = int(m.get("edit_n") or 0) if isinstance(m.get("edit_n"), int) else 0
        e = m.get("edit")
        if not isinstance(e, dict) or out.get("state") != "ok":
            return
        body, ok, _k = self._open_v2(ch.get("ref") or "", e)
        lim = x3_limits(self.me)
        if not ok or body is None or C.edit_check(m, e, body, lim["edit_window"]) is not None:
            return                                        # nicht bestaetigt: das Original bleibt
        out["orig_text"] = out["text"]
        out["text"] = str(body["t"])[:20000]
        out["edited_at"] = m.get("edited_at") or e.get("created") or 0
        b = dict(out["body"])
        b["text"] = out["text"]
        out["body"] = b

    def rx_pks(self):
        """Signaturschluessel aller selbst geprueften Geraete: {(handle, geraet): sign_pk}"""
        out = {}
        for h, f in self.fk.items():
            if not f or not f.get("keys") or f.get("trust") == "reject":
                continue
            for d in f["keys"].get("devices") or []:
                if not d.get("revoked"):
                    try:
                        out[(h, d["id"])] = C.unb64(d["sign_pub"], 32)
                    except (C.CryptoError, KeyError):
                        continue
        return out

    def _open_rx(self, ch, out, items, pks=None):
        """(2.5) Reaktionen einer Nachricht pruefen und oeffnen -> [{by, e, ts}] (Hintergrund-Thread)"""
        if not out.get("_k") or not items:
            return []
        try:
            return C.open_reactions(out["_k"], ch.get("ref") or "", out["id"], items, pks if pks is not None else self.rx_pks())
        except Exception:  # noqa: BLE001 - Reaktionen bleiben unsichtbar
            return []

    def load_messages(self, cid, older=False, done=None):
        if not self.ready:
            return
        c = self.cache.setdefault(cid, {"msgs": [], "more": False, "last_seq": 0, "loaded": False})
        q = f"api/chats/{cid}/messages?device={self.device_id}&limit=50&calls=1"     # calls=1: Anruf-Eintraege (2.1)
        if server_has("moddel1"):                         # (2.5) Grabsteine von Admins geloeschter Nachrichten
            q += "&tombs=1"
        if older and c["msgs"]:
            q += f"&before={c['msgs'][0]['seq']}"
        elif c["loaded"] and c["msgs"]:
            q += f"&after={max(x['seq'] or 0 for x in c['msgs'])}"
            self.check_delivery(cid)                      # (2.3) wartende eigene Nachrichten (gedrosselt) abgleichen

        ch0 = self.chat(cid)

        def work():
            ch = ch0
            if ch is None:                                # Liste noch nicht da: Art des Chats (v1/v2) erst erfragen
                try:
                    ch = (client.get(f"api/chats/{cid}?device={self.device_id}") or {}).get("chat")
                except APIError:
                    ch = None
                if isinstance(ch, dict):
                    self._note_ref(ch)
            if is_fed(ch):                                # v2: Schluessel der Absender (selbst geprueft) vor dem Entschluesseln
                self._adopt_handle(ch)
                hs = self.fed_handles(ch)
                if any(h not in self.fk for h in hs):
                    try:
                        self.fed_keys(hs)
                    except (APIError, ChatError):
                        pass
            j = client.get(q)
            return j, [self._decode(cid, m, j.get("devices"), j.get("idents"), ch) for m in j.get("messages") or [] if isinstance(m, dict)]

        def fin(r):
            j, msgs = r
            floor = int(c.get("floor") or 0)                 # inzwischen geloescht (2.1): nichts unter der Grenze zurueckholen
            if floor:
                msgs = [m for m in msgs if (m.get("seq") or 0) > floor]
            have = {m["id"] for m in c["msgs"]}
            new = [m for m in msgs if m["id"] not in have]
            if older:
                c["msgs"] = new + c["msgs"]
                c["more"] = bool(j.get("more"))
            elif c["loaded"]:
                c["msgs"] = c["msgs"] + new
            else:
                c["msgs"] = msgs
                c["more"] = bool(j.get("more"))
            c["msgs"].sort(key=lambda m: m.get("seq") or 0)
            # (2.4) fseq fuer schon geladene Kopien nachtragen (N3; nur v2-Nachrichten haben fseq)
            known = dict(self.fed_fseq)
            known.update({m["id"]: m.get("fseq") for m in msgs if isinstance(m.get("fseq"), int)})
            fed_take_fseq(c["msgs"], known)
            c["loaded"] = True
            c["last_seq"] = max(int(j.get("last_seq") or 0), c.get("last_seq") or 0)
            c["last_read"] = j.get("last_read")
            if any(m.get("fstate") == "pending" for m in new):
                fed_apply(c["msgs"], {}, self.fed_confirmed)   # (2.3) per POST schon bestaetigt
            self._resolve_notes([n for m in new for n in m["notes"]] + [int(x) for m in new for x in NOTE_RX.findall(m["text"])])
            self.emit("messages", cid)
            if done:
                done()

        def err(e):
            c["error"] = str(e)
            self.emit("messages", cid)
            if done:
                done()
        bg(work, done=fin, error=err)

    def check_delivery(self, cid, force=False):
        """(2.3) Stand wartender eigener Nachrichten beim Server nachsehen (ab der aeltesten) - Server bis 2.3.0 melden die
        sofortige Bestaetigung des Heims nicht als Ereignis; so heilen auch schon haengende "wird zugestellt" von selbst.
        Nur wenn etwas wartet, hoechstens alle FED_CHECK_EVERY_S Sekunden (force: Drossel aus). -> True, wenn gestartet"""
        c = self.cache.get(cid)
        if not self.ready or not c or not c.get("loaded") or c.get("dcheck_run"):
            return False
        now = time.monotonic()
        if not (fed_oldest_pending(c["msgs"]) is not None if force else fed_check_due(c["msgs"], c.get("dcheck"), now)):
            return False
        frm = fed_oldest_pending(c["msgs"])
        c["dcheck"], c["dcheck_run"] = now, True

        def fin(j):
            c["dcheck_run"] = False
            if self.cache.get(cid) is not c or not isinstance(j, dict):
                return
            got = [m for m in j.get("messages") or [] if isinstance(m, dict) and m.get("id")]
            server = {m["id"]: m.get("fstate") for m in got}
            # after=0 liefert die neuesten statt ab Anfang: dann nichts als verschwunden werten
            gone = set() if frm <= 1 else fed_gone(c["msgs"], server, bool(j.get("more")), max([m.get("seq") or 0 for m in got] or [0]))
            if gone:
                c["msgs"] = [m for m in c["msgs"] if m["id"] not in gone]
            fs = fed_take_fseq(c["msgs"], {m["id"]: m.get("fseq") for m in got})
            if fed_apply(c["msgs"], server, self.fed_confirmed) or gone or fs:
                self.emit("messages", cid)

        def err(_e):
            c["dcheck_run"] = False
        bg(client.get, f"api/chats/{cid}/messages?device={self.device_id}&after={frm - 1}&limit=200&calls=1", done=fin, error=err)
        return True

    def _post_fseq(self, cid, mid, n):
        """(2.4) fseq aus der Antwort von POST .../messages: auch an eine schon geladene Kopie"""
        self.fed_fseq[mid] = n
        if len(self.fed_fseq) > 500:
            self.fed_fseq.pop(next(iter(self.fed_fseq)))
        c = self.cache.get(cid)
        if c and fed_take_fseq(c.get("msgs"), {mid: n}):
            self.emit("messages", cid)
        return False

    def _post_confirmed(self, cid, mid):
        """(2.3) vom Heim bei POST bestaetigt: eine schon (ueber das Live-Ereignis) mit ⏳ geladene Kopie gleich als zugestellt"""
        self.fed_confirmed.add(mid)
        c = self.cache.get(cid)
        if c and fed_apply(c["msgs"], {}, self.fed_confirmed):
            self.emit("messages", cid)
        return False

    def _resolve_notes(self, ids):
        want = sorted({i for i in ids if i not in self.notes and i > 0})[:100]
        if not want:
            return

        def fin(j):
            got = (j or {}).get("notes") or {}
            for i in want:
                self.notes[i] = got.get(str(i))
            for cid in list(self.cache):
                self.emit("messages", cid)
        bg(client.get, "api/chat/notes?ids=" + ",".join(map(str, want)), done=fin, error=lambda e: None)

    def mark_read(self, cid, visible=None):
        """Lese-Zeiger wie bisher (POST /read mit seq). Dazu (2.4) die Gelesen-Bestaetigung: nur wenn visible() sagt, dass
        die zu bestaetigende Nachricht wirklich zu sehen ist (Fenster aktiv, Chat offen, Zeile im Bild), hoechstens eine je
        Chat und receipt_gap Sekunden (spaeter nachziehen statt verwerfen). Ohne Bestaetigung bleibt /read wie bisher."""
        c = self.cache.get(cid)
        ch = self.chat(cid)
        if not c or not c["msgs"]:
            return
        seq = max(m.get("seq") or 0 for m in c["msgs"])
        if ch is not None and ch.get("unread"):
            # stummgeschaltete und archivierte (2.1) Chats zaehlen nicht zur Gesamtzahl
            self.unread = max(0, self.unread - (0 if ch.get("muted") or ch.get("archived") else int(ch.get("unread") or 0)))
            ch["unread"] = 0
            self.emit("changed")
        w = self.receipt_want(cid) if visible is not None else None
        if w and not (visible() if callable(visible) else visible):
            w = None
        if w:
            wait = S.gap(self.me) - (time.monotonic() - self.rc_at.get(cid, -1e9))
            if wait > 0:
                self._rc_later(cid, visible, wait)
                w = None
        mark = bool(ch is not None and ch.get("unread_mark"))
        if mark:                                          # (2.5, markunread1) Oeffnen loescht die Markierung (POST /read)
            ch["unread_mark"] = False
            self.emit("changed")
        if c.get("read_seq") == seq and not w and not mark:
            return
        c["read_seq"] = seq
        body = {"seq": seq}
        if w:
            self.rc_at[cid] = time.monotonic()

        def work():
            if w:
                try:
                    keys = self._receipt_keys(cid, ch, w)
                except (APIError, ChatError, C.CryptoError, KeyError, TypeError, ValueError):
                    keys = None
                if keys:
                    body["receipt"] = {"keys": keys}
                elif keys is not None:                    # niemand zu benachrichtigen: diese Position ist erledigt
                    GLib.idle_add(self._rc_done, cid, w["n"])
            return client.json("POST", f"api/chats/{cid}/read", body)

        def fin(j):
            if isinstance(j, dict) and "unread" in j:
                self.unread = int(j["unread"] or 0)
                self.emit("changed")
            if not (w and "receipt" in body and isinstance(j, dict)):
                return
            r = j.get("receipt")
            if r in ("ok", "none"):
                self._rc_done(cid, w["n"])
            elif r == "off":                              # anderswo abgeschaltet: gegenseitig - auch nichts mehr anzeigen
                self._privacy_applied(dict(S.privacy(self.me), receipts=False))
            elif r == "rate":
                self._rc_later(cid, visible, 5)
        bg(work, done=fin, error=lambda e: None)

    def _rc_done(self, cid, n):
        self.rc_sent[cid] = max(self.rc_sent.get(cid, 0), n)
        return False

    def _rc_later(self, cid, visible, wait):
        """Bestaetigung nachziehen (Abstand je Chat, zu viele) - nur, wenn der Chat dann noch offen ist"""
        if cid in self._rc_timer:
            return

        def fire():
            self._rc_timer.pop(cid, None)
            if self.open_chat == cid:
                self.mark_read(cid, visible)
            return False
        self._rc_timer[cid] = GLib.timeout_add(int(wait * 1000) + 50, fire)

    _typing_sent = {}

    def send_typing(self, cid):
        now = time.monotonic()
        if now - self._typing_sent.get(cid, 0) < 2.5:
            return
        self._typing_sent[cid] = now
        bg(client.json, "POST", f"api/chats/{cid}/typing", {}, error=lambda e: None)

    def typing_names(self, cid):
        now = time.monotonic()
        t = self.typing.get(cid) or {}
        return [n for u, (n, until) in t.items() if until > now]

    # --- Gelesen-Bestaetigungen und Online-Status (2.4) ------------------------------------------------------------------
    def receipt_want(self, cid):
        """zu bestaetigende Nachricht {"id", "n"} oder None (Server/Einstellung/Chat ohne Bestaetigungen, nichts Neues)"""
        c = self.cache.get(cid)
        if not c or not self.ready:
            return None
        return S.want(self.me, self.chat(cid), c.get("msgs"), self.rc_sent.get(cid))

    def _receipt_keys(self, cid, ch, w):
        """Hintergrund: Bestaetigung signieren und fuer den Backup-Schluessel jedes anderen Mitglieds versiegeln
        -> {"backup:<name|handle>": versiegelt}. Schluessel nur geprueft: lokal backup_sig wie beim Senden, v2 selbst geprueft
        (TOFU reject/block: weglassen)."""
        k = self.keys
        if not k or not isinstance(ch, dict):
            return {}
        body = C.receipt_body(w["id"], w["n"])
        keys = {}
        if is_fed(ch):
            my = ch.get("my_handle") or self.my_handle
            if not self._handle_ok(my):
                return {}
            hs = [h for h in self.fed_handles(ch) if h != my]
            if any(h not in self.fk for h in hs):
                self.fed_keys([h for h in hs if h not in self.fk])
            for m in ch.get("members") or []:
                h = m.get("handle") if isinstance(m, dict) else None
                f = self.fk.get(h) or {}
                if not h or m.get("me") or h == my or not f.get("keys") or f.get("trust") in ("reject", "block"):
                    continue
                keys["backup:" + h] = C.seal_receipt(ch.get("ref") or "", my, k["device"], body, f["keys"]["backup_pk"], True)
        else:
            for r in self.recipients(cid):
                u = r.get("username")
                if not r.get("ready") or not u or u == self.uid:
                    continue
                if not C.backup_ok(u, r.get("ident_pub"), r.get("backup_pub"), r.get("backup_sig")):
                    continue
                keys["backup:" + u] = C.seal_receipt(str(cid), self.uid, k["device"], body, C.unb64(r["backup_pub"], 32))
        return dict(list(keys.items())[:50])

    def _reader_key(self, cid, ch, frm, handle, dev):
        """Hintergrund: Ed25519-Schluessel des Geraets dev der lesenden Person - nur gepruefte Geraete, sonst None"""
        if is_fed(ch):
            if not self._handle_ok(handle):
                return None
            if handle not in self.fk:
                self.fed_keys([handle])
            f = self.fk.get(handle) or {}
            if not f.get("keys") or f.get("trust") == "reject":
                return None
            d = next((x for x in f["keys"]["devices"] if x.get("id") == dev), None)
            return C.unb64(d["sign_pub"], 32) if d else None
        r = next((x for x in self.recipients(cid) if x.get("username") == frm and x.get("ready")), None)
        if r is None:
            return None
        d = next((x for x in r.get("devices") or [] if isinstance(x, dict) and x.get("id") == dev), None)
        if d is None or not C.device_ok(frm, r.get("ident_pub"), d):
            return None
        return C.unb64(d["sign_pub"], 32)

    def _take_receipts(self, cid, ch, lst, base=None):
        """Hintergrund: versiegelte Bestaetigungen oeffnen und pruefen (Geraet von 'from', Signatur mit chat_id bzw.
        chat_ref und Benutzername bzw. Handle) -> {von: {n, id, ts}} (je Person das groesste n); Ungueltiges ignorieren"""
        k = self.keys
        out = dict(base or {})
        if not k or not isinstance(ch, dict):
            return out
        fed = is_fed(ch)
        for x in lst or []:
            if not isinstance(x, dict) or not isinstance(x.get("from"), str) or not isinstance(x.get("sealed"), str):
                continue
            try:
                dev, body, sig = C.open_receipt(x["sealed"], k["backup_pk"], k["backup_sk"])
                pk = self._reader_key(cid, ch, x["from"], x.get("handle"), dev)
                ok = pk is not None and C.verify_receipt((ch.get("ref") or "") if fed else str(cid), x.get("handle") if fed else x["from"],
                                                         dev, body, sig, pk, fed)
            except (APIError, ChatError, C.CryptoError, KeyError, TypeError, ValueError):
                continue
            b = C.parse_receipt_body(body) if ok else None
            old = out.get(x["from"])
            if b is None or (old and old["n"] > b["n"]):
                continue
            out[x["from"]] = b
        return out

    def load_receipts(self, cid):
        """Beim Oeffnen eines Chats (und bei "more"): GET /api/chats/{id}/receipts - neueste Bestaetigung je Mitglied"""
        ch = self.chat(cid)
        if not self.ready or not S.receipts_on(self.me) or not isinstance(ch, dict):
            return

        def work():
            j = client.get(f"api/chats/{cid}/receipts")
            if not isinstance(j, dict) or j.get("enabled") is False:
                return None
            return self._take_receipts(cid, ch, j.get("receipts") or [])

        def fin(r):
            if r is None or not S.receipts_on(self.me):
                return
            self.rcpts[cid] = r
            self.emit("receipts", cid)
        bg(work, done=fin, error=lambda e: None)

    def _receipt_live(self, cid, d):
        ch = self.chat(cid)
        if not self.ready or cid != self.open_chat or not S.receipts_on(self.me) or not isinstance(ch, dict):
            return
        if d.get("more"):                                 # grosse Gruppe: nur Hinweis, Stand abrufen
            self.load_receipts(cid)
            return
        lst = [x for x in d.get("receipts") or [] if isinstance(x, dict)][:50]

        def fin(r):
            if S.receipts_on(self.me) and r != self.rcpts.get(cid):
                self.rcpts[cid] = r
                self.emit("receipts", cid)
        bg(self._take_receipts, cid, ch, lst, dict(self.rcpts.get(cid) or {}), done=fin, error=lambda e: None)

    def set_privacy(self, field, on, done=None, error=None):
        """Einstellungen -> Datenschutz: PUT /api/chat/privacy {receipts|online: bool}"""
        def fin(j):
            if isinstance(j, dict):
                self._privacy_applied(j)
            if done:
                done(j)
        bg(client.json, "PUT", "api/chat/privacy", {field: bool(on)}, done=fin, error=error or (lambda e: None))

    def _privacy_applied(self, p):
        """neuer Stand (eigene Aenderung, Live-Ereignis chat.privacy, Antwort "off"): gegenseitig - Gesehenes verwerfen"""
        if not isinstance(self.me, dict):
            return
        old = S.privacy(self.me)
        self._privacy_gen += 1
        self.me["privacy"] = {"receipts": p.get("receipts") is not False, "online": p.get("online") is not False}
        new = S.privacy(self.me)
        self.rcpts, self.rc_sent = {}, {}
        if self.open_chat is not None:
            self.emit("receipts", self.open_chat)
            if new["receipts"]:
                self.load_receipts(self.open_chat)
        if old != new:
            self.emit("changed")
        self.presence_sync()

    def presence_watch(self, key, fn):
        """Ansicht meldet die Personen an, die sie gerade sichtbar zeigt (fn() -> [Benutzername | Prinzipal]); fn=None meldet
        ab. Abonniert wird nur, was sichtbar ist - erneuert alle 60 s, solange etwas sichtbar ist."""
        if fn is None:
            if self._pres_src.pop(key, None) is None:
                return
        else:
            self._pres_src[key] = fn
        self._pres_soon()

    def presence_want(self):
        if not self.ready or not S.presence_on(self.me):
            return []
        out = []
        for fn in list(self._pres_src.values()):
            try:
                us = fn() or []
            except Exception:  # noqa: BLE001 - Ansicht schon abgebaut
                us = []
            out += [u for u in us if isinstance(u, str) and u and u not in out]
        return out[:S.PRESENCE_MAX]

    def presence_sync(self):
        """POST /api/chat/presence mit den sichtbaren Personen (ohne: abmelden, Anzeige leeren)"""
        users = self.presence_want()
        if not users:
            old, self._pres_users = self._pres_users, []
            if old and self.ready and "online" in S.features(self.me):
                bg(client.json, "POST", "api/chat/presence", {"users": old, "leave": True}, error=lambda e: None)
            if self.pres or self.ustat:
                self.pres, self.ustat = {}, {}
                self.emit("presence")
            self._pres_stop()
            return
        if self._pres_run:
            self._pres_again = True
            return
        self._pres_users, self._pres_at, self._pres_run = users, time.monotonic(), True
        if not self._pres_timer:
            self._pres_timer = GLib.timeout_add_seconds(15, self._pres_tick)
        srv = config.settings.server
        sent = time.monotonic()

        def fin(j):
            self._pres_run = False
            if srv != config.settings.server or not isinstance(j, dict) or self._pres_users is not users:
                if self._pres_again:                      # inzwischen abgemeldet bzw. anderes Abo: Antwort veraltet
                    self._pres_again = False
                    self._pres_soon()
                return
            ust = S.has_userstatus(self.me)
            if j.get("enabled") is False and not ust:     # eigener Online-Status aus (anderswo geaendert): nichts sehen
                self._pres_users = []                     # der Server hat das Abo schon verworfen
                self._privacy_applied(dict(S.privacy(self.me), online=False))
                return
            if j.get("enabled") is False and S.privacy(self.me)["online"] and isinstance(self.me, dict):
                # (2.6) Online-Status anderswo abgeschaltet: das Abo laeuft fuer den eigenen Status weiter (kein neues Abo)
                self._privacy_gen += 1
                self.me["privacy"] = dict(S.privacy(self.me), online=False)
                self.emit("changed")
            got = j.get("users") if isinstance(j.get("users"), dict) and j.get("enabled") is not False else {}
            self.pres = {u: {"online": bool(v.get("online")), "last": v.get("last")} for u, v in got.items()
                         if u in users and isinstance(v, dict)}
            # (2.6, userstatus1) eigener Status der Personen; fehlt eine: kein Status - ausser chat.status kam nach dem Senden
            st = j.get("status") if isinstance(j.get("status"), dict) else {}
            old, self.ustat = self.ustat, {}
            for u, x in st.items():
                x = S.peer_status(x) if u in users else None            # Verfuegbar zeigt nichts
                if x is not None:
                    self.ustat[u] = x
            for u, at in list(self._ustat_at.items()):
                if at < sent:
                    self._ustat_at.pop(u, None)
                elif u in old:
                    self.ustat[u] = old[u]
                else:
                    self.ustat.pop(u, None)
            # Personen anderer Server: der eigene Server fragt dort erst nach - fehlende eine Minute lang alle 10 s erneut
            miss = any(u.startswith("@") and u not in got and u not in st for u in users)
            self._pres_miss = self._pres_miss + 1 if miss else 0
            if self._pres_retry:
                GLib.source_remove(self._pres_retry)
                self._pres_retry = 0
            if miss and self._pres_miss <= 6:
                self._pres_retry = GLib.timeout_add_seconds(10, self._pres_retry_fire)
            self.emit("presence")
            if self._pres_again:
                self._pres_again = False
                self._pres_soon()

        def err(_e):
            self._pres_run = False
        bg(client.json, "POST", "api/chat/presence", {"users": users}, done=fin, error=err)

    def _pres_retry_fire(self):
        self._pres_retry = 0
        self.presence_sync()
        return False

    def _pres_tick(self):
        """alle 15 s: Abo erneuern, wenn es 60 s alt ist; nichts mehr sichtbar -> abmelden"""
        if not self.presence_want():
            self._pres_timer = 0
            self.presence_sync()
            return False
        if time.monotonic() - self._pres_at >= S.PRESENCE_RENEW_S:
            self.presence_sync()
        return True

    def _pres_stop(self):
        for a in ("_pres_timer", "_pres_retry"):
            if getattr(self, a, 0):
                GLib.source_remove(getattr(self, a))
                setattr(self, a, 0)

    def peer_status(self, c):
        """(2.6) eigener Status des Gegenuebers eines Direkt-Chats -> {s, until?, text?} oder None (Verfuegbar: None)"""
        return S.peer_status(self.ustat.get(S.presence_user(self.me, c))) if isinstance(c, dict) and c.get("kind") == "dm" else None

    def _status_live(self, d):
        """(2.6) chat.status {username, status: {s, until?, text?} | null} - null = nicht mehr bekannt -> entfernen"""
        u = d.get("username") if isinstance(d, dict) else None
        if not isinstance(u, str) or u not in self._pres_users:
            return
        st = d.get("status")
        self._ustat_at[u] = time.monotonic()
        if S.peer_status(st) is not None:
            self.ustat[u] = S.peer_status(st)
        elif self.ustat.pop(u, None) is None:             # Verfuegbar bzw. null: nichts (mehr) anzeigen
            return
        self.emit("presence")

    def _presence_live(self, d):
        u = d.get("username")
        if not isinstance(u, str) or u not in self._pres_users or not S.online_on(self.me):
            return
        if d.get("online") or d.get("last"):
            self.pres[u] = {"online": bool(d.get("online")), "last": d.get("last")}
        elif self.pres.pop(u, None) is None:              # online false + last null: Status nicht mehr verfuegbar
            return
        self.emit("presence")

    # --- Empfaenger pruefen und senden --------------------------------------------------------------------------------
    def check_recipients(self, rc):
        """Empfaenger der API pruefen (Zertifikate, Backup-Signaturen, Vertrauen) -> ({empfaenger: pk}, nicht eingerichtet)"""
        me = self.uid
        out, missing = {}, []
        for r in rc or []:
            uname, name = r.get("username"), r.get("name") or r.get("username")
            if not r.get("ready"):
                missing.append(name)
                continue
            ip = r.get("ident_pub")
            if not C.backup_ok(uname, ip, r.get("backup_pub"), r.get("backup_sig")):
                raise ChatError(_("Invalid keys from {name} – sending cancelled.").format(name=name))
            if uname == me:
                if not self.keys or C.b64(self.keys["ident_pk"]) != ip:
                    raise ChatError(_("Your keys on the server don't match this device."))
            elif trust_check(me, uname, ip) == "changed":
                raise SafetyChanged(uname, name)
            out["backup:" + uname] = C.unb64(r["backup_pub"], 32)
            for d in r.get("devices") or []:
                if not C.device_ok(uname, ip, d):
                    raise ChatError(_("Invalid keys from {name} – sending cancelled.").format(name=name))
                out[d["id"]] = C.unb64(d["enc_pub"], 32)
        return out, missing

    def recipients(self, cid, fresh=False):
        """Hintergrund: Empfaenger (zwischengespeichert bis chat.changed)"""
        c = self.cache.setdefault(cid, {"msgs": [], "more": False, "last_seq": 0, "loaded": False})
        if fresh or not c.get("rc"):
            c["rc"] = (client.get(f"api/chats/{cid}/recipients") or {}).get("recipients") or []
        return c["rc"]

    def verify_recipients(self, cid):
        """Hintergrund, beim Oeffnen eines Chats: Empfaenger frisch holen und pruefen - eine geaenderte Sicherheitsnummer
        wird so schon vor dem ersten Senden gemerkt (pending), nicht erst beim Sendeversuch (BUG-076)"""
        try:
            self.check_recipients(self.recipients(cid, fresh=True))
        except ChatError:
            pass                                          # geaendert -> pending; anderes meldet das Senden
        return True

    def upload_file(self, cid, data, name, mime):
        """Hintergrund: Datei verschluesseln und hochladen -> Eintrag fuer den Inhalt"""
        blob, key = chatmedia.encrypt(cid, data)          # v1: AD mit Chat-ID, v2: mit chat_ref
        j = client.json("POST", f"api/chats/{cid}/files", raw=blob, ctype="application/octet-stream", timeout=180)
        chatmedia.put_blob(j["id"], blob, cid)             # eigene Anhaenge nicht gleich wieder herunterladen
        return {"id": j["id"], "k": C.b64(key), "n": name, "m": mime or "application/octet-stream", "s": len(data)}

    def upload_attachments(self, cid, files, progress=None, cancelled=None, pending=None):
        """Hintergrund: Anhaenge [(name, mime, bytes | chatvideo.LocalVideo)] hochladen; Bilder bekommen w/h und ein
        Vorschaubild ("th", 2.1-c), Videos (2.4) Poster, Dauer und Abmessungen - solange die Anhang-Grenze je Nachricht
        reicht. Videos ueber limits.file_max gehen als saga-file/v2 (fortsetzbar). progress(index, text) aus diesem
        Thread; cancelled() -> True bricht ab (chatvideo.Cancelled). pending: Liste, in die laufende v2-Uploads kommen
        (nach dem Senden chatvideo.pending_drop). -> (Eintraege fuer den Inhalt, alle Datei-IDs)"""
        lim = self.limits or {}
        # Grenze fuer Datei-Kennungen je Nachricht (Anhaenge + Vorschaubilder): neuer Server "file_ids_per_msg" (20),
        # aeltere Server ohne das Feld zaehlen nur "files_per_msg" (10)
        nmax = int(lim.get("file_ids_per_msg") or lim.get("files_per_msg") or 10)
        out, ids, posters = [], [], []
        for idx, (name, mime, data) in enumerate(files):
            if isinstance(data, chatvideo.LocalVideo):
                e, poster = self.upload_video(cid, name, mime, data, lambda t, i=idx: progress and progress(i, t), cancelled, pending)
                posters.append((e, poster))
            elif isinstance(data, chatvideo.LocalFile):   # 4.11.: grosse Datei - ueber der v1-Grenze saga-file/v2
                e = self.upload_big_file(cid, name, mime, data, lambda t, i=idx: progress and progress(i, t), cancelled, pending)
            else:
                if cancelled and cancelled():
                    raise chatvideo.Cancelled()
                e = self.upload_file(cid, data, name, mime)
            ids.append(e["id"])
            out.append(e)
        for e, poster in posters:                         # Poster wie Vorschaubilder (v1, eigener Schluessel)
            if poster is None or len(ids) >= nmax:
                continue
            jpeg, tw, th = poster
            te = self.upload_file(cid, jpeg, "poster.jpg", "image/jpeg")
            e["th"] = {"id": te["id"], "k": te["k"], "m": "image/jpeg", "w": tw, "h": th, "s": len(jpeg)}
            ids.append(te["id"])
        for e, (name, mime, data) in zip(out, files):
            if isinstance(data, chatvideo.LocalFile) or not chatmedia.is_image(e):
                continue
            t = chatmedia.make_thumb(data)
            if t is None:
                continue
            tb, (w, h), (tw, th) = t
            e["w"], e["h"] = w, h
            if len(ids) >= nmax:
                continue                                 # kein Platz mehr: Empfaenger erzeugen das Vorschaubild selbst
            te = self.upload_file(cid, tb, "thumb.jpg", "image/jpeg")
            e["th"] = {"id": te["id"], "k": te["k"], "m": "image/jpeg", "w": tw, "h": th, "s": len(tb)}
            ids.append(te["id"])
        return out, ids

    def upload_big_file(self, cid, name, mime, v, progress=None, cancelled=None, pending=None):
        """Hintergrund (4.11.): Datei vom Pfad senden - bis zur v1-Grenze (file_max, ueber Servergrenzen hoechstens 10 MiB)
        als v1, darueber saga-file/v2 (blockweise aus der Datei, fortsetzbar). Ohne Poster/Dauer. -> Eintrag"""
        ch = self.chat(cid)
        size = os.path.getsize(v.path)
        how, n = chatfiles.send_plan(size, self.limits, is_fed(ch), ch.get("big_files") if isinstance(ch, dict) else None)
        mime = mime or "application/octet-stream"
        if how == "empty":
            raise ChatError(_("“{name}” is empty (0 bytes) and was not attached.").format(name=name))
        if how == "peer":
            raise ChatError(_("The other person's server can't take large files yet (at most {n} MB).").format(n=n))
        if how in ("server", "max"):
            raise ChatError(_("“{name}” is too large (at most {n} MB).").format(name=name, n=n))
        if cancelled and cancelled():
            raise chatvideo.Cancelled()
        if how == "v1":
            with open(v.path, "rb") as fh:
                data = fh.read()
            return self.upload_file(cid, data, name, mime)

        def prog(sent, total):
            if progress:
                progress(_("Uploading {pct} %").format(pct=int(sent * 100 / max(1, total))))
        r = chatvideo.upload(cid, v.path, prog, cancelled, self.limits)
        if pending is not None:
            pending.append(r["pending"])
        return {"id": r["id"], "k": r["k"], "n": name[:200], "m": mime, "s": size, "x": 2, "cs": r["cs"]}

    def upload_video(self, cid, name, mime, v, progress=None, cancelled=None, pending=None):
        """Hintergrund (2.4): Video senden - Metadaten und Poster per GStreamer (falls vorhanden), optional "optimiert"
        (verkleinerte Kopie), bis file_max als v1, darueber saga-file/v2. -> (Eintrag, (jpeg, w, h) | None)"""
        from . import videotools
        ch = self.chat(cid)
        path, tmp = v.path, None
        try:
            meta = videotools.probe(path)
            if v.optimize and videotools.can_optimize():
                tmp = chatvideo.tmp_path()
                if progress:
                    progress(_("Optimizing …"))
                videotools.optimize(path, tmp, meta, lambda x: progress and progress(_("Optimizing {pct} %").format(pct=int(x * 100))),
                                    cancelled)
                path, mime = tmp, "video/mp4"
                name = re.sub(r"\.[^.]{1,8}$", "", name) + "-720p.mp4"
                meta = videotools.probe(path) or meta
            size = os.path.getsize(path)
            how = chatvideo.plan(name, size, self.limits, ch, is_fed(ch))
            e = {"n": name[:200], "m": mime if (mime or "").startswith("video/") else "video/mp4", "s": size}
            if meta.get("dur"):
                e["dur"] = meta["dur"]
            if meta.get("w") and meta.get("h"):
                e["w"], e["h"] = int(meta["w"]), int(meta["h"])
                if meta.get("rot"):
                    e["rot"] = int(meta["rot"])
            if meta.get("vc"):
                e["vc"] = meta["vc"]
            fs = chatvideo.mp4_faststart(path)
            if fs is not None:
                e["fs"] = fs
            poster = None
            try:
                poster = videotools.poster(path, meta) if meta.get("video") else None
            except Exception:  # noqa: BLE001 - ohne Poster senden
                poster = None
            if how == "v1":
                if cancelled and cancelled():
                    raise chatvideo.Cancelled()
                with open(path, "rb") as fh:
                    data = fh.read()
                e1 = self.upload_file(cid, data, name, e["m"])
                e["id"], e["k"] = e1["id"], e1["k"]
            else:
                def prog(sent, total):
                    if progress:
                        progress(_("Uploading {pct} %").format(pct=int(sent * 100 / max(1, total))))
                r = chatvideo.upload(cid, path, prog, cancelled, self.limits)
                e["id"], e["k"], e["x"], e["cs"] = r["id"], r["k"], 2, r["cs"]
                if pending is not None:
                    pending.append(r["pending"])
            return e, poster
        finally:
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def send(self, cid, body, reply_to=None, kind="msg", file_ids=None, extra=None):
        """Hintergrund: verschluesseln, signieren, an alle aktuellen Empfaenger versiegeln, senden. 409 (Mitglieder/Geraete
        geaendert) -> einmal neu versiegeln. extra: weitere Felder des Sende-Bodys (nicht signiert, z. B. ai_reply).
        -> (Antwort mit "id" der Nachricht, nicht eingerichtete Namen)"""
        k = self.keys
        if not k:
            raise ChatError(_("Chats on this device"))
        ch = self.chat(cid)
        if is_fed(ch):
            return self.send_v2(ch, body, reply_to=reply_to, kind=kind, file_ids=file_ids, extra=extra)
        rc = self.recipients(cid)
        rmap, missing = self.check_recipients(rc)
        enc = C.encrypt(cid, self.uid, k["device"], body, rmap, reply_to=reply_to)
        key = enc.pop("_key")
        req = {x: enc[x] for x in ("id", "ts", "sender_device", "body_ct", "sig", "keys")}
        if reply_to:
            req["reply_to"] = reply_to
        if kind != "msg":
            req["kind"] = kind
        if file_ids:
            req["files"] = list(file_ids)
        for k2, v2 in (extra or {}).items():
            req[k2] = v2
        for attempt in range(2):
            try:
                resp = client.json("POST", f"api/chats/{cid}/messages", req)
                resp = resp if isinstance(resp, dict) else {}
                resp.setdefault("id", req["id"])
                return resp, missing
            except APIError as e:
                changed = e.code == 409 and isinstance(e.data, dict) and e.data.get("chat_changed")
                if attempt == 0 and (changed or e.code == 400):
                    # (2.5) inzwischen auf Stufe 3 umgestellt (409 chat_changed waehrend des Sendens; 400, wenn die eigene
                    # Liste noch v1 zeigt - z. B. chat.changed verpasst): Chat neu laden, dann im Format v2 senden
                    try:
                        nc = (client.get(f"api/chats/{cid}?device={self.device_id}") or {}).get("chat")
                    except APIError:
                        nc = None
                    if isinstance(nc, dict) and is_fed(nc):
                        self._note_ref(nc)
                        GLib.idle_add(lambda nc=dict(nc): (self._merge_new(nc), False)[1])
                        return self.send_v2(nc, body, reply_to=reply_to, kind=kind, file_ids=file_ids, extra=extra)
                    if changed:
                        raise ChatError(str(e), e.code, e.data) from e
                if e.code == 409 and attempt == 0 and isinstance(e.data, dict) and isinstance(e.data.get("recipients"), list):
                    self.cache.setdefault(cid, {})["rc"] = e.data["recipients"]
                    rmap, missing = self.check_recipients(e.data["recipients"])
                    req["keys"] = C.reseal(key, rmap)
                    continue
                raise ChatError(str(e), e.code, e.data) from e
        raise ChatError(_("The members or their devices have changed – please send again."))

    # --- Chats ueber Servergrenzen (2.3, saga-chat/v2) ----------------------------------------------------------------
    def fed_certs_soon(self):
        """Zertifikate v2 still im Hintergrund hochladen (nach dem Entsperren, neuem/entferntem Geraet, chat.keys.changed)"""
        if self.ready:
            bg(self.fed_certs, error=lambda e: None)

    def fed_certs(self):
        """Hintergrund (docs/APP-API-FED.md 3.1): Handle-Zertifikat und Geraete-Zertifikate v2 signieren, danach die signierte
        Liste der aktiven Geraete. Andere eigene Geraete nur, wenn ihr v1-Zertifikat zum eigenen Identitaetsschluessel passt
        (der Server kann so keine fremden Geraete unterschieben). Aeltere Server (404): nichts zu tun. -> Stand oder None"""
        k = self.keys
        if not k:
            return None
        try:
            v = client.get("api/chat/v2/me")
        except APIError as e:
            if e.code in (400, 404):
                return None
            raise
        if not isinstance(v, dict) or not self._handle_ok(v.get("handle")):
            return None                                   # Foederation aus bzw. noch kein Handle: nichts zu signieren
        self.my_handle = v["handle"]
        r = v
        if v.get("need") and self.my_handle:
            h = self.my_handle
            body = {}
            if not v.get("cert_ok"):
                body["handle_sig"] = C.b64(C.handle_sig(h, k["ident_sk"], k["ident_pk"], k["backup_pk"]))
            missing = set(v.get("missing") or [])
            devs = {}
            if missing:
                me = client.get(f"api/chat/me?device={self.device_id}") or {}
                ip = C.b64(k["ident_pk"])
                if k["device"]["id"] in missing:
                    devs[k["device"]["id"]] = C.b64(C.device_sig_v2(h, k["ident_sk"], k["device"]))
                for d in me.get("devices") or []:
                    if not isinstance(d, dict) or d.get("revoked") or d.get("id") == k["device"]["id"] or d.get("id") not in missing:
                        continue
                    if not C.device_ok(self.uid, ip, d):          # nur Geraete mit gueltigem v1-Zertifikat
                        continue
                    try:
                        devs[d["id"]] = C.b64(C.device_sig_v2(h, k["ident_sk"], {"id": d["id"], "enc_pk": C.unb64(d["enc_pub"], 32),
                                                                                "sign_pk": C.unb64(d["sign_pub"], 32)}))
                    except C.CryptoError:
                        continue
            if devs:
                body["devices"] = devs
            if body:
                r = client.json("PUT", "api/chat/v2/cert", body) or {}
        if isinstance(r, dict) and r.get("handle") and r.get("cert_ok") and not r.get("device_set_ok") and r.get("device_set_want"):
            ver = int((r.get("device_set") or {}).get("ver") or 0) + 1
            r = client.json("PUT", "api/chat/v2/cert", {"device_set": C.devices_sig(r["handle"], k["ident_sk"], ver,
                                                                                     list(r["device_set_want"]))}) or r
        return r

    @staticmethod
    def fed_handles(c):
        return [m["handle"] for m in (c or {}).get("members") or [] if isinstance(m, dict) and isinstance(m.get("handle"), str)
                and ChatState._handle_ok(m["handle"])]

    def fed_keys(self, handles, fresh=False):
        """Hintergrund: Schluessel zu Handles ueber den eigenen Server holen, selbst pruefen, TOFU anwenden.
        -> {handle: {"keys": gepruefte Schluessel | None, "trust": trust|warn|block|reject|missing, "stale", "stored"}}"""
        hs = [h for h in dict.fromkeys(handles or []) if self._handle_ok(h)]
        if not hs:
            return {}
        got = {}
        for i in range(0, len(hs), 20):                   # hoechstens 20 je Abfrage - grosse Gruppen (2.3) in Teilen
            q = urllib.parse.quote(",".join(hs[i:i + 20]), safe=",~@:")
            r = client.get(f"api/chat/v2/keys?handles={q}" + ("&fresh=1" if fresh else "")) or {}
            if isinstance(r.get("keys"), dict):
                got.update({h: v for h, v in r["keys"].items() if h in hs[i:i + 20]})
        k = self.keys
        out = {}
        for h in hs:
            e = got.get(h)
            if not e:
                out[h] = {"keys": None, "trust": "missing"}
                continue
            kk = C.check_keys_v2(h, e)
            if kk is None:
                out[h] = {"keys": None, "trust": "reject"}
                continue
            if h == self.my_handle:                       # eigene Schluessel: muessen zu diesem Geraet passen
                out[h] = {"keys": kk, "trust": "trust" if k and kk["ident_pk"] == k["ident_pk"] else "reject"}
                continue
            res, store, st = tofu_for(self.uid, h, kk["ident_pub"], kk["ver"])
            if store is not None:
                trust2_set(self.uid, h, store)
            out[h] = {"keys": kk, "trust": res, "stale": bool(e.get("stale")), "stored": store or st}
        self.fk.update(out)
        return out

    def fed_verify(self, handle, ident_pub, verified):
        """"Ueberprueft" (Sicherheitsnummer verglichen) bzw. Warnung bestaetigen ("Verstanden": nicht ueberprueft, Warnung weg)"""
        st = trust2_get(self.uid, handle) or {}
        f = self.fk.get(handle)
        dver = int(st.get("dver") or 0) if st.get("ident") == ident_pub else 0
        if f and f.get("keys") and f["keys"].get("ident_pub") == ident_pub:       # gerade gesehene Geraete-Liste gilt als bekannt
            dver = max(dver, int(f["keys"].get("ver") or 0))
        trust2_set(self.uid, handle, {"ident": ident_pub, "verified": bool(verified), "dver": dver})
        if f and f.get("keys") and f["keys"].get("ident_pub") == ident_pub:
            f["trust"] = "trust"
            f["stored"] = trust2_get(self.uid, handle)

    def fed_load(self, c, fresh=False):
        """Hintergrund: Schluessel aller Mitglieder eines v2-Chats (Kopf, Warnung, Echtheit)"""
        self._adopt_handle(c)
        return self.fed_keys(self.fed_handles(c), fresh)

    def _adopt_handle(self, c):
        if not self.my_handle and self._handle_ok((c or {}).get("my_handle")):
            self.my_handle = c["my_handle"]

    def fed_problems(self, c):
        """Mitglieder (nicht ich) mit Warnung, Blockade oder ungueltigen Schluesseln -> [(mitglied, trust)]"""
        out = []
        for m in (c or {}).get("members") or []:
            if not isinstance(m, dict) or m.get("me") or not m.get("handle") or m.get("handle") == (c or {}).get("my_handle"):
                continue
            f = self.fk.get(m["handle"])
            if f and f.get("trust") in ("warn", "block", "reject"):
                out.append((m, f["trust"]))
        return out

    def fed_verified(self, handle):
        f = self.fk.get(handle) or {}
        st = f.get("stored") or {}
        return bool(f.get("keys") and f.get("trust") == "trust" and st.get("verified") and st.get("ident") == f["keys"].get("ident_pub"))

    def send_v2(self, ch, body, reply_to=None, kind="msg", file_ids=None, extra=None):
        """Hintergrund (docs/APP-API-FED.md 6.4): Empfaenger = aktive Geraete aus den selbst geprueften Schluesseln aller
        Mitglieder (+ backup:<handle>); bei Warnung/Blockade/ungueltig nicht senden. 409 mit handles -> einmal frisch.
        -> (Antwort {ok, seq, fseq, pending?, id}, Namen ohne Schluessel)"""
        k = self.keys
        cid = ch["id"]
        self._adopt_handle(ch)
        my = ch.get("my_handle") or self.my_handle
        if not self._handle_ok(my):
            raise ChatError(_("Your keys for chats across servers aren't ready yet – please try again in a moment."))
        extra = dict(extra or {})
        ai = extra.pop("ai", None)
        ai = ai if isinstance(ai, str) and re.fullmatch(r"[0-9a-f]{64}", ai) else None
        hs = self.fed_handles(ch)
        if my not in hs:
            hs.append(my)
        for attempt in range(2):
            if attempt and ch.get("kind") != "dm":           # Gruppe/Seiten-Chat (2.3): erst die aktuelle Mitgliederliste
                try:
                    nc = (client.get(f"api/chats/{cid}?device={self.device_id}") or {}).get("chat")
                except APIError:
                    nc = None
                if isinstance(nc, dict) and isinstance(nc.get("members"), list):
                    ch["members"] = nc["members"]
                    hs = self.fed_handles(ch)
                    if my not in hs:
                        hs.append(my)
            fk = self.fed_keys(hs, fresh=attempt > 0)
            mine = fk.get(my) or {}
            if not mine.get("keys") or mine.get("trust") != "trust":
                self.fed_certs()                              # eigene Zertifikate v2 fehlen noch: hochladen, frisch holen
                fk = self.fed_keys(hs, fresh=True)
                mine = fk.get(my) or {}
                if not mine.get("keys") or mine.get("trust") != "trust":
                    raise ChatError(_("Your keys for chats across servers aren't ready yet – please try again in a moment."))
            bad = [(m, t) for m, t in self.fed_problems(ch)]
            if bad:
                m0 = bad[0][0]
                if bad[0][1] == "warn":
                    raise SafetyChanged(m0.get("handle"), m0.get("name") or m0.get("handle"))
                raise ChatError(_("Sending to {name} is blocked until you compare the safety number again.").format(
                    name=", ".join(m.get("name") or "?" for m, _t in bad)))
            ents = [fk[h]["keys"] for h in hs if (fk.get(h) or {}).get("keys")]
            missing = [m.get("name") or m.get("handle") for m in ch.get("members") or []
                       if isinstance(m, dict) and not m.get("me") and m.get("handle") != my and not (fk.get(m.get("handle")) or {}).get("keys")]
            enc = C.encrypt_v2(ch.get("ref") or "", my, k["device"], body, C.recipients_v2(ents), reply_to=reply_to, ai=ai)
            enc.pop("_key")
            req = dict(enc)
            if kind != "msg":
                req["kind"] = kind
            if file_ids:
                req["files"] = list(file_ids)
            req.update(extra)
            try:
                resp = client.json("POST", f"api/chats/{cid}/messages", req)
            except APIError as e:
                if e.code == 409 and attempt == 0 and isinstance(e.data, dict) and e.data.get("handles"):
                    continue
                if e.code == 409:
                    raise FedNotDelivered(str(e) or _("Not delivered."), e.code, e.data) from e
                raise ChatError(str(e), e.code, e.data) from e
            resp = resp if isinstance(resp, dict) else {}
            resp.setdefault("id", req["id"])
            if not resp.get("pending"):                  # ohne pending = vom Heim bestaetigt (Server bis 2.3.0: kein Ereignis)
                GLib.idle_add(self._post_confirmed, cid, req["id"])
            if isinstance(resp.get("fseq"), int) and not isinstance(resp.get("fseq"), bool):
                GLib.idle_add(self._post_fseq, cid, req["id"], resp["fseq"])
            return resp, missing
        raise ChatError(_("The members or their devices have changed – please send again."))

    def resend(self, cid, m, done=None, error=None):
        """"Erneut senden" (2.3): nicht zugestellte eigene Nachricht neu verschluesseln und senden, die alte loeschen"""
        body = m.get("body")
        if not isinstance(body, dict):
            return

        def reup(fid):
            """Anhaenge der alten Nachricht bleiben beim Server an sie gebunden (neue Nachricht: 400 "Anhang nicht gefunden")
            -> denselben Ciphertext (gleicher Chat, gleicher Schluessel) als neue Datei hochladen"""
            blob = chatmedia.get_blob(fid, cid=cid)
            j = client.json("POST", f"api/chats/{cid}/files", raw=blob, ctype="application/octet-stream", timeout=180)
            chatmedia.put_blob(j["id"], blob, cid)
            return j["id"]

        def work():
            fids = []
            nb = dict(body)
            nfiles = []
            for f in body.get("files") or []:
                if isinstance(f, dict) and f.get("id"):
                    f = dict(f, id=chatvideo.copy_v2(cid, f) if chatvideo.fmt(f) == 2 else reup(f["id"]))
                    fids.append(f["id"])
                    th = chatmedia.thumb_ref(f)
                    if th and th.get("id"):
                        f["th"] = dict(th, id=reup(th["id"]))
                        fids.append(f["th"]["id"])
                nfiles.append(f)
            if "files" in body:
                nb["files"] = nfiles
            r = self.send(cid, nb, reply_to=m.get("reply_to"), file_ids=fids or None)
            try:
                client.request("DELETE", f"api/chats/{cid}/messages/{m['id']}")
            except APIError:
                pass
            return r

        def fin(r):
            c = self.cache.get(cid)
            if c:
                c["msgs"] = [x for x in c["msgs"] if x.get("id") != m.get("id")]
            self.load_messages(cid)
            self._list_soon()
            if done:
                done(r)
        bg(work, done=fin, error=error)

    def answer_request(self, cid, action, scope="person", done=None, error=None):
        """Nachrichtenanfrage: accept | decline | block (scope person | instance) - POST /api/chats/{id}/request"""
        def fin(j):
            if action == "accept":
                self.load_chat(cid)
            else:
                self.purge(cid, drop=True)
                self.emit("chat-gone", cid, "hidden", "")
            self.load_chats()
            if done:
                done(j)
        bg(client.json, "POST", f"api/chats/{cid}/request", {"action": action, "scope": "instance" if scope == "instance" else "person"},
           done=fin, error=error)

    def load_blocks(self, done, error=None):
        """GET /api/chat/blocks -> Liste [{target, kind, name, host, label, created}] (aeltere Server: Fehler -> error)"""
        bg(client.get, "api/chat/blocks", done=lambda j: done([b for b in (j or {}).get("blocks") or [] if isinstance(b, dict)]),
           error=error)

    def unblock(self, target, done=None, error=None):
        bg(client.request, "DELETE", "api/chat/blocks?target=" + urllib.parse.quote(str(target), safe=""), done=done, error=error)

    def fetch_file(self, cid, f):
        """Hintergrund: Anhang (v1) laden und entschluesseln -> Bytes; v2 nur als Strom (save_file)"""
        if chatvideo.fmt(f) != 1:
            raise ChatError(_("Open with a newer Saga version"))
        return chatmedia.original(cid, f)

    def save_file(self, cid, f, write, progress=None, cancelled=None):
        """Hintergrund: Anhang entschluesselt schreiben (write(bytes)); v2 (2.4) als Strom, Block fuer Block"""
        x = chatvideo.fmt(f)
        if x == 2:
            return chatvideo.save(cid, f, write, progress, cancelled)
        if x != 1:
            raise ChatError(_("Open with a newer Saga version"))
        data = chatmedia.original(cid, f)
        write(data)
        return len(data)

    def delete_message(self, cid, mid, done=None, error=None):
        def fin(_r):
            c = self.cache.get(cid)
            if c:
                c["msgs"] = [m for m in c["msgs"] if m["id"] != mid]
            self.emit("messages", cid)
            if done:
                done()
        bg(client.request, "DELETE", f"api/chats/{cid}/messages/{mid}", done=fin, error=error)

    def patch(self, cid, fields, done=None, error=None):
        def fin(j):
            ch = (j or {}).get("chat")
            if isinstance(ch, dict):
                self._merge(ch)
            if done:
                done(ch)
        bg(client.json, "PATCH", f"api/chats/{cid}", fields, done=fin, error=error)

    def _pres_check(self):
        """(2.4) Liste bzw. Chat neu (z. B. Anfrage angenommen): Online-Abo nachziehen, wenn sich die sichtbaren Personen
        dadurch aendern - sonst bliebe das Gegenueber bis zum naechsten Oeffnen ohne Online-Anzeige"""
        if self._pres_src and self.presence_want() != self._pres_users:
            self._pres_soon()

    def _merge(self, ch):
        self._note_ref(ch)
        h2u_note(self.uid, [ch])
        if "_desc" not in ch and "_avf" not in ch:
            self._grp_info([ch])
        old = self.chat(ch.get("id"))
        if old is not None and old is not ch:                # eben neu aufgenommen (dasselbe dict): nichts zu mischen,
            keep = {k: old[k] for k in ("_title", "_desc", "_avf") if k in old}   # clear() wuerde es leeren (BUG-030)
            old.clear()
            old.update(ch)
            for k, v in keep.items():
                if k not in ch and (k == "_title" or isinstance(ch.get("desc_msg" if k == "_desc" else "avatar_msg"), dict)):
                    old[k] = v
        self.emit("chat-changed", ch.get("id"))
        self.emit("changed")
        self._pres_check()

    def _merge_new(self, ch):
        if self.chat(ch.get("id")) is None:
            self.chats.insert(0, ch)
        self._merge(ch)

    # --- Chat-Grundlagen (2.5): Reaktionen, Bearbeiten, Sprachnachrichten ----------------------------------------------------
    def _cached(self, cid, mid):
        return next((m for m in (self.cache.get(cid) or {}).get("msgs") or [] if m.get("id") == mid), None)

    def react(self, cid, mid, emoji, error=None):
        """Eigene Reaktion setzen ('' = zuruecknehmen): sofort anzeigen, gebuendelt senden (nur die letzte Wahl innerhalb von
        500 ms geht raus). error(text) im Hauptthread, wenn es nicht geklappt hat"""
        ch, m = self.chat(cid), self._cached(cid, mid)
        if not can_react(ch, m) or (emoji and not C.emoji_ok(emoji)):
            return False
        me = ch.get("my_handle") or self.my_handle
        m["rx"] = [x for x in m.get("rx") or [] if x.get("by") != me] + ([{"by": me, "e": emoji, "ts": int(time.time() * 1000)}] if emoji else [])
        self.emit("reactions", cid)
        t = self._rx_timers = getattr(self, "_rx_timers", {})
        if mid in t:
            GLib.source_remove(t.pop(mid)[0])

        def fire():
            t.pop(mid, None)
            k = self.keys
            if not k:
                return False

            def work():
                r = C.encrypt_reaction(m["_k"], ch.get("ref") or "", mid, me, k["device"], emoji)
                client.json("PUT", f"api/chats/{cid}/messages/{urllib.parse.quote(mid)}/reaction",
                            {"dev": r["dev"], "ts": r["ts"], "ct": r["ct"], "sig": r["sig"]})
                return r

            def fin(r):
                m["rx_raw"] = [x for x in m.get("rx_raw") or [] if x.get("by") != me] + [r]

            def err(e):
                if error:
                    error(_("Reaction not sent: {err}").format(err=e))
                self._rx_reopen(cid, [m])
            bg(work, done=fin, error=err)
            return False
        t[mid] = (GLib.timeout_add(REACT_DEBOUNCE_MS, fire), emoji)
        return True

    def _rx_reopen(self, cid, msgs):
        """Reaktionen (rx_raw) dieser Nachrichten neu pruefen und oeffnen (Hintergrund), dann neu zeichnen"""
        ch = self.chat(cid)
        if not ch or not msgs:
            return
        pend = set(getattr(self, "_rx_timers", {}))

        def work():
            pks = self.rx_pks()
            return [(m, self._open_rx(ch, m, m.get("rx_raw") or [], pks)) for m in msgs]

        def fin(res):
            for m, rx in res:
                if m.get("id") not in pend:              # eigene, noch nicht gesendete Wahl nicht ueberschreiben
                    m["rx"] = rx
            self.emit("reactions", cid)
        bg(work, done=fin, error=lambda e: None)

    def _react_live(self, cid, d):
        """chat.react {chat_id, items: [{id, by, dev, ts, ct, sig}]} bzw. {more: true, mids}"""
        c = self.cache.get(cid)
        if not c or not c.get("loaded"):
            return
        if d.get("more"):
            mids = [x for x in d.get("mids") or [] if isinstance(x, str) and self._cached(cid, x)][:100]
            if not mids:
                return

            def fin(j):
                hit = []
                for mid, lst in ((j or {}).get("reactions") or {}).items():
                    m = self._cached(cid, mid)
                    if m is not None and isinstance(lst, list):
                        m["rx_raw"] = [x for x in lst if isinstance(x, dict)]
                        hit.append(m)
                self._rx_reopen(cid, hit)
            bg(client.get, f"api/chats/{cid}/reactions?mids=" + ",".join(urllib.parse.quote(x) for x in mids), done=fin, error=lambda e: None)
            return
        per = {}
        for x in d.get("items") or []:
            if isinstance(x, dict) and isinstance(x.get("id"), str) and self._cached(cid, x["id"]) is not None:
                per.setdefault(x["id"], []).append({k: x.get(k) for k in ("by", "dev", "ts", "ct", "sig")})
        hit = []
        for mid, items in per.items():
            m = self._cached(cid, mid)
            by = {x.get("by"): x for x in m.get("rx_raw") or []}
            for x in items:
                if x["by"] not in by or (by[x["by"]].get("ts") or 0) < (x.get("ts") or 0):
                    by[x["by"]] = x
            m["rx_raw"] = list(by.values())
            hit.append(m)
        self._rx_reopen(cid, hit)

    def _edited_live(self, cid, d):
        """chat.edited {chat_id, id, seq, edit_seq}: das Original neu holen (mit edit) und neu entschluesseln"""
        m = self._cached(cid, d.get("id"))
        if m is None or not isinstance(m.get("seq"), int):
            return
        ch = self.chat(cid)

        def work():
            # before=seq+1 (nicht after=seq-1: after=0 liefert beim Server die neuesten statt ab Anfang - erste Nachricht)
            j = client.get(f"api/chats/{cid}/messages?device={self.device_id}&calls=1&limit=1&before={m['seq'] + 1}") or {}
            x = next((y for y in j.get("messages") or [] if isinstance(y, dict) and y.get("id") == m["id"]), None)
            return self._decode(cid, x, j.get("devices"), j.get("idents"), ch) if x else None

        def fin(n):
            if n is None or self._cached(cid, m["id"]) is not m:
                return
            for k in ("text", "body", "edited_at", "edit_n", "orig_text", "state"):
                if k in n:
                    m[k] = n[k]
            self.emit("messages", cid)
        bg(work, done=fin, error=lambda e: None)

    def send_edit(self, cid, mid, text, done=None, error=None):
        """Eigene Nachricht bearbeiten: v2-Nachricht kind 'edit' mit edit_of und Inhalt {edit, t} an die aktuellen
        Empfaenger (keine Anhaenge, keine Antwort). Danach sofort den neuen Text zeigen."""
        ch, m = self.chat(cid), self._cached(cid, mid)
        if not can_edit(ch, m, lim=x3_limits(self.me)):
            if error:
                error(_("This message can't be edited (any more)."))
            return

        def work():
            return self.send_v2(ch, {"edit": mid, "t": text}, kind="edit", extra={"edit_of": mid})

        def fin(_r):
            if "orig_text" not in m:
                m["orig_text"] = m.get("text")
            m["text"] = text
            if isinstance(m.get("body"), dict):
                m["body"] = dict(m["body"], text=text)
            m["edited_at"] = time.time()
            m["edit_n"] = int(m.get("edit_n") or 0) + 1
            self.emit("messages", cid)
            self._list_soon()
            if done:
                done()
        bg(work, done=fin, error=lambda e: error and error(str(e)))

    def send_voice(self, cid, data, dur, wf, reply_to=None, progress=None, cancelled=None):
        """Hintergrund: Sprachnachricht (Ogg/Opus) als saga-file/v2 hochladen und als Anhang {voice, dur, wf} senden.
        -> wie send()"""
        lim = x3_limits(self.me)
        if len(data) > lim["voice_max_bytes"]:
            raise ChatError(_("Voice message too large."))
        path = chatvideo.tmp_path(".ogg")
        pend = None
        try:
            with open(path, "wb") as fh:
                fh.write(data)
            r = chatvideo.upload(cid, path, progress, cancelled, self.limits)
            pend = r.get("pending")
            f = {"id": r["id"], "k": r["k"], "n": "voice.ogg", "m": "audio/ogg; codecs=opus", "s": len(data), "x": 2, "cs": r["cs"],
                 "voice": True, "dur": round(float(dur), 1), "wf": C.b64(bytes(wf))}
            out = self.send(cid, {"v": 1, "type": "text", "text": "", "files": [f]}, reply_to=reply_to, file_ids=[r["id"]])
            chatvideo.pending_drop(pend)
            return out
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    def load_chat(self, cid, done=None, error=None):
        def fin(j):
            ch = (j or {}).get("chat")
            if isinstance(ch, dict):
                self._note_ref(ch)
                self._free_titles([ch])
                self._grp_info([ch])
                if self.chat(cid) is None:
                    self.chats.insert(0, ch)
                self._merge(ch)
            if done:
                done(ch)
        bg(client.get, f"api/chats/{cid}?device={self.device_id}", done=fin, error=error)

    def new_chat(self, body, done, error):
        def fin(j):
            ch = (j or {}).get("chat") or {}
            self._note_ref(ch)
            if self.chat(ch.get("id")) is None and ch:
                self.chats.insert(0, ch)
            self.emit("changed")
            done(ch)
        bg(client.json, "POST", "api/chats", dict(body, device=self.device_id), done=fin, error=error)

    # --- Gruppeninfo und Kontakte (2.5, docs/APP-API-CHAT.md 6 und 7) ---------------------------------------------------
    def set_admin(self, cid, who, on, done=None, error=None):
        """PATCH /api/chats/{cid}/members/{who} {admin} -> 200 {chat} (neue Liste); who = members[].username"""
        def fin(j):
            ch = (j or {}).get("chat")
            if isinstance(ch, dict):
                self._free_titles([ch])
                self._grp_info([ch])
                self._merge(ch)
            if done:
                done(ch)
        bg(client.json, "PATCH", f"api/chats/{cid}/members/{urllib.parse.quote(str(who), safe='')}", {"admin": bool(on)},
           done=fin, error=error)

    def load_contacts(self, done, error=None, limit=30):
        """GET /api/chat/contacts?limit= -> done([kontakt, ...]) (zuletzt zuerst)"""
        bg(client.get, f"api/chat/contacts?limit={int(limit)}", done=lambda j: done(contacts_sorted((j or {}).get("contacts"))),
           error=error or (lambda e: done([])))

    def drop_contact(self, ref, done=None, error=None):
        """DELETE /api/chat/contacts/{ref} (URL-kodiert, '@' erlaubt) - ausgeblendet bis zu einem neuen gemeinsamen Chat"""
        bg(client.request, "DELETE", "api/chat/contacts/" + urllib.parse.quote(str(ref), safe="@~"),
           done=lambda _r: done and done(), error=error)

    # --- Archivieren und Loeschen (2.1, docs/APP-API-CHAT.md) -----------------------------------------------------------
    @staticmethod
    def can_archive(c):
        """Server kann archivieren (Feld "archived" in der Chat-Liste) - aeltere Server: Funktion ausblenden"""
        return isinstance(c, dict) and "archived" in c

    @staticmethod
    def can_delete(c):
        """Server kann Chats loeschen (Feld "delete_for_all", auch wenn es null ist)"""
        return isinstance(c, dict) and "delete_for_all" in c

    def set_archived(self, cid, on, done=None, error=None):
        """PATCH /api/chats/{cid} {archived} (nur fuer mich); danach Liste und Ungelesen-Zahl (ohne Archiv) neu"""
        def fin(ch):
            self.load_chats()
            if done:
                done(ch)
        self.patch(cid, {"archived": bool(on)}, done=fin, error=error)

    def delete_chat(self, cid, scope="me", leave=False, done=None, error=None):
        """DELETE /api/chats/{cid}?scope=me|all; leave (freie Gruppe, nur mit "me"): danach austreten.
        Lokal: Zwischenspeicher bis zur Grenze leeren, Direkt-Chat bzw. geloeschten Chat aus der Liste. done(antwort)"""
        scope = "all" if scope == "all" else "me"
        c0 = self.chat(cid) or {}
        me = self.uid

        def work():
            r = client.json("DELETE", f"api/chats/{cid}?scope={scope}") or {}
            if leave and scope == "me" and not r.get("removed"):
                client.request("DELETE", f"api/chats/{cid}/members/{urllib.parse.quote(me, safe='')}")
                r = dict(r, left=True)
            return r

        def fin(r):
            r = r if isinstance(r, dict) else {}
            if r.get("removed") or r.get("left") or r.get("hidden") or (scope == "me" and c0.get("kind") == "dm"):
                self.purge(cid, drop=True)
                self.emit("chat-gone", cid, "removed" if r.get("removed") or r.get("left") else "hidden", "")
            else:
                upto = r.get("cleared_seq") if scope == "me" else None
                self.purge(cid, upto=upto if isinstance(upto, int) else None)
                c = self.chat(cid)
                if c is not None:
                    if isinstance(upto, int):
                        c["cleared_seq"] = max(int(c.get("cleared_seq") or 0), upto)
                    if r.get("archived"):
                        c["archived"] = True
                self.emit("chat-gone", cid, "cleared", "")
                self.emit("changed")
            self.load_chats()
            if done:
                done(r)
        bg(work, done=fin, error=error)

    @staticmethod
    def _file_ids(msgs):
        out = set()
        for m in msgs:
            for f in m.get("files") or []:
                if isinstance(f, dict):
                    out.add(f.get("id"))
                    th = chatmedia.thumb_ref(f)
                    if th:
                        out.add(th.get("id"))
        return {x for x in out if isinstance(x, str) and x}

    def purge(self, cid, upto=None, drop=False):
        """Lokale Daten eines Chats wirklich loeschen (2.1): entschluesselte Nachrichten bis upto (None = alles Bekannte),
        Anhaenge/Vorschaubilder im Speicher und auf der Platte, Tipp-Anzeige, laufende KI-Antwort, Benachrichtigungen
        (Glocke + Desktop-Mitteilung). drop: der Chat ist ganz weg (aus Liste und Zwischenspeicher)."""
        c = self.cache.get(cid) or {}
        msgs = c.get("msgs") or []
        if upto is None or drop:
            ch = self.chat(cid) or {}
            upto = max([m.get("seq") or 0 for m in msgs] + [int(ch.get("last_seq") or 0), int(c.get("last_seq") or 0),
                                                              int(upto or 0)])
        gone = [m for m in msgs if (m.get("seq") or 0) <= upto]
        kept = [] if drop else [m for m in msgs if (m.get("seq") or 0) > upto]
        chatmedia.purge_chat(cid, fids=self._file_ids(gone), keep=self._file_ids(kept))
        chatvideo.purge_chat(cid, keep=self._file_ids(kept))
        for m in gone:
            m.clear()                                     # Klartext nicht ueber andere Verweise weiter halten
        if drop:
            self.cache.pop(cid, None)
            self.chats = [x for x in self.chats if x.get("id") != cid]
        elif c:
            c["msgs"] = kept
            c["floor"] = max(int(c.get("floor") or 0), upto)
            c["more"] = False if not kept else c.get("more")
            c.pop("error", None)
        self.typing.pop(cid, None)
        p = self.ai_pending.pop(cid, None)
        if p and p.get("stream"):
            p["stream"].cancel()
        from .notifications import notifications
        notifications.drop_chat(cid)
        from gi.repository import Gio
        app = Gio.Application.get_default()
        if app is not None:
            app.withdraw_notification(f"chat-{cid}")
        if p:
            self.emit("ai-pending", cid)
        self.emit("messages", cid)
        if drop:
            self.emit("changed")

    def _cleared_live(self, d):
        """Live chat.cleared: scope "me" (anderes eigenes Geraet oder dieses) bzw. "all" (jemand hat den Verlauf fuer alle
        geloescht)"""
        cid = d.get("chat_id")
        if not isinstance(cid, int):
            return
        c = self.chat(cid)
        if d.get("scope") == "me":
            upto = d.get("cleared_seq") if isinstance(d.get("cleared_seq"), int) else None
            if (c or {}).get("kind") == "dm":
                self.purge(cid, upto=upto, drop=True)
                self.emit("chat-gone", cid, "hidden", "")
            else:
                self.purge(cid, upto=upto)
                if c is not None:
                    c["archived"] = True
                    if upto is not None:
                        c["cleared_seq"] = max(int(c.get("cleared_seq") or 0), upto)
                self.emit("chat-gone", cid, "cleared", "")
            self._list_soon()
            return
        by = d.get("by") if isinstance(d.get("by"), dict) else {}
        name = "" if by.get("username") == self.uid else str(by.get("name") or by.get("username") or "")
        self.purge(cid)
        self.emit("chat-gone", cid, "cleared", name)
        if self.ready:
            self.load_chat(cid, error=lambda e: self._gone(cid, e))   # neue Grenze cleared_seq
            if (self.cache.get(cid) or {}).get("loaded"):
                self.load_messages(cid)
        self._list_soon()

    def _removed_live(self, d):
        """Live chat.removed: Chat fuer alle geloescht - schliessen, aus Liste und Zwischenspeicher"""
        cid = d.get("chat_id")
        if not isinstance(cid, int):
            return
        by = d.get("by") if isinstance(d.get("by"), dict) else {}
        name = "" if by.get("username") == self.uid else str(by.get("name") or by.get("username") or "")
        self.purge(cid, drop=True)
        self.emit("chat-gone", cid, "removed", name)
        self._list_soon()

    # --- KI im Chat (2.1): nur auf Zuruf ------------------------------------------------------------------------------
    def ai_on(self, c):
        """Ist die KI in diesem Chat erlaubt (Chat-Schalter) und bietet der Server sie mir an?"""
        from .assistant import ai
        return bool((c or {}).get("ai")) and ai.chat_allowed

    def ask_ai(self, cid, text, qid, on_error=None):
        """Nach dem Senden einer Nachricht mit @Name: Frage + Verlauf an POST /api/chats/{cid}/ai, Antwort mitlaufend in
        ai_pending[cid] (Signal "ai-pending"), dann als verschluesselte Nachricht mit Beleg (ai_reply) an alle senden.
        Die App muss bis "done" offen bleiben - sonst gibt es keine Antwort im Chat. -> gestartet?"""
        from .assistant import Stream, ai_name
        if cid in self.ai_pending:
            return False
        name = ai_name()
        hist = aichat.history((self.cache.get(cid) or {}).get("msgs"), qid, name)
        body = {"q": aichat.question(text), "msg_id": qid, "history": hist}
        p = {"text": "", "q_msg": qid, "stream": None}
        self.ai_pending[cid] = p

        def end(err=None):
            if self.ai_pending.get(cid) is p:
                self.ai_pending.pop(cid, None)
            self.emit("ai-pending", cid)
            if err and on_error:
                on_error(err)

        def delta(t):
            p["text"] += t
            self.emit("ai-pending", cid)

        def reset():
            p["text"] = ""
            self.emit("ai-pending", cid)

        def done(d):
            text_ = str((d or {}).get("text") or "").strip()
            rep = (d or {}).get("reply") if isinstance((d or {}).get("reply"), dict) else {}
            if not text_ or not rep.get("id"):
                end(_("No reply received."))
                return
            p["text"], p["sending"] = text_, True
            self.emit("ai-pending", cid)
            nm = ((d or {}).get("persona") or {}).get("name") if isinstance((d or {}).get("persona"), dict) else None
            msg = aichat.reply_body(text_, rep["id"], nm or name)

            def fin(_r):
                if self.ready and (self.cache.get(cid) or {}).get("loaded"):
                    self.load_messages(cid, done=end)       # erst die gesendete Antwort zeigen, dann den Platzhalter weg
                else:
                    end()
                self._list_soon()
            ex = {"ai_reply": rep["id"]}
            if is_fed(self.chat(cid)) and isinstance(rep.get("sha256"), str):
                ex["ai"] = rep["sha256"]                    # v2: Hash des Antworttexts wird mitsigniert
            bg(lambda: self.send(cid, msg, reply_to=qid, extra=ex), done=fin, error=lambda e: end(str(e)))

        def error(msg, _partial=False):
            end(msg)
        p["stream"] = Stream(f"api/chats/{cid}/ai", body, lambda _s: None, delta, done, error, reset)
        self.emit("ai-pending", cid)
        return True

    def set_ai(self, cid, allowed, done=None, error=None):
        """KI in diesem Chat erlauben/verbieten: PUT /api/chats/{cid}/ai {allowed}"""
        def fin(j):
            c = self.chat(cid)
            if c is not None:
                c["ai"] = bool((j or {}).get("ai", allowed))
                self.emit("chat-changed", cid)
            if done:
                done()
        bg(client.json, "PUT", f"api/chats/{cid}/ai", {"allowed": bool(allowed)}, done=fin, error=error)

    # --- Live ---------------------------------------------------------------------------------------------------------------
    def _avatar_changed(self, d):
        """Live "avatar.changed" {user, avatar} (Server 2.1): neue Bildadresse (bzw. None = Initialen) in Chat-Liste und
        geladenen Nachrichten eintragen, ohne Listen neu zu laden"""
        user, url = d.get("user"), d.get("avatar")
        if not isinstance(user, str) or not user or not (url is None or isinstance(url, str)):
            return

        def fix(p):
            if isinstance(p, dict) and p.get("username") == user and p.get("avatar") != url:
                p["avatar"] = url
                return True
            return False
        hit = False
        for c in self.chats:
            hit = fix(c.get("peer")) or hit
        if hit:
            self.emit("changed")
        for cid, cc in list(self.cache.items()):
            if any([fix(m.get("sender")) for m in cc.get("msgs") or []]):
                self.emit("messages", cid)

    def on_live(self, typ, d):
        if not isinstance(d, dict):
            return
        cid = d.get("chat_id")
        if typ == "chat.message":
            c = self.cache.get(cid)
            if c and d.get("id"):                             # (2.3) eigene wartende Nachricht: zugestellt bzw. abgewiesen
                for m in c.get("msgs") or []:
                    if m.get("id") != d.get("id"):
                        continue
                    hit = False
                    if m.get("fstate"):
                        m["fstate"] = "failed" if d.get("failed") else None
                        hit = True
                    # (2.4) Position fuer die Haken - auch wenn die Kopie nicht (mehr) als wartend markiert ist (N3)
                    hit = fed_take_fseq([m], {m["id"]: d.get("fseq")}) or hit
                    if hit:
                        self.emit("messages", cid)
            if cid in self.cache and self.cache[cid].get("loaded"):
                self.load_messages(cid)
            self._list_soon()
        elif typ == "chat.react":                             # (2.5) Reaktionen (je Chat gebuendelt)
            self._react_live(cid, d)
        elif typ == "chat.edited":                            # (2.5) Nachricht bearbeitet
            self._edited_live(cid, d)
        elif typ == "chat.contacts":                          # (2.5) Kontakt auf einem anderen Geraet ausgeblendet
            self.emit("contacts")
        elif typ == "chat.request":                           # (2.3) neue Nachrichtenanfrage - still, nur die Liste
            self._list_soon()
        elif typ == "chat.keys.changed":                      # (2.3) Schluessel einer Person bzw. die eigenen geaendert
            h = d.get("handle")
            if d.get("own"):
                self.fed_certs_soon()
            elif isinstance(h, str) and self.ready:
                self.fk.pop(h, None)
                hit = [c for c in self.chats if is_fed(c) and h in self.fed_handles(c)]

                def fin(_r, hit=hit):
                    for c in hit:
                        self.emit("chat-changed", c["id"])
                        if (self.cache.get(c["id"]) or {}).get("loaded"):
                            self.load_messages(c["id"])
                bg(self.fed_keys, [h], True, done=fin, error=lambda e: None)
        elif typ == "chat.deleted":
            c = self.cache.get(cid)
            if c:
                if d.get("by_admin") and server_has("moddel1"):     # (2.5) Grabstein statt Entfernen
                    for m in c["msgs"]:
                        if m["id"] == d.get("id"):
                            self._tomb(m)
                else:
                    c["msgs"] = [m for m in c["msgs"] if m["id"] != d.get("id")]
                self.emit("messages", cid)
            ch = self.chat(cid)
            if ch is not None and d.get("id") in (ch.get("pins") or []):
                ch["pins"] = [x for x in ch["pins"] if x != d.get("id")]
                self.emit("chat-changed", cid)
            self._list_soon()
        elif typ == "chat.hidden":                        # (2.5) Nachrichten fuer mich ausgeblendet (anderes Geraet)
            self._hidden_live(cid, [x for x in d.get("ids") or [] if isinstance(x, str)])
        elif typ == "chat.blocks":                        # (2.5, block2) Sperrliste auf einem meiner Geraete geaendert
            self.emit("blocks")
            if self.ready:
                self.load_chats()
                if self.open_chat is not None:
                    self.load_chat(self.open_chat, error=lambda e: None)
        elif typ == "chat.mention":                       # (2.5) erwaehnt: Liste (ausgeblendeter Chat kommt zurueck)
            if cid in self.cache and self.cache[cid].get("loaded"):
                self.load_messages(cid)
            self._list_soon()
        elif typ == "chat.read":
            self._list_soon()
        elif typ == "chat.receipt":                       # (2.4) Gelesen-Bestaetigungen (gebuendelt bzw. nur Hinweis)
            self._receipt_live(cid, d)
        elif typ == "chat.presence":
            self._presence_live(d)
        elif typ == "chat.status":                        # (2.6) eigener Status eines Chat-Partners
            self._status_live(d)
        elif typ == "chat.privacy":                       # eigene Einstellung auf einem anderen Geraet geaendert
            self._privacy_applied(d)
        elif typ == "chat.typing":
            u = d.get("user") if isinstance(d.get("user"), dict) else {}
            if u.get("username") and u.get("username") != self.uid:
                self.typing.setdefault(cid, {})[u["username"]] = (u.get("name") or u["username"], time.monotonic() + 6)
                self.emit("typing", cid)
                GLib.timeout_add(6200, lambda: (self.emit("typing", cid), False)[1])
        elif typ == "avatar.changed":
            self._avatar_changed(d)
        elif typ == "chat.cleared":                       # (2.1) Verlauf fuer mich (anderes Geraet) bzw. fuer alle geloescht
            self._cleared_live(d)
        elif typ == "chat.removed":                       # (2.1) Chat fuer alle geloescht
            self._removed_live(d)
        elif typ == "chat.changed" and "archived" in d:   # (2.1) archiviert/aus dem Archiv - auf einem meiner Geraete
            c = self.chat(cid)
            if c is not None and isinstance(d.get("archived"), bool) and c.get("archived") != d["archived"]:
                c["archived"] = d["archived"]
                self.emit("chat-changed", cid)
                self.emit("changed")
            if self.ready:
                self.load_chats()                         # Ungelesen-Zahl ohne Archiv; ausgeblendete Direkt-Chats bleiben weg
        elif typ == "chat.changed":
            c = self.cache.get(cid)
            if c:
                c.pop("rc", None)
            if self.ready:
                self.load_chat(cid, error=lambda e: self._gone(cid, e))
        elif typ == "chat.link":
            if d.get("approved") or d.get("gone"):
                lw = self.link_wait
                if lw and lw.get("id") == d.get("id"):
                    self.emit("link-done", "poll")
            elif self.ready:
                self.check_links()
        elif typ == "chat.device":
            if d.get("revoked") and d.get("id") == self.device_id:
                self.forget_local()
            else:
                self.refresh()
        elif typ == "reset":
            self.refresh()

    # --- Chat-Standard (2.5): Anheften, Admin-Loeschen, Ausblenden, Sperren, Melden, Linkvorschau, Medien ----------------
    @staticmethod
    def _tomb(m):
        """Nachricht -> Grabstein (Inhalt, Anhaenge, Reaktionen weg; Absender und Zeit bleiben)"""
        for k in ("body", "files", "notes", "rx", "rx_raw", "_k", "edited_at", "orig_text"):
            m.pop(k, None)
        m.update(state="tomb", by_admin=True, text="", files=[], notes=[])

    def _hidden_live(self, cid, ids):
        c = self.cache.get(cid)
        if not c or not ids:
            return
        n = len(c["msgs"])
        c["msgs"] = [m for m in c["msgs"] if m.get("id") not in ids]
        if len(c["msgs"]) != n:
            self.emit("messages", cid)

    def pin_msg(self, cid, mid, on, done=None, error=None):
        """POST/DELETE /api/chats/{cid}/pins/{mid} -> pins (409 hoechstens 3)"""
        def fin(j):
            ch = self.chat(cid)
            pins = [x for x in (j or {}).get("pins") or [] if isinstance(x, str)]
            if ch is not None:
                ch["pins"] = pins
                self.emit("chat-changed", cid)
            if done:
                done(pins)
        bg(client.json, "POST" if on else "DELETE", f"api/chats/{cid}/pins/{urllib.parse.quote(str(mid), safe='')}", None,
           done=fin, error=error)

    def mod_delete(self, cid, mid, done=None, error=None):
        """Admin loescht eine fremde Nachricht (moddel1) -> Grabstein"""
        def fin(_r):
            m = self._cached(cid, mid)
            if m is not None:
                self._tomb(m)
            ch = self.chat(cid)
            if ch is not None and mid in (ch.get("pins") or []):
                ch["pins"] = [x for x in ch["pins"] if x != mid]
                self.emit("chat-changed", cid)
            self.emit("messages", cid)
            if done:
                done()
        bg(client.request, "DELETE", f"api/chats/{cid}/messages/{urllib.parse.quote(str(mid), safe='')}", done=fin, error=error)

    def hide_msgs(self, cid, ids, done=None, error=None):
        """"Fuer mich loeschen": POST /api/chats/{cid}/hide in Teilen zu 500 -> done(True); aelterer Server (404/405 ohne
        Saga-Fehler): nur hier ausblenden -> done(False)"""
        from .chatstd import HIDE_MAX, chunks

        def work():
            try:
                for part in chunks(list(ids), HIDE_MAX):
                    client.json("POST", f"api/chats/{cid}/hide", {"ids": part})
                return True
            except APIError as e:
                if e.code == 405 or (e.code == 404 and isinstance(e.data, dict) and "detail" in e.data):
                    return False
                raise

        def fin(all_dev):
            c = self.cache.get(cid)
            if c:
                c["msgs"] = [m for m in c["msgs"] if m.get("id") not in set(ids)]
            self.emit("messages", cid)
            if done:
                done(all_dev)
        bg(work, done=fin, error=error)

    def block(self, target, done=None, error=None):
        """POST /api/chat/blocks {target} (block2)"""
        def fin(j):
            self.load_chats()
            if self.open_chat is not None:
                self.load_chat(self.open_chat, error=lambda e: None)
            self.emit("blocks")
            if done:
                done(j)
        bg(client.json, "POST", "api/chat/blocks", {"target": target}, done=fin, error=error)

    def report(self, body, done=None, error=None):
        """POST /api/chat/report {chat, msgs, reason, text}"""
        bg(client.json, "POST", "api/chat/report", body, done=done, error=error)

    def load_hidden(self, done, error=None):
        """GET /api/chats?hidden=1 -> nur ausgeblendete Chats"""
        def fin(j):
            lst = [c for c in (j or {}).get("chats") or [] if isinstance(c, dict)]
            for c in lst:
                self._note_ref(c)
            self._free_titles(lst)
            done(lst)
        bg(client.get, f"api/chats?hidden=1&device={self.device_id}", done=fin, error=error)

    def unfurl(self, url, done, error=None):
        """GET /api/chat/unfurl?url= -> done(dict) ({} = nichts)"""
        bg(client.get, "api/chat/unfurl?url=" + urllib.parse.quote(url, safe=""), done=lambda j: done(j if isinstance(j, dict) else {}),
           error=error)

    def upload_preview_img(self, cid, image):
        """Hintergrund: Bild der Linkvorschau ({mime, w, h, b64}) verschluesselt hochladen -> img-Eintrag {id, k, m, w, h, s}"""
        import base64
        data = base64.b64decode(image.get("b64") or "")
        e = self.upload_file(cid, data, "preview.jpg", "image/jpeg")
        return {"id": e["id"], "k": e["k"], "m": "image/jpeg", "w": int(image.get("w") or 0), "h": int(image.get("h") or 0), "s": len(data)}

    def media_page(self, cid, before=None, files=True):
        """Hintergrund (chatmedia1): eine Seite Nachrichten (mit Anhaengen: has=file) entschluesseln -> (msgs, more, kleinste seq)"""
        ch = self.chat(cid)
        q = f"api/chats/{cid}/messages?device={self.device_id}&limit=100" + ("&has=file" if files else "")
        if before:
            q += f"&before={int(before)}"
        if is_fed(ch):
            hs = self.fed_handles(ch)
            if any(h not in self.fk for h in hs):
                try:
                    self.fed_keys(hs)
                except (APIError, ChatError):
                    pass
        j = client.get(q) or {}
        raw = [m for m in j.get("messages") or [] if isinstance(m, dict)]
        msgs = [self._decode(cid, m, j.get("devices"), j.get("idents"), ch) for m in raw]
        low = min([m.get("seq") or 0 for m in raw] or [0])
        return msgs, bool(j.get("more")), low

    def _gone(self, cid, e):
        if isinstance(e, APIError) and e.code == 404:
            self.purge(cid, drop=True)                    # samt Anhaengen/Vorschaubildern (2.1)
            self.emit("chat-changed", cid)
            self.emit("changed")


chat = ChatState()


def safety_for(me_uid, me_pk, other_uid, other_pub_b64):
    try:
        return C.safety_number(me_uid, me_pk, other_uid, C.unb64(other_pub_b64, 32))
    except C.CryptoError:
        return None


def safety_qr_text(number):
    return "saga-safety:1:" + number.replace(" ", "")
