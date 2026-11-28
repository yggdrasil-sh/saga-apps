import Foundation

// Bugs-DB 2274 K-F: Diktat im Ort "Saga" - Entscheidung (decide-Vektoren), status.stt, Hinweis, Einfuegen an der
// Schreibmarke, Markierung "diktiert" (input), Antworten von /api/ai/transcribe, WAV-/Ogg-Kopf und Dauer, Locale,
// Bruecke der Mac-Huelle (dictate), Texte de/en/es/ru/th wortgleich zu den Vektoren.
// Gegen Tests/vectors/stt_contract.json (Kopie von Server tests/vectors/stt_contract.json).

private func sttVectors() -> [String: Any]? {
    let u = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("vectors/stt_contract.json")
    return (try? Data(contentsOf: u)).flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
}

/// Ogg/Opus wie in den Vektoren: Pakete zu 20 ms (TOC 0xF8), letzte Granule = s*48000 + pre-skip 312
private func oggOf(seconds s: Double) -> Data {
    let want = Int64((s * 48_000).rounded())
    var w = OggOpus.Writer(preSkip: 312, serial: 0x5A6A_0002)
    var n: Int64 = 0
    while n < want + 312 { w.add(Data([0xF8, 0x01, 0x02])); n += 960 }
    return w.finish(samples: want)
}

