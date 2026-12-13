import Foundation

// 3627 (Folge von 2785): /join mit 429 einmal nach retry_after wiederholen wie im Web (static/calls.js joinPost).
// App/CallRoomLogic.swift: CallRoom.joinRetryWait (Regeln) und CallRoom.joinRetrying (Ablauf; send/alive/pause als Parameter)
func joinRetryTests() {
    func body(_ o: [String: Any]) -> Data { (try? JSONSerialization.data(withJSONObject: o)) ?? Data() }
    let ok = (body(["ok": true]), 200), r429 = { (ra: Any?) -> (Data, Int) in
        var o: [String: Any] = ["error": "Zu viele"]
        if let ra { o["retry_after"] = ra }
        return (body(o), 429)
    }

    // Regeln
    check(CallRoom.joinRetryWait(code: 429, body: ["retry_after": 2]) == 2, "2 s: 2 s")
    check(CallRoom.joinRetryWait(code: 429, body: ["retry_after": 15]) == 15, "15 s: noch wiederholen")
    check(CallRoom.joinRetryWait(code: 429, body: ["retry_after": 20]) == nil, "20 s: sofort Fehler")
    check(CallRoom.joinRetryWait(code: 429, body: nil) == 3 && CallRoom.joinRetryWait(code: 429, body: [:]) == 3, "ohne Wert: 3 s")
    check(CallRoom.joinRetryWait(code: 429, body: ["retry_after": 0]) == 3, "0: 3 s")
    check(CallRoom.joinRetryWait(code: 429, body: ["retry_after": -5]) == 3, "negativ: 3 s")
    check(CallRoom.joinRetryWait(code: 429, body: ["retry_after": "7"]) == 3, "Text: 3 s")
    check(CallRoom.joinRetryWait(code: 429, body: ["retry_after": true]) == 3, "Bool: 3 s")
    check(CallRoom.joinRetryWait(code: 429, body: ["retry_after": NSNull()]) == 3, "null: 3 s")
    check(CallRoom.joinRetryWait(code: 409, body: ["retry_after": 2]) == nil && CallRoom.joinRetryWait(code: 500, body: nil) == nil, "nur 429")

    // Ablauf
    final class Run { var sends = 0, slept = 0.0, hints: [Bool] = [], hangAfter: Int? = nil, pauses = 0 }
    func run(_ answers: [(Data, Int)], hangAfterPauses: Int? = nil, aliveAtStart: Bool = true) -> (res: (Data, Int)?, r: Run, threw: Bool) {
        let r = Run()
        var res: (Data, Int)?, threw = false, done = false
        Task { @MainActor in
            do {
                res = try await CallRoom.joinRetrying(
                    send: { defer { r.sends += 1 }; return answers[min(r.sends, answers.count - 1)] },
                    alive: { aliveAtStart && (hangAfterPauses.map { r.pauses < $0 } ?? true) },
                    pause: { r.slept += $0; r.pauses += 1 },
                    hint: { r.hints.append($0) })
            } catch { threw = true }
            done = true
        }
        let end = Date().addingTimeInterval(5)
        while !done && Date() < end { RunLoop.main.run(until: Date().addingTimeInterval(0.01)) }
        return (res, r, threw)
    }

    let a = run([r429(2), ok])
    check(a.r.sends == 2 && a.res?.1 == 200 && abs(a.r.slept - 2) < 0.001 && a.r.hints == [true, false], "429 mit 2 s: eine Wiederholung, Erfolg, Hinweis an und weg")
    let b = run([r429(20), ok])
    check(b.r.sends == 1 && b.res?.1 == 429 && b.r.slept == 0 && b.r.hints.isEmpty, "429 mit 20 s: sofort Fehler, keine Wartezeit, kein Hinweis")
    let c = run([r429(nil), ok])
    check(c.r.sends == 2 && abs(c.r.slept - 3) < 0.001 && c.res?.1 == 200, "429 ohne Wert: 3 s")
    let d = run([r429(2), ok], hangAfterPauses: 3)
    check(d.res == nil && d.r.sends == 1 && !d.threw && d.r.slept < 2, "Auflegen in der Wartezeit: keine Wiederholung, nil")
    let e = run([r429(2), r429(2), ok])
    check(e.r.sends == 2 && e.res?.1 == 429 && !e.threw, "zweites 429: Fehlerantwort, keine dritte Anfrage")
    let f = run([ok])
    check(f.r.sends == 1 && f.res?.1 == 200 && f.r.hints.isEmpty, "Erfolg gleich: eine Anfrage")
    let g = run([(body(["join_block": "full"]), 409), ok])
    check(g.r.sends == 1 && g.res?.1 == 409, "409: nie wiederholen")
    let h = run([r429(2), ok], aliveAtStart: false)
    check(h.r.sends == 1 && h.res?.1 == 429 && h.r.hints.isEmpty, "schon aufgelegt bei 429: Antwort durchreichen, kein Hinweis, keine Wartezeit")
    let i = run([r429(2), ok], hangAfterPauses: 8)
    check(i.res == nil && i.r.sends == 1, "Auflegen genau am Ende der Wartezeit: keine Wiederholung")
}
