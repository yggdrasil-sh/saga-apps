import Foundation

// Anrufe 2.4 (saga-call v3, Etappe E0) und Bild-im-Bild: reine Logik ohne WebRTC/UI (mit swiftc pruefbar).
// Vertrag: Saga-Server docs/APP-API.md, "Anrufe: saga-call v3 (2.4, Etappe E0)". Neue Felder im (signierten,
// versiegelten) Body - pc, caps, n, restart; t-Typen offer/answer/ice/state/bye; state.pip/want/path.
// Neuverhandlung (Perfect Negotiation, ICE-Restart) nur, wenn BEIDE Seiten "reneg" melden (eigenes "reneg" nur mit
// Server-Feature "reneg") - gegenueber 2.3-Apps bleibt das Verhalten exakt wie bisher.

enum CallV3 {
    /// Faehigkeiten dieses Geraets (gehen in jedes offer/answer): "reneg" nur, wenn der eigene Server es anbietet
    /// (GET /api/calls/config features), "want" und "bye" immer
    /// 2.4 E3: "screen2" (Bildschirm als eigene Videospur) nur mit Server-Features "reneg" UND "screen2" und wenn der
    /// Client Betriebsart B kann (screen2: false = immer A)
    /// 2.4 E4/E5: "multi" (Raum: weitere Geraete, Gruppen) nur mit Server-Features "reneg" UND "multi"
    /// 2.5: "horn" (Gruppenanrufe ueber Gjallarhorn-Knoten, Frame-E2E per FrameCryptor) nur mit reneg + multi + horn am Server
    /// 2.5 A3 (Vertrag S10): "ws" mit "horn" - das Geraet kann den Medien-Tunnel; nur dann zaehlt Saga Knoten im
    /// Tunnel-Betrieb (hinter einem Proxy ohne eigenes Zertifikat) fuer dieses Geraet als bereit
    static func myCaps(serverFeatures: [String], screen2: Bool = true, horn: Bool = true) -> [String] {
        let reneg = serverFeatures.contains("reneg")
        let multi = reneg && serverFeatures.contains("multi")
        return (reneg ? ["reneg"] : []) + ["want", "bye"] + (reneg && screen2 && serverFeatures.contains("screen2") ? ["screen2"] : [])
            + (multi ? ["multi"] : []) + (multi && horn && serverFeatures.contains("horn") ? ["horn", "ws"] : [])
            + (CallHoldLogic.reportsWaiting(serverFeatures: serverFeatures) ? [CallHoldLogic.cap] : [])   // 2.6: Anklopfen (CallHold.swift)
    }
    /// Neuverhandlung (Angebote waehrend des Gespraechs, ICE-Restart) nur, wenn beide Seiten "reneg" melden
    static func canReneg(mine: [String], peer: [String]?) -> Bool { mine.contains("reneg") && peer?.contains("reneg") == true }
    /// "bye" nur an eine Gegenstelle, die es meldet
    static func canBye(_ peer: [String]?) -> Bool { peer?.contains("bye") == true }
    /// pc-Kennung: der Anrufer legt sie je Zielgeraet fest, sortiertes Paar der device_ids "min:max"
    static func pairPC(_ a: String, _ b: String) -> String { min(a, b) + ":" + max(a, b) }

    enum Want: String, Equatable { case off, small, large }

