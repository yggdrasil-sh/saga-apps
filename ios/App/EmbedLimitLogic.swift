import Foundation

/// 2896: Eingebettete Datenbank-Ansichten (Block auf einer Seite) zeigen hoechstens `maxRows` Zeilen (Karten je Board-Spalte).
/// Darunter fuehrt ein Knopf auf die volle Datenbank-Seite. Filter, Sortierung und Suche wirken VOR der Begrenzung
/// (die Eingabe ist schon die gefilterte Liste); die Rechenzeile und die Leer-Hinweise sehen weiter alle Zeilen.
/// Hintergrund: Eine Tabelle mit 141 Zeilen x 14 Spalten in der Seiten-ScrollView blockierte den Hauptthread ~11 s,
/// weil dort auch ein LazyVStack nicht verzoegert baut. Reine Logik ohne UI (Tests/Logic/EmbedLimitTests.swift).
enum EmbedLimitLogic {
    /// feste Grenze je Ansicht bzw. Board-Spalte
    static let maxRows = 25

    struct Cut<T> {
        /// die gezeigten Zeilen (Reihenfolge unveraendert)
        let shown: [T]
        /// Anzahl aller Zeilen vor der Begrenzung
        let total: Int
        /// wie viele nicht gezeigt werden
        var hidden: Int { total - shown.count }
        var isCut: Bool { hidden > 0 }
    }

    /// nicht eingebettet (oder `limit` <= 0): nichts wird abgeschnitten
    static func cut<T>(_ rows: [T], embedded: Bool, limit: Int = maxRows) -> Cut<T> {
        guard embedded, limit > 0, rows.count > limit else { return Cut(shown: rows, total: rows.count) }
        return Cut(shown: Array(rows.prefix(limit)), total: rows.count)
    }
}
