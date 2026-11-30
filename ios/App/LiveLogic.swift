import Foundation

// Live-Kanal (Saga 1.4), Benachrichtigungen, Anwesenheit, KI-Strom: reine Logik ohne UI (mit swiftc pruefbar).
// Server: GET /api/events (text/event-stream), POST /api/presence, /api/notifications[...]; KI: POST /api/ai/... (SSE).

/// Ein Ereignis aus einem text/event-stream (id/event/data, Leerzeile = Ende des Ereignisses)
struct SSEEvent: Equatable {
    var id: String?
    var event: String
    var data: String
    var json: [String: Any] { (try? JSONSerialization.jsonObject(with: Data(data.utf8))) as? [String: Any] ?? [:] }
}

/// Zeilenweiser Parser: Kommentarzeilen (": ping …", Fuellblock) zaehlen nur als Lebenszeichen
struct SSEParser {
    private var event = ""
    private var data: [String] = []
    private var id: String?
    private var buffer = Data()
    init() {}

    /// Eine Zeile (ohne Zeilenende) -> fertiges Ereignis bei Leerzeile
    mutating func feed(line raw: String) -> SSEEvent? {
        let line = raw.hasSuffix("\r") ? String(raw.dropLast()) : raw
        if line.isEmpty {
            defer { event = ""; data = []; id = nil }
            guard !data.isEmpty || !event.isEmpty else { return nil }
            return SSEEvent(id: id, event: event.isEmpty ? "message" : event, data: data.joined(separator: "\n"))
        }
        if line.hasPrefix(":") { return nil }
        let (k, v): (Substring, Substring)
        if let c = line.firstIndex(of: ":") {
            k = line[..<c]; var rest = line[line.index(after: c)...]
            if rest.hasPrefix(" ") { rest = rest.dropFirst() }
            v = rest
        } else { k = Substring(line); v = "" }
        switch k {
        case "event": event = String(v)
        case "data": data.append(String(v))
        case "id": id = String(v)
        default: break
        }
        return nil
    }

    /// Rohdaten (beliebig zerstueckelt) -> fertige Ereignisse; UTF-8 erst an Zeilengrenzen dekodieren
    mutating func feed(bytes: Data) -> [SSEEvent] {
        buffer.append(bytes)
        var out: [SSEEvent] = []
        while let nl = buffer.firstIndex(of: 0x0A) {
            let lineData = buffer[buffer.startIndex..<nl]
            buffer.removeSubrange(buffer.startIndex...nl)
            if let e = feed(line: String(decoding: lineData, as: UTF8.self)) { out.append(e) }
        }
        return out
    }
}

/// Was nach "bye" zu tun ist
enum LiveReconnect: Equatable {
    case now, after(Double), resumeSession, stop
    static func after(bye reason: String) -> LiveReconnect {
        switch reason {
        case "refresh": return .now
        case "limit": return .after(300)              // andere Verbindung hat uebernommen: nicht sofort neu
        case "auth": return .resumeSession
        case "account": return .stop
        case "mfa": return .stop                      // 2786: zweiter Faktor verlangt - nicht neu verbinden, Pruefung beim Vordergrund
        default: return .after(5)                     // shutdown, slow, closed
        }
    }
    /// Wartezeit nach Verbindungsfehlern: 2, 4, 8 … hoechstens 60 s
    static func backoff(_ n: Int) -> Double { min(60, pow(2, Double(min(n, 6))) ) }
}