    /// Zusatzfelder eines Signal-Bodys (2.3-Bodys: alles nil)
    struct Meta: Equatable {
        var pc: String?
        var caps: [String]?
        var n: Int?
        var pip: Bool?
        var want: Want?
        var path: Path?
        var restart: Bool?
        // 2.4 E3 (Bildschirm v2): Rolle je m-Zeile, Stream-IDs, mid des Bildschirms, Systemton gemischt
        var tracks: [String: String]?
        var msid: [String: String]?
        var screenMid: String?
        var screenAudio: Bool?
        // 2.4 E4/E5: Uebernahme fertig (state.ready + replaces), Grund eines bye (hangup | handover)
        var ready: Bool?
        var replaces: String?
        var reason: String?
    }
    /// mid wie im Vertrag: [A-Za-z0-9_-]{1,16}
    static func validMid(_ s: String) -> Bool {
        !s.isEmpty && s.count <= 16 && s.unicodeScalars.allSatisfy { CharacterSet.alphanumerics.contains($0) && $0.isASCII || $0 == "_" || $0 == "-" }
    }
    static let roles: Set<String> = ["mic", "cam", "screen"]
    /// tracks des Gegenuebers: hoechstens 8 Eintraege, gueltige mid, bekannte Rolle - Unbekanntes faellt weg
    static func tracksOf(_ any: Any?) -> [String: String] {
        guard let d = any as? [String: Any] else { return [:] }
        var out: [String: String] = [:]
        for k in d.keys.sorted() where out.count < 8 {
            if validMid(k), let r = d[k] as? String, roles.contains(r) { out[k] = r }
        }
        return out
    }
    static func msidOf(_ any: Any?) -> [String: String] {
        guard let d = any as? [String: Any] else { return [:] }
        var out: [String: String] = [:]
        for k in d.keys.sorted() where out.count < 8 {
            if validMid(k), let s = d[k] as? String, !s.isEmpty, s.count <= 64 { out[k] = s }
        }
        return out
    }
    /// pc wie Web (/^[0-9a-f:]{1,200}$/) und Android (hoechstens 200 Zeichen): ein echtes Paar zweier device_ids
    /// (je 32 Hex) hat 65 Zeichen. Ungueltig = wie ohne pc (2.3)
    static func validPC(_ s: String) -> Bool {
        let u = s.utf8
        return !u.isEmpty && u.count <= 200 && u.allSatisfy { (0x30...0x39).contains($0) || (0x61...0x66).contains($0) || $0 == 0x3A }
    }
    static func meta(_ body: String) -> Meta {
        guard let j = (try? JSONSerialization.jsonObject(with: Data(body.utf8))) as? [String: Any] else { return Meta() }
        var m = Meta()
        if let p = j["pc"] as? String, validPC(p) { m.pc = p }
        if let c = j["caps"] as? [Any] { m.caps = Array(c.compactMap { $0 as? String }.prefix(32)) }
        if let n = j["n"] as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID() { m.n = n.intValue }
        if let p = j["pip"] as? Bool { m.pip = p }
        if let w = j["want"] as? [String: Any], let v = w["video"] as? String { m.want = Want(rawValue: v) }
        if let p = j["path"] as? String { m.path = Path(rawValue: p) }
        if let r = j["restart"] as? Bool { m.restart = r }
        if j["tracks"] != nil { let t = tracksOf(j["tracks"]); if !t.isEmpty { m.tracks = t } }
        if j["msid"] != nil { let s = msidOf(j["msid"]); if !s.isEmpty { m.msid = s } }
        if let s = j["screen_mid"] as? String, validMid(s) { m.screenMid = s }
        if let a = j["screen_audio"] as? Bool { m.screenAudio = a }
        if let r = j["ready"] as? Bool { m.ready = r }
        if let r = j["replaces"] as? String, !r.isEmpty, r.count <= 64 { m.replaces = r }
        if let r = j["reason"] as? String, r == "hangup" || r == "handover" { m.reason = r }
        return m
    }

    // MARK: Bodys (Felder von 2.3 bleiben gleich, neue kommen dazu - aeltere Apps lesen nur t/sdp/media/fp/c/mic/cam/screen)

