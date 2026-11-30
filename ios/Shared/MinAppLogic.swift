import Foundation

// 2882: Server verlangt eine neuere App (/api/version: min_app, min_app_strict). Reine Logik, gemeinsam fuer iOS-App und
// Mac-Huelle. Grundsatz: im Zweifel KEIN Hinweis. Nur drei Zahlen "x.y.z" (Zusatz "-rc.N" wird ignoriert) sind lesbar;
// eigene Version unlesbar (z. B. nur eine Build-Nummer) oder Anforderung unlesbar -> kein Alarm. Loescht und aendert nichts.
enum MinApp {
    /// "2.7.0" / "v2.7.0" / "2.7.0-rc.3" -> [2,7,0]; alles andere nil
    static func parse(_ s: String?) -> [Int]? {
        guard var t = s?.trimmingCharacters(in: .whitespaces), t.count < 40 else { return nil }
        if t.hasPrefix("v") || t.hasPrefix("V") { t.removeFirst() }
        let core = t.split(separator: "-", maxSplits: 1, omittingEmptySubsequences: false).first.map(String.init) ?? ""
        guard core.range(of: #"^[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}$"#, options: .regularExpression) != nil else { return nil }
        let n = core.split(separator: ".").compactMap { Int($0) }
        return n.count == 3 ? n : nil
    }

    /// Die noetige Version: das Maximum der lesbaren Angaben (min_app, min_app_strict); nil = keine lesbare Angabe
    static func needed(minApp: String?, strict: String?) -> String? {
        let c = [minApp, strict].compactMap { s -> (s: String, v: [Int])? in parse(s).map { (s!.trimmingCharacters(in: .whitespaces), $0) } }
        return c.max { $0.v.lexicographicallyPrecedes($1.v) }?.s
    }

    /// Ist die App zu alt? Liefert die noetige Version (zur Anzeige), sonst nil. `own` = numerische App-Version
    /// (CFBundleShortVersionString, nie die Build-Nummer).
    static func required(own: String, minApp: String?, strict: String?) -> String? {
        guard let o = parse(own), let need = needed(minApp: minApp, strict: strict), let n = parse(need),
              o.lexicographicallyPrecedes(n) else { return nil }
        return need
    }

    /// Antwort von /api/version einordnen. nil = Antwort unbrauchbar bzw. Netz weg (alter Stand bleibt)
    enum Fetch: Equatable {
        case info(minApp: String?, strict: String?)
        case gone                                    // 404/410: aelterer Server ohne /api/version -> nichts anzeigen
    }
    static func fetch(status: Int?, body: Data?) -> Fetch? {
        guard let status else { return nil }
        if status == 404 || status == 410 { return .gone }
        guard status == 200, let body, let j = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any] else { return nil }
        return .info(minApp: j["min_app"] as? String, strict: j["min_app_strict"] as? String)
    }

    /// Signal "zweiter Faktor verlangt" (403 oder 503 mit code mfa_setup_required): dann /api/version neu holen
    static func isGateSignal(status: Int, body: Data?) -> Bool {
        guard status == 403 || status == 503, let body, let o = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any] else { return false }
        return (o["code"] as? String) == MfaGate.code
    }

    /// Drossel: hoechstens ein Abruf je Minute
    struct Throttle: Equatable {
        static let interval: TimeInterval = 60
        private(set) var last: Date = .distantPast
        mutating func due(now: Date) -> Bool {
            guard now.timeIntervalSince(last) >= Self.interval || now < last else { return false }
            last = now; return true
        }
    }
}
