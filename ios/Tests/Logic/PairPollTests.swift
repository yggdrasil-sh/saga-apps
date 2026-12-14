import Foundation

// Bugs-DB 3660: QR-Kopplung wartet auf die Bestaetigung im Web (Shared/PairPollLogic.swift)
// Zustandsmaschine: 202 -> abfragen, 200/403/409/410/426, Zeitueberschreitung, Abbruch, alter Server mit sofort 200.
private final class PairClock { var t = Date(timeIntervalSince1970: 0); var sleeps: [TimeInterval] = [] }
private final class PairBox<T> { var v: T? }
private func pairRun<T>(_ op: @escaping () async -> T) -> T {
    let sem = DispatchSemaphore(value: 0), box = PairBox<T>()
    Task.detached { box.v = await op(); sem.signal() }
    sem.wait()
    return box.v!
}

func pairPollTests() {
    typealias R = PairPoll.Reply
    // Gegenprobe zum alten Code: er sendete weder confirm noch platform und bekam deshalb vom neuen Server keinen Token
    let b = PairPoll.startBody(code: "C0DE", device: "iPhone")
    check(b["confirm"] as? Bool == true, "Start sendet confirm: true")
    check(b["platform"] as? String == "ios" || b["platform"] as? String == "macos", "Start sendet platform (ios/macos)")
    check(b["code"] as? String == "C0DE" && b["device"] as? String == "iPhone" && b["app_key"] as? Bool == true, "Start: code, device, app_key wie bisher")
    #if os(macOS)
    check(PairPoll.platform == "macos", "Plattform macos")
    #else
    check(PairPoll.platform == "ios", "Plattform ios")
    #endif
    check(PairPoll.pollBody("P")["poll"] as? String == "P" && PairPoll.pollBody("P").count == 1, "Abfrage sendet nur poll")

    // erster Aufruf
    check(PairPoll.start(R(status: 202, body: ["pending": true, "poll": "P1", "interval": 2, "expires_in": 90])) == .pending(poll: "P1", interval: 2, expiresIn: 90), "202 -> abfragen (Frist aus expires_in)")
    check(PairPoll.start(R(status: 202, body: ["poll": "P1"])) == .pending(poll: "P1", interval: 2, expiresIn: 90), "202 ohne interval/expires_in: 2 s, Frist 90 s")
    check(PairPoll.start(R(status: 202, body: ["poll": "P1", "interval": 0.1])) == .pending(poll: "P1", interval: 1, expiresIn: 90), "interval nie unter 1 s")
    check(PairPoll.start(R(status: 202, body: ["poll": "P1", "interval": 600])) == .pending(poll: "P1", interval: 10, expiresIn: 90), "interval nie ueber 10 s")
    check(PairPoll.start(R(status: 202, body: ["poll": "P1", "expires_in": 45])) == .pending(poll: "P1", interval: 2, expiresIn: 45), "Frist = expires_in der 202-Antwort")
    check(PairPoll.expiresIn(["expires_in": 0]) == 90 && PairPoll.expiresIn(["expires_in": "x"]) == 90 && PairPoll.expiresIn(nil) == 90, "ungueltige Frist: 90 s")
    check(PairPoll.expiresIn(["expires_in": 1]) == 5 && PairPoll.expiresIn(["expires_in": 99999]) == 600, "Frist begrenzt (5...600 s)")
    check(PairPoll.start(R(status: 202, body: ["pending": true])) == .failed(.init(kind: .other, serverText: nil)), "202 ohne poll: Fehler statt endlos warten")
    check(PairPoll.start(R(status: 200, body: ["device_token": "hkd_x"])) == .done, "alter Server: sofort 200 -> wie bisher")
    check(PairPoll.start(R(status: 426, body: ["error": "App zu alt", "upgrade": true])) == .failed(.init(kind: .upgrade, serverText: "App zu alt")), "426: Text des Servers")
    check(PairPoll.start(R(status: 401, body: ["error": "Code ungueltig"])) == .failed(.init(kind: .other, serverText: "Code ungueltig")), "401: Text des Servers")
    check(PairPoll.start(R(status: nil)) == .failed(.init(kind: .network, serverText: nil)), "keine Antwort: Netz")
    check(PairPoll.start(R(status: 429, body: nil)) == .failed(.init(kind: .other, serverText: nil)), "429 beim Start: Fehler")

    // Entscheidung je Statuscode der Abfrage
    check(PairPoll.step(R(status: 200), interval: 2) == .approved, "200 -> zugelassen")
    check(PairPoll.step(R(status: 202, body: ["pending": true, "interval": 3]), interval: 2) == .waiting(interval: 3), "202 -> weiter (interval vom Server)")
    check(PairPoll.step(R(status: 202, body: ["pending": true]), interval: 4) == .waiting(interval: 4), "202 ohne interval: bisheriger")
    check(PairPoll.step(R(status: 403, body: ["error": "Im Browser abgelehnt.", "denied": true]), interval: 2) == .failed(.init(kind: .denied, serverText: "Im Browser abgelehnt.")), "403 abgelehnt")
    check(PairPoll.step(R(status: 409, body: ["error": "zwei Geraete", "conflict": true]), interval: 2) == .failed(.init(kind: .conflict, serverText: "zwei Geraete")), "409 Konflikt")
    check(PairPoll.step(R(status: 410, body: ["error": "abgelaufen", "expired": true]), interval: 2) == .failed(.init(kind: .expired, serverText: "abgelaufen")), "410 abgelaufen")
    check(PairPoll.step(R(status: 426, body: ["error": "Bitte aktualisieren"]), interval: 2) == .failed(.init(kind: .upgrade, serverText: "Bitte aktualisieren")), "426 App zu alt")
    check(PairPoll.step(R(status: 401, body: nil), interval: 2) == .failed(.init(kind: .other, serverText: nil)), "401 -> Fehler")
    for c in [429, 500, 502, 503, 504] as [Int?] + [nil] { check(PairPoll.step(R(status: c), interval: 2) == .transient, "Aussetzer \(String(describing: c)): weiter versuchen") }

    // Schleife mit gespielter Uhr: kein echtes Warten
    func scripted(_ replies: [R], max: TimeInterval = 90, interval: TimeInterval = 2, repeatLast: Bool = false) -> (PairPoll.Outcome, Int, [TimeInterval]) {
        pairRun {
            let clock = PairClock(); var i = 0, sent = 0
            let o = await PairPoll.run(interval: interval, maxWait: max, now: { clock.t },
                                       sleep: { clock.sleeps.append($0); clock.t += $0 },
                                       send: { sent += 1; defer { i += 1 }
                                               return i < replies.count ? replies[i] : (repeatLast ? replies.last! : R(status: 410)) })
            return (o, sent, clock.sleeps)
        }
    }
    var r = scripted([R(status: 202), R(status: 202), R(status: 200)])
    check(r.0 == .approved && r.1 == 3 && r.2 == [2, 2, 2], "202 -> 202 -> 200: nach 3 Abfragen zugelassen, alle 2 s")
    r = scripted([R(status: 200)])
    check(r.0 == .approved && r.1 == 1, "gleich beim ersten Mal zugelassen")
    r = scripted([R(status: 202, body: ["interval": 5]), R(status: 200)])
    check(r.2 == [2, 5], "neuer interval des Servers gilt ab der naechsten Abfrage")
    r = scripted([R(status: 202), R(status: 403, body: ["error": "Im Browser abgelehnt."])])
    check(r.0 == .failed(.init(kind: .denied, serverText: "Im Browser abgelehnt.")) && r.1 == 2, "202 -> 403: abgelehnt, Abfrage endet")
    r = scripted([R(status: 409)])
    check(r.0 == .failed(.init(kind: .conflict, serverText: nil)) && r.1 == 1, "409: Konflikt, endet sofort")
    r = scripted([R(status: 202), R(status: 410)])
    check(r.0 == .failed(.init(kind: .expired, serverText: nil)) && r.1 == 2, "410: abgelaufen")
    r = scripted([R(status: 426)])
    check(r.0 == .failed(.init(kind: .upgrade, serverText: nil)), "426 in der Abfrage")
    r = scripted([R(status: 202)], repeatLast: true)
    check(r.0 == .failed(.init(kind: .timeout, serverText: nil)) && r.1 == 45 && r.2.reduce(0, +) == 90, "immer 202: nach 90 s Zeitueberschreitung (45 Abfragen)")
    r = scripted([R(status: 202)], max: 10, interval: 4, repeatLast: true)
    check(r.0 == .failed(.init(kind: .timeout, serverText: nil)) && r.2.reduce(0, +) <= 10, "Zeitgrenze wird nie ueberschritten")
    r = scripted([R(status: nil), R(status: 503), R(status: 429), R(status: 200)])
    check(r.0 == .approved && r.1 == 4, "kurze Aussetzer (Netz/503/429) werden ueberbrueckt")
    r = scripted([R(status: nil)], repeatLast: true)
    check(r.0 == .failed(.init(kind: .network, serverText: nil)) && r.1 == PairPoll.maxTransient, "dauernd keine Antwort: Netzfehler nach \(PairPoll.maxTransient) Versuchen")
    r = scripted([R(status: nil), R(status: nil), R(status: 202), R(status: nil), R(status: nil), R(status: 200)])
    check(r.0 == .approved, "Aussetzer zaehlen nur am Stueck")

    // Hintergrund: pausieren, danach fortsetzen (Link auf demselben Geraet: im Browser zulassen, zurueck zur App)
    func withPause(until resume: TimeInterval, replies: [R], max: TimeInterval = 90) -> (PairPoll.Outcome, [TimeInterval]) {
        pairRun {
            let clock = PairClock(); var i = 0, at: [TimeInterval] = []
            let o = await PairPoll.run(interval: 2, maxWait: max, now: { clock.t },
                                       sleep: { clock.t += $0 },
                                       paused: { clock.t.timeIntervalSince1970 >= 4 && clock.t.timeIntervalSince1970 < resume },   // Hintergrund ab 4 s
                                       send: { at.append(clock.t.timeIntervalSince1970); defer { i += 1 }; return i < replies.count ? replies[i] : R(status: 202) })
            return (o, at)
        }
    }
    var pz = withPause(until: 30, replies: [R(status: 202), R(status: 202), R(status: 202), R(status: 200)])
    check(pz.0 == .approved, "Pause, Rueckkehr, 200: zugelassen")
    check(pz.1.first == 2 && pz.1[1] >= 30 && pz.1[1] < 31, "im Hintergrund wird nichts gesendet, bei Rueckkehr sofort abgefragt")
    check(!pz.1.contains { $0 > 2 && $0 < 30 }, "keine Abfrage waehrend der Pause")
    pz = withPause(until: 500, replies: [R(status: 202)])
    check(pz.0 == .failed(.init(kind: .timeout, serverText: nil)), "Pause ueber das Fristende hinaus: Zeitueberschreitung")
    check(pz.1 == [2], "nach der Pause ueber das Fristende hinaus kein Poll mehr (\(pz.1))")
    pz = withPause(until: 95, replies: [R(status: 202), R(status: 200)], max: 90)
    check(pz.0 == .failed(.init(kind: .timeout, serverText: nil)) && pz.1 == [2], "Rueckkehr nach Fristende: auch ein moeglicher 200 wird nicht mehr abgeholt")
    pz = withPause(until: 40, replies: [R(status: 202), R(status: 202), R(status: 403, body: ["error": "Im Browser abgelehnt."])])
    check(pz.0 == .failed(.init(kind: .denied, serverText: "Im Browser abgelehnt.")), "im Browser abgelehnt, waehrend die App im Hintergrund war")
    // Pause und Abbruch: Abbrechen beendet auch eine Pause sofort
    let pc: (PairPoll.Outcome, Int) = pairRun {
        var sent = 0
        let t = Task { await PairPoll.run(interval: 1, sleep: { _ in try await Task.sleep(for: .milliseconds(20)) }, paused: { true }, send: { sent += 1; return R(status: 202) }) }
        try? await Task.sleep(for: .milliseconds(100)); t.cancel()
        return (await t.value, sent)
    }
    check(pc.0 == .cancelled && pc.1 == 0, "Abbrechen waehrend der Pause: sofort zu Ende, nichts gesendet")

    // Abbruch: der Schlaf wirft -> sofort zu Ende, keine Abfrage mehr
    let c1: (PairPoll.Outcome, Int) = pairRun {
        var sent = 0
        let t = Task { await PairPoll.run(interval: 2, send: { sent += 1; return R(status: 202) }) }   // echter Schlaf: 2 s
        try? await Task.sleep(for: .milliseconds(100)); t.cancel()
        let started = Date()
        let o = await t.value
        return (Date().timeIntervalSince(started) < 1 ? o : .failed(.init(kind: .timeout, serverText: nil)), sent)
    }
    check(c1.0 == .cancelled && c1.1 == 0, "Abbruch waehrend des Wartens: sofort .cancelled, keine Abfrage gesendet")
    // Abbruch waehrend einer laufenden Abfrage: auch eine Antwort 200 danach wird nicht mehr uebernommen
    let c2: (PairPoll.Outcome, Int) = pairRun {
        var sent = 0
        final class H { var t: Task<PairPoll.Outcome, Never>? }
        let h = H()
        let t = Task { await PairPoll.run(interval: 1, sleep: { _ in }, send: { sent += 1; h.t?.cancel(); return R(status: 200) }) }
        h.t = t
        return (await t.value, sent)
    }
    check(c2.0 == .cancelled && c2.1 == 1, "Abbruch mitten in der Abfrage: 200 danach wird verworfen (kein Token uebernommen)")
    let c3: (PairPoll.Outcome, Int) = pairRun {
        var sent = 0
        let t = Task { await PairPoll.run(interval: 1, sleep: { _ in }, send: { sent += 1; return R(status: 202) }) }
        t.cancel()
        return (await t.value, sent)
    }
    check(c3.0 == .cancelled, "schon vor dem Start abgebrochen: nichts gesendet oder sofort zu Ende")

    // Texte: Server-Text hat Vorrang, sonst eigener Text (nie leer)
    check(PairPoll.message(.init(kind: .denied, serverText: "Nein.")) == "Nein.", "Text des Servers wird angezeigt")
    for k in [PairPoll.Kind.denied, .conflict, .expired, .upgrade, .timeout, .network, .other] {
        check(!PairPoll.message(.init(kind: k, serverText: nil)).isEmpty, "eigener Text fuer \(k)")
    }
}