    /// 2.4 E3: Rolle und Stream-ID je eigener m-Zeile (nur senden, wer "screen2" meldet)
    struct Roles: Equatable {
        var tracks: [String: String] = [:]
        var msid: [String: String] = [:]
    }
    private static func put(_ r: Roles?, _ o: inout [String: Any]) {
        guard let r, !r.tracks.isEmpty else { return }
        o["tracks"] = r.tracks; o["msid"] = r.msid
    }
    static func offerBody(sdp: String, media: String, pc: String, n: Int, caps: [String], restart: Bool = false, roles: Roles? = nil) -> String {
        var o: [String: Any] = ["t": "offer", "sdp": sdp, "media": media, "fp": CallLogic.sdpFingerprints(sdp), "pc": pc, "caps": caps, "n": n]
        if restart { o["restart"] = true }                                  // nur Hinweis
        put(roles, &o)
        return CallLogic.json(o)
    }
    static func answerBody(sdp: String, media: String, pc: String, n: Int, caps: [String], roles: Roles? = nil) -> String {
        var o: [String: Any] = ["t": "answer", "sdp": sdp, "media": media, "fp": CallLogic.sdpFingerprints(sdp), "pc": pc, "caps": caps, "n": n]
        put(roles, &o)
        return CallLogic.json(o)
    }
    static func iceBody(_ c: [CallLogic.Candidate], pc: String) -> String {
        CallLogic.json(["t": "ice", "c": c.prefix(CallLogic.iceBatch).map(\.dict), "pc": pc])
    }
    /// state immer mit pip/want/path (auch ohne reneg; aeltere Clients ignorieren die Felder); path fehlt = unbekannt
    /// 2.4 E3: screen_mid/screen_audio nur bei screen = true; tracks/msid nur mit roles (eigene "screen2")
    static func stateBody(pc: String, mic: Bool, cam: Bool, screen: Bool, pip: Bool, want: Want, path: Path?,
                          screenMid: String? = nil, screenAudio: Bool = false, roles: Roles? = nil, replaces: String? = nil) -> String {
        var o: [String: Any] = ["t": "state", "pc": pc, "mic": mic, "cam": cam, "screen": screen, "pip": pip, "want": ["video": want.rawValue]]
        if let replaces { o["ready"] = true; o["replaces"] = replaces }      // 2.4 E4: Uebernahme fertig (an das alte Geraet)
        if let path { o["path"] = path.rawValue }
        if screen, let screenMid { o["screen_mid"] = screenMid }
        if screen && roles != nil { o["screen_audio"] = screenAudio }
        put(roles, &o)
        return CallLogic.json(o)
    }
    static func byeBody(pc: String, reason: String = "hangup") -> String { CallLogic.json(["t": "bye", "pc": pc, "reason": reason]) }

    // MARK: ICE-Kandidaten je Generation (ufrag)

    /// ufrag eines Kandidaten: Feld usernameFragment, sonst "ufrag <x>" in der candidate-Zeile
    static func candidateUfrag(_ c: CallLogic.Candidate) -> String? {
        if let u = c.usernameFragment, !u.isEmpty { return u }
        let parts = c.candidate.split(separator: " ")
        if let i = parts.firstIndex(of: "ufrag"), i + 1 < parts.count { return String(parts[i + 1]) }
        return nil
    }
    /// alle a=ice-ufrag-Werte einer SDP
    static func sdpUfrags(_ sdp: String) -> Set<String> {
        var out = Set<String>()
        for raw in sdp.split(whereSeparator: { $0 == "\n" || $0 == "\r\n" }) {
            let line = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            if line.hasPrefix("a=ice-ufrag:") { out.insert(String(line.dropFirst("a=ice-ufrag:".count))) }
        }
        return out
    }
    enum IceUse: Equatable { case apply, hold, drop }
    /// Kandidat zur aktuellen Remote-SDP? Passt -> setzen; aeltere Generation -> verwerfen; unbekannt (kommt oft vor der
    /// Antwort) -> zurueckhalten bis zur passenden SDP. Ohne ufrag (2.3) bzw. ohne ufrag in der SDP: setzen.
    static func iceUse(_ c: CallLogic.Candidate, current: Set<String>, old: Set<String>) -> IceUse {
        guard let u = candidateUfrag(c), !current.isEmpty else { return .apply }
        if current.contains(u) { return .apply }
        return old.contains(u) ? .drop : .hold
    }

    /// Gehoert ein Signal zu unserer PeerConnection? Ohne pc (2.3) bzw. vor der Festlegung: ja
    static func samePC(_ signal: String?, _ mine: String?) -> Bool { signal == nil || mine == nil || signal == mine }
    /// handleRaw (Calls.swift): Signal eines Absendergeraets an diese Verbindung? Erwartet wird die festgelegte Kennung
    /// der Verbindung (vom Anrufer bzw. Hinzukommenden uebernommen), vorher das sortierte Paar mit dem Absender.
    /// Signal ohne (gueltiges) pc: ja - wie bisher bei 2.3-Gegenstellen
    static func forLink(_ m: Meta, linkPC: String?, me: String, from: String) -> Bool { samePC(m.pc, linkPC ?? pairPC(me, from)) }

    // MARK: Perfect Negotiation

    /// Hoeflich ("polite") ist die lexikographisch groessere device_id (Konzept §1.3)
    static func polite(me: String, peer: String) -> Bool { me > peer }

