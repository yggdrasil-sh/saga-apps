import SwiftUI
import AVFoundation

// Diktat im Ort "Saga" (2.6, Bugs-DB 2274 K-F, APP-API-KI 15): Knopf "Diktieren" am Eingabefeld (SagaViews.swift).
// Weg: Geraet zuerst (DictationEngine.swift), sonst Server (POST /api/ai/transcribe mit Ogg/Opus bzw. WAV 16 kHz - nur im
// Speicher, keine Datei, kein Cache, nicht die Vorschau-Datei der Sprachnachrichten), sonst kein Knopf (15.3).
// Vor dem ersten Start und waehrend der Aufnahme steht die Zeile, wohin die Aufnahme geht; der erste Tipp auf dem
// Server-Weg zeigt nur sie. Der Text kommt an die Schreibmarke und wird nie automatisch gesendet. Logik: DictationLogic.

/// Aufnahme fuer den Server-Weg: 48 kHz mono -> Opus/Ogg (VoiceEncoder) bzw. 16 kHz mono PCM 16 bit -> WAV, nur im Speicher
@MainActor
final class DictationServerRecorder {
    let format: String
    private var engine: AVAudioEngine?
    private let q = DispatchQueue(label: "saga.dictation.rec", qos: .userInitiated)
    private nonisolated(unsafe) var enc: VoiceEncoder?
    private nonisolated(unsafe) var pcm = Data()
    private nonisolated(unsafe) var conv: AVAudioConverter?
    private nonisolated(unsafe) var samples: Int64 = 0
    private nonisolated(unsafe) var lastRMS: Float = 0
    private let rate: Double
    private let target: AVAudioFormat

    init(format: String) throws {
        self.format = format
        if format == "ogg" { rate = 48_000; target = VoiceFormats.pcm; enc = try VoiceEncoder(kbps: 24) }
        else {
            rate = Double(DictationLogic.wavRate)
            guard let f = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: rate, channels: 1, interleaved: false) else { throw VoiceCodecError.format }
            target = f
        }
    }

    /// Sekunden und Pegel (von der Audio-Warteschlange gelesen)
    var status: (secs: Double, level: Double) { q.sync { (Double(samples) / rate, DictationLogic.level(rms: lastRMS)) } }

    func start() throws {
        do { try open() } catch { stopEngine(); throw error }             // Startfehler: Tap weg, Audio-Sitzung frei
    }
    private func open() throws {
        #if os(iOS)
        let s = AVAudioSession.sharedInstance()
        try s.setCategory(.playAndRecord, mode: .spokenAudio, options: [.defaultToSpeaker, .allowBluetoothHFP])
        try s.setActive(true)
        #endif
        let e = AVAudioEngine()
        let input = e.inputNode
        let fmt = input.outputFormat(forBus: 0)
        guard fmt.sampleRate > 0, fmt.channelCount > 0, let c = AVAudioConverter(from: fmt, to: target) else { throw VoiceCodecError.format }
        conv = c
        input.installTap(onBus: 0, bufferSize: 4096, format: fmt) { [weak self] buf, _ in self?.q.async { self?.push(buf) } }
        engine = e
        e.prepare()
        try e.start()
    }
    private nonisolated func push(_ buf: AVAudioPCMBuffer) {
        guard let c = conv else { return }
        let ratio = target.sampleRate / buf.format.sampleRate
        guard let out = AVAudioPCMBuffer(pcmFormat: target, frameCapacity: AVAudioFrameCount(Double(buf.frameLength) * ratio + 64)) else { return }
        var given = false
        _ = c.convert(to: out, error: nil) { _, st in
            if given { st.pointee = .noDataNow; return nil }
            given = true; st.pointee = .haveData; return buf
        }
        guard out.frameLength > 0, let p = out.floatChannelData?[0] else { return }
        let bp = UnsafeBufferPointer(start: p, count: Int(out.frameLength))
        lastRMS = DictationLogic.rms(bp)
        guard Double(samples) / rate < DictationLogic.maxS else { return }      // harte Grenze: nichts mehr anhaengen
        samples += Int64(out.frameLength)
        if let en = enc { try? en.append(bp) } else { pcm.append(DictationLogic.pcm16(bp)) }
    }
    private func stopEngine() {
        if let e = engine { e.inputNode.removeTap(onBus: 0); e.stop() }
        engine = nil
        #if os(iOS)
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        #endif
    }
    /// Aufnahme beenden -> fertige Datei im Speicher und Dauer laut Kopf
    func finish() async -> (data: Data, dur: Double)? {
        stopEngine()
        let r: (Data, Double)? = await withCheckedContinuation { c in
            q.async { [self] in
                let out: (Data, Double)?
                if let en = enc {
                    if let d = try? en.finish(), let f = try? OggOpus.demux(d) { out = (d, f.duration) } else { out = nil }
                } else {
                    let d = DictationLogic.wav(rate: Int(rate), pcm: pcm)
                    out = (d, DictationLogic.wavInfo(d)?.duration ?? 0)
                }
                enc = nil; pcm = Data(); conv = nil
                c.resume(returning: out)
            }
        }
        return r.map { (data: $0.0, dur: $0.1) }
    }
    /// Verwerfen (ohne Anfrage)
    func cancel() {
        stopEngine()
        q.sync { enc = nil; pcm.resetBytes(in: 0..<pcm.count); pcm = Data(); conv = nil }
    }
}

