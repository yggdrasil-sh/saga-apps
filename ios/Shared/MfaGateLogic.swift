import Foundation

// 2786: Verlangter zweiter Faktor - strenge Sperre des Servers (docs/APP-API.md, "Verlangter zweiter Faktor: strenge Sperre").
// Reine Logik (ohne UI): Erkennen der Antwort, "loeschen?", "wiederholen?", Zustand mit Pruef-Drossel, Adresse der Einrichtung.
// 403 {code: "mfa_setup_required", mfa_setup: true, url} ist KEIN Rechte- und KEIN Anmeldefehler: nichts loeschen (Geraete-
// Schluessel, App-Schluessel, Zwischenspeicher), Chat nicht abschalten, nichts wiederholen, nicht neu verbinden.

/// Was der Server zur Sperre mitteilt (Text in der App-Sprache, Adresse der Einrichtung)
struct MfaGateInfo: Equatable {
    var message: String
    var url: String
}

enum MfaGate {
    static let code = "mfa_setup_required"
    /// WebSocket-Schliesscode (Push-Verbindung, Live-Bearbeiten)
    static let wsCloseCode = 4430
    /// Live-Kanal: bye {reason: "mfa"}
    static let byeReason = "mfa"

    /// Antwort einordnen: 403 mit code == mfa_setup_required bzw. mfa_setup == true (aeltere Server: nur mfa_setup) -> Sperre
    static func info(status: Int, body: Data?) -> MfaGateInfo? {
        guard status == 403, let body, let o = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any] else { return nil }
        return info(status: status, json: o)
    }
    static func info(status: Int, json o: [String: Any]?) -> MfaGateInfo? {
        guard status == 403, let o else { return nil }
        let flag = (o["mfa_setup"] as? Bool) == true
        guard (o["code"] as? String) == code || flag else { return nil }
        return MfaGateInfo(message: (o["error"] as? String) ?? "", url: (o["url"] as? String) ?? "")
    }
    /// WebSocket-Schliesscode 4430 bzw. bye-Grund "mfa"
    static func isGateClose(_ code: Int) -> Bool { code == wsCloseCode }
    static func isGateBye(_ reason: String) -> Bool { reason == byeReason }

    /// Erneuern der Sitzung (POST /app/resume) einordnen
    enum ResumeVerdict: Equatable { case ok, rejected, gate(MfaGateInfo), offline }
    static func resumeVerdict(status: Int?, body: Data?) -> ResumeVerdict {
        guard let status else { return .offline }
        if status == 200 { return .ok }
        if let g = info(status: status, body: body) { return .gate(g) }
        if status == 401 || status == 403 { return .rejected }
        return .offline
    }
    /// Darf der Geraete-Schluessel (und was an ihm haengt) wegen dieser Antwort auf /app/resume geloescht werden?
    /// Nein bei der Sperre; ja nur bei 401/403 ohne Sperren-Kennung.
    static func wipesCredentials(resumeStatus: Int, body: Data?) -> Bool {
        resumeVerdict(status: resumeStatus, body: body) == .rejected
    }
    /// Darf eine Anfrage/Warteschlange nach dieser Antwort wiederholt werden? (Sperre: nie; 429-Logik bleibt bei den Aufrufern)
    static func mayRetry(status: Int, body: Data?) -> Bool { info(status: status, body: body) == nil }

    /// Adresse der Einrichtung: `info.url` nur, wenn sie zum eingetragenen Server gehoert (sonst Server + /security);
    /// `?user=<Anmeldename>` laut Spezifikation, wenn bekannt
    static func setupURL(_ info: MfaGateInfo?, server: URL?, user: String?) -> URL? {
        func origin(_ u: URL) -> String { "\(u.scheme ?? "")://\(u.host ?? "")\(u.port.map { ":\($0)" } ?? "")".lowercased() }
        var base: URL?
        if let s = info?.url, !s.isEmpty, let u = URL(string: s), let srv = server, origin(u) == origin(srv) { base = u }
        if base == nil, let srv = server { base = URL(string: srv.absoluteString.trimmingCharacters(in: CharacterSet(charactersIn: "/")) + "/security") }
        guard let b = base, var c = URLComponents(url: b, resolvingAgainstBaseURL: false) else { return nil }
        if let u = user?.trimmingCharacters(in: .whitespacesAndNewlines), !u.isEmpty {
            var q = (c.queryItems ?? []).filter { $0.name != "user" }
            q.append(URLQueryItem(name: "user", value: u))
            c.queryItems = q
        }
        return c.url
    }

    /// Zustand "Zweiter Faktor noetig": solange gesetzt, gehen keine Anfragen mehr raus (ausser der Pruefung), und der
    /// Hintergrund-Abgleich ruht. Pruefung beim Vordergrund hoechstens alle `every` Sekunden.
    struct State: Equatable {
        private(set) var info: MfaGateInfo?
        private(set) var lastCheck: Date = .distantPast
        var active: Bool { info != nil }
        mutating func enter(_ i: MfaGateInfo) { info = i }
        mutating func leave() { info = nil }
        /// Anfrage erlaubt? Pruefanfragen (probe) immer, sonst nur ohne Sperre
        func allowsRequest(probe: Bool) -> Bool { info == nil || probe }
        /// Jetzt erneut pruefen (Vordergrund / "Erneut pruefen")? Nur mit Sperre und nicht zu oft
        mutating func shouldRecheck(now: Date, every: TimeInterval = 3) -> Bool {
            guard info != nil, now.timeIntervalSince(lastCheck) >= every else { return false }
            lastCheck = now; return true
        }
    }
}
