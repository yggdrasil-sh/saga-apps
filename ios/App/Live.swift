import SwiftUI
import Combine

// Live-Kanal (Saga 1.4): EINE Verbindung GET /api/events, nur im Vordergrund; Ereignisse ohne Inhalt.
// Benachrichtigungen (Glocke), Anwesenheit auf Seiten, Hinweis "{name} hat diese Seite geaendert". Logik: LiveLogic.swift

/// Ereignis vom Server (typ + JSON)
struct LiveEvent { let type: String; let data: [String: Any] }

@MainActor
final class LiveHub: ObservableObject {
    weak var store: Store?
    @Published private(set) var connected = false
    /// Server meldet Baum-Aenderungen (notes.tree schon einmal empfangen): Minutentakt nur noch als Sicherheitsnetz
    private(set) var treeEvents = false
    /// Alle Ereignisse fuer Ansichten (offene Seite, Chat ...)
    let events = PassthroughSubject<LiveEvent, Never>()
    private var task: Task<Void, Never>?
    private var lastID: String?
    private var lastLine = Date()
    private var fails = 0
    private lazy var session: URLSession = {
        let c = URLSessionConfiguration.default
        c.timeoutIntervalForRequest = 80; c.timeoutIntervalForResource = 7200
        c.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: c)
    }()

    /// Verbinden (App im Vordergrund, angemeldet). Mehrfach aufrufbar.
    func start() {
        guard task == nil, let store, AppConfig.hasServer, !store.needsLogin, store.mfaGate == nil else { return }   // 2786: bei verlangtem zweitem Faktor nicht verbinden
        task = Task { [weak self] in await self?.run() }
    }
    /// Trennen (Hintergrund, Abmelden)
    func stop() { task?.cancel(); task = nil; if connected { connected = false } }
    /// Abmelden/anderer Server: Faehigkeit des Servers neu lernen
    func forgetServer() { treeEvents = false }

    private func run() async {
        while !Task.isCancelled {
            let wait = await connectOnce()
            if Task.isCancelled { break }
            if store?.mfaGate != nil { task = nil; connected = false; return }      // 2786: Sperre - nicht neu verbinden
            switch wait {
            case .stop: task = nil; connected = false; return
            case .now: continue
            case .resumeSession:
                if await store?.resumeSession() != .ok, store?.mfaGate == nil { try? await Task.sleep(for: .seconds(30)) }
            case .after(let s): try? await Task.sleep(for: .seconds(s))
            }
        }
    }

    /// Eine Verbindung bis zum Ende -> was danach
    private func connectOnce() async -> LiveReconnect {
        guard let store else { return .stop }
        var path = "api/events"
        if let l = lastID, let e = l.addingPercentEncoding(withAllowedCharacters: .alphanumerics) { path += "?last=" + e }
        do {
            let (bytes, code, _) = try await store.openStream(path, headers: lastID.map { ["Last-Event-ID": $0] } ?? [:], session: session)
            if code == 401 { return .resumeSession }
            if code == 403, store.mfaGate != nil { return .stop }                   // 2786: zweiter Faktor verlangt (Store hat es vermerkt)
            if code == 404 || code == 405 { return .stop }                     // aelterer Server ohne Live-Kanal
            guard code == 200 else { fails += 1; return .after(LiveReconnect.backoff(fails)) }
            lastLine = Date()
            var outcome: LiveReconnect = .after(LiveReconnect.backoff(1))
            // Lesen im Hintergrund (nicht Byte fuer Byte auf dem Hauptthread); Waechter: ohne Ping > 70 s neu verbinden
            let reader = Task.detached { [weak self] () -> LiveReconnect? in
                var parser = SSEParser()
                var buf = Data()
                for try await b in bytes {
                    if b == 0x0A {
                        buf.append(b)
                        let evs = parser.feed(bytes: buf); buf.removeAll(keepingCapacity: true)
                        await MainActor.run { [weak self] in self?.lastLine = Date() }   // eigene Erfassung: Swift 6 erlaubt kein "var self" hier
                        for e in evs { if let r = await self?.handle(e) { return r } }
                    } else { buf.append(b) }
                }
                return nil
            }
            let watchdog = Task { [weak self] in
                while !Task.isCancelled {
                    try? await Task.sleep(for: .seconds(10))
                    guard let self else { return }
                    if Date().timeIntervalSince(self.lastLine) > 70 { reader.cancel(); return }
                }
            }
            defer { watchdog.cancel(); reader.cancel() }
            if let r = try await withTaskCancellationHandler(operation: { try await reader.value }, onCancel: { reader.cancel() }) { outcome = r }
            else { fails += 1; outcome = .after(LiveReconnect.backoff(fails)) }
            connected = false
            ClientLog.shared.conn("sse", "retry")
            return outcome
        } catch {
            if !Task.isCancelled { ClientLog.shared.conn("sse", "error") }
            connected = false
            fails += 1
            return .after(LiveReconnect.backoff(fails))
        }
    }

    /// Ereignis verarbeiten; Rueckgabe != nil beendet die Verbindung (bye)
    private func handle(_ e: SSEEvent) -> LiveReconnect? {
        if let id = e.id, !id.isEmpty { lastID = id }
        let d = e.json
        switch e.event {
        case "hello":
            connected = true; fails = 0
            if store?.reachable == false { store?.reachable = true }      // Kanal steht: Server erreichbar (Live-Laempchen)
            ClientLog.shared.conn("sse", "open")                            // 2.5 clientlog1
            Task { await store?.calls.checkActive() }                     // verpasstes Klingeln nachholen
            Task { await store?.liveConnected() }                         // (wieder) verbunden: verpasste Seitenaenderungen nachholen
            Task { await store?.ustatus.load() }                          // 2.6: eigener Status (Ablauf/Ruhezeit verpasst)
            Task { await store?.saga.resync() }                           // 2515: Auftraege (ai.job.changed verpasst)
            Task { await store?.todayLine.resync() }                      // 2.6 (2271): ai.today.changed verpasst
        case "bye":
            let why = d["reason"] as? String ?? "closed"
            if MfaGate.isGateBye(why) { store?.mfaGateFromLive() }                  // 2786: bye {reason: "mfa"}: nicht neu verbinden
            return LiveReconnect.after(bye: why)
        case "reset":
            lastID = nil
            store?.forgetNoteCursor()                                     // Server-Vorgabe: nach reset den ganzen Baum laden
            Task { await store?.refresh(quiet: true); await store?.notifs.load() }
        case "notification": store?.notifs.apply(d)
        case "notes.tree":                                                // Seitenbaum geaendert (neuere Server)
            treeEvents = true
            store?.treeChanged()
        case "shared.changed": Task { await store?.loadShared(); await store?.loadFedShared() }
        case "avatar.changed":                                            // 2.1: Profilbild einer Person (auch meins) geaendert
            if let c = AvatarLogic.change(d) {
                AvatarCache.shared.changed(path: c.path, avatar: c.avatar)
                if let store, (d["user"] as? String) == store.chat.me.uid || AvatarLogic.path(store.myAvatar) == c.path { store.myAvatar = c.avatar }
                Task { await store?.chat.loadList() }                    // Personen ohne bisheriges Bild: Adresse neu aus der Liste
            }
        case "ai.persona.changed":                                        // 2.1: Name/Bild der KI oder Schalter geaendert
            if let p = AIPersona(d) { store?.setPersona(p) }
            Task { await store?.loadAIStatus() }                         // "enabled"/"chat" sind je Person verschieden
        case "ai.today.changed": store?.todayLine.live(d)                // 2.6 (2271): Tageszeile, 400 ms entprellt
        case "comments.changed":
            if let nid = ShareJSON.int(d["note_id"]), let c = d["counts"] as? [String: Any] { store?.setUnread(nid, (ShareJSON.int(c["unread"]) ?? 0) > 0) }
        default: break
        }
        if e.event.hasPrefix("chat.") { store?.chat.live(e.event, d) }
        if e.event.hasPrefix("call.") { store?.calls.live(e.event, d) }     // Anrufe (2.1)
        if e.event.hasPrefix("status.") { store?.ustatus.live(e.event, d) }  // 2.6: eigener Status, Sammelmeldung
        if e.event.hasPrefix("contacts.") { store?.contacts.live(e.event, d) }   // 2.6 (2027a): Adressbuch geaendert (ohne Inhalt)
        if e.event == "call.state" { store?.ustatus.callChanged() }           // 2.6: "Im Anruf" kommt ohne Ereignis
        if e.event == "ai.job.changed" { store?.saga.live(LiveEvent(type: e.event, data: d)) }   // 2.6 (2267): Auftraege (nur Kennungen)
        events.send(LiveEvent(type: e.event, data: d))
        return nil
    }
}

extension Store {
    /// Ungelesen-Punkt in Liste/Baum (comments.changed)
    func setUnread(_ id: Int, _ on: Bool) {
        if let i = shared.firstIndex(where: { $0.id == id }), (shared[i].unread ?? false) != on { shared[i].unread = on }
        if let p = page(id), !p.isRemote, (p.unread ?? false) != on { editPage(id) { $0.unread = on } }
    }
}