extension Store {
    /// POST /api/ai/transcribe: roher Koerper im Speicher, eigene Sitzung ohne Cache (nichts auf der Platte)
    func transcribe(_ audio: Data, format: String, lang: String) async -> (code: Int, body: Data?) {
        guard let url = apiURL(DictationLogic.transcribePath(lang: lang)) else { return (0, nil) }
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: DictationLogic.clientTimeout)
        req.httpMethod = "POST"; req.httpShouldHandleCookies = false
        req.setValue("1", forHTTPHeaderField: "X-Hlidskjalf"); req.setValue("1", forHTTPHeaderField: "X-Saga")
        req.setValue(DictationLogic.contentType(format), forHTTPHeaderField: "Content-Type")
        req.httpBody = audio
        do {
            let (d, code) = try await sendQuiet(req, session: Self.dictationSession)
            return (code, d)
        } catch { return (0, nil) }
    }
    /// ohne URL-Cache und ohne Cookie-Speicher (die Aufnahme bleibt im Speicher)
    static let dictationSession: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.urlCache = nil; c.requestCachePolicy = .reloadIgnoringLocalCacheData
        c.timeoutIntervalForRequest = DictationLogic.clientTimeout; c.timeoutIntervalForResource = DictationLogic.clientTimeout + 15
        return URLSession(configuration: c)
    }()
}

/// Zustand des Knopfes "Diktieren" im Ort "Saga"
@MainActor
final class DictationModel: ObservableObject {
    enum Phase: Equatable { case idle, starting, loading, recording, working }
    /// fertiger Text fuer das Feld (die Ansicht fuegt ihn an der Schreibmarke ein)
    struct Piece: Equatable { var id = UUID(); var text: String }

    @Published private(set) var phase: Phase = .idle
    @Published private(set) var route: DictationRoute = .none
    /// Server-Weg: erster Tipp hat den Hinweis gezeigt, der naechste startet
    @Published private(set) var armed = false
    @Published private(set) var secs: Double = 0
    @Published private(set) var level: Double = 0
    @Published private(set) var partial = ""
    @Published var message: String?
    @Published var piece: Piece?
    @Published private(set) var seen: String? = UserDefaults.standard.string(forKey: DictationModel.seenKey)
    /// ai_prefs.dictation (server | device)
    @Published private(set) var dictation = "server"
    /// ai_prefs.dictation schon vom Server gelesen (sonst kein Server-Weg)
    private var prefsKnown = false

    static let seenKey = "hk.dictation.noticeSeen"
    weak var store: Store?
    private var deviceOK: [String: Bool] = [:]
    /// Geraete-Weg ist in dieser Sitzung ausgefallen (unavailable) -> neu entschieden ohne Geraet
    private var deviceBroken = false
    private var device: DeviceDictation?
    private var server: DictationServerRecorder?
    private var ticker: Task<Void, Never>?
    private var upload: Task<Void, Never>?
    private var gen = 0
    private nonisolated(unsafe) var observers: [NSObjectProtocol] = []