/// Person auf derselben Seite (POST /api/presence, SSE presence)
struct PresenceUser: Equatable, Identifiable {
    var username: String; var name: String; var editing: Bool; var me: Bool
    var avatar: String? = nil
    var id: String { username }
    init(username: String, name: String, editing: Bool, me: Bool, avatar: String? = nil) {
        self.username = username; self.name = name; self.editing = editing; self.me = me; self.avatar = avatar
    }
    init?(_ v: Any?) {
        guard let d = v as? [String: Any], let u = d["username"] as? String else { return nil }
        self.init(username: u, name: PersonName.shown((d["name"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? u, id: u),
                  editing: (d["editing"] as? Bool) ?? false, me: (d["me"] as? Bool) ?? false, avatar: d["avatar"] as? String)
    }
    static func others(_ list: [Any]?) -> [PresenceUser] { (list ?? []).compactMap(PresenceUser.init).filter { !$0.me } }
}

enum LiveLogic {
    /// Presence: "bearbeitet gerade" nur in den ersten 30 s nach einer Eingabe und nur mit Bearbeiten-Recht
    static func editing(lastInput: Date?, now: Date = Date(), canEdit: Bool) -> Bool {
        guard canEdit, let t = lastInput else { return false }
        return now.timeIntervalSince(t) < 30
    }
    /// note.changed / presence-rev: was tun mit der offenen Seite?
    /// refreshHeader (2.5, Bugs-DB 2121): nur Kopf-Felder geaendert (meta) - still nachziehen, Inhalt bleibt (PageMetaLogic)
    enum PageChange: Equatable { case ignore, reloadSilently, ask, gone, refreshHeader }
    static func pageChange(eventRev: Int?, ownRev: Int, dirty: Bool, gone: Bool) -> PageChange {
        if gone { return .gone }
        guard let r = eventRev, r > ownRev else { return .ignore }
        return dirty ? .ask : .reloadSilently
    }
    /// Anwesenheits-Satz fuer die Kopfzeile (nil = niemand)
    enum PresenceLine: Equatable { case one(name: String, editing: Bool), many(n: Int, editing: Int) }
    static func presenceLine(_ others: [PresenceUser]) -> PresenceLine? {
        guard let f = others.first else { return nil }
        if others.count == 1 { return .one(name: f.name, editing: f.editing) }
        return .many(n: others.count, editing: others.filter(\.editing).count)
    }
    /// Eintraege der Datenbank `db` anderswo geaendert? db.rows {db} (Server ab 2.5, an alle mit Zugriff) bzw.
    /// note.changed {id: db, row} (nur wer die Datenbank-Seite selbst offen hat)
    static func dbRowsChanged(_ type: String, _ d: [String: Any], db: Int) -> Bool {
        switch type {
        case "db.rows": return ShareJSON.int(d["db"]) == db
        case "note.changed": return ShareJSON.int(d["id"]) == db && d["row"] != nil && !(d["row"] is NSNull)
        default: return false
        }
    }
    /// Live-Laempchen: gruen nur mit verbundenem Live-Kanal und erreichbarem Server - sonst rot (gespeicherter Stand)
    enum Lamp: Equatable { case live, cache }
    static func lamp(connected: Bool, reachable: Bool) -> Lamp { connected && reachable ? .live : .cache }
    /// Anfangsbuchstaben fuer Avatare
    static func initials(_ name: String) -> String {
        // wie Android (ChatDesign.initials): nur Woerter, die mit Buchstabe/Ziffer beginnen ("(Test)" zaehlt nicht)
        let seps: Set<Character> = [" ", "\u{00A0}", "-", "_", "."]
        let t = name.trimmingCharacters(in: .whitespacesAndNewlines)
        let words = t.split(whereSeparator: { seps.contains($0) }).filter { $0.first.map { $0.isLetter || $0.isNumber } ?? false }
        if words.isEmpty { return t.first.map { String($0).uppercased() } ?? "?" }
        return words.prefix(2).compactMap { $0.first }.map { String($0).uppercased() }.joined()
    }
}

// MARK: - Benachrichtigungen (Glocke)

struct NotifItem: Identifiable, Equatable {
    var id: Int
    var kind: String
    var created: Double
    var read: Bool
    var actorName: String?
    var actorAvatar: String?
    var count: Int
    var access: Bool
    var noteID: Int?
    var noteTitle: String?
    var noteIcon: String?
    var host: String?
    var title: String
    var text: String
    var url: String?
    var role: String?
    var excerpt: String?
    var threadID: Int?
    var blockID: String?
    var chatID: Int?

    init?(_ v: Any?) {
        guard let d = v as? [String: Any], let i = ShareJSON.int(d["id"]) else { return nil }
        id = i; kind = d["kind"] as? String ?? ""; created = ShareJSON.num(d["created"]) ?? 0; read = ShareJSON.bool(d["read"])
        actorName = ShareJSON.str((d["actor"] as? [String: Any])?["name"]).map { PersonName.shown($0) }     // D01
        actorAvatar = ShareJSON.str((d["actor"] as? [String: Any])?["avatar"])
        count = ShareJSON.int(d["count"]) ?? 1
        access = d["access"].map(ShareJSON.bool) ?? true
        let n = d["note"] as? [String: Any]
        noteID = ShareJSON.int(n?["id"]); noteTitle = n?["title"] as? String; noteIcon = ShareJSON.str(n?["icon"]); host = ShareJSON.str(n?["host"])
        title = d["title"] as? String ?? ""; text = d["text"] as? String ?? ""; url = ShareJSON.str(d["url"])
        role = ShareJSON.str(d["role"]); excerpt = ShareJSON.str(d["excerpt"])
        threadID = ShareJSON.int(d["thread_id"]); blockID = ShareJSON.str(d["block_id"])
        chatID = ShareJSON.int((d["chat"] as? [String: Any])?["id"]) ?? NotifLogic.chatID(fromURL: url)
        system = ShareJSON.bool(d["system"]) || CloudLogic.isSystemKind(kind)
    }
    /// Systemmeldung ohne Person/Seite (2.3: backup.failed, userbackup.failed)
    var system = false
    /// antippbar: Seite mit Zugriff oder Chat, Systemmeldung mit Ziel (Einstellungen, Admin-Bereich)
    var openable: Bool { access && (noteID != nil || chatID != nil || kind == NotifLogic.tasksKind || (system && NotifLogic.target(url: url, kind: kind) != .none)) }
}

/// Ziel beim Antippen einer Benachrichtigung bzw. Mitteilung (url relativ zu BASE_URL)
enum NotifTarget: Equatable {
    case page(id: Int, block: String?)
    case chat(id: Int)
    /// Einstellungen der App, Abschnitt (2.3: "backup" aus "/?settings=backup")
    case settings(String)
    /// Adresse ausserhalb der App (2.3: Admin-Bereich "Backups" auf eigenem Port)
    case web(String)
    /// Aufgaben (Bugs-DB 2187: Erinnerung "task.due" - der Server schickt nur "/")
    case tasks
    /// 2270: Auftrag im Ort "Saga" ("/saga?tab=jobs&job=42"; ohne Kennung nur der Bereich "Auftraege")
    case job(id: Int?)
    /// 2.6 (2271): Termine (Tageszeile) bzw. Saga › Aufträge, Gruppe „Wartet auf dich“
    case events
    case sagaJobs
    case none
}

enum NotifLogic {
    /// Erinnerung an faellige Aufgaben (saga/tasksrc.py DIGEST_KIND)
    static let tasksKind = "task.due"
    /// "/chats#c12" oder "/chats#12" -> 12
    static func chatID(fromURL u: String?) -> Int? {
        guard let u, let r = u.range(of: "/chats#") else { return nil }
        var s = u[r.upperBound...]
        if s.hasPrefix("c") { s = s.dropFirst() }
        return Int(s.prefix { $0.isNumber })
    }
    /// 4.11.: Mitteilung zu einer Chat-Nachricht nicht anzeigen, wenn genau dieser Chat gerade offen ist (App vorne)
    static func hideWhileOpen(kind: String?, url: String?, openChat: Int?) -> Bool {
        guard let openChat, kind == "chat.message" || kind == "chat.mention", let id = chatID(fromURL: url) else { return false }
        return id == openChat
    }
    /// "/notes#12", "/notes#-2049:block", "/chats#c3", "/" -> Ziel
    /// `kind`: Art der Meldung - absolute Adressen (Admin-Bereich auf eigenem Port) nur bei `backup.failed` (2.3)
    static func target(url: String?, kind: String? = nil) -> NotifTarget {
        if kind == tasksKind { return .tasks }
        guard let u = url else { return .none }
        if let c = chatID(fromURL: u) { return .chat(id: c) }
        if let s = settingsSection(u) { return .settings(s) }
        if let j = PushJobLogic.jobTarget(url: u) { return .job(id: j.job) }          // 2270
        if kind == "backup.failed", u.hasPrefix("http://") || u.hasPrefix("https://"), CloudLogic.httpURL(u) != nil, !u.contains("/notes#") { return .web(u) }
        guard let r = u.range(of: "/notes#") else { return .none }
        let frag = u[r.upperBound...]
        let parts = frag.split(separator: ":", maxSplits: 1)
        guard let first = parts.first, let id = Int(first) else { return .none }
        return .page(id: id, block: parts.count > 1 ? String(parts[1]) : nil)
    }
    /// "/?settings=backup" -> "backup" (nur einfache Namen)
    static func settingsSection(_ u: String) -> String? {
        guard u.hasPrefix("/?") || u.hasPrefix("?"), let q = URLComponents(string: u.hasPrefix("/") ? u : "/" + u)?.queryItems,
              let v = q.first(where: { $0.name == "settings" })?.value, !v.isEmpty, v.allSatisfy({ $0.isLetter || $0 == "-" }) else { return nil }
        return v
    }
    static func target(_ n: NotifItem) -> NotifTarget {
        if let c = n.chatID { return .chat(id: c) }
        if !n.access { return .none }
        if let id = n.noteID { return .page(id: id, block: n.blockID) }
        return target(url: n.url, kind: n.kind)
    }
    /// SSE "notification": neue (ggf. gebuendelte) Benachrichtigung einsortieren bzw. "anderswo gelesen" markieren
    static func apply(_ data: [String: Any], to items: [NotifItem]) -> (items: [NotifItem], unread: Int?) {
        var list = items
        let unread = ShareJSON.int(data["unread"])
        if let it = NotifItem(data["item"]) {
            let rep = ShareJSON.int(data["replaces"])
            list.removeAll { $0.id == it.id || (rep != nil && $0.id == rep) }
            list.insert(it, at: 0)
        } else if let r = data["read"] {
            if (r as? String) == "all" { for i in list.indices { list[i].read = true } }
            else if let ids = r as? [Any] {
                let set = Set(ids.compactMap(ShareJSON.int))
                for i in list.indices where set.contains(list[i].id) { list[i].read = true }
            }
        }
        return (list, unread)
    }
}
