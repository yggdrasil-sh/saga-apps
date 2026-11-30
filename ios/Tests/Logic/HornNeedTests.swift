import Foundation

// 2784: Nachforderung wie HORN-E2E.md Abschnitt 4 - dieselben Faelle wie tests/horn_nachfordern.js (Web).
func hornNeedTests() {
    typealias N = HornNeed
    // Konstanten
    check(N.ms == 2000 && N.every == 5000 && N.max == 30000 && N.jit == 1000, "Konstanten 2 s / 5 s / 30 s / Streuung 1 s")
    check(N.resendMs == 250 && N.resendJit == 250 && N.resendEvery == 2000, "Sender: 250 ms + 250 ms, je Empfaenger 2 s")

    // erste Anforderung nach 2 s, Fenster 5 -> 10 -> 20 -> 30 -> 30
    var w = N.Watch(), at: [Double] = []
    w.bad("a", now: 1000)
    var t = 1000.0
    while t <= 200_000 { if !w.due(now: t, rnd: { 0 }).isEmpty { at.append(t) }; t += 50 }
    let gaps = zip(at.dropFirst(), at).map { $0 - $1 }
    check(at.first == 1000 + N.ms, "erste Anforderung 2 s nach dem ersten Fehler")
    check(Array(gaps.prefix(5)) == [5000, 10000, 20000, 30000, 30000], "Fenster 5, 10, 20, 30 s (Deckel)")
    check(at.count <= 9, "in 200 s hoechstens 9 Anforderungen")

    // Streuung 0,5 -> 2,5 s
    var q = N.Watch()
    q.bad("a", now: 1000)
    check(q.due(now: 3499, rnd: { 0.5 }).isEmpty && q.due(now: 3500, rnd: { 0.5 }) == ["a"], "Streuung 0,5 -> erste Anforderung nach 2,5 s")

    // 100 Empfaenger gestreut
    var s: UInt64 = 7
    func rng() -> Double { s ^= s << 13; s ^= s >> 7; s ^= s << 17; return Double(s % 1_000_000) / 1_000_000 }
    var first: [Double] = []
    for _ in 0..<100 {
        var p = N.Watch(); p.bad("x", now: 0)
        var tt = 0.0
        while tt <= 4000 { if !p.due(now: tt, rnd: rng).isEmpty { first.append(tt); break }; tt += 10 }
    }
    first.sort()
    let span = (first.last ?? 0) - (first.first ?? 0)
    let maxIn = first.map { x in first.filter { $0 >= x && $0 < x + 100 }.count }.max() ?? 0
    check(first.count == 100 && span >= 800 && maxIn <= 25, "100 Empfaenger: gestreut (Spanne \(span) ms, \(maxIn) je 100 ms)")

    // lesbarer Rahmen setzt zurueck; bad() mitten im Fenster verschiebt den ersten Fehler nicht
    var r = N.Watch()
    r.bad("a", now: 0); r.bad("a", now: 1500)
    check(r.due(now: 2000, rnd: { 0 }) == ["a"], "zweites bad() setzt den Start nicht zurueck")
    r.good("a"); r.bad("a", now: 10_000)
    check(r.due(now: 11_999, rnd: { 0 }).isEmpty && r.due(now: 12_000, rnd: { 0 }) == ["a"], "nach good() wieder 2 s, Fenster zurueck auf 5 s")
    check(r.due(now: 16_999, rnd: { 0 }).isEmpty && r.due(now: 17_000, rnd: { 0 }) == ["a"], "... zweite Anforderung nach 5 s")
    r.forget("a"); check(r.due(now: 99_000, rnd: { 0 }).isEmpty, "forget: nichts mehr")
    // lesbar -> unlesbar im Wechsel (Web: needAt bleibt): hoechstens eine Anforderung je 5 s, nicht alle 2 s
    var fl = N.Watch()
    fl.bad("a", now: 0)
    check(fl.due(now: 2000, rnd: { 0 }) == ["a"], "Wechsel: erste Anforderung nach 2 s")
    fl.good("a"); fl.bad("a", now: 3000)
    check(fl.due(now: 5000, rnd: { 0 }).isEmpty && fl.due(now: 6999, rnd: { 0 }).isEmpty && fl.due(now: 7000, rnd: { 0 }) == ["a"],
          "Wechsel: nach good() und erneutem Fehler erst 5 s nach der letzten Anforderung")
    fl.good("a"); check(fl.due(now: 60_000, rnd: { 0 }).isEmpty, "good() ohne neuen Fehler: nichts")
    var g0 = N.Watch(); g0.good("z"); check(g0.peers.isEmpty, "good() fuer unbekannten Sender legt nichts an")
    // bosher Sender 2 min: Anforderungen nach 2, 7, 17, 37, 67, 97 s
    var b = N.Watch(), n = 0; b.bad("c", now: 0)
    var tb = 0.0
    while tb <= 120_000 { n += b.due(now: tb, rnd: { 0 }).count; tb += 100 }
    check(n == 6, "falscher Schluessel 2 min: 6 Anforderungen (\(n))")

    // Sender: Sammeln und Drosseln
    var Q = N.Resend()
    let d0 = Q.add("a", now: 1000, rnd: { 0 }), d1 = Q.add("b", now: 1010, rnd: { 0.9 }), d2 = Q.add("a", now: 1020, rnd: { 0 })
    check(d0 == N.resendMs && d1 == 0 && d2 == 0, "erste Anfrage plant Termin, weitere sammeln sich")
    check(Q.take(now: 1250) == ["a", "b"], "ein Termin beantwortet alle in einer Liste")
    check(Q.add("a", now: 1250 + N.resendEvery - 1, rnd: { 0 }) == nil, "je Empfaenger hoechstens einmal je 2 s")
    check(Q.add("a", now: 1250 + N.resendEvery, rnd: { 0.5 }) == N.resendMs + 125, "danach wieder, Streuung 0,5 -> 375 ms")
    var e1 = N.Resend(), e2 = N.Resend(), e3 = N.Resend()
    check((e1.add("x", now: 0, rnd: { 0.9999 }) ?? 0) < N.resendMs + N.resendJit && e2.add("x", now: 0, rnd: { -3 }) == N.resendMs && e3.add("", now: 0) == nil, "Streuung in [250, 500), leere Kennung verworfen")
    var Rq = N.Resend(), due: Double?, sends = 0, served = 0
    for tk in stride(from: 0.0, through: 1500, by: 10) {
        if let d = due, tk >= d { served += Rq.take(now: tk).count; sends += 1; due = nil }
        for i in 0..<100 where Double(i * 10) == tk { if let ms = Rq.add("d\(i)", now: tk, rnd: rng), ms > 0 { due = tk + ms } }
    }
    if let d = due { served += Rq.take(now: d).count; sends += 1 }
    check(served == 100 && sends <= 5, "100 Nachforderungen in 1 s -> \(sends) Anfragen, \(served) beantwortet")
}