    /// Hintergrund bzw. Unterbrechung (Anruf, Siri, Wecker): Mikrofon sofort zu, Aufnahme verwerfen - nie im Hintergrund
    /// weiter aufnehmen (UIBackgroundModes audio) und nie haengen bleiben (AVAudioEngine startet nach einer Unterbrechung
    /// nicht von selbst neu). "Wird zu Text …" (Mikrofon schon zu) laeuft weiter.
    init() {
        #if os(iOS)
        let nc = NotificationCenter.default
        observers.append(nc.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { if self?.capturing == true { self?.cancel() } }
        })
        observers.append(nc.addObserver(forName: AVAudioSession.interruptionNotification, object: nil, queue: .main) { [weak self] n in
            let began = (n.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt).flatMap(AVAudioSession.InterruptionType.init) == .began
            MainActor.assumeIsolated {
                guard began, let self, self.capturing else { return }
                self.cancel(); self.message = String(localized: "Das Diktat hat nicht geklappt. Dein Text bleibt stehen.")
            }
        })
        #endif
    }
    deinit { for o in observers { NotificationCenter.default.removeObserver(o) } }

    /// Mikrofon offen bzw. wird gerade geoeffnet (nicht: "Wird zu Text …")
    var capturing: Bool { phase == .starting || phase == .loading || phase == .recording }

    var lang: String { DictationLogic.lang(AppConfig.appLanguage) }
    var stt: SagaSTT? { store?.sagaStatus?.stt }
    var aistt1: Bool { store?.features.has(DictationLogic.feature) ?? false }
    var key: String { DictationLogic.noticeKey(route: route, stt: stt) }
    var active: Bool { phase != .idle }
    /// Zeile "wohin die Aufnahme geht": Geraet fester Text, Server genau stt.notice
    var noticeText: String? {
        switch route {
        case .device: return String(localized: "Auf diesem Gerät – die Aufnahme verlässt es nicht.")
        case .server: return stt?.notice
        case .none: return nil
        }
    }
    var showsNotice: Bool { DictationLogic.showsNotice(route: route, seen: seen, key: key, active: active, armed: armed) && noticeText?.isEmpty == false }

    /// Weg neu bestimmen (Status, Merkmale, Einstellung, Geraet)
    func refresh(prefs: Bool = true) async {
        guard let store else { return }
        // Einstellung der Person (15.7) ueber SagaModel.loadPrefs; ist sie (noch) nicht geladen, gilt "nur auf dem Geraet"
        // - sonst ginge bei einem Ladefehler eine Aufnahme trotz "device" an den Server (der dann erst mit 409 ablehnt)
        if prefs, aistt1, stt != nil, let p = await store.saga.loadPrefs() { dictation = p.dictation; prefsKnown = true }
        let l = lang
        if deviceOK[l] == nil { deviceOK[l] = await DeviceDictation.available(lang: l) }
        decide()
    }
    func prefsChanged(_ v: String) { dictation = v == "device" ? "device" : "server"; prefsKnown = true; decide() }
    private func decide() {
        let s = stt
        let r = DictationLogic.decide(deviceOK: (deviceOK[lang] ?? false) && !deviceBroken, aistt1: aistt1, sttOn: s?.usable ?? false,
                                      dictation: DictationLogic.prefDictation(dictation, known: prefsKnown), fmtOK: DictationLogic.fmtOK(s?.formats ?? []))
        if r != route { route = r; armed = false }
        if r == .none && phase != .idle { cancel() }
    }

    // MARK: Ablauf

    func tap() {
        guard phase == .idle, route != .none else { return }
        message = nil
        guard DictationLogic.tapStarts(route: route, seen: seen, key: key, armed: armed) else {
            armed = true
            if let n = noticeText { AccessibilityNotification.Announcement(n).post() }
            return
        }
        markSeen()
        gen += 1
        switch route {
        case .device: startDevice()
        case .server: startServer()
        case .none: break
        }
    }
    private func markSeen() {
        armed = false
        if seen != key { seen = key; UserDefaults.standard.set(key, forKey: Self.seenKey) }
    }

    private func startDevice() {
        let g = gen
        phase = .starting; secs = 0; level = 0; partial = ""
        let d = DeviceDictation(lang: lang) { [weak self] e in self?.deviceEvent(e, gen: g) }
        device = d
        Task { await d.start() }
    }
    private func deviceEvent(_ e: DeviceDictationEvent, gen g: Int) {
        guard g == gen else { return }
        switch e {
        case .loading: phase = .loading
        case .listening: phase = .recording; startTicker { [weak self] in self?.device?.seconds ?? 0 }
        case .level(let v): level = v
        case .partial(let t): partial = t
        case .done(let t, _, _, _):
            endRecording()
            if t.isEmpty { message = String(localized: "Nichts verstanden – versuch es noch mal.") } else { piece = Piece(text: t) }
        case .error(let c):
            endRecording()
            switch c {
            case "denied": message = String(localized: "Ohne Mikrofon geht kein Diktat.")
            case "unavailable":
                deviceBroken = true; decide()                                 // 15.3: neu entscheiden, Server nur nach Hinweis
                if route == .server {                                         // zuerst stt.notice zeigen, nie selbst starten
                    armed = true
                    if let n = noticeText { AccessibilityNotification.Announcement(n).post() }
                } else { message = String(localized: "Das Diktat hat nicht geklappt. Dein Text bleibt stehen.") }
            default: message = String(localized: "Das Diktat hat nicht geklappt. Dein Text bleibt stehen.")
            }
        }
    }

    private func startServer() {
        guard let s = stt, let f = DictationLogic.serverFormat(s.formats) else { return }
        let g = gen
        phase = .starting; secs = 0; level = 0; partial = ""
        Task {
            #if DEBUG
            let granted = UserDefaults.standard.bool(forKey: "hkDictFakeMic") ? true : await AVAudioApplication.requestRecordPermission()
            #else
            let granted = await AVAudioApplication.requestRecordPermission()
            #endif
            guard g == gen, phase == .starting else { return }
            guard granted else { phase = .idle; message = String(localized: "Ohne Mikrofon geht kein Diktat."); return }
            do {
                let r = try DictationServerRecorder(format: f)
                #if DEBUG
                if !UserDefaults.standard.bool(forKey: "hkDictFakeMic") { try r.start() }
                #else
                try r.start()
                #endif
                server = r
                phase = .recording
                startTicker { [weak r] in r?.status.secs ?? 0 }
            } catch {
                phase = .idle; message = String(localized: "Das Diktat hat nicht geklappt. Dein Text bleibt stehen.")
            }
        }
    }

    private func startTicker(_ now: @escaping () -> Double) {
        ticker?.cancel()
        ticker = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(100))
                guard let self, self.phase == .recording else { return }
                self.secs = now()
                if let r = self.server { self.level = r.status.level }
                if DictationLogic.atLimit(self.secs) { self.done(); return }      // harte Grenze: wie "Fertig"
            }
        }
    }
    private func endRecording() {
        ticker?.cancel(); ticker = nil
        phase = .idle; device = nil; level = 0; partial = ""
    }

    /// "Fertig": Geraet erkennt den Rest; Server: Datei im Speicher senden (nie automatisch weiter an die KI)
    func done() {
        guard phase == .recording || phase == .loading || phase == .starting else { return }
        ticker?.cancel(); ticker = nil
        if let d = device { phase = .working; Task { await d.stop() }; return }
        guard let r = server, let store else { cancel(); return }
        server = nil
        phase = .working
        let g = gen, l = lang
        upload = Task { [weak self] in
            guard let out = await r.finish() else { self?.failed(g); return }
            guard DictationLogic.sendable(bytes: out.data.count, duration: out.dur) else {
                guard let self, g == self.gen else { return }
                self.phase = .idle
                self.message = out.data.count > DictationLogic.maxBytes ? String(localized: "Die Aufnahme ist zu groß.") : String(localized: "Nichts verstanden – versuch es noch mal.")
                return
            }
            let (code, body) = await store.transcribe(out.data, format: r.format, lang: l)
            await self?.answer(code: code, body: body, gen: g)
        }
    }
    private func failed(_ g: Int) {
        guard g == gen else { return }
        phase = .idle; message = String(localized: "Das Diktat hat nicht geklappt. Dein Text bleibt stehen.")
    }
    private func answer(code: Int, body: Data?, gen g: Int) async {
        guard g == gen else { return }
        phase = .idle
        switch DictationLogic.outcome(code: code, body: body) {
        case .text(let t, _): piece = Piece(text: t)
        case .nothing: message = String(localized: "Nichts verstanden – versuch es noch mal.")
        case .tooBig: message = String(localized: "Die Aufnahme ist zu groß.")
        case .error(let m): message = m.isEmpty ? String(localized: "Das Diktat hat nicht geklappt. Dein Text bleibt stehen.") : m
        case .hide: route = .none
        case .consent: message = nil
        case .redecide(let m): message = m.isEmpty ? nil : m; dictation = "device"; prefsKnown = true; decide()
        case .login: message = String(localized: "Das Diktat hat nicht geklappt. Dein Text bleibt stehen.")
        }
        if DictationLogic.reloadsStatus(code: code, body: body) || code == 403 {
            await store?.loadAIStatus(); await refresh()
        }
    }

    /// "Abbrechen": alles verwerfen, keine Anfrage
    func cancel() {
        gen += 1
        ticker?.cancel(); ticker = nil
        upload?.cancel(); upload = nil
        device?.cancel(); device = nil
        server?.cancel(); server = nil
        phase = .idle; level = 0; partial = ""; armed = false
    }

    #if DEBUG
    /// nur fuer Bilder/Tests: Zustand setzen, ohne Mikrofon
    func setMock(route r: DictationRoute, phase p: Phase, secs t: Double = 0, level lv: Double = 0, partial pt: String = "", seen s: String? = nil) {
        route = r; phase = p; secs = t; level = lv; partial = pt; seen = s
    }
    #endif
}

