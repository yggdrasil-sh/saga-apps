import XCTest

// Bugs-DB 2665: Kaestchen einer Checkliste im Lesen (nichts fokussiert) antippen -> der Haken ist sofort zu sehen.
// Vorher wurde er gespeichert, die Liste aber erst beim Wechsel in den Editor neu gezeichnet.
// Ohne Server: -hkE2Preview checkliste (E2Preview.swift, Punkte wie per MCP mit Block-IDs md1...).
// Aufruf: Tests/Checklist/run.sh <sim-id> <derived-data>
final class ChecklistUITests: XCTestCase {
    override func setUp() { continueAfterFailure = false }

    func testTapShowsCheckImmediately() {
        let app = XCUIApplication()
        app.launchArguments = ["-hkE2Preview", "checkliste", "-AppleLanguages", "(de)", "-AppleLocale", "de_DE"]
        app.launch()
        let boxes = app.buttons.matching(identifier: "Abhaken")
        XCTAssertTrue(boxes.firstMatch.waitForExistence(timeout: 20), "Kaestchen erscheinen")
        XCTAssertEqual(boxes.count, 3)
        let first = boxes.element(boundBy: 0), last = boxes.element(boundBy: 2)
        XCTAssertFalse(first.isSelected, "Milch: anfangs offen")
        XCTAssertTrue(last.isSelected, "Äpfel: anfangs abgehakt")

        first.tap()                                                     // abhaken
        XCTAssertTrue(wait(first, selected: true), "Haken nach dem Tippen sofort sichtbar")
        last.tap()                                                      // Gegenrichtung: Haken entfernen
        XCTAssertTrue(wait(last, selected: false), "Haken entfernt sofort sichtbar")
        first.tap()                                                     // zweiter Tipp auf denselben Punkt schaltet zurueck
        XCTAssertTrue(wait(first, selected: false), "zweiter Tipp sofort sichtbar")
        XCTAssertFalse(app.keyboards.firstMatch.exists, "Abhaken oeffnet den Editor nicht")
    }

    private func wait(_ e: XCUIElement, selected: Bool) -> Bool {
        let p = NSPredicate(format: "isSelected == %@", NSNumber(value: selected))
        return XCTWaiter.wait(for: [XCTNSPredicateExpectation(predicate: p, object: e)], timeout: 3) == .completed
    }
}
