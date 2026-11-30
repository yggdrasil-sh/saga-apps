import Foundation
import Darwin
#if os(iOS)
import UIKit
#else
import AppKit
#endif

/// 2897: Waechter fuer Haenger des Hauptthreads (Art "anr", iOS und macOS-App; Entscheidungen: ClientLogLogic.Hang).
/// Ein Zeitgeber auf einer eigenen Warteschlange (1 Wecken/s, mit Toleranz) schickt dem Hauptthread einen Ping und merkt
/// sich die Zeit; antwortet der Hauptthread erst nach >= 2 s, ist das EIN Haenger und wird nach seinem Ende gemeldet
/// (waehrend er haengt, kann nichts gesendet werden). Kein Dauer-Busy-Loop, nur ein offener Ping zugleich.
/// Nie melden: App nicht aktiv (Hintergrund/Suspend sieht wie ein Haenger aus), Debugger haengt dran, laengere Luecke
/// zwischen zwei Schritten (Schlaf/Suspend), Test-Prozess. Keine Inhalte: nur gerundete Dauer und grober Bildschirm.
final class HangWatch: @unchecked Sendable {
    static let shared = HangWatch()
    private let q = DispatchQueue(label: "saga.hangwatch", qos: .utility)
    private var timer: DispatchSourceTimer?
    private var gate = ClientLogLogic.Hang.Gate()
    private var gen = 0                                   // jede Aenderung des Zustands macht offene Pings ungueltig
    private var pending: (gen: Int, sent: Double)?
    private var lastTick = 0.0
    private var active = false
    private var wanted = false
    private var observing = false

    private static func nowMs() -> Double { Double(DispatchTime.now().uptimeNanoseconds) / 1_000_000 }

    /// Vom Hauptthread (ClientLog.ready): laufen lassen oder anhalten, je nachdem ob der Server clientlog1 kann
    @MainActor func want(_ on: Bool) {
        #if DEBUG
        if ProcessInfo.processInfo.environment["XCTestConfigurationFilePath"] != nil { return }
        #endif
        if on, !observing {
            observing = true
            let nc = NotificationCenter.default
            #if os(iOS)
            nc.addObserver(forName: UIApplication.didBecomeActiveNotification, object: nil, queue: .main) { [weak self] _ in self?.set(active: true) }
            nc.addObserver(forName: UIApplication.willResignActiveNotification, object: nil, queue: .main) { [weak self] _ in self?.set(active: false) }
            #else
            nc.addObserver(forName: NSApplication.didBecomeActiveNotification, object: nil, queue: .main) { [weak self] _ in self?.set(active: true) }
            nc.addObserver(forName: NSApplication.willResignActiveNotification, object: nil, queue: .main) { [weak self] _ in self?.set(active: false) }
            #endif
        }
        #if os(iOS)
        let nowActive = UIApplication.shared.applicationState == .active
        #else
        let nowActive = NSApp?.isActive ?? false
        #endif
        q.async { [self] in
            guard wanted != on || active != nowActive else { return }               // ready() kommt oft: nichts neu starten
            wanted = on; active = nowActive; sync()
        }
    }

    private func set(active a: Bool) { q.async { [self] in active = a; sync() } }

    /// auf `q`: Zeitgeber nur, wenn gewollt UND aktiv; jeder Wechsel verwirft offene Pings
    private func sync() {
        gen += 1; pending = nil
        let run = wanted && active
        if !run { timer?.cancel(); timer = nil; return }
        guard timer == nil else { return }
        let t = DispatchSource.makeTimerSource(queue: q)
        t.schedule(deadline: .now() + .milliseconds(Int(ClientLogLogic.Hang.tickMs)), repeating: .milliseconds(Int(ClientLogLogic.Hang.tickMs)), leeway: .milliseconds(250))
        lastTick = Self.nowMs()
        t.setEventHandler { [weak self] in self?.tick() }
        timer = t; t.resume()
    }

    private func tick() {
        let now = Self.nowMs(), gap = now - lastTick
        lastTick = now
        if ClientLogLogic.Hang.isSuspendGap(gap) || Self.debuggerAttached() { gen += 1; pending = nil; return }   // angehalten bzw. Debugger: kein Haenger
        guard pending == nil else { return }                                                                        // vorheriger Ping noch offen: Haenger laeuft
        let g = gen
        pending = (g, now)
        DispatchQueue.main.async { [weak self] in
            let answered = Self.nowMs()
            self?.q.async { self?.pong(g, answered) }
        }
    }

    private func pong(_ g: Int, _ answered: Double) {
        guard let p = pending, p.gen == g, g == gen else { return }                                                 // veraltet (Zustand gewechselt)
        pending = nil
        let now = Self.nowMs()
        guard let msg = gate.accept(sent: p.sent, answered: answered, active: active, debugger: Self.debuggerAttached(), now: now) else { return }
        Task { @MainActor in ClientLog.shared.hang(message: msg) }
    }

    /// P_TRACED: Debugger (Xcode) haengt am Prozess - Haltepunkte sind keine Haenger
    static func debuggerAttached() -> Bool {
        var info = kinfo_proc(), size = MemoryLayout<kinfo_proc>.stride
        var mib: [Int32] = [CTL_KERN, KERN_PROC, KERN_PROC_PID, getpid()]
        guard sysctl(&mib, UInt32(mib.count), &info, &size, nil, 0) == 0 else { return false }
        return (info.kp_proc.p_flag & P_TRACED) != 0
    }
}
