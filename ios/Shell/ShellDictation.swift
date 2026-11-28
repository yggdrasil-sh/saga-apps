import Foundation

// Bruecke `dictate` der Mac-Huelle (2.6, Bugs-DB 2274 K-F, APP-API-KI 15.6, docs/APP-API-HOST.md): Diktat im Ort "Saga"
// auf dem Mac mit SpeechAnalyzer (DictationEngine.swift, gemeinsam mit der iOS-App). Die Aufnahme bleibt im Mac und geht
// nie ueber die Bruecke - nur Text. Web -> Huelle: dictate.start {v, id, lang} / stop / cancel; Huelle -> Web:
// dictate.state (loading|listening), dictate.level (<= 10/s), dictate.partial (ganzer bisheriger Text, <= 10/s),
// dictate.done {text, dur, limit, cut}, dictate.error {code: unavailable|denied|busy|failed}. Nach cancel (und nach
// done/error) kommt fuer diese id nichts mehr. Seitenwechsel, Neuladen, Abmelden, Fenster zu: abbrechen (ShellModel).
// Mikrofon: wie die Web-Aufnahmen (Fix 2252) ueber die Freigabe der Huelle (Entitlement audio-input,
// NSMicrophoneUsageDescription); die Systemfrage stellt macOS beim ersten Start selbst.
@MainActor
final class ShellDictation {
    private var session = ShellLogic.DictateSession()
    private var engine: DeviceDictation?
    private let send: ([String: Any]) -> Void

    init(send: @escaping ([String: Any]) -> Void) { self.send = send }

    func handle(_ cmd: ShellLogic.DictateCmd) {
        switch cmd {
        case .start(let id, let lang):
            switch session.start(id) {
            case .busy: send(ShellLogic.dictateEvent("error", id: id, ["code": "busy"]))
            case .ignore: break
            case .begin:
                let e = DeviceDictation(lang: lang) { [weak self] ev in self?.event(ev, id: id) }
                engine = e
                Task { await e.start() }
            }
        case .stop(let id):
            guard session.owns(id), let e = engine else { return }
            Task { await e.stop() }
        case .cancel(let id):
            if session.cancel(id) { engine?.cancel(); engine = nil }
        }
    }

    /// Seitenwechsel, Neuladen, Absturz des Inhaltsprozesses, Abmelden, Fenster zu
    func cancelAll() {
        if session.drop() != nil { engine?.cancel() }
        engine = nil
    }

    private func event(_ ev: DeviceDictationEvent, id: Int) {
        switch ev {
        case .loading: if session.emit(id, final: false) { send(ShellLogic.dictateEvent("state", id: id, ["state": "loading"])) }
        case .listening: if session.emit(id, final: false) { send(ShellLogic.dictateEvent("state", id: id, ["state": "listening"])) }
        case .level(let v): if session.emit(id, final: false) { send(ShellLogic.dictateEvent("level", id: id, ["level": (v * 100).rounded() / 100])) }
        case .partial(let t): if session.emit(id, final: false) { send(ShellLogic.dictateEvent("partial", id: id, ["text": t])) }
        case .done(let t, let dur, let limit, let cut):
            if session.emit(id, final: true) {
                send(ShellLogic.dictateEvent("done", id: id, ["text": t, "dur": dur, "limit": limit, "cut": cut]))
            }
            engine = nil
        case .error(let c):
            if session.emit(id, final: true) { send(ShellLogic.dictateEvent("error", id: id, ["code": c])) }
            engine = nil
        }
    }
}
