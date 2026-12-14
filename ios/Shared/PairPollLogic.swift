import Foundation

/// Bugs-DB 3660: QR-Kopplung mit Bestaetigung im Web. Reine Logik (ohne SwiftUI/AppKit), gemeinsam fuer die iOS-App
/// (Store.pair) und die Mac-Huelle (ShellModel.pair); mit swiftc in Tests/Logic pruefbar.
///
/// Ablauf: `POST app/pair` mit `confirm: true` -> 202 {poll, interval} -> alle `interval` s `POST app/pair/poll` {poll}
/// bis 200 (Token), 403 (abgelehnt), 409 (Konflikt), 410 (abgelaufen), 426 (App zu alt) oder bis zur Frist (`expires_in` der
/// 202-Antwort, sonst 90 s, ab der 202). Geht die App in den Hintergrund, wird nur pausiert (Link auf demselben Geraet: im Browser
/// zulassen, zurueck zur App); nach Fristende wird nie mehr abgefragt.
/// Ein alter Server liefert direkt 200 mit Token: das gilt wie bisher als fertig (`Start.done`).
enum PairPoll {
    /// So lange wartet die App auf die Bestaetigung, wenn die 202-Antwort keine Frist nennt (der Server laesst 90 s ab dem Scan)
    static let maxWait: TimeInterval = 90
    static let defaultInterval: TimeInterval = 2
    /// Mehrere Netzfehler/5xx/429 hintereinander: aufgeben (einzelne Aussetzer ueberbrueckt die Abfrage)
    static let maxTransient = 5

    /// Plattform fuer die Anzeige im Web ("ios" bzw. "macos")
    static var platform: String {
        #if os(macOS)
        return "macos"
        #else
        return "ios"
        #endif
    }

    /// Koerper des ersten Aufrufs: immer `confirm: true` (sonst bekommt die App vom neuen Server keinen Token) und `platform`
    static func startBody(code: String, device: String) -> [String: Any] {
        ["code": code, "device": device, "app_key": true, "confirm": true, "platform": platform]
    }
    static func pollBody(_ poll: String) -> [String: Any] { ["poll": poll] }

    enum Kind: Equatable {
        case denied, conflict, expired, upgrade, timeout, network, other
    }
    struct Failure: Equatable {
        let kind: Kind
        /// Text des Servers (`error`), falls vorhanden - hat Vorrang vor dem eigenen Text
        let serverText: String?
    }

