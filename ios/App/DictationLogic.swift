import Foundation

// Diktat im Ort "Saga" (2.6, Bugs-DB 2274 K-F, Vertrag APP-API-KI 15, Vektoren Tests/vectors/stt_contract.json).
// Reine Logik (ohne SwiftUI/AVFoundation/Speech, mit Tests/Logic/run.sh pruefbar): Entscheidung Geraet/Server/kein Knopf
// (15.3), status.stt (15.2), Hinweis "wohin die Aufnahme geht" (15.4), Einfuegen an der Schreibmarke, Markierung
// "diktiert" fuer POST /api/ai/jobs input (15.5), Antworten von POST /api/ai/transcribe (15.1), WAV-Kopf und Dauer,
// Sprache -> Locale fuer SpeechTranscriber/DictationTranscriber, Pegel. Geraet: DictationEngine.swift, iOS: Dictation.swift,
// Mac-Huelle: Shell/ShellDictation.swift.

/// Weg des Diktats (15.3)
enum DictationRoute: String, Equatable { case device, server, none }

/// `stt` aus GET /api/ai/status (15.2): nil = nicht eingerichtet bzw. aelterer Server
struct SagaSTT: Equatable {
    var on = false
    /// fertiger Satz am Knopf (Sprache + Anrede der Person, inkl. where.note) - nie selbst bauen
    var notice = ""
    var host: String?
    var net: String?
    var maxS = 60
    var maxBytes = DictationLogic.maxBytes
    var formats: [String] = DictationLogic.clientFormats
    var langs: [String] = DictationLogic.langs
    init(on: Bool = false, notice: String = "", host: String? = nil, net: String? = nil, formats: [String] = DictationLogic.clientFormats) {
        self.on = on; self.notice = notice; self.host = host; self.net = net; self.formats = formats
    }
    init?(_ v: Any?) {
        guard let d = v as? [String: Any] else { return nil }
        on = d["on"] as? Bool ?? false
        notice = (d["notice"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if let w = d["where"] as? [String: Any] { host = w["host"] as? String; net = w["net"] as? String }
        if let n = d["max_s"] as? Int, n > 0 { maxS = min(n, 60) }
        if let n = d["max_bytes"] as? Int, n > 0 { maxBytes = min(n, DictationLogic.maxBytes) }
        if let f = d["formats"] as? [Any] { formats = f.compactMap { $0 as? String } }
        if let l = d["langs"] as? [Any] { langs = l.compactMap { $0 as? String } }
    }
    /// Server-Weg moeglich: an und mit einem Satz (ohne Satz koennte die App nicht sagen, wohin die Aufnahme geht)
    var usable: Bool { on && !notice.isEmpty }
}

enum DictationLogic {
    static let feature = "aistt1"
    static let maxS: Double = 60
    static let maxBytes = 2_097_152
    static let textMax = 1000
    static let langs = ["de", "en", "es", "ru", "th"]
    /// was die App erzeugen kann (VoiceEncoder -> Ogg/Opus, PCM -> WAV 16 kHz)
    static let clientFormats = ["ogg", "wav"]
    static let wavRate = 16_000
    /// Antwort abwarten (Dienst-Frist hoechstens 60 s)
    static let clientTimeout: TimeInterval = 75

    // MARK: Entscheidung (15.3)

    static func decide(deviceOK: Bool, aistt1: Bool, sttOn: Bool, dictation: String, fmtOK: Bool) -> DictationRoute {
        if deviceOK { return .device }
        if aistt1 && sttOn && dictation == "server" && fmtOK { return .server }
        return .none
    }
    /// ai_prefs.dictation fuer decide: noch nicht vom Server gelesen (Ladefehler) -> "device" (kein Server-Weg, 15.7)
    static func prefDictation(_ v: String, known: Bool) -> String { known && v == "server" ? "server" : "device" }
    static func fmtOK(_ formats: [String]) -> Bool { serverFormat(formats) != nil }
    /// ogg, wenn der Dienst es annimmt, sonst wav (15.1 "Format waehlen")
    static func serverFormat(_ formats: [String]) -> String? {
        if formats.contains("ogg") { return "ogg" }
        if formats.contains("wav") { return "wav" }
        return nil
    }
    static func contentType(_ format: String) -> String { format == "ogg" ? "audio/ogg" : "audio/wav" }
    /// App-Sprache -> lang (de/en/es/ru/th); sonst en
    static func lang(_ appLanguage: String) -> String {
        let l = String(appLanguage.lowercased().prefix(2))
        return langs.contains(l) ? l : "en"
    }
    static func transcribePath(lang: String) -> String { "api/ai/transcribe?lang=" + self.lang(lang) }

    /// Locale fuer supportedLocale(equivalentTo:): Region des Geraets nur, wenn sie zur Sprache passt, sonst die
    /// Hauptregion (am Mac liefert "en" allein en_AU, "en_DE" en_IN - so wird es en_US bzw. de_AT bleibt de_AT)
    static func localeID(lang: String, region: String?) -> String {
        let l = self.lang(lang)
        let known: [String: [String]] = [
            "de": ["DE", "AT", "CH", "LI", "LU"],
            "en": ["US", "GB", "AU", "CA", "IE", "IN", "NZ", "SG", "ZA"],
            "es": ["ES", "MX", "US", "AR", "CL", "CO", "PE"],
            "ru": ["RU"], "th": ["TH"]]
        let main = ["de": "DE", "en": "US", "es": "ES", "ru": "RU", "th": "TH"][l] ?? "US"
        let r = (region ?? "").uppercased()
        return l + "_" + ((known[l] ?? []).contains(r) ? r : main)
    }
    /// gefundene Locale passt zur Sprache? (nie in einer anderen Sprache erkennen)
    static func sameLanguage(_ localeID: String, _ lang: String) -> Bool {
        localeID.lowercased().prefix(2) == self.lang(lang).prefix(2)
    }

    // MARK: Hinweis "wohin die Aufnahme geht" (15.4)

    /// Schluessel des gesehenen Hinweises: neu nach jedem Wechsel des Weges bzw. von stt.where.host/net
    static func noticeKey(route: DictationRoute, stt: SagaSTT?) -> String {
        switch route {
        case .device: return "device"
        case .server: return "server|" + (stt?.host ?? "") + "|" + (stt?.net ?? "")
        case .none: return ""
        }
    }
    /// Zeile sichtbar: vor dem ersten Start (Schluessel noch nicht gesehen), waehrend der Aufnahme, nach dem ersten Tipp
    static func showsNotice(route: DictationRoute, seen: String?, key: String, active: Bool, armed: Bool) -> Bool {
        guard route != .none else { return false }
        return active || armed || seen != key
    }
    /// Erster Tipp auf dem Server-Weg zeigt nur den Hinweis, erst der zweite startet (Geraet: sofort)
    static func tapStarts(route: DictationRoute, seen: String?, key: String, armed: Bool) -> Bool {
        switch route {
        case .device: return true
        case .server: return armed || seen == key
        case .none: return false
        }
    }

    // MARK: Einfuegen an der Schreibmarke (Auswahl ersetzen, Leerzeichen an der Naht)

    /// -> neuer Text und Schreibmarke direkt hinter dem Eingefuegten
    static func insert(_ piece: String, into text: String, selection: Range<String.Index>?) -> (text: String, cursor: String.Index) {
        let p = clean(piece).text
        let sel = selection.map { r -> Range<String.Index> in
            let lo = min(max(r.lowerBound, text.startIndex), text.endIndex), hi = min(max(r.upperBound, lo), text.endIndex)
            return lo..<hi
        } ?? (text.endIndex..<text.endIndex)
        guard !p.isEmpty else { return (text, sel.upperBound) }
        let before = text[text.startIndex..<sel.lowerBound], after = text[sel.upperBound..<text.endIndex]
        var mid = p
        if let b = before.last, !b.isWhitespace, !"([{„“\"'«‚".contains(b), let f = p.first, !".,;:!?)]}".contains(f) { mid = " " + mid }
        var tail = ""
        if let a = after.first, !a.isWhitespace, !".,;:!?)]}“\"'»‘".contains(a) { tail = " " }
        let head = String(before) + mid
        let out = head + tail + String(after)
        return (out, out.index(out.startIndex, offsetBy: head.count))
    }

    /// Markierung "diktiert" (15.4/15.5): einmal eingefuegt gilt sie, auch wenn die Person danach tippt oder aendert;
    /// erst ein leeres Feld (oder das Senden) vergisst sie
    struct Mark: Equatable {
        private(set) var dictated = false
        mutating func inserted() { dictated = true }
        mutating func changed(_ text: String) { if text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { dictated = false } }
        mutating func reset() { dictated = false }
        /// `input` fuer POST /api/ai/jobs: nur mit aistt1, nie mit geteiltem Inhalt oder Rezept (Server: 400 input)
        func input(aistt1: Bool, shared: Bool = false, recipe: Bool = false) -> String? {
            dictated && aistt1 && !shared && !recipe ? "dictation" : nil
        }
    }

    /// Teile der Erkennung zusammensetzen (Leerzeichen an der Naht, keins vor Satzzeichen)
    static func join(_ a: String, _ b: String) -> String {
        guard let l = a.last, let f = b.first else { return a + b }
        return l.isWhitespace || f.isWhitespace || ".,;:!?".contains(f) ? a + b : a + " " + b
    }

    // MARK: Antwort von POST /api/ai/transcribe (15.1, Vektoren errors)

    enum Outcome: Equatable {
        case text(String, cut: Bool)
        /// ui.nothing
        case nothing
        /// ui.too_big (413: Koerper nicht auswerten)
        case tooBig
        /// Fehlertext des Servers zeigen, Text im Feld bleibt
        case error(String)
        /// Knopf weg; reload: Status neu laden (ai/off/blocked)
        case hide(reload: Bool)
        /// 403 consent needed -> Kennenlernen-Karte (Status neu laden)
        case consent
        /// 409 device_only -> Einstellungen neu laden, neu entscheiden
        case redecide(String)
        /// 401 -> wie sonst (Anmeldung)
        case login
    }
    static func outcome(code: Int, body: Data?) -> Outcome {
        let j = body.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
        let c = j?["code"] as? String
        let msg = (j?["error"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        switch code {
        case 200:
            let (t, cut) = clean(j?["text"] as? String ?? "")
            return t.isEmpty ? .nothing : .text(t, cut: cut || (j?["cut"] as? Bool ?? false))
        case 413: return .tooBig
        case 401: return .login
        case 400 where c == "empty": return .nothing
        case 403 where j?["consent"] as? String == "needed": return .consent
        case 403: return .hide(reload: c == "ai")
        case 404: return .hide(reload: c == "off")
        case 409 where c == "device_only": return .redecide(msg)
        case 502 where c == "blocked":
            return .error(msg)                                   // zeigen; Status danach neu laden (stt.on kann false sein)
        default: return .error(msg)
        }
    }
    /// Nach einer Antwort den Status neu laden? (off/ai/blocked/device_only)
    static func reloadsStatus(code: Int, body: Data?) -> Bool {
        let c = (body.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any])?["code"] as? String
        return ["off", "ai", "blocked", "device_only"].contains(c ?? "")
    }
    /// Steuerzeichen ausser Zeilenumbruch weg, Enden getrimmt, hoechstens 1000 Zeichen (-> cut)
    static func clean(_ s: String) -> (text: String, cut: Bool) {
        let kept = String(String.UnicodeScalarView(s.unicodeScalars.filter { $0 == "\n" || !CharacterSet.controlCharacters.contains($0) }))
        let t = kept.trimmingCharacters(in: .whitespacesAndNewlines)
        return t.count > textMax ? (String(t.prefix(textMax)), true) : (t, false)
    }

    // MARK: Zeit, Grenze, Pegel

    static func clock(_ secs: Double) -> String {
        let s = max(0, Int(secs.rounded(.down)))
        return "\(s / 60):" + (s % 60 < 10 ? "0" : "") + "\(s % 60)"
    }
    /// harte Grenze 60 s (danach wie "Fertig")
    static func atLimit(_ secs: Double) -> Bool { secs >= maxS }
    /// RMS -> Pegel 0…1 (etwa -50 dB … 0 dB)
    static func level(rms: Float) -> Double {
        guard rms > 0, rms.isFinite else { return 0 }
        let db = 20 * log10(Double(rms))
        return min(1, max(0, (db + 50) / 50))
    }
    static func rms(_ p: UnsafeBufferPointer<Float>) -> Float {
        guard !p.isEmpty else { return 0 }
        var s: Float = 0
        for x in p { s += x * x }
        return (s / Float(p.count)).squareRoot()
    }
    /// Drossel: hoechstens 10 Ereignisse/s (Pegel, Zwischentext)
    static func throttled(last: Double?, now: Double, perSecond: Double = 10) -> Bool {
        guard let last else { return false }
        return now - last < 1 / perSecond
    }

    // MARK: WAV (PCM 16 bit mono) im Speicher

    static func wavHeader(rate: Int, dataBytes: Int) -> Data {
        func le(_ v: Int, _ n: Int) -> Data { Data((0..<n).map { UInt8(truncatingIfNeeded: v >> (8 * $0)) }) }
        var h = Data("RIFF".utf8); h.append(le(36 + dataBytes, 4)); h.append(Data("WAVE".utf8))
        h.append(Data("fmt ".utf8)); h.append(le(16, 4)); h.append(le(1, 2)); h.append(le(1, 2))
        h.append(le(rate, 4)); h.append(le(rate * 2, 4)); h.append(le(2, 2)); h.append(le(16, 2))
        h.append(Data("data".utf8)); h.append(le(dataBytes, 4))
        return h
    }
    /// Float (-1…1) -> Int16 little endian
    static func pcm16(_ p: UnsafeBufferPointer<Float>) -> Data {
        var d = Data(count: p.count * 2)
        d.withUnsafeMutableBytes { raw in
            let o = raw.bindMemory(to: Int16.self)
            for (i, x) in p.enumerated() { o[i] = Int16(littleEndian: Int16(max(-1, min(1, x)) * 32767)) }
        }
        return d
    }
    static func wav(rate: Int, pcm: Data) -> Data { var d = wavHeader(rate: rate, dataBytes: pcm.count); d.append(pcm); return d }

    struct WAVInfo: Equatable { var rate: Int; var channels: Int; var bits: Int; var tag: Int; var dataBytes: Int
        var duration: Double { rate > 0 && channels > 0 && bits > 0 ? Double(dataBytes) / Double(rate * channels * bits / 8) : 0 }
    }
    /// RIFF/WAVE lesen (Bloecke durchgehen; andere Bloecke wie LIST erlaubt)
    static func wavInfo(_ d: Data) -> WAVInfo? {
        let b = [UInt8](d.prefix(4096))
        guard b.count >= 12, b[0..<4] == [0x52, 0x49, 0x46, 0x46], b[8..<12] == [0x57, 0x41, 0x56, 0x45] else { return nil }
        func u(_ at: Int, _ n: Int) -> Int { (0..<n).reduce(0) { $0 | Int(b[at + $1]) << (8 * $1) } }
        var at = 12, fmt: (Int, Int, Int, Int)?
        while at + 8 <= b.count {
            let id = String(bytes: b[at..<(at + 4)], encoding: .ascii) ?? "", size = u(at + 4, 4)
            if id == "fmt ", at + 24 <= b.count { fmt = (u(at + 8, 2), u(at + 10, 2), u(at + 12, 4), u(at + 22, 2)) }
            if id == "data", let f = fmt {
                return WAVInfo(rate: f.2, channels: f.1, bits: f.3, tag: f.0, dataBytes: min(size, d.count - at - 8))
            }
            at += 8 + size + (size & 1)
        }
        return nil
    }
    /// Vor dem Senden: Groesse und Dauer (60 s mit 0,5 s Spiel) - sonst gar nicht senden
    static func sendable(bytes: Int, duration: Double) -> Bool { bytes > 0 && bytes <= maxBytes && duration > 0 && duration <= maxS + 0.5 }
}
