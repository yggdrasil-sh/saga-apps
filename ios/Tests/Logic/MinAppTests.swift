import Foundation

// 2882: App zu alt fuer den Server - Shared/MinAppLogic.swift
func minAppTests() {
    // Lesen
    check(MinApp.parse("2.7.0") == [2, 7, 0] && MinApp.parse("v2.7.0") == [2, 7, 0], "x.y.z lesbar")
    check(MinApp.parse("2.7.0-rc.3") == [2, 7, 0], "-rc.N: Kern gilt")
    check(MinApp.parse("2.7") == nil && MinApp.parse("123") == nil && MinApp.parse("") == nil && MinApp.parse(nil) == nil, "unlesbar: zwei Zahlen, Build-Nummer, leer, nil")
    check(MinApp.parse("abc") == nil && MinApp.parse("2.x.0") == nil && MinApp.parse("2.7.0.1") == nil && MinApp.parse("-rc.1") == nil, "unlesbar: Text, Buchstabe, vier Teile, nur Zusatz")

    // Maximum
    check(MinApp.needed(minApp: "1.0.0", strict: "2.7.0") == "2.7.0", "Maximum: strict groesser")
    check(MinApp.needed(minApp: "2.9.0", strict: "2.7.0") == "2.9.0", "Maximum: min_app groesser")
    check(MinApp.needed(minApp: "2.10.0", strict: "2.9.0") == "2.10.0", "numerisch, nicht textlich (2.10 > 2.9)")
    check(MinApp.needed(minApp: "1.0.0", strict: nil) == "1.0.0" && MinApp.needed(minApp: nil, strict: "2.7.0") == "2.7.0", "ein Wert fehlt")
    check(MinApp.needed(minApp: "1.0.0", strict: "kaputt") == "1.0.0", "unlesbarer Wert wird ignoriert")
    check(MinApp.needed(minApp: nil, strict: nil) == nil && MinApp.needed(minApp: "x", strict: "") == nil, "nichts lesbar")

    // Vergleich
    check(MinApp.required(own: "2.6.0", minApp: "1.0.0", strict: "2.7.0") == "2.7.0", "zu alt wegen strict")
    check(MinApp.required(own: "2.7.0", minApp: "1.0.0", strict: "2.7.0") == nil, "gleich: kein Hinweis")
    check(MinApp.required(own: "2.8.1", minApp: "1.0.0", strict: "2.7.0") == nil, "neuer: kein Hinweis")
    check(MinApp.required(own: "2.6.0", minApp: "2.6.5", strict: nil) == "2.6.5", "zu alt wegen min_app (wie bisher)")
    check(MinApp.required(own: "2.6.0", minApp: "1.0.0", strict: nil) == nil, "ohne strict wie bisher: kein Hinweis")
    check(MinApp.required(own: "2.7.0-rc.3", minApp: "1.0.0", strict: "2.7.0") == nil, "-rc der noetigen Version: kein Fehlalarm")
    check(MinApp.required(own: "2.6.9-rc.1", minApp: nil, strict: "2.7.0") == "2.7.0", "-rc einer aelteren Version bleibt zu alt")
    check(MinApp.required(own: "2.7.0", minApp: nil, strict: "2.7.0-rc.2") == nil, "noetig mit -rc: Kern gleich, kein Hinweis")
    // unlesbare eigene Version (nur Build-Nummer, leer, "0"): nie ein Fehlalarm
    check(MinApp.required(own: "1234", minApp: "1.0.0", strict: "2.7.0") == nil, "Build-Nummer als eigene Version: kein Hinweis")
    check(MinApp.required(own: "0", minApp: "1.0.0", strict: "2.7.0") == nil && MinApp.required(own: "", minApp: nil, strict: "2.7.0") == nil, "eigene Version unlesbar: kein Hinweis")
    check(MinApp.required(own: "dev", minApp: nil, strict: "9.0.0") == nil, "Entwickler-Label: kein Hinweis")

    // Abruf: offline/unbrauchbar -> nil (alter Stand bleibt)
    let ok = Data(#"{"version":"2.7.0","min_app":"1.0.0","min_app_strict":"2.7.0"}"#.utf8)
    check(MinApp.fetch(status: 200, body: ok) == .info(minApp: "1.0.0", strict: "2.7.0"), "Abruf 200 mit strict")
    check(MinApp.fetch(status: 200, body: Data(#"{"version":"2.7.0","min_app":"1.0.0","min_app_strict":null}"#.utf8)) == .info(minApp: "1.0.0", strict: nil), "strict null")
    check(MinApp.fetch(status: 200, body: Data(#"{"version":"2.0.0"}"#.utf8)) == .info(minApp: nil, strict: nil), "alter Server ohne Felder")
    check(MinApp.fetch(status: nil, body: nil) == nil, "offline: kein Ergebnis, alter Stand bleibt")
    check(MinApp.fetch(status: 502, body: nil) == nil && MinApp.fetch(status: 500, body: ok) == nil && MinApp.fetch(status: 503, body: nil) == nil, "5xx: alter Stand bleibt")
    check(MinApp.fetch(status: 200, body: Data("kein json".utf8)) == nil && MinApp.fetch(status: 200, body: nil) == nil, "unlesbare Antwort: alter Stand")
    check(MinApp.fetch(status: 404, body: nil) == .gone, "404: aelterer Server")

    // Signal: 403 oder 503 mit code
    let gate = Data(#"{"error":"x","code":"mfa_setup_required"}"#.utf8)
    check(MinApp.isGateSignal(status: 403, body: gate) && MinApp.isGateSignal(status: 503, body: gate), "403 und 503 mfa_setup_required")
    check(!MinApp.isGateSignal(status: 503, body: Data(#"{"error":"wartung"}"#.utf8)) && !MinApp.isGateSignal(status: 503, body: nil), "normales 503: kein Signal")
    check(!MinApp.isGateSignal(status: 401, body: gate) && !MinApp.isGateSignal(status: 200, body: gate), "nur 403/503")

    // Drossel: hoechstens einmal je Minute
    var t = MinApp.Throttle(); let t0 = Date(timeIntervalSince1970: 1_000_000)
    check(t.due(now: t0), "erster Abruf")
    check(!t.due(now: t0.addingTimeInterval(30)), "nach 30 s gedrosselt")
    check(!t.due(now: t0.addingTimeInterval(59.9)), "nach 59,9 s gedrosselt")
    check(t.due(now: t0.addingTimeInterval(60)), "nach 60 s wieder")
    check(!t.due(now: t0.addingTimeInterval(61)), "danach wieder gedrosselt")
    check(t.due(now: t0), "Uhr zurueckgestellt: erlaubt")
}