    /// Antwort des Servers: `status` nil = keine Antwort (Netz, Zeitueberschreitung)
    struct Reply {
        var status: Int?
        var body: [String: Any]?
        init(status: Int?, body: [String: Any]? = nil) { self.status = status; self.body = body }
        init(status: Int?, data: Data?) {
            self.init(status: status, body: data.flatMap { (try? JSONSerialization.jsonObject(with: $0)) as? [String: Any] })
        }
        var errorText: String? {
            let t = (body?["error"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
            return t?.isEmpty == false ? t : nil
        }
    }

    // MARK: Erster Aufruf

    enum Start: Equatable {
        case done                                     // alter Server: sofort 200 mit Token (unveraendert uebernehmen)
        case pending(poll: String, interval: TimeInterval, expiresIn: TimeInterval)
        case failed(Failure)
        static func == (a: Start, b: Start) -> Bool {
            switch (a, b) {
            case (.done, .done): return true
            case (.pending(let p, let i, let e), .pending(let q, let j, let f)): return p == q && i == j && e == f
            case (.failed(let f), .failed(let g)): return f == g
            default: return false
            }
        }
    }

    static func start(_ r: Reply) -> Start {
        switch r.status {
        case 200?: return .done
        case 202?:
            // 202 ohne poll-Geheimnis ist kein gueltiger Server: nicht endlos auf nichts warten
            guard let p = r.body?["poll"] as? String, !p.isEmpty else { return .failed(Failure(kind: .other, serverText: r.errorText)) }
            return .pending(poll: p, interval: interval(r.body, fallback: defaultInterval), expiresIn: expiresIn(r.body))
        case nil: return .failed(Failure(kind: .network, serverText: nil))
        default: return .failed(failure(status: r.status!, r))
        }
    }

    /// Frist ab der 202-Antwort: `expires_in`, begrenzt auf 5...600 s, sonst 90 s
    static func expiresIn(_ body: [String: Any]?) -> TimeInterval {
        guard let v = (body?["expires_in"] as? NSNumber)?.doubleValue, v > 0 else { return maxWait }
        return min(600, max(5, v))
    }

    // MARK: Abfragen

    enum Step: Equatable {
        case approved
        case waiting(interval: TimeInterval)
        case failed(Failure)
        case transient                                // Netzfehler/5xx/429: weiter versuchen
    }

    /// Entscheidung je Statuscode der Abfrage
    static func step(_ r: Reply, interval cur: TimeInterval) -> Step {
        switch r.status {
        case 200?: return .approved
        case 202?: return .waiting(interval: interval(r.body, fallback: cur))
        case nil, 429?, 500?, 502?, 503?, 504?: return .transient
        default: return .failed(failure(status: r.status!, r))
        }
    }

    private static func failure(status: Int, _ r: Reply) -> Failure {
        let kind: Kind
        switch status {
        case 403: kind = .denied
        case 409: kind = .conflict
        case 410: kind = .expired
        case 426: kind = .upgrade
        default: kind = .other
        }
        return Failure(kind: kind, serverText: r.errorText)
    }

    /// Abstand des Servers, begrenzt auf 1...10 s (nie schneller als 1/s, nie so langsam, dass die 90 s verstreichen)
    static func interval(_ body: [String: Any]?, fallback: TimeInterval) -> TimeInterval {
        let v = (body?["interval"] as? NSNumber)?.doubleValue ?? fallback
        return min(10, max(1, v))
    }

    /// Text fuer die Anzeige: der Text des Servers (in der App-Sprache angefragt), sonst ein eigener
    static func message(_ f: Failure) -> String {
        if let t = f.serverText { return t }
        switch f.kind {
        case .denied: return String(localized: "Im Browser abgelehnt.")
        case .conflict: return String(localized: "Zwei Geräte haben diesen Code gescannt – aus Sicherheitsgründen abgebrochen. Bitte neuen Code erzeugen.")
        case .expired: return String(localized: "Der Kopplungs-Code ist abgelaufen. Bitte neuen Code erzeugen.")
        case .upgrade: return String(localized: "Diese App-Version kann die Kopplung noch nicht bestätigen lassen. Bitte die App aktualisieren oder über „Im Browser anmelden“ anmelden.")
        case .timeout: return String(localized: "Keine Bestätigung im Browser. Bitte neuen Code erzeugen.")
        case .network: return String(localized: "Server nicht erreichbar – bitte die Adresse prüfen.")
        case .other: return String(localized: "Anmeldung fehlgeschlagen")
        }
    }

    // MARK: Schleife

    enum Outcome: Equatable {
        case approved
        case failed(Failure)
        case cancelled
    }

    /// Fragt ab, bis eine Entscheidung da ist, die Frist `maxWait` (ab Aufruf) verstrichen ist oder die Aufgabe abgebrochen wird.
    /// `paused` (App im Hintergrund): es wird nichts gesendet, die Frist laeuft weiter; bei Rueckkehr wird sofort abgefragt -
    /// ist die Frist da schon um, endet es mit `.timeout` ohne weitere Abfrage. `send`: ein Aufruf von `POST app/pair/poll`;
    /// `sleep`/`now` einspeisbar (Tests). Nach `Task.cancel()` endet die Schleife sofort (der Schlaf wirft, ein laufender
    /// URLSession-Aufruf wird abgebrochen) - es bleibt keine Abfrage zurueck.
    static func run(interval first: TimeInterval, maxWait: TimeInterval = PairPoll.maxWait,
                    now: @escaping () -> Date = Date.init,
                    sleep: @escaping (TimeInterval) async throws -> Void = { try await Task.sleep(for: .seconds($0)) },
                    paused: @escaping () -> Bool = { false },
                    send: @escaping () async -> Reply) async -> Outcome {
        let t0 = now()
        let timeout = Outcome.failed(Failure(kind: .timeout, serverText: nil))
        var cur = first, transient = 0
        while true {
            if Task.isCancelled { return .cancelled }
            if now().timeIntervalSince(t0) + cur > maxWait { return timeout }
            do { try await sleep(cur) } catch { return .cancelled }
            while paused() {                                  // Hintergrund: warten, aber die Frist und den Abbruch im Blick
                if Task.isCancelled { return .cancelled }
                if now().timeIntervalSince(t0) > maxWait { return timeout }
                do { try await sleep(pauseStep) } catch { return .cancelled }
            }
            if Task.isCancelled { return .cancelled }
            if now().timeIntervalSince(t0) > maxWait { return timeout }   // nach Fristende nie mehr abfragen
            let r = await send()
            if Task.isCancelled { return .cancelled }       // Antwort nach dem Abbruch nicht mehr auswerten (kein Token uebernehmen)
            switch step(r, interval: cur) {
            case .approved: return .approved
            case .failed(let f): return .failed(f)
            case .waiting(let i): cur = i; transient = 0
            case .transient:
                transient += 1
                if transient >= maxTransient { return .failed(Failure(kind: r.status == nil ? .network : .other, serverText: r.errorText)) }
            }
        }
    }
    /// Takt, in dem eine pausierte Abfrage nach dem Ende der Pause und der Frist schaut
    static let pauseStep: TimeInterval = 0.25
}
