import Foundation

/// 2784 (HORN-E2E.md Abschnitt 4): gedrosselte Nachforderung im Knoten-Anruf, gleiches Verhalten wie das Web
/// (static/frame-e2e.js needDue, static/horn.js ResendQueue). Reine Logik: Uhr (ms) und Zufall werden uebergeben.
enum HornNeed {
    /// Empfaenger: erste Anforderung nach `ms` (+ Streuung), Fenster `every` verdoppelt sich bis `max`, Streuung 0 ... `jit`
    static let ms = 2000.0, every = 5000.0, max = 30000.0, jit = 1000.0
    /// Sender: Nachforderungen `resendMs` + Streuung 0 ... `resendJit` sammeln, je Empfaenger hoechstens eine Antwort je `resendEvery`
    static let resendMs = 250.0, resendJit = 250.0, resendEvery = 2000.0

    static func jitter(_ rnd: Double, _ span: Double) -> Double { (min(0.999, Swift.max(0, rnd)) * span).rounded(.down) }

    /// Zustand je Sender (Web: Horn.peers[from] mit bad/needAt/needN/needJ)
    struct Peer: Equatable {
        var bad: Double?        // seit wann nur Unlesbares (erster Fehler)
        var needAt: Double?     // letzte Anforderung
        var needN = 0           // Anzahl ohne Erfolg
        var needJ: Double?      // Streuung dieser Runde
    }

    /// Empfaenger-Seite: nokey (MissingKey) und auth (DecryptionFailed) zaehlen gleich; ein lesbarer Rahmen setzt zurueck.
    struct Watch: Equatable {
        private(set) var peers: [String: Peer] = [:]
        mutating func bad(_ dev: String, now: Double) {
            var p = peers[dev] ?? Peer()
            if p.bad == nil { p.bad = now }
            peers[dev] = p
        }
        /// lesbarer Rahmen (Web: p.ok = now; p.bad = 0; p.needN = 0): Fenster zurueck auf 5 s, letzte Anforderung bleibt -
        /// ein Sender, der zwischen lesbar und unlesbar wechselt, loest so hoechstens eine Anforderung je 5 s aus
        mutating func good(_ dev: String) {
            guard var p = peers[dev] else { return }
            p.bad = nil; p.needN = 0
            peers[dev] = p
        }
        mutating func forget(_ dev: String) { peers[dev] = nil }
        /// Fenster nach n Anforderungen ohne Erfolg: 5, 10, 20, dann 30 s
        static func window(_ n: Int) -> Double { Swift.min(max, every * pow(2, Double(Swift.max(0, n - 1)))) }
        /// Liefert die Sender, bei denen jetzt nachgefordert wird (sortiert). rnd() in [0, 1).
        mutating func due(now: Double, rnd: () -> Double = { Double.random(in: 0..<1) }) -> [String] {
            var out: [String] = []
            for d in peers.keys.sorted() {
                var p = peers[d]!
                guard let since = p.bad else { continue }
                if p.needJ == nil { p.needJ = jitter(rnd(), jit) }
                let j = p.needJ ?? 0
                if now - since < ms + j { peers[d] = p; continue }
                if let at = p.needAt, now - at < Watch.window(p.needN) + j { peers[d] = p; continue }
                p.needAt = now; p.needN += 1; p.needJ = jitter(rnd(), jit)
                peers[d] = p
                out.append(d)
            }
            return out
        }
    }

    /// Sender-Seite: Nachforderungen sammeln und in EINER Anfrage beantworten (Web: ResendQueue)
    struct Resend: Equatable {
        private var q = Set<String>()
        private var at: [String: Double] = [:]
        private var armed = false
        /// Wartezeit in ms, wenn jetzt ein Termin noetig ist; 0 = schon vorgemerkt; nil = zu frueh, verworfen.
        mutating func add(_ dev: String, now: Double, rnd: () -> Double = { Double.random(in: 0..<1) }) -> Double? {
            guard !dev.isEmpty else { return nil }
            if let t = at[dev], now - t < resendEvery { return nil }
            q.insert(dev)
            if armed { return 0 }
            armed = true
            return resendMs + jitter(rnd(), resendJit)
        }
        /// Anfragende (sortiert); merkt die Antwortzeit
        mutating func take(now: Double) -> [String] {
            let out = q.sorted()
            for d in out { at[d] = now }
            q = []; armed = false
            return out
        }
        mutating func forget(_ dev: String) { q.remove(dev); at[dev] = nil }
    }
}
