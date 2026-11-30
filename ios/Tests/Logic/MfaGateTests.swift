import Foundation

// 2786: zweiter Faktor verlangt (strenge Sperre) - App/../Shared/MfaGateLogic.swift, CallRoom.signalReply, LiveReconnect
func mfaGateTests() {
    let gateBody = Data(#"{"error":"Bitte zweiten Faktor einrichten","code":"mfa_setup_required","mfa_setup":true,"url":"https://saga.example.org/security"}"#.utf8)
    let oldBody = Data(#"{"error":"Zweiter Faktor fehlt","mfa_setup":true}"#.utf8)
    let plain403 = Data(#"{"error":"Kein Recht"}"#.utf8)

    // Erkennen
    let g = MfaGate.info(status: 403, body: gateBody)
    check(g == MfaGateInfo(message: "Bitte zweiten Faktor einrichten", url: "https://saga.example.org/security"), "403 + code erkannt (Text und Adresse)")
    check(MfaGate.info(status: 403, body: oldBody) != nil, "aeltere Server: nur mfa_setup:true gilt auch")
    check(MfaGate.info(status: 403, body: plain403) == nil, "normales 403 ist keine Sperre")
    check(MfaGate.info(status: 401, body: gateBody) == nil, "nur 403 zaehlt")
    check(MfaGate.info(status: 200, body: gateBody) == nil && MfaGate.info(status: 403, body: nil) == nil, "200/ohne Body keine Sperre")
    check(MfaGate.info(status: 403, body: Data(#"{"mfa_setup":"true"}"#.utf8)) == nil, "mfa_setup nur als Bool")
    check(MfaGate.isGateClose(4430) && !MfaGate.isGateClose(1000) && !MfaGate.isGateClose(4401), "WebSocket-Schliesscode 4430")
    check(MfaGate.isGateBye("mfa") && !MfaGate.isGateBye("auth"), "bye-Grund mfa")
    check(LiveReconnect.after(bye: "mfa") == .stop, "Live-Kanal bye mfa: nicht neu verbinden")

    // /app/resume: loeschen? (bei der Sperre: NEIN)
    check(MfaGate.resumeVerdict(status: 403, body: gateBody) == .gate(g!), "resume 403 mfa -> gate")
    check(MfaGate.wipesCredentials(resumeStatus: 403, body: gateBody) == false, "mfa_setup_required: Schluessel NICHT loeschen")
    check(MfaGate.wipesCredentials(resumeStatus: 403, body: oldBody) == false, "aelterer Server mfa_setup: nicht loeschen")
    check(MfaGate.wipesCredentials(resumeStatus: 403, body: plain403) == true, "normales 403: wie bisher loeschen")
    check(MfaGate.wipesCredentials(resumeStatus: 401, body: nil) == true, "401: wie bisher loeschen")
    check(MfaGate.wipesCredentials(resumeStatus: 200, body: nil) == false && MfaGate.wipesCredentials(resumeStatus: 500, body: nil) == false, "200/500 loeschen nichts")
    check(MfaGate.resumeVerdict(status: nil, body: nil) == .offline && MfaGate.resumeVerdict(status: 502, body: nil) == .offline, "Netz/5xx: offline")
    check(MfaGate.resumeVerdict(status: 200, body: Data("{}".utf8)) == .ok, "200 = eingerichtet, normal weiter")
    check(MfaGate.mayRetry(status: 403, body: gateBody) == false && MfaGate.mayRetry(status: 429, body: nil) && MfaGate.mayRetry(status: 403, body: plain403), "Wiederholen: nie bei der Sperre")

    // Adresse der Einrichtung
    let srv = URL(string: "https://saga.example.org")!
    check(MfaGate.setupURL(g, server: srv, user: "anna")?.absoluteString == "https://saga.example.org/security?user=anna", "url + ?user=")
    check(MfaGate.setupURL(g, server: srv, user: nil)?.absoluteString == "https://saga.example.org/security", "ohne Name ohne Abfrage")
    check(MfaGate.setupURL(MfaGateInfo(message: "", url: "https://evil.example.net/x"), server: srv, user: "a b")?.absoluteString == "https://saga.example.org/security?user=a%20b", "fremde Adresse ignoriert, Name kodiert")
    check(MfaGate.setupURL(nil, server: URL(string: "https://saga.example.org/")!, user: "")?.absoluteString == "https://saga.example.org/security", "ohne Info: Server + /security")
    check(MfaGate.setupURL(g, server: nil, user: nil) == nil, "ohne Server keine Adresse")

    // Zustand: Anfragen stehen still, Pruefung gedrosselt
    var st = MfaGate.State()
    check(st.allowsRequest(probe: false) && !st.active, "ohne Sperre geht alles")
    check(!st.shouldRecheck(now: Date()), "ohne Sperre keine Pruefung")
    st.enter(g!)
    check(st.active && !st.allowsRequest(probe: false) && st.allowsRequest(probe: true), "mit Sperre nur die Pruefung")
    let t0 = Date(timeIntervalSince1970: 1_000_000)
    check(st.shouldRecheck(now: t0), "erste Pruefung")
    check(!st.shouldRecheck(now: t0.addingTimeInterval(1)) && st.shouldRecheck(now: t0.addingTimeInterval(3.5)), "Pruefung gedrosselt (3 s)")
    check(st.shouldRecheck(now: t0.addingTimeInterval(3.6), every: 0), "force umgeht die Drossel")
    st.leave()
    check(st.allowsRequest(probe: false) && !st.active, "Sperre aufgehoben: normal weiter")

    // Signal-Warteschlange (2437) bei der Sperre: keine Schleife, nichts bleibt liegen
    let o = (try? JSONSerialization.jsonObject(with: gateBody)) as? [String: Any]
    check(CallRoom.signalReply(code: 403, body: o) == .gate, "signalReply 403 mfa -> gate")
    check(CallRoom.signalReply(code: 403, body: ["error": "x"]) == .other, "signalReply normales 403 bleibt other")
    check(CallRoom.signalReply(code: 429, body: ["retry_after": 2]) == .rateLimited(after: 2), "429 bleibt Wiederholung")
    let fkey = #"{"t":"fkey","k":"x"}"#, state = #"{"t":"state","mic":true}"#
    var q = CallRoom.RateQueue()
    let since = q.supersede(["d1": fkey, "d2": state])
    var tok = q.park(["d1": fkey, "d2": state], since: since)              // 429: zurueckgestellt
    var rounds = 0, sent = 0
    var reply: CallRoom.SignalReply = .rateLimited(after: nil)
    while rounds < 1000 {                                              // Modell von hornSend/hornRateRetry
        rounds += 1
        let due = q.due(token: tok, live: ["d1", "d2"], here: "me", active: true)
        if due.isEmpty { break }
        sent += 1
        reply = rounds == 1 ? .rateLimited(after: nil) : CallRoom.signalReply(code: 403, body: o)
        if reply == .gate { q.clear(); break }                         // Sperre: Warteschlange verwerfen, nicht wiederholen
        if case .rateLimited = reply { tok = q.park(due, since: since) } else { break }
    }
    check(reply == .gate && sent == 2 && rounds == 2, "403 mfa nach einer Wiederholung: Schluss (keine Schleife), rounds=\(rounds) sent=\(sent)")
    let leftover = q.due(token: tok, live: ["d1", "d2"], here: "me", active: true)
    check(leftover.isEmpty, "nach der Sperre wartet nichts mehr")
    // Dauer-Sperre: sofort Schluss, auch ohne Wartezeit-Grenze
    var n = 0
    var r2: CallRoom.SignalReply = .gate
    while case .rateLimited = r2 { n += 1; r2 = CallRoom.signalReply(code: 403, body: o) }
    check(n == 0 && r2 == .gate, "gate ist kein rateLimited: Schleife laeuft nie")
    check(CallRoom.rateDelay(retryAfter: nil, attempt: CallRoom.rateMax, jitter: 0) == nil, "429-Grenze bleibt (rateMax)")
}
