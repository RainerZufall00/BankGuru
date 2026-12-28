import XCTest

/// Taps through the app against "e2e/server.py --demo" after prepare.py. Every stop leaves a screenshot.
final class WalkThrough: XCTestCase {
    private let app = XCUIApplication()

    /// Without any server: look around, change something, leave.
    @MainActor
    func testDemo() {
        continueAfterFailure = false
        app.launchArguments = ["-AppleLanguages", "(de)", "-AppleLocale", "de_DE"]
        app.launch()
        find(app.buttons["Ohne Server ausprobieren"])
        shot("20-ohne-server")
        app.buttons["Ohne Server ausprobieren"].tap()
        find(app.staticTexts["Demo mit erfundenen Daten"])
        find(app.staticTexts["Was war das?"])
        shot("21-demo-uebersicht")
        app.buttons["Restaurant & Lieferdienst"].firstMatch.tap()
        let sorted = expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: app.staticTexts["Marktstand"])
        wait(for: [sorted], timeout: 10)
        app.swipeUp()
        shot("22-demo-unten")
        app.tabBars.buttons["Umsätze"].tap()
        find(app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'Marktstand'")).firstMatch)
        shot("23-demo-umsaetze")
        app.tabBars.buttons["Konten"].tap()
        find(app.staticTexts["Bankkonten"])
        shot("24-demo-konten")
        app.tabBars.buttons["Mehr"].tap()
        find(app.buttons["Urlaube und Tags"])
        XCTAssertFalse(app.buttons["Abmelden"].exists)
        shot("25-demo-mehr")
        app.buttons["Urlaube und Tags"].tap()
        find(app.buttons.matching(NSPredicate(format: "label CONTAINS 'Urlaub am See'")).firstMatch).tap()
        find(app.staticTexts["Davor oder danach gebucht"])
        shot("26-demo-urlaub")
        app.tabBars.buttons["Übersicht"].tap()
        app.swipeDown()
        find(app.buttons["Beenden"]).tap()
        find(app.staticTexts["Adresse deines Servers"])
    }

    @MainActor
    func testWholeApp() {
        continueAfterFailure = false
        app.launchArguments = ["-AppleLanguages", "(de)", "-AppleLocale", "de_DE"]
        app.launch()

        let address = app.textFields["192.168.1.10:8000"]
        find(address).tap()
        address.typeText("127.0.0.1:8766")
        app.buttons["Weiter"].tap()
        let name = app.textFields["Name"]
        find(name)
        XCTAssertTrue(app.buttons["Mit Heim-Login anmelden"].exists)
        name.tap()
        name.typeText("demo")
        app.secureTextFields["Passwort"].tap()
        app.secureTextFields["Passwort"].typeText("falsch")
        app.buttons["Anmelden"].tap()
        find(app.staticTexts["Name oder Passwort stimmt nicht."])
        shot("01-anmeldung")
        app.secureTextFields["Passwort"].tap()
        app.secureTextFields["Passwort"].typeText("demo-passwort")
        app.buttons["Anmelden"].tap()

        find(app.staticTexts["Was war das?"])
        // iOS offers to save the password, on top of the app.
        let system = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        for later in [app.buttons["Nicht jetzt"], system.buttons["Nicht jetzt"], system.buttons["Not Now"]]
        where later.waitForExistence(timeout: 2) { later.tap() }
        // Apple's model may be missing on this Mac; the pictures show whether it answered.
        _ = app.buttons.matching(NSPredicate(format: "label CONTAINS 'Vorschlag'")).firstMatch.waitForExistence(timeout: 15)
        shot("02-uebersicht")
        app.buttons["Andere …"].tap()
        find(app.navigationBars["Kategorie"])
        shot("03-kategorie")
        app.searchFields.firstMatch.tap()
        app.searchFields.firstMatch.typeText("geschenke")
        find(app.buttons["Geschenke & Spenden"].firstMatch).tap()
        let sorted = expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: app.staticTexts["Oma"])
        wait(for: [sorted], timeout: 10)
        app.swipeUp()
        shot("04-uebersicht-unten")