    /// Zustandsmaschine nach W3C "Perfect Negotiation": n = laufende Nummer je Absender. Bei Zusammenstoss (beide bieten
    /// gleichzeitig an) verwirft die unhoefliche Seite das fremde Angebot, die hoefliche nimmt ihr eigenes zurueck.
    struct Negotiator: Equatable {
        var polite = false
        private(set) var makingOffer = false
        /// n meines letzten Angebots bzw. des noch offenen (auf Antwort wartend)
        private(set) var localN = 0
        private(set) var pendingN: Int?
        /// hoechstes n eines Angebots des Gegenuebers (aeltere/doppelte werden verworfen)
        private(set) var remoteN = 0
        /// zuletzt ein fremdes Angebot verworfen (Zusammenstoss, ich bin unhoeflich)
        private(set) var ignoredOffer = false

        init(polite: Bool = false) { self.polite = polite }

        enum OfferAction: Equatable { case ignore, stale, accept(rollback: Bool) }
        enum AnswerAction: Equatable { case apply, ignore }

        /// Eigenes Angebot beginnt: liefert dessen n
        mutating func beginOffer() -> Int { makingOffer = true; localN += 1; return localN }
        /// Angebot gesetzt und verschickt -> wartet auf Antwort
        mutating func offerSent(_ n: Int) { makingOffer = false; pendingN = n }
        mutating func offerFailed() { makingOffer = false; pendingN = nil }
        /// Erstes Angebot (Anrufer, vor dem Klingeln)
        mutating func initialOffer() -> Int { let n = beginOffer(); offerSent(n); return n }
        /// Erstes Angebot des Gegenuebers angenommen (Angerufener)
        mutating func initialRemote(_ n: Int?) { remoteN = max(remoteN, n ?? 0) }

        /// Angebot des Gegenuebers; stable = Signalisierungszustand "stable" der PeerConnection
        mutating func remoteOffer(n: Int?, stable: Bool) -> OfferAction {
            if let n, n <= remoteN { return .stale }
            let collision = makingOffer || !stable
            ignoredOffer = !polite && collision
            if ignoredOffer { return .ignore }
            if let n { remoteN = n }
            if collision { makingOffer = false; pendingN = nil; return .accept(rollback: true) }
            return .accept(rollback: false)
        }
        /// Antwort des Gegenuebers; haveLocalOffer = Zustand "have-local-offer". Ohne n (2.3): nur das erste Angebot
        mutating func remoteAnswer(n: Int?, haveLocalOffer: Bool) -> AnswerAction {
            guard haveLocalOffer, let p = pendingN else { return .ignore }
            if let n, n != p { return .ignore }
            pendingN = nil
            return .apply
        }
    }

    // MARK: ICE-Restart

    enum IceAction: Equatable { case none, wait, restart, fail }
    /// Verbindungszustand -> Reaktion. Ohne "reneg" beim Gegenueber wie 2.3 (unterbrochen: warten, fehlgeschlagen: Ende).
    /// Vor der ersten Verbindung bleibt es beim alten Ablauf (Zeitgrenze/Fehler).
    static let maxRestarts = 3
    static let restartDelay = 2.5
    static let restartTimeout = 20.0
    static func iceAction(state: String, everConnected: Bool, canReneg: Bool, attempts: Int) -> IceAction {
        switch state {
        case "failed":
            return everConnected && canReneg && attempts < maxRestarts ? .restart : .fail
        case "disconnected":
            return everConnected && canReneg && attempts < maxRestarts ? .wait : .none
        default: return .none
        }
    }

