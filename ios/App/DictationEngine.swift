import AVFoundation
import Speech

// Diktat auf dem Geraet (2.6, Bugs-DB 2274 K-F, APP-API-KI 15.3/15.6): Mikrofon -> SpeechAnalyzer mit SpeechTranscriber,
// Rueckfall DictationTranscriber (beide nur on-device - die Aufnahme verlaesst das Geraet nicht und wird nirgends
// abgelegt). Sprache = App-Sprache ueber supportedLocale(equivalentTo:); fehlt das Modell, laedt AssetInventory es
// (Ereignis .loading -> "Sprachpaket wird geladen …"). Gemeinsam fuer die iOS-App (Dictation.swift) und die Mac-Huelle
// (Shell/ShellDictation.swift). Reine Logik (Locale, Pegel, Text): DictationLogic.swift.
//
// Berechtigung: Mikrofon (NSMicrophoneUsageDescription). Ob SpeechAnalyzer zusaetzlich die Spracherkennungs-Freigabe
// verlangt, sagt die Doku nicht - die App fragt sie darum nicht vorab, sondern nur, wenn der Start scheitert und der
// Zustand noch offen ist (dann einmal fragen und neu starten); NSSpeechRecognitionUsageDescription steht in den
// Info.plist (ohne den Schluessel beendet das System die App bei der Frage).

/// Ereignisse eines Diktats (loading? -> listening -> level/partial … -> done | error)
enum DeviceDictationEvent: Equatable {
    case loading
    case listening
    case level(Double)
    /// ganzer bisheriger Text (nicht nur das Neue)
    case partial(String)
    case done(text: String, dur: Double, limit: Bool, cut: Bool)
    /// unavailable | denied | failed
    case error(String)
}

enum DictationAudioError: Error { case format }

@MainActor
final class DeviceDictation {
    private enum Module {
        case speech(SpeechTranscriber, Locale)
        case dictation(DictationTranscriber, Locale)
        var module: any SpeechModule {
            switch self { case .speech(let t, _): return t; case .dictation(let t, _): return t }
        }
        var locale: Locale { switch self { case .speech(_, let l), .dictation(_, let l): return l } }
    }

    /// Kann dieses Geraet `lang` selbst erkennen? (Modell nachladen ist erlaubt; Simulator: nein)
    static func available(lang: String) async -> Bool {
        #if DEBUG
        if UserDefaults.standard.object(forKey: "hkDictDeviceOK") != nil { return UserDefaults.standard.bool(forKey: "hkDictDeviceOK") }   // nur Tests/Bilder (Startparameter YES/NO)
        #endif
        #if targetEnvironment(simulator)
        return false
        #else
        guard let m = await module(lang: lang) else { return false }
        return await AssetInventory.status(forModules: [m.module]) != .unsupported
        #endif
    }

    private static func module(lang: String) async -> Module? {
        let want = Locale(identifier: DictationLogic.localeID(lang: lang, region: Locale.current.region?.identifier))
        if SpeechTranscriber.isAvailable, let l = await SpeechTranscriber.supportedLocale(equivalentTo: want),
           DictationLogic.sameLanguage(l.identifier, lang) {
            return .speech(SpeechTranscriber(locale: l, preset: .progressiveTranscription), l)
        }
        if let l = await DictationTranscriber.supportedLocale(equivalentTo: want), DictationLogic.sameLanguage(l.identifier, lang) {
            return .dictation(DictationTranscriber(locale: l, preset: .progressiveShortDictation), l)
        }
        return nil
    }

    let lang: String
    private let onEvent: (DeviceDictationEvent) -> Void
    private var engine: AVAudioEngine?
    private var analyzer: SpeechAnalyzer?
    private var feed: AsyncStream<AnalyzerInput>.Continuation?
    private var results: Task<Void, Never>?
    private var ticker: Task<Void, Never>?
    private var startedAt: Date?
    private var finalized = ""
    private var volatile = ""
    private var lastLevel: Double?
    private var lastPartial: Double?
    private var finished = false
    private var cancelled = false
    /// "Fertig" kam schon (auch waehrend des Startens): kein Mikrofon mehr oeffnen
    private var stopping = false
    private var askedSpeech = false
    private var resultError = false

