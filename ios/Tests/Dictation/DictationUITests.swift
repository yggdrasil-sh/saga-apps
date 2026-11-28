import XCTest

// Bugs-DB 2274 K-F: Diktat im Ort "Saga" - nur bis zum Knopf und zur Zeile, wohin die Aufnahme geht (der Simulator hat
// keinen SpeechTranscriber; die Aufnahme laeuft mit -hkDictFakeMic ohne Mikrofon). Ohne Server: -hkKFPreview (KFPreview.swift).
// Aufruf: Tests/Dictation/run.sh <sim-id> <derived-data>
final class DictationUITests: XCTestCase {
    override func setUp() { continueAfterFailure = false }

    private func launch(_ args: [String]) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments = args + ["-AppleLanguages", "(de)", "-AppleLocale", "de_DE"]   // Texte deutsch, auch auf frischem Simulator
        app.launch()
        return app
    }
    private func el(_ app: XCUIApplication, _ id: String) -> XCUIElement { app.descendants(matching: .any).matching(identifier: id).firstMatch }

    /// Server-Weg: Knopf da, Zeile vor dem Start; erster Tipp startet nicht (nur Hinweis), zweiter startet; Abbrechen ohne Text
    func testServerRouteNoticeFirst() {
        let app = launch(["-hkKFPreview", "saga", "-hkDictFakeMic", "YES", "-hkDictDeviceOK", "NO", "-hk.dictation.noticeSeen", "none"])
        let mic = el(app, "kf-dictate")
        XCTAssertTrue(mic.waitForExistence(timeout: 20), "Knopf Diktieren da")
        XCTAssertEqual(mic.label, "Diktieren")
        let notice = el(app, "kf-notice")
        XCTAssertTrue(notice.waitForExistence(timeout: 5), "Zeile vor dem ersten Start")
        XCTAssertTrue(notice.label.contains("whisper.lan:8000"), "Zeile nennt das Ziel (stt.notice): \(notice.label)")
        mic.tap()
        sleep(1)
        XCTAssertFalse(el(app, "kf-done").exists, "erster Tipp startet nicht")
        XCTAssertTrue(notice.exists, "Zeile bleibt")
        mic.tap()
        XCTAssertTrue(el(app, "kf-done").waitForExistence(timeout: 5), "zweiter Tipp startet die Aufnahme")
        XCTAssertTrue(el(app, "kf-notice").exists, "Zeile waehrend der Aufnahme")
        XCTAssertTrue(app.staticTexts["Höchstens 60 Sekunden"].exists, "Grenze sichtbar")
        el(app, "kf-cancel").tap()
        XCTAssertFalse(el(app, "kf-done").waitForExistence(timeout: 2), "Abbrechen beendet")
        XCTAssertFalse(el(app, "kf-message").exists, "Abbrechen ohne Meldung")
        let field = app.textFields.firstMatch.exists ? app.textFields.firstMatch : app.textViews.firstMatch
        XCTAssertTrue(((field.value as? String) ?? "").hasPrefix("Schreib") || ((field.value as? String) ?? "").isEmpty, "Feld bleibt leer (nichts eingefuegt, nichts gesendet)")
        // Neustart: Hinweis schon gesehen -> Zeile weg, erster Tipp startet sofort
        app.terminate()
        let app2 = launch(["-hkKFPreview", "saga", "-hkDictFakeMic", "YES", "-hkDictDeviceOK", "NO"])
        XCTAssertTrue(el(app2, "kf-dictate").waitForExistence(timeout: 20))
        XCTAssertFalse(el(app2, "kf-notice").exists, "Zeile nach dem ersten Start weg")
        el(app2, "kf-dictate").tap()
        XCTAssertTrue(el(app2, "kf-done").waitForExistence(timeout: 5), "danach startet der erste Tipp")
        el(app2, "kf-done").tap()
        XCTAssertTrue(el(app2, "kf-message").waitForExistence(timeout: 10), "leere Aufnahme -> Nichts verstanden, kein Senden")
        XCTAssertTrue(el(app2, "kf-message").label.contains("Nichts verstanden"))
    }

    /// Pruefung: App in den Hintergrund waehrend der Aufnahme -> Aufnahme verworfen (Mikrofon zu), nichts eingefuegt
    func testBackgroundCancels() {
        let app = launch(["-hkKFPreview", "saga", "-hkDictFakeMic", "YES", "-hkDictDeviceOK", "NO", "-hk.dictation.noticeSeen", "none"])
        let mic = el(app, "kf-dictate")
        XCTAssertTrue(mic.waitForExistence(timeout: 20))
        mic.tap(); sleep(1); mic.tap()
        XCTAssertTrue(el(app, "kf-done").waitForExistence(timeout: 5), "Aufnahme laeuft")
        XCUIDevice.shared.press(.home)
        sleep(2)
        app.activate()
        XCTAssertTrue(el(app, "kf-dictate").waitForExistence(timeout: 10))
        XCTAssertFalse(el(app, "kf-done").exists, "nach dem Hintergrund keine Aufnahme mehr")
        XCTAssertFalse(el(app, "kf-message").exists, "verworfen ohne Meldung, ohne Anfrage")
    }

    /// Geraete-Weg: Zeile "Auf diesem Geraet ..." (Simulator: erzwungen)
    func testDeviceRouteNotice() {
        let app = launch(["-hkKFPreview", "saga", "-hkDictDeviceOK", "YES"])
        XCTAssertTrue(el(app, "kf-dictate").waitForExistence(timeout: 20))
        let n = el(app, "kf-notice")
        XCTAssertTrue(n.waitForExistence(timeout: 5) && n.label.contains("Auf diesem Gerät"), "Geraete-Zeile: \(n.label)")
    }

    /// Vorher (kein stt, kein aistt1, kein Geraet): kein Knopf
    func testNoButtonWithoutRoute() {
        let app = launch(["-hkKFPreview", "saga", "-hkKFVorher", "YES", "-hkDictDeviceOK", "NO"])
        XCTAssertTrue(app.buttons["Senden"].waitForExistence(timeout: 20))
        XCTAssertFalse(el(app, "kf-dictate").exists, "ohne Weg kein Knopf")
        XCTAssertFalse(el(app, "kf-notice").exists)
    }

    /// Plan-Karte: Herkunft "Diktiert" mit Warnung
    func testPlanOrigin() {
        let app = launch(["-hkKFPreview", "plan", "-hkDictDeviceOK", "NO"])
        let o = el(app, "kf-origin")
        XCTAssertTrue(o.waitForExistence(timeout: 20), "Herkunft Diktiert")
        XCTAssertTrue(o.label.contains("Diktiert"))
        XCTAssertTrue(el(app, "kg-warn").exists && el(app, "kg-warn").label.contains("Radio oder Fernseher"), "Warnung mit Text")
    }

    /// Einstellungen › Saga: Schalter "Diktat nur auf dem Geraet" (nur mit aistt1)
    func testSetting() {
        let app = launch(["-hkKFPreview", "einstellung"])
        XCTAssertTrue(el(app, "kf-setting").waitForExistence(timeout: 20), "Schalter da")
        let app2 = launch(["-hkKFPreview", "einstellung", "-hkKFVorher", "YES"])
        XCTAssertTrue(app2.navigationBars["Saga"].waitForExistence(timeout: 20), "Einstellungen › Saga offen")
        sleep(2)
        XCTAssertFalse(el(app2, "kf-setting").exists, "ohne aistt1 kein Schalter")
    }
}
