import Foundation

struct AppView: Codable, Hashable { var id: String?; var name: String?; var type: String? }
struct AppPage: Codable, Hashable {
    var id: Int; var title: String; var icon: String; var kind: String; var parent_id: Int?; var views: [AppView]?
    var cover: Bool?; var cover_pos: Double?
    /// 2.6 (2188): Versionsschluessel des Titelbilds ("" = keins; aeltere Server: nil) und letzte Aenderung
    var cover_v: String?; var updated: Double?
    var isDatabase: Bool { kind == "database" }
    /// Symbol nur, wenn es ein Emoji ist (eigene Bilder koennen Widgets nicht laden)
    var emoji: String? { icon.isEmpty || icon.count > 4 || icon.hasPrefix("/") ? nil : icon }
    /// Bild-Symbol, das GET /api/app/page-image/{id}/icon als Bild liefert: eigenes Bild bzw. (2.5) Saga-Siegel (PNG)
    var imageIcon: Bool { icon.hasPrefix("/files/") || icon.hasPrefix("/siegel/") }
}

enum APIError: LocalizedError {
    case noToken, http(Int, String), other(String)
    /// 2786: 403 mfa_setup_required (zweiter Faktor verlangt) - kein Rechte-/Anmeldefehler, nichts loeschen, nicht wiederholen
    case mfaSetup(String)
    var errorDescription: String? {
        switch self {
        case .noToken: return String(localized: "Kein App-Schlüssel – in der App unter Einstellungen eintragen.")
        case .http(401, let m): return m.isEmpty ? String(localized: "Schlüssel ungültig oder widerrufen.") : m
        case .http(let c, let m): return m.isEmpty ? String(localized: "Server-Fehler \(c)") : m
        case .other(let m): return m
        case .mfaSetup(let m): return m.isEmpty ? String(localized: "Zweiter Faktor nötig") : m
        }
    }
}

/// Zugriff auf die eng begrenzten App-Endpunkte (/api/app/*) mit dem App-Schluessel.
enum API {
    private static func request(_ path: String, method: String = "GET", body: [String: Any]? = nil, fresh: Bool = false) async throws -> Data {
        let (data, code) = try await response(path, method: method, body: body, fresh: fresh)
        guard (200..<300).contains(code) else {
            let msg = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["error"] as? String ?? ""
            throw APIError.http(code, msg)
        }
        return data
    }
    /// fresh: nie aus dem URL-Zwischenspeicher (Bilder kommen mit max-age=3600 unter gleicher Adresse - Bugs-DB 2185)
    private static func response(_ path: String, method: String = "GET", body: [String: Any]? = nil, fresh: Bool = false) async throws -> (Data, Int) {
        // Schluessel nur an den Server, der ihn ausgestellt hat (AppConfig.token prueft das), und nur verschluesselt
        guard AppConfig.hasServer, AppConfig.isAllowedServer(AppConfig.server), AppConfig.hasToken else { throw APIError.noToken }
        // NICHT appendingPathComponent: das kodiert "?" als %3F (Abfrage-Parameter wie ?w= wuerden zum Pfad)
        guard let url = URL(string: AppConfig.server.absoluteString.trimmingCharacters(in: CharacterSet(charactersIn: "/")) + "/" + path) else { throw APIError.noToken }
        var req = URLRequest(url: url, cachePolicy: fresh ? .reloadIgnoringLocalCacheData : .useProtocolCachePolicy, timeoutInterval: 20)
        req.httpMethod = method
        req.setValue("Bearer \(AppConfig.token)", forHTTPHeaderField: "Authorization")
        req.setValue(AppConfig.appLanguage, forHTTPHeaderField: "Accept-Language")       // Fehlertexte in der App-Sprache
        if let body {
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = try JSONSerialization.data(withJSONObject: body)
        }
        let (data, resp) = try await URLSession.shared.data(for: req)
        return (data, (resp as? HTTPURLResponse)?.statusCode ?? 0)
    }

    static func today() async throws -> TodayData {
        // aeltere Server ignorieren sources; 2.6 (2271): line=1 haengt die Tageszeile an (Zone des Geraets)
        try JSONDecoder().decode(TodayData.self, from: try await request(TodayLineLogic.widgetPath(tz: TimeZone.current.identifier)))
    }