    init(lang: String, onEvent: @escaping (DeviceDictationEvent) -> Void) {
        self.lang = DictationLogic.lang(lang); self.onEvent = onEvent
    }

    var seconds: Double { startedAt.map { Date().timeIntervalSince($0) } ?? 0 }

    private func emit(_ e: DeviceDictationEvent) {
        guard !cancelled, !finished else { return }
        if case .done = e { finished = true }
        if case .error = e { finished = true }
        onEvent(e)
    }

    /// Starten: Mikrofon, Modell (ggf. laden), Analyse, Aufnahme
    func start() async {
        guard await AVAudioApplication.requestRecordPermission() else { emit(.error("denied")); return }
        guard !cancelled else { return }
        guard let m = await Self.module(lang: lang) else { emit(.error("unavailable")); return }
        do {
            switch await AssetInventory.status(forModules: [m.module]) {
            case .unsupported: emit(.error("unavailable")); return
            case .installed: break
            default:
                emit(.loading)
                _ = try? await AssetInventory.reserve(locale: m.locale)
                if let req = try await AssetInventory.assetInstallationRequest(supporting: [m.module]) { try await req.downloadAndInstall() }
            }
        } catch { emit(.error("unavailable")); return }
        guard !cancelled, !finished else { return }
        guard let fmt = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [m.module]) else { emit(.error("unavailable")); return }
        let (seq, cont) = AsyncStream.makeStream(of: AnalyzerInput.self)
        let an = SpeechAnalyzer(modules: [m.module])
        analyzer = an; feed = cont
        listen(m)
        do { try await an.start(inputSequence: seq) }
        catch { await startFailed(); return }
        guard !cancelled else { await an.cancelAndFinishNow(); return }
        guard !stopping else { return }                                  // stop() schliesst die Analyse ab
        do { try startAudio(to: fmt, into: cont) }
        catch { teardownAudio(); await an.cancelAndFinishNow(); emit(.error("failed")); return }
        startedAt = Date()
        emit(.listening)
        ticker = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .milliseconds(100))
                guard let self, !self.finished, !self.cancelled else { return }
                if DictationLogic.atLimit(self.seconds) { await self.stop(limit: true); return }
            }
        }
    }

    /// Start scheitert: Spracherkennung noch nie gefragt -> einmal fragen und neu starten; verweigert -> denied
    private func startFailed() async {
        results?.cancel(); results = nil; feed?.finish(); feed = nil
        if let a = analyzer { await a.cancelAndFinishNow() }
        analyzer = nil
        switch SFSpeechRecognizer.authorizationStatus() {
        case .notDetermined where !askedSpeech:
            askedSpeech = true
            let st = await withCheckedContinuation { c in SFSpeechRecognizer.requestAuthorization { c.resume(returning: $0) } }
            if st == .authorized && !cancelled { await start() } else { emit(.error(st == .authorized ? "failed" : "denied")) }
        case .denied, .restricted: emit(.error("denied"))
        default: emit(.error("failed"))
        }
    }

    private func listen(_ m: Module) {
        switch m {
        case .speech(let t, _):
            results = Task { [weak self] in
                do { for try await r in t.results { self?.got(String(r.text.characters), final: r.isFinal) } }
                catch { self?.resultError = !(error is CancellationError) }
            }
        case .dictation(let t, _):
            results = Task { [weak self] in
                do { for try await r in t.results { self?.got(String(r.text.characters), final: r.isFinal) } }
                catch { self?.resultError = !(error is CancellationError) }
            }
        }
    }

    private func got(_ t: String, final: Bool) {
        if final { finalized = DictationLogic.join(finalized, t); volatile = "" } else { volatile = t }
        let now = Date().timeIntervalSinceReferenceDate
        guard !DictationLogic.throttled(last: lastPartial, now: now) else { return }
        lastPartial = now
        emit(.partial(DictationLogic.clean(DictationLogic.join(finalized, volatile)).text))
    }

    private func startAudio(to fmt: AVAudioFormat, into cont: AsyncStream<AnalyzerInput>.Continuation) throws {
        #if os(iOS)
        let s = AVAudioSession.sharedInstance()
        try s.setCategory(.playAndRecord, mode: .spokenAudio, options: [.defaultToSpeaker, .allowBluetoothHFP])
        try s.setActive(true)
        #endif
        let e = AVAudioEngine()
        let input = e.inputNode
        let inFmt = input.outputFormat(forBus: 0)
        guard inFmt.sampleRate > 0, inFmt.channelCount > 0, let conv = AVAudioConverter(from: inFmt, to: fmt) else { throw DictationAudioError.format }
        let box = DictConv(conv, to: fmt)
        input.installTap(onBus: 0, bufferSize: 4096, format: inFmt) { [weak self] buf, _ in
            let lv = buf.floatChannelData.map { DictationLogic.level(rms: DictationLogic.rms(UnsafeBufferPointer(start: $0[0], count: Int(buf.frameLength)))) } ?? 0
            if let out = box.convert(buf) { cont.yield(AnalyzerInput(buffer: out)) }
            Task { @MainActor in self?.level(lv) }
        }
        e.prepare()
        try e.start()
        engine = e
    }

    private func level(_ v: Double) {
        let now = Date().timeIntervalSinceReferenceDate
        guard !DictationLogic.throttled(last: lastLevel, now: now) else { return }
        lastLevel = now
        emit(.level(v))
    }

    private func teardownAudio() {
        ticker?.cancel(); ticker = nil
        if let e = engine { e.inputNode.removeTap(onBus: 0); e.stop() }
        engine = nil
        #if os(iOS)
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        #endif
    }

    /// Fertig (bzw. 60 s erreicht): Aufnahme zu, Rest erkennen, .done mit dem ganzen Text
    func stop(limit: Bool = false) async {
        guard !finished, !cancelled, !stopping else { return }
        stopping = true
        let dur = min(DictationLogic.maxS, seconds)
        teardownAudio()
        feed?.finish(); feed = nil
        guard let an = analyzer else {                                   // noch beim Laden: nichts aufgenommen
            emit(.done(text: "", dur: 0, limit: false, cut: false)); cancelled = true; return
        }
        do { try await an.finalizeAndFinishThroughEndOfInput() } catch { resultError = true }
        await results?.value
        analyzer = nil
        if resultError && finalized.isEmpty && volatile.isEmpty { emit(.error("failed")); return }
        let (t, cut) = DictationLogic.clean(DictationLogic.join(finalized, volatile))
        emit(.done(text: t, dur: (dur * 10).rounded() / 10, limit: limit, cut: cut))
    }

    /// Abbrechen: sofort, alles verwerfen, danach kein Ereignis mehr
    func cancel() {
        guard !cancelled else { return }
        cancelled = true
        teardownAudio()
        feed?.finish(); feed = nil
        results?.cancel(); results = nil
        finalized = ""; volatile = ""
        if let an = analyzer { analyzer = nil; Task { await an.cancelAndFinishNow() } }
    }
}

/// Wandler auf dem Audio-Thread (Tap-Aufrufe kommen nacheinander)
private final class DictConv: @unchecked Sendable {
    private let conv: AVAudioConverter
    private let fmt: AVAudioFormat
    init(_ c: AVAudioConverter, to f: AVAudioFormat) { conv = c; fmt = f }
    func convert(_ buf: AVAudioPCMBuffer) -> AVAudioPCMBuffer? {
        let ratio = fmt.sampleRate / buf.format.sampleRate
        guard let out = AVAudioPCMBuffer(pcmFormat: fmt, frameCapacity: AVAudioFrameCount(Double(buf.frameLength) * ratio + 64)) else { return nil }
        var given = false
        _ = conv.convert(to: out, error: nil) { _, st in
            if given { st.pointee = .noDataNow; return nil }
            given = true; st.pointee = .haveData; return buf
        }
        return out.frameLength > 0 ? out : nil
    }
}