        app.tabBars.buttons["Umsätze"].tap()
        let search = app.searchFields.firstMatch
        find(search).tap()
        search.typeText("geschenk")
        let found = app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'Oma'")).firstMatch
        find(found)
        shot("05-suche")
        found.tap()
        find(app.navigationBars["Umsatz"])
        XCTAssertTrue(app.buttons.matching(NSPredicate(format: "label CONTAINS 'Geschenke'")).firstMatch.exists)
        shot("06-umsatz")

        app.tabBars.buttons["Verträge"].tap()
        find(app.staticTexts["Laufende Kosten"])
        shot("07-vertraege")

        app.tabBars.buttons["Konten"].tap()
        find(app.staticTexts["Bankkonten"])
        shot("08-konten")
        let fetch = app.buttons["Abrufen"]
        for _ in 0..<5 where !(fetch.exists && fetch.isHittable) { app.swipeUp() }
        app.swipeUp()  // out from under the tab bar
        shot("09-bankzugang")
        fetch.tap()
        let tan = app.textFields["TAN oder Code"]
        find(tan).tap()
        tan.typeText("654321")
        shot("10-tan")
        app.buttons["Weiter"].tap()
        find(app.staticTexts["Alles auf dem neuesten Stand."])
        shot("11-abgerufen")
        app.buttons["Fertig"].tap()

        app.tabBars.buttons["Mehr"].tap()
        find(app.staticTexts["KI auf dem iPhone"])
        shot("12-mehr")
        app.buttons["Urlaube und Tags"].tap()
        let trip = app.buttons.matching(NSPredicate(format: "label CONTAINS 'Urlaub Gardasee'")).firstMatch
        find(trip).tap()
        find(app.staticTexts["Gehört das dazu?"])
        shot("15-urlaub")
        app.buttons["1 Umsatz zuordnen"].tap()
        let assigned = expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: app.staticTexts["Gehört das dazu?"])
        wait(for: [assigned], timeout: 10)
        shot("16-urlaub-zugeordnet")
        app.navigationBars.buttons["Urlaube und Tags"].tap()
        app.buttons["Anlegen"].tap()
        find(app.textFields["Name"]).tap()
        app.textFields["Name"].typeText("Italien")
        shot("17-neuer-urlaub")
        app.navigationBars["Urlaub oder Tag"].buttons["Anlegen"].tap()
        find(app.buttons.matching(NSPredicate(format: "label CONTAINS 'Italien'")).firstMatch)
        shot("18-urlaube")
        app.navigationBars.buttons["Mehr"].tap()
        let report = app.staticTexts["ideas"]
        print("KI-STATUS: \(report.exists ? report.label : "Modell hier nicht verfügbar")")
        // The session survives a restart, and logging out ends it.
        app.terminate()
        app.launch()
        find(app.staticTexts["Wohin es ging"])
        XCUIDevice.shared.appearance = .dark
        sleep(3)
        shot("13-neu-gestartet")
        XCUIDevice.shared.appearance = .light
        app.tabBars.buttons["Mehr"].tap()
        find(app.buttons["Abmelden"]).tap()
        shot("14-abmelden")
        app.buttons.matching(identifier: "Abmelden").allElementsBoundByIndex.last { $0.isHittable }?.tap()
        find(app.staticTexts["Adresse deines Servers"])
    }

    @MainActor @discardableResult
    private func find(_ element: XCUIElement, line: UInt = #line) -> XCUIElement {
        let there = element.waitForExistence(timeout: 20)
        if !there { shot("fehler") }
        XCTAssertTrue(there, "\(element) fehlt", line: line)
        return element
    }

    @MainActor
    private func shot(_ name: String) {
        let picture = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