    // --- Widgets ---
    /// Seitenliste; mehrere Widgets im selben Prozess teilen sich einen Abruf (30 s) - weniger Speicher und Netz
    static func pages() async throws -> [AppPage] {
        try await PagesMemo.shared.get { try JSONDecoder().decode([AppPage].self, from: try await request("api/app/pages")) }
    }
    /// 2.6 (2188): EINE Seite (Seiten-Karte) - .gone bei 404 {error}; aelterer Server ohne den Endpunkt: aus der Liste
    enum PageResult { case page(AppPage), gone }
    static func page(_ id: Int) async throws -> PageResult {
        let (data, code) = try await response("api/app/page/\(id)")
        if (200..<300).contains(code) { return .page(try JSONDecoder().decode(AppPage.self, from: data)) }
        switch WidgetFeed.pageGone(status: code, data: data) {
        case .some(true): return .gone
        case .none:                                                            // Server vor 2.6: ganze Liste
            return try await pages().first { $0.id == id }.map { .page($0) } ?? .gone
        default:
            let msg = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["error"] as? String ?? ""
            throw APIError.http(code, msg)
        }
    }
    static func rows(_ db: Int) async throws -> Data { try await request("api/app/rows/\(db)") }
    /// 2185: Ansicht rechnet der Server (nur die ersten Zeilen + matched) - nicht mehr die ganze Datenbank ins Widget
    static func rows(_ db: Int, view: String?) async throws -> Data {
        try await request(WidgetFeed.rowsPath(db: db, view: view, tz: TimeZone.current.identifier))
    }
    /// Titelbild ("cover", sonst erstes Bild im Inhalt) bzw. Symbol-Bild ("icon") einer eigenen Seite - nil, wenn keins
    static func pageImage(_ id: Int, _ which: String) async -> Data? {
        if case .image(let d) = await pageImageResult(id, which) { return d }
        return nil
    }
    /// 2185: immer frisch (kein Versionsschluessel in der Adresse) und Fehler von "kein Bild" unterscheidbar
    /// 2.6 (2188): mit Versionsschluessel (cover_v bzw. Symbol-Adresse) eigene Adresse - darf aus dem Zwischenspeicher kommen
    static func pageImageResult(_ id: Int, _ which: String, version: String? = nil) async -> WidgetImage {
        let r = try? await response(WidgetFeed.imagePath(id: id, which: which, version: version), fresh: version == nil)
        return WidgetImage.from(status: r?.1, data: r?.0)
    }
    static func taskDone(_ id: Int, done: Bool) async throws {
        let f = DateFormatter.isoDay()
        _ = try await request("api/app/tasks/\(id)/done", method: "POST", body: ["done": done, "today": f.string(from: .now)])
    }
    /// 2.5: Zeile einer Aufgabenquelle abhaken (Antwort mit prev fuer Rueckgaengig)
    @discardableResult
    static func rowDone(_ row: Int, done: Bool, value: TaskValue? = nil) async throws -> TaskValue? {
        let d = try await request("api/app/tasks/src/\(row)/done", method: "POST", body: TaskSourceLogic.doneBody(done: done, value: value))
        return ((try? JSONSerialization.jsonObject(with: d)) as? [String: Any])?["prev"].map(TaskValue.init)
    }
    static func check(row: Int, pid: String, value: Bool) async throws {
        _ = try await request("api/app/rows/\(row)/check", method: "POST", body: ["pid": pid, "value": value])
    }

    /// Teilen-Blatt (2.5): Namen der eigenen Lesezeichen-Kategorien und ein Lesezeichen anlegen (nur diese zwei Rechte).
    struct BookmarkCategories: Decodable { var categories: [String]; var `default`: String? }
    static func bookmarkCategories() async throws -> BookmarkCategories {
        try JSONDecoder().decode(BookmarkCategories.self, from: try await request("api/app/bookmarks/categories"))
    }
    static func addBookmark(_ body: [String: Any]) async throws {
        _ = try await request("api/app/bookmarks", method: "POST", body: body)
    }

    /// 2.5 capsrc1: Aufgabe ablegen, optional als Zeile in einer Aufgabenquelle (src nur, wenn der Server es kann)
    static func captureTask(title: String, due: Date?, src: Int?, capsrc: Bool) async throws {
        let d = due.map { DateFormatter.isoDay().string(from: $0) }
        _ = try await request("api/app/capture", method: "POST", body: CaptureTargetLogic.body(title: title, due: d, src: src, capsrc: capsrc))
    }
    /// Faehigkeiten des Servers (/api/version, oeffentlich) - nil, wenn nicht abrufbar
    static func features() async -> Set<String>? {
        guard AppConfig.hasServer, AppConfig.isAllowedServer(AppConfig.server),
              let url = URL(string: AppConfig.server.absoluteString.trimmingCharacters(in: CharacterSet(charactersIn: "/")) + "/api/version") else { return nil }
        guard let (d, r) = try? await URLSession.shared.data(for: URLRequest(url: url, timeoutInterval: 10)),
              (r as? HTTPURLResponse)?.statusCode == 200, let j = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] else { return nil }
        return Set((j["features"] as? [Any] ?? []).compactMap { $0 as? String })
    }
    /// Aktuell abonnierte Quellen (nur db/title/icon) ueber den App-Schluessel - nil, wenn nicht abrufbar
    static func todaySources() async -> [TaskSource]? { (try? await today())?.sources }

    /// Link/Text ablegen: kind "page" (Seite im Eingang) oder "task" (Aufgabe).
    static func capture(kind: String, title: String, text: String, url: String?, due: Date? = nil) async throws {
        var b: [String: Any] = ["kind": kind, "title": title, "text": text]
        if let url, !url.isEmpty { b["url"] = url }
        if let due { let f = DateFormatter.isoDay(); b["due"] = f.string(from: due) }
        _ = try await request("api/app/capture", method: "POST", body: b)
    }
}

/// Gemeinsamer Abruf der Seitenliste: laeuft einer, warten die anderen darauf; Ergebnis 30 s gueltig (nur im Speicher)
actor PagesMemo {
    static let shared = PagesMemo()
    private var cached: (at: Date, key: String, pages: [AppPage])?
    private var running: (key: String, task: Task<[AppPage], Error>)?
    func get(_ load: @escaping @Sendable () async throws -> [AppPage]) async throws -> [AppPage] {
        let key = WidgetFeed.fnv((AppConfig.serverOrigin ?? "") + "|" + AppConfig.token)   // anderer Server/Konto: nicht teilen
        if let c = cached, c.key == key, Date().timeIntervalSince(c.at) < 30 { return c.pages }
        if let r = running, r.key == key { return try await r.task.value }
        let t = Task { try await load() }
        running = (key, t)
        defer { if running?.key == key { running = nil } }
        let p = try await t.value
        cached = (Date(), key, p)
        return p
    }
}
