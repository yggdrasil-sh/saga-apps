import Foundation

// 2896: Begrenzung eingebetteter Datenbank-Ansichten (App/EmbedLimitLogic.swift)
func embedLimitTests() {
    typealias E = EmbedLimitLogic
    check(E.maxRows == 25, "Grenze 25")
    // unter, gleich, ueber der Grenze
    let a = E.cut(Array(1...24), embedded: true)
    check(a.shown.count == 24 && a.hidden == 0 && !a.isCut && a.total == 24, "24: alles, kein Knopf")
    let b = E.cut(Array(1...25), embedded: true)
    check(b.shown.count == 25 && b.hidden == 0 && !b.isCut, "25 genau: alles, kein Knopf")
    let c = E.cut(Array(1...26), embedded: true)
    check(c.shown == Array(1...25) && c.hidden == 1 && c.isCut && c.total == 26, "26: 25 gezeigt, 1 weiter, Knopf")
    let d = E.cut(Array(1...141), embedded: true)
    check(d.shown.count == 25 && d.hidden == 116 && d.total == 141 && d.shown.first == 1 && d.shown.last == 25, "141: Reihenfolge bleibt, 116 versteckt")
    // leer
    let e = E.cut([Int](), embedded: true)
    check(e.shown.isEmpty && e.hidden == 0 && !e.isCut && e.total == 0, "leer")
    // nicht eingebettet: nie begrenzen
    let f = E.cut(Array(1...141), embedded: false)
    check(f.shown.count == 141 && f.hidden == 0 && !f.isCut, "volle Seite: keine Grenze")
    // andere Grenze / Grenze 0 = aus
    check(E.cut(Array(1...10), embedded: true, limit: 3).hidden == 7, "eigene Grenze")
    check(E.cut(Array(1...10), embedded: true, limit: 0).shown.count == 10, "Grenze 0: aus")

    // Suche und Filter wirken VOR der Begrenzung: 141 Zeilen, 60 treffen -> 25 gezeigt, "Alle 60"; der Rest steht nur in der vollen Seite
    let rows = (1...141).map { (id: $0, title: $0 % 2 == 0 ? "Alpha \($0)" : "Beta \($0)", n: Double($0)) }
    let hits = rows.filter { $0.title.lowercased().contains("alpha") }          // 70 Treffer
    let g = E.cut(hits, embedded: true)
    check(hits.count == 70 && g.total == 70 && g.shown.count == 25 && g.hidden == 45, "Suche vor der Grenze: 70 Treffer, 25 gezeigt")
    check(g.shown.allSatisfy { $0.title.hasPrefix("Alpha") }, "gezeigt nur Treffer")
    let few = E.cut(rows.filter { $0.title.hasSuffix("Alpha 14") }, embedded: true)
    check(few.shown.count == 1 && !few.isCut, "wenige Treffer: kein Knopf")
    // Rechenzeile rechnet ueber alle gefilterten Zeilen (die Eingabe), nicht ueber die gezeigten
    let sumAll = hits.reduce(0) { $0 + $1.n }, sumShown = g.shown.reduce(0) { $0 + $1.n }
    check(sumAll != sumShown && sumAll == Double((1...70).map { $0 * 2 }.reduce(0, +)), "Summe ueber alle \(sumAll), gezeigt \(sumShown)")
    // Leer-Hinweise: nach der Zahl ALLER gefilterten Zeilen, nicht der gezeigten
    check(EmptyStateLogic.rows(total: rows.count, shown: g.total) == .shown, "Leer-Hinweis: Treffer da")
    check(EmptyStateLogic.rows(total: rows.count, shown: E.cut([Int](), embedded: true).total) == .filtered, "Leer-Hinweis: nichts passt zum Filter")
    check(EmptyStateLogic.rows(total: 0, shown: 0) == .empty, "Leer-Hinweis: Datenbank leer")
    // Board: je Spalte einzeln begrenzt
    let colA = E.cut(Array(1...40), embedded: true), colB = E.cut(Array(1...3), embedded: true)
    check(colA.hidden == 15 && colB.hidden == 0, "Board: je Spalte")
}