/// Zeile(n) am Eingabefeld: Hinweis, Aufnahme (Zeit, Pegel, Fertig/Abbrechen), Laden, "Wird zu Text …", Meldung
struct DictationStrip: View {
    @ObservedObject var d: DictationModel
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            switch d.phase {
            case .recording:
                HStack(spacing: 10) {
                    Image(systemName: "record.circle").foregroundStyle(.red).accessibilityHidden(true)
                    Text("Aufnahme läuft").font(.subheadline.weight(.semibold))
                    Text(verbatim: DictationLogic.clock(d.secs)).font(.subheadline.monospacedDigit()).foregroundStyle(.secondary)
                    ProgressView(value: d.level).frame(width: 60).accessibilityLabel(Text("Pegel"))
                    Spacer(minLength: 4)
                }
                .accessibilityElement(children: .combine)
                if !d.partial.isEmpty {
                    Text(verbatim: d.partial).font(.subheadline).foregroundStyle(.secondary).lineLimit(3)
                        .accessibilityIdentifier("kf-partial")
                }
                HStack(spacing: 10) {
                    Button("Abbrechen") { d.cancel() }.buttonStyle(.bordered).frame(minHeight: 44).accessibilityIdentifier("kf-cancel")
                    Button("Fertig") { d.done() }.prominentGold().frame(minHeight: 44).accessibilityIdentifier("kf-done")
                    Spacer(minLength: 4)
                    Text("Höchstens 60 Sekunden").font(.footnote).foregroundStyle(.secondary)
                }
            case .loading, .starting:
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    if d.phase == .loading { Text("Sprachpaket wird geladen …").font(.subheadline).foregroundStyle(.secondary) }
                    Spacer(minLength: 4)
                    Button("Abbrechen") { d.cancel() }.buttonStyle(.borderless).frame(minHeight: 44)
                }
            case .working:
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text("Wird zu Text …").font(.subheadline).foregroundStyle(.secondary)
                }
                .accessibilityElement(children: .combine)
            case .idle: EmptyView()
            }
            if d.showsNotice, let n = d.noticeText {
                Label { Text(verbatim: n).fixedSize(horizontal: false, vertical: true) } icon: {
                    Image(systemName: d.route == .device ? "iphone" : "arrow.up.forward.circle").accessibilityHidden(true)
                }
                .font(.footnote).foregroundStyle(d.armed ? Color.primary : Color.secondary)
                .accessibilityElement(children: .ignore).accessibilityLabel(Text(verbatim: n))   // VoiceOver: nur der Satz
                .accessibilityIdentifier("kf-notice")
            }
            if let m = d.message, d.phase == .idle {
                Label(m, systemImage: "exclamationmark.circle").font(.footnote).foregroundStyle(.orange)
                    .accessibilityIdentifier("kf-message")
            }
        }
    }
}

/// Knopf "Diktieren" (44 pt)
struct DictationButton: View {
    @ObservedObject var d: DictationModel
    var body: some View {
        Button { d.tap() } label: {
            Image(systemName: d.active ? "mic.fill" : "mic").font(.title3).frame(width: 44, height: 44)
        }
        .buttonStyle(.borderless)
        .disabled(d.active)
        .accessibilityLabel(Text("Diktieren"))
        .accessibilityIdentifier("kf-dictate")
    }
}