func dictationTests() {
    guard let v = sttVectors() else { check(false, "stt_contract.json lesbar"); return }
    check(v["format"] as? String == "saga-stt/1" && v["feature"] as? String == DictationLogic.feature, "Format saga-stt/1, Merkmal aistt1")
    let limits = v["limits"] as? [String: Any] ?? [:]
    check(limits["max_bytes"] as? Int == DictationLogic.maxBytes && limits["max_s"] as? Int == Int(DictationLogic.maxS)
          && limits["text_max"] as? Int == DictationLogic.textMax && (limits["wav"] as? [String: Any])?["rate_send"] as? Int == DictationLogic.wavRate
          && limits["client_timeout_s"] as? Int == Int(DictationLogic.clientTimeout), "Grenzen wie der Vertrag (60 s, 2 MiB, 1000 Zeichen, 16 kHz, 75 s)")
    check(Set(limits["langs"] as? [String] ?? []) == Set(DictationLogic.langs), "Sprachen de/en/es/ru/th")

    // --- decide (15.3) --------------------------------------------------------------------------------------------------
    let dec = v["decide"] as? [[String: Any]] ?? []
    check(dec.count >= 18, "decide: alle Faelle (\(dec.count))")
    for (i, c) in dec.enumerated() {
        let r = DictationLogic.decide(deviceOK: c["device_ok"] as? Bool ?? false, aistt1: c["aistt1"] as? Bool ?? false,
                                      sttOn: c["stt_on"] as? Bool ?? false, dictation: c["dictation"] as? String ?? "",
                                      fmtOK: c["fmt_ok"] as? Bool ?? false)
        check(r.rawValue == c["result"] as? String, "decide #\(i): \(c) -> \(r.rawValue)")
    }
    check(DictationLogic.fmtOK(["wav"]) && DictationLogic.serverFormat(["wav"]) == "wav" && DictationLogic.serverFormat(["wav", "ogg"]) == "ogg"
          && !DictationLogic.fmtOK(["mp3"]) && !DictationLogic.fmtOK([]), "Format: ogg vor wav, sonst kein Server-Weg")
    check(DictationLogic.contentType("ogg") == "audio/ogg" && DictationLogic.contentType("wav") == "audio/wav", "Content-Type")
    check(DictationLogic.transcribePath(lang: "de-DE") == "api/ai/transcribe?lang=de" && DictationLogic.transcribePath(lang: "fr") == "api/ai/transcribe?lang=en",
          "Adresse: nur lang in der Query (uvicorn loggt sie)")

    // --- status.stt (15.2) -----------------------------------------------------------------------------------------------
    let st = v["status"] as? [String: Any] ?? [:]
    if let h = SagaSTT(st["home"]) {
        check(h.on && h.usable && h.host == "whisper.lan:8000" && h.net == "home" && h.notice.hasPrefix("Deine Aufnahme geht an whisper.lan:8000")
              && h.formats == ["ogg", "wav"] && h.maxS == 60, "stt home gelesen")
    } else { check(false, "stt home") }
    if let w = SagaSTT(st["home_mit_satz"]) { check(w.formats == ["wav"] && DictationLogic.serverFormat(w.formats) == "wav" && w.notice.hasSuffix("Keller."), "stt nur wav, Zusatzsatz im notice") }
    if let i = SagaSTT(st["internet"]) { check(i.net == "internet" && i.notice.contains("übers Internet"), "stt internet") }
    check(SagaSTT(NSNull()) == nil && SagaSTT(nil) == nil, "stt null/fehlt -> nicht eingerichtet")
    let off = SagaSTT(["on": false]); check(off != nil && off?.usable == false, "stt on:false -> kein Server-Weg")
    check(SagaSTT(["on": true, "notice": "  "])?.usable == false, "ohne Satz kein Server-Weg (Ziel muss genannt sein)")
    let sjs = #"{"enabled":true,"consent":{"state":"granted","at":1,"host":"x"},"intro":{"version":"k","host":"x","lines":[],"details":[],"bar":""},"stt":{"on":true,"where":{"host":"whisper.lan:8000","net":"home"},"notice":"N","formats":["wav"]}}"#
    let sg = SagaStatus(data: Data(sjs.utf8))
    check(sg?.stt?.on == true && sg?.stt?.formats == ["wav"] && sg?.stt?.notice == "N", "SagaStatus liest stt")
    check(SagaStatus(data: Data(#"{"enabled":true}"#.utf8))?.stt == nil, "aelterer Server: stt fehlt")
    check(SagaPrefs(data: Data(#"{"dictation":"device"}"#.utf8))?.dictation == "device" && SagaPrefs(data: Data("{}".utf8))?.dictation == "server"
          && SagaPrefs(data: Data(#"{"dictation":"x"}"#.utf8))?.dictation == "server", "prefs.dictation (Standard server)")

    // --- Hinweis (15.4) --------------------------------------------------------------------------------------------------
    let home = SagaSTT(on: true, notice: "N", host: "whisper.lan:8000", net: "home")
    let kS = DictationLogic.noticeKey(route: .server, stt: home)
    let kNet = DictationLogic.noticeKey(route: .server, stt: SagaSTT(on: true, notice: "N", host: "whisper.lan:8000", net: "internet"))
    let kHost = DictationLogic.noticeKey(route: .server, stt: SagaSTT(on: true, notice: "N", host: "stt.example.net", net: "home"))
    check(kS != kNet && kS != kHost && kS != DictationLogic.noticeKey(route: .device, stt: home), "Hinweis neu nach Wechsel von Weg, host oder net")
    check(!DictationLogic.tapStarts(route: .server, seen: nil, key: kS, armed: false), "Server: erster Tipp zeigt nur den Hinweis")
    check(DictationLogic.tapStarts(route: .server, seen: nil, key: kS, armed: true), "Server: zweiter Tipp startet")
    check(DictationLogic.tapStarts(route: .server, seen: kS, key: kS, armed: false), "Server: schon gesehen -> startet")
    check(!DictationLogic.tapStarts(route: .server, seen: kS, key: kNet, armed: false), "Server: Ziel jetzt im Internet -> wieder erst der Hinweis")
    check(DictationLogic.tapStarts(route: .device, seen: nil, key: "device", armed: false) && !DictationLogic.tapStarts(route: .none, seen: nil, key: "", armed: true),
          "Geraet startet sofort; kein Weg: nie")
    check(DictationLogic.showsNotice(route: .server, seen: nil, key: kS, active: false, armed: false), "Zeile vor dem ersten Start")
    check(!DictationLogic.showsNotice(route: .server, seen: kS, key: kS, active: false, armed: false), "Zeile danach weg ...")
    check(DictationLogic.showsNotice(route: .server, seen: kS, key: kS, active: true, armed: false), "... aber waehrend der Aufnahme da")
    check(DictationLogic.showsNotice(route: .device, seen: nil, key: "device", active: false, armed: false)
          && !DictationLogic.showsNotice(route: .none, seen: nil, key: "", active: true, armed: true), "Geraet: Zeile vor dem Start; ohne Weg nie")

    // --- Einfuegen an der Schreibmarke ----------------------------------------------------------------------------------
    func ins(_ piece: String, _ text: String, _ a: Int, _ b: Int? = nil) -> (String, Int) {
        let lo = text.index(text.startIndex, offsetBy: a), hi = text.index(text.startIndex, offsetBy: b ?? a)
        let r = DictationLogic.insert(piece, into: text, selection: lo..<hi)
        return (r.text, r.text.distance(from: r.text.startIndex, to: r.cursor))
    }
    check(DictationLogic.insert("Hallo Welt", into: "", selection: nil).text == "Hallo Welt", "leeres Feld")
    check(ins("morgen", "Erinner mich an", 15) == ("Erinner mich an morgen", 22), "am Ende mit Leerzeichen")
    check(ins("morgen", "Erinner mich  an", 13) == ("Erinner mich morgen an", 19), "mitten drin nach Leerzeichen: Leerzeichen danach")
    check(ins("Freitag", "bis zum.", 7) == ("bis zum Freitag.", 15), "vor Satzzeichen kein Leerzeichen danach")
    check(ins("Freitag", "bis zum Montag", 8, 14) == ("bis zum Freitag", 15), "Auswahl ersetzen")
    check(ins(", bitte", "Mach das", 8) == ("Mach das, bitte", 15), "Komma ohne Leerzeichen davor")
    check(ins("Saga", "Hallo", 0) == ("Saga Hallo", 4), "am Anfang: Leerzeichen danach")
    check(ins("  \u{7}x\u{1B}  ", "a", 1).0 == "a x", "Steuerzeichen und Rand weg")
    check(DictationLogic.insert("", into: "abc", selection: nil).text == "abc", "nichts verstanden: Feld bleibt")
    let t0 = "abc", far = "abcdef".endIndex
    check(DictationLogic.insert("x", into: t0, selection: far..<far).text == "abc x", "Schreibmarke ausserhalb -> geklemmt")

    // --- Markierung diktiert (input) ------------------------------------------------------------------------------------
    var m = DictationLogic.Mark()
    check(m.input(aistt1: true) == nil, "nichts diktiert -> kein input")
    m.inserted(); m.changed("Erinner mich morgen, geändert")
    check(m.input(aistt1: true) == "dictation", "diktiert, danach bearbeitet -> input dictation")
    check(m.input(aistt1: false) == nil && m.input(aistt1: true, shared: true) == nil && m.input(aistt1: true, recipe: true) == nil,
          "ohne aistt1, mit geteiltem Inhalt oder Rezept nie input")
    m.changed("   "); check(m.input(aistt1: true) == nil, "Feld geleert -> Markierung vergessen")
    m.inserted(); m.reset(); check(!m.dictated, "nach dem Senden vergessen")
    let gb = SagaLogic.giveBody(text: " Schreib allen ", input: "dictation")
    check(gb["input"] as? String == "dictation" && gb["text"] as? String == "Schreib allen" && gb["source"] as? String == "saga", "giveBody mit input dictation")
    check(SagaLogic.giveBody(text: "x")["input"] == nil, "giveBody ohne input wie bisher")
    check(SagaLogic.giveBody(text: "x", shared: SharePayload(text: "t", url: nil, title: nil), input: "dictation")["input"] == nil, "geteilt + input -> kein input (Server 400)")
    check(SagaLogic.giveBody(text: "  ", input: "dictation")["input"] == nil, "leerer Text + input -> kein input (Server 400)")
    for j in v["jobs"] as? [[String: Any]] ?? [] where (j["status"] as? Int) == 200 {
        let b = j["body"] as? [String: Any] ?? [:]
        let mine = SagaLogic.giveBody(text: b["text"] as? String ?? "", input: b["input"] as? String)
        check((mine["input"] as? String) == ((b["input"] as? String) == "dictation" ? "dictation" : nil), "jobs \(j["name"] ?? ""): input wie im Vektor")
    }

    // --- Herkunft dictation ---------------------------------------------------------------------------------------------
    let og = v["origin"] as? [String: Any] ?? [:]
    for k in ["ohne_warnung", "mit_warnung", "mit_warnung_sie"] {
        guard let raw = og[k] as? [String: Any], let o = SagaPlanOrigin(raw) else { check(k == "mit_warnung_sie" && og[k] == nil, "origin \(k)"); continue }
        check(o.kind == "dictation" && o.text == "Diktiert" && o.shown, "origin \(k): Diktiert")
        check(o.warnShown == (raw["warn_text"] as? String), "origin \(k): Warnung woertlich vom Server (du/Sie)")
    }

    // --- Antworten von /api/ai/transcribe (15.1, errors) -----------------------------------------------------------------
    let ex = v["examples"] as? [String: Any] ?? [:]
    func body(_ k: String) -> (Int, Data?) {
        let e = ex[k] as? [String: Any] ?? [:]
        return (e["status"] as? Int ?? 0, (e["body"]).flatMap { try? JSONSerialization.data(withJSONObject: $0) })
    }
    let ok = body("ok")
    check(DictationLogic.outcome(code: ok.0, body: ok.1) == .text("Erinner mich Freitag an den Pavillon", cut: false), "200 -> Text")
    let blank = body("leer_verstanden")
    check(DictationLogic.outcome(code: blank.0, body: blank.1) == .nothing, "200 leer -> Nichts verstanden")
    let cutb = try? JSONSerialization.data(withJSONObject: ["text": String(repeating: "a", count: 1000), "cut": true])
    check(DictationLogic.outcome(code: 200, body: cutb) == .text(String(repeating: "a", count: 1000), cut: true), "200 gekuerzt")
    let fmt = body("format")
    if case .error(let msg) = DictationLogic.outcome(code: fmt.0, body: fmt.1) { check(msg.hasPrefix("Dieses Tonformat"), "400 format -> Text des Servers") } else { check(false, "400 format") }
    check(DictationLogic.outcome(code: 413, body: body("too_big_grenze").1) == .tooBig && DictationLogic.outcome(code: 413, body: nil) == .tooBig, "413 ohne Koerper auszuwerten -> zu gross")
    check(DictationLogic.outcome(code: 400, body: Data(#"{"code":"empty","error":"x"}"#.utf8)) == .nothing, "400 empty -> Nichts verstanden")
    check(DictationLogic.outcome(code: 403, body: body("consent").1) == .consent, "403 consent -> Kennenlernen")
    check(DictationLogic.outcome(code: 403, body: body("ai").1) == .hide(reload: true), "403 ai -> Status neu, Knopf weg")
    check(DictationLogic.outcome(code: 403, body: body("key").1) == .hide(reload: false), "403 Schluessel -> Knopf weg")
    check(DictationLogic.outcome(code: 404, body: body("off").1) == .hide(reload: true) && DictationLogic.outcome(code: 404, body: Data("{}".utf8)) == .hide(reload: false),
          "404 off / aelterer Server -> Knopf weg")
    if case .redecide = DictationLogic.outcome(code: 409, body: body("device_only").1) {} else { check(false, "409 device_only -> neu entscheiden") }
    check(DictationLogic.outcome(code: 401, body: nil) == .login, "401 -> Anmeldung")
    for k in ["busy", "rate", "full", "upstream", "blocked", "timeout"] {
        let b = body(k)
        if b.0 == 0 { continue }
        if case .error(let msg) = DictationLogic.outcome(code: b.0, body: b.1) { check(!msg.isEmpty, "\(b.0) \(k) -> Text des Servers, Feld bleibt") }
        else { check(false, "\(k) -> error") }
    }
    check(DictationLogic.reloadsStatus(code: 502, body: Data(#"{"code":"blocked"}"#.utf8)) && !DictationLogic.reloadsStatus(code: 502, body: Data(#"{"code":"upstream"}"#.utf8)),
          "blocked -> Status neu laden")
    check(DictationLogic.clean("a\u{0}b\nc\t ").text == "ab\nc" && DictationLogic.clean(String(repeating: "x", count: 1001)) == (String(repeating: "x", count: 1000), true),
          "Text bereinigen, 1000 Zeichen")
    let errs = v["errors"] as? [[String: Any]] ?? []
    check(errs.count >= 15, "Fehler-Tabelle vollstaendig (\(errs.count))")

    // Pruefung: Einstellung nicht geladen -> wie "nur auf dem Geraet" (kein Server-Weg trotz device)
    check(DictationLogic.prefDictation("server", known: false) == "device" && DictationLogic.prefDictation("server", known: true) == "server"
          && DictationLogic.prefDictation("device", known: true) == "device", "Einstellung unbekannt -> kein Server-Weg")
    check(DictationLogic.decide(deviceOK: false, aistt1: true, sttOn: true, dictation: DictationLogic.prefDictation("server", known: false), fmtOK: true) == .none
          && DictationLogic.decide(deviceOK: true, aistt1: true, sttOn: true, dictation: DictationLogic.prefDictation("server", known: false), fmtOK: true) == .device,
          "ohne Einstellung: Geraet ja, Server nein")

    // --- WAV / Ogg: Kopf und Dauer ---------------------------------------------------------------------------------------
    let w60 = DictationLogic.wav(rate: 16_000, pcm: Data(count: 16_000 * 2 * 60))
    check(w60.count == 1_920_044, "WAV 60 s 16 kHz = 1 920 044 Bytes (Vektor wav_60s_16k)")
    let wi = DictationLogic.wavInfo(w60)
    check(wi == DictationLogic.WAVInfo(rate: 16_000, channels: 1, bits: 16, tag: 1, dataBytes: 1_920_000) && abs((wi?.duration ?? 0) - 60) < 1e-9, "WAV-Kopf lesen")
    check(DictationLogic.sendable(bytes: w60.count, duration: 60) && !DictationLogic.sendable(bytes: w60.count, duration: 61)
          && !DictationLogic.sendable(bytes: DictationLogic.maxBytes + 1, duration: 10) && !DictationLogic.sendable(bytes: 44, duration: 0), "vor dem Senden: <= 60,5 s, <= 2 MiB, nicht leer")
    let pcm: [Float] = [0, 0.5, -0.5, 1, -1, 2]
    let p16 = pcm.withUnsafeBufferPointer { DictationLogic.pcm16($0) }
    check([UInt8](p16) == [0, 0, 0xFF, 0x3F, 0x01, 0xC0, 0xFF, 0x7F, 0x01, 0x80, 0xFF, 0x7F], "PCM 16 bit little endian, geklemmt")
    var withList = Data("RIFF".utf8) + Data([0, 0, 0, 0]) + Data("WAVE".utf8) + Data("LIST".utf8) + Data([4, 0, 0, 0]) + Data("INFO".utf8)
    withList.append(DictationLogic.wavHeader(rate: 8000, dataBytes: 16_000).dropFirst(12)); withList.append(Data(count: 16_000))
    check(DictationLogic.wavInfo(withList)?.duration == 1, "WAV mit LIST-Block")
    check(DictationLogic.wavInfo(Data("RIFF\0\0\0\0WAVX".utf8)) == nil, "RIFF ohne WAVE -> kein WAV")
    let o42 = oggOf(seconds: 4.2)
    if let f = try? OggOpus.demux(o42) {
        check(abs(f.duration - 4.2) < 1e-9 && f.lastGranule == 201_912 && f.preSkip == 312 && o42.prefix(4) == Data("OggS".utf8), "Ogg 4,2 s: Granule = s*48000+312")
        check(DictationLogic.sendable(bytes: o42.count, duration: f.duration), "Ogg 4,2 s darf raus")
    } else { check(false, "Ogg lesbar") }
    if let f61 = try? OggOpus.demux(oggOf(seconds: 61)) { check(!DictationLogic.sendable(bytes: 10_000, duration: f61.duration), "Ogg 61 s bleibt hier") }
    var vorbis = o42; vorbis.replaceSubrange(28..<36, with: Data("\u{1}vorbis\u{0}".utf8))
    check((try? OggOpus.demux(vorbis)) == nil, "Ogg ohne OpusHead -> nicht senden")

    // --- Sprache -> Locale -------------------------------------------------------------------------------------------------
    check(DictationLogic.localeID(lang: "en", region: "DE") == "en_US" && DictationLogic.localeID(lang: "en", region: "GB") == "en_GB"
          && DictationLogic.localeID(lang: "de", region: "AT") == "de_AT" && DictationLogic.localeID(lang: "de", region: "US") == "de_DE"
          && DictationLogic.localeID(lang: "es", region: nil) == "es_ES" && DictationLogic.localeID(lang: "th", region: "DE") == "th_TH"
          && DictationLogic.localeID(lang: "ru-RU", region: "de") == "ru_RU", "Locale: Region nur, wenn sie zur Sprache passt")
    check(DictationLogic.sameLanguage("de_AT", "de") && !DictationLogic.sameLanguage("en_US", "de"), "nie in einer anderen Sprache erkennen")
    check(DictationLogic.lang("th") == "th" && DictationLogic.lang("fr") == "en", "App-Sprache -> lang")

    // --- Zeit, Pegel, Text zusammensetzen ----------------------------------------------------------------------------------
    check(DictationLogic.clock(7.9) == "0:07" && DictationLogic.clock(60) == "1:00" && DictationLogic.atLimit(60) && !DictationLogic.atLimit(59.9), "Zeit, Grenze 60 s")
    check(DictationLogic.level(rms: 0) == 0 && DictationLogic.level(rms: 1) == 1 && abs(DictationLogic.level(rms: 0.01) - 0.2) < 1e-6, "Pegel 0…1")
    check(DictationLogic.throttled(last: 1.0, now: 1.05) && !DictationLogic.throttled(last: 1.0, now: 1.1) && !DictationLogic.throttled(last: nil, now: 0), "hoechstens 10/s")
    check(DictationLogic.join("Erinner mich", "Freitag") == "Erinner mich Freitag" && DictationLogic.join("Hallo", ".") == "Hallo." && DictationLogic.join("", "x") == "x"
          && DictationLogic.join("a ", "b") == "a b", "Teile zusammensetzen")

    // --- Bruecke der Mac-Huelle (15.6) ------------------------------------------------------------------------------------
    check(ShellLogic.caps.contains("dictate") && ShellLogic.hostInfoScript(version: "2.6").contains("'dictate'"), "Huelle meldet dictate")
    let br = v["bridge"] as? [String: Any] ?? [:]
    check(br["cap"] as? String == "dictate", "Vektor cap dictate")
    let cmds = (br["web_to_shell"] as? [[String: Any]] ?? []).map(ShellLogic.dictateCommand)
    check(cmds == [.start(id: 7, lang: "de"), .stop(id: 7), .cancel(id: 7)], "Web -> Huelle aus den Vektoren")
    check(ShellLogic.dictateCommand(["action": "dictate.start", "id": 7, "lang": "de"]) == nil, "ohne v -> verworfen")
    check(ShellLogic.dictateCommand(["action": "dictate.start", "v": 1, "id": 0, "lang": "de"]) == nil
          && ShellLogic.dictateCommand(["action": "dictate.start", "v": 1, "id": 1_000_000_001, "lang": "de"]) == nil
          && ShellLogic.dictateCommand(["action": "dictate.stop", "v": 1, "id": 7.5]) == nil
          && ShellLogic.dictateCommand(["action": "dictate.start", "v": 1, "id": 7, "lang": "fr"]) == nil
          && ShellLogic.dictateCommand(["action": "dictate.start", "v": 1, "id": "7", "lang": "de"]) == nil
          && ShellLogic.dictateCommand(["action": "dictate.pause", "v": 1, "id": 7]) == nil
          && ShellLogic.dictateCommand(["action": "dictate.start", "v": 2, "id": 7, "lang": "de"]) == nil, "falsche id/lang/v/Aktion -> verworfen")
    var s = ShellLogic.DictateSession()
    check(s.start(7) == .begin && s.start(8) == .busy && s.start(7) == .ignore, "eins zur Zeit, andere id -> busy")
    check(s.emit(7, final: false) && !s.emit(8, final: false) && s.owns(7) && !s.owns(8), "Ereignisse nur fuer die laufende id")
    check(!s.cancel(8) && s.cancel(7) && !s.emit(7, final: false) && !s.emit(7, final: true), "nach cancel kein Ereignis mehr")
    check(s.start(9) == .begin && s.emit(9, final: true) && !s.emit(9, final: false) && s.start(10) == .begin, "nach done frei fuer die naechste")
    check(s.drop() == 10 && s.drop() == nil && !s.emit(10, final: false), "Seitenwechsel/Abmelden: still beendet")
    let shellTo = br["shell_to_web"] as? [[String: Any]] ?? []
    func same(_ a: [String: Any], _ b: [String: Any]) -> Bool { NSDictionary(dictionary: a).isEqual(to: b) }
    let built: [[String: Any]] = [
        ShellLogic.dictateEvent("state", id: 7, ["state": "loading"]), ShellLogic.dictateEvent("state", id: 7, ["state": "listening"]),
        ShellLogic.dictateEvent("level", id: 7, ["level": 0.42]), ShellLogic.dictateEvent("partial", id: 7, ["text": "Erinner mich Frei"]),
        ShellLogic.dictateEvent("done", id: 7, ["text": "Erinner mich Freitag an den Pavillon", "dur": 4.2, "limit": false, "cut": false]),
        ShellLogic.dictateEvent("error", id: 7, ["code": "unavailable"]), ShellLogic.dictateEvent("error", id: 7, ["code": "denied"]),
        ShellLogic.dictateEvent("error", id: 8, ["code": "busy"]), ShellLogic.dictateEvent("error", id: 7, ["code": "failed"])]
    check(built.count == shellTo.count && zip(built, shellTo).allSatisfy { same($0, $1) }, "Huelle -> Web genau wie die Vektoren")
    check(ShellLogic.eventJS(built[4])?.contains("\"type\":\"dictate.done\"") == true, "Ereignis als JSON an sagaHost.receive")
    let codes = Set((br["error_codes"] as? [String: Any] ?? [:]).keys)
    check(codes == ["unavailable", "denied", "busy", "failed"], "Fehlercodes der Bruecke")

    // --- Texte wortgleich zu ui (Localizable.xcstrings, 5 Sprachen) ------------------------------------------------------
    let cat = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Shared/Localizable.xcstrings")
    guard let cd = try? Data(contentsOf: cat), let cj = (try? JSONSerialization.jsonObject(with: cd)) as? [String: Any],
          let strings = cj["strings"] as? [String: Any], let ui = v["ui"] as? [String: [String: String]] else { check(false, "Katalog/ui lesbar"); return }
    var n = 0
    for (k, de) in ui["de"] ?? [:] {
        guard let e = strings[de] as? [String: Any], let loc = e["localizations"] as? [String: Any] else { check(false, "Text fehlt im Katalog: \(k)"); continue }
        for l in DictationLogic.langs {
            let have = ((loc[l] as? [String: Any])?["stringUnit"] as? [String: Any])?["value"] as? String
            check(have == ui[l]?[k], "ui.\(k) \(l): \(have ?? "-") != \(ui[l]?[k] ?? "-")"); n += 1
        }
    }
    check(n == 14 * 5, "alle 14 Oberflaechentexte in 5 Sprachen (\(n))")
}