    /// 2.5 (Feldfehler D-MKYEV): eigener ICE-Restart je Verbindung. Er gilt als erledigt, sobald die Verbindung (wieder)
    /// steht - per Wechsel des Verbindungszustands auf "connected" ODER (wie settled() im Web, static/calls.js), wenn nach
    /// der Neuverhandlung die Signalisierung "stable" ist und ICE connected/completed meldet. Bleibt die Verbindung
    /// waehrend des Restarts "connected" (alter Pfad traegt weiter, Restart nach Netz-/SSE-Ereignis), kommt sonst kein
    /// Ereignis, und der Anruf endete nach maxRestarts x restartTimeout trotz laufender Medien.
    struct Restart: Equatable {
        private(set) var active = false                                  // Restart offen ("Verbindung wird neu aufgebaut")
        var count = 0                                                    // Versuche seit der letzten stehenden Verbindung
        mutating func begin() { count += 1; active = true }
        /// Verbindung steht (wieder): true, wenn dabei ein Restart offen war
        @discardableResult mutating func connected() -> Bool {
            let was = active
            active = false; count = 0
            return was
        }
        /// Neuverhandlung fertig (Antwort gesetzt bzw. gesendet) oder ICE-Zustand gemeldet: true = Restart hiermit erledigt
        mutating func settle(stable: Bool, iceUp: Bool) -> Bool {
            guard active, stable, iceUp else { return false }
            return connected()
        }
        /// Frist restartTimeout abgelaufen: nichts (erledigt), erneut oder Ende
        func timeout(canReneg: Bool) -> IceAction {
            guard active else { return .none }
            return iceAction(state: "failed", everConnected: true, canReneg: canReneg, attempts: count) == .restart ? .restart : .fail
        }
    }

    /// Netz (NWPathMonitor): erreichbar + Art der bevorzugten Schnittstelle (wifi, cellular, wired, other)
    struct NetPath: Equatable { var satisfied: Bool; var primary: String? }
    /// Netzwechsel WLAN <-> LTE bzw. Netz wieder da -> ICE-Restart. Erste Meldung (Start) loest nichts aus.
    static func netChangeNeedsRestart(old: NetPath?, new: NetPath) -> Bool {
        guard let old, new.satisfied else { return false }
        return !old.satisfied || old.primary != new.primary
    }

    // MARK: Pfad und Bitrate (Tabelle §1.3)

    enum Path: String, Equatable { case direct, relayUDP = "relay-udp", relayTCP = "relay-tcp" }
    /// Es gilt der schlechtere Weg von eigenem und gemeldetem (state.path)
    static func worse(_ a: Path?, _ b: Path?) -> Path? {
        guard let a else { return b }
        guard let b else { return a }
        let rank: [Path: Int] = [.direct: 0, .relayUDP: 1, .relayTCP: 2]
        return rank[a]! >= rank[b]! ? a : b
    }
    /// Gewaehltes Kandidatenpaar (getStats: local-candidate/remote-candidate) -> Pfad. TCP ohne Relais (ICE-TCP) hat
    /// dieselben Probleme wie TURN/TLS (Head-of-Line-Blocking) und bekommt dieselben Grenzen.
    static func path(local: [String: Any]?, remote: [String: Any]?) -> Path? {
        guard let local else { return nil }
        let lt = local["candidateType"] as? String, rt = remote?["candidateType"] as? String
        let proto = (local["protocol"] as? String)?.lowercased()
        if lt == "relay" {
            let rp = (local["relayProtocol"] as? String)?.lowercased()
            return rp == "tcp" || rp == "tls" ? .relayTCP : .relayUDP
        }
        if proto == "tcp" { return .relayTCP }
        return rt == "relay" ? .relayUDP : .direct
    }

    enum Kind: Equatable { case camera, screen }
    struct Limits: Equatable {
        var maxBitrate: Int
        var scaleDown: Double
        var maxFramerate: Int
        var maintainResolution = false
        var active = true
    }
    /// Grenzen fuer einen Video-Sender. streams = Gegenstellen, an die dieses Geraet sendet (1:1 = 1, Mesh n>=3 -> >=2),
    /// want = Wunsch des Gegenuebers (PiP: small), sourceHeight = kurze Seite der Quelle (Kamera 720, Testbild 360;
    /// nil = unbekannt: keine Skalierung, bei want small 480 angenommen wie im Web).
    /// 2.4 E3: sharing = ich teile daneben den Bildschirm auf eigener Spur (Betriebsart B): Kamera <= 300 kbit/s,
    /// hoechstens 360p, ueber Relais TCP aus (Summe je Richtung <= 1,6 Mbit/s, Konzept §4.5)
    static let shareCamBitrate = 300_000
    static func videoLimits(path: Path, kind: Kind, streams: Int, want: Want, sourceHeight: Int?, sharing: Bool = false) -> Limits {
        var l = baseLimits(path: path, kind: kind, streams: streams, want: want, sourceHeight: sourceHeight)
        guard sharing, kind == .camera else { return l }
        l.maxBitrate = min(l.maxBitrate, shareCamBitrate)
        l.scaleDown = max(l.scaleDown, max(1, Double(sourceHeight ?? 480) / 360))
        if path == .relayTCP { l.active = false }
        return l
    }
    private static func baseLimits(path: Path, kind: Kind, streams: Int, want: Want, sourceHeight: Int?) -> Limits {
        let src = sourceHeight.map { Double(max(1, $0)) }
        func scale(_ target: Double) -> Double { src.map { max(1, $0 / target) } ?? 1 }   // "<= 720p": Quellhoehe / 720, nur wenn groesser
        let mesh = streams >= 2
        var l: Limits
        switch (kind, path) {
        case (.screen, .direct): l = Limits(maxBitrate: 2_500_000, scaleDown: 1, maxFramerate: 15)          // Bildschirm: nie skalieren
        case (.screen, .relayUDP): l = Limits(maxBitrate: 1_800_000, scaleDown: 1, maxFramerate: 15)
        case (.screen, .relayTCP): l = Limits(maxBitrate: 1_200_000, scaleDown: 1, maxFramerate: 8, maintainResolution: true)
        case (.camera, .direct): l = mesh ? Limits(maxBitrate: 600_000, scaleDown: scale(540), maxFramerate: 30) : Limits(maxBitrate: 1_500_000, scaleDown: scale(720), maxFramerate: 30)
        case (.camera, .relayUDP): l = mesh ? Limits(maxBitrate: 500_000, scaleDown: scale(540), maxFramerate: 30) : Limits(maxBitrate: 1_200_000, scaleDown: scale(720), maxFramerate: 30)
        case (.camera, .relayTCP): l = mesh ? Limits(maxBitrate: 350_000, scaleDown: scale(360), maxFramerate: 15) : Limits(maxBitrate: 800_000, scaleDown: scale(540), maxFramerate: 30)
        }
        if kind == .screen { l.maintainResolution = true }                 // Text bleibt lesbar, PiP-Wunsch aendert nichts
        guard kind == .camera else { return l }
        switch want {
        case .large: break
        case .small:                                                        // Gegenstelle im PiP: <= 300 (Mesh 200) kbit/s
            l.maxBitrate = min(l.maxBitrate, mesh ? 200_000 : 300_000)
            l.scaleDown = max(2, min(3, (src ?? 480) / 240))                // max(2, min(3, Hoehe/240)), ungerundet
        case .off: l.active = false
        }
        return l
    }
    /// Opus: 32 kbit/s, ueber TCP/TLS 24 kbit/s (FEC ist bei Opus in WebRTC Standard)
    static func audioBitrate(path: Path) -> Int { path == .relayTCP ? 24_000 : 32_000 }
}

// MARK: - Bild-im-Bild: Zustand und want-Signal (iOS-PiP bzw. Mac-Schwebefenster)

enum PiPLogic {
    /// Gegenueber bitten: im PiP/Schwebefenster kleines Bild, sonst gross
    static func want(pip: Bool) -> CallV3.Want { pip ? .small : .large }
    /// PiP moeglich: Anruf verbunden bzw. im Aufbau und ein Fernbild ist da
    static func available(phase: String, hasRemoteVideo: Bool) -> Bool {
        (phase == "connecting" || phase == "active") && hasRemoteVideo
    }
    /// iPhone/iPad: PiP beim Verkleinern (Leiste) bzw. beim Wechsel in den Hintergrund starten, beim Zurueckkehren beenden
    static func iosWantsPiP(phase: String, hasRemoteVideo: Bool, minimized: Bool, background: Bool) -> Bool {
        available(phase: phase, hasRemoteVideo: hasRemoteVideo) && (minimized || background)
    }
    /// Mac: Schwebefenster, wenn das Anruffenster verkleinert/verdeckt ist (oder per Knopf verkleinert wurde)
    static func macPanelShows(phase: String, video: Bool, callWindowVisible: Bool) -> Bool {
        CallLogic.isOngoing(phase) && phase != "preparing" && video && !callWindowVisible
    }
    /// want nur bei Aenderung senden (ein state-Signal je Wechsel)
    struct WantSender: Equatable {
        private(set) var last = CallV3.Want.large
        mutating func update(_ w: CallV3.Want) -> Bool { guard w != last else { return false }; last = w; return true }
    }
}
