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
        // Through the months, with the arrows and by swiping; there is nothing after this one.
        let back = app.buttons["Vorheriger Monat"], next = app.buttons["Nächster Monat"]
        let card = app.descendants(matching: .any)["card"].firstMatch
        func isLatest(_ wanted: Bool, _ next: XCUIElement, line: UInt = #line) {
            let there = expectation(for: NSPredicate(format: "isEnabled == %@", NSNumber(value: !wanted)), evaluatedWith: next)
            XCTAssertEqual(XCTWaiter().wait(for: [there], timeout: 10), .completed, "latest month: \(!wanted)", line: line)
        }
        isLatest(true, next)
        back.tap()
        isLatest(false, next)
        shot("50-demo-vormonat")
        card.swipeRight()
        next.tap()
        isLatest(false, next)
        card.swipeLeft()
        isLatest(true, next)
        // The flow of money turns the screen, although the phone is held upright, and back again.
        flow("52-demo-geldfluss")
        isWide(true)
        app.buttons["Schließen"].tap()
        isWide(false)
        find(card)
        flow()
        isWide(true)
        // The page behind the diagram has the same arrows.
        let diagram = app.descendants(matching: .any)["flow"].firstMatch
        let before = diagram.buttons["Vorheriger Monat"], after = diagram.buttons["Nächster Monat"]
        before.tap()
        isLatest(false, after)
        after.tap()
        isLatest(true, after)
        swipeFlow(from: 0.4, to: 0.6)
        isLatest(false, after)
        shot("53-demo-geldfluss-vormonat")
        swipeFlow(from: 0.6, to: 0.4)
        isLatest(true, after)
        before.tap()
        isLatest(false, after)
        // More than once, because this is where the screen turns and another page opens.
        for round in 1...5 {
            if round > 1 { flow() }
            find(diagram.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Miete & Wohnen'")).firstMatch).tap()
            find(app.navigationBars["Miete & Wohnen"])
            find(app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'Hausverwaltung'")).firstMatch)
            isWide(false)
            if round == 1 { shot("54-demo-aus-dem-geldfluss") }
            app.navigationBars.buttons.firstMatch.tap()
            find(card)
        }
        find(next).tap()
        isLatest(true, next)
        app.buttons["Restaurant & Lieferdienst"].firstMatch.tap()
        let sorted = expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: app.staticTexts["Marktstand"])
        wait(for: [sorted], timeout: 10)
        let goesOn = app.buttons["Weiterlaufen lassen"]
        for _ in 0..<4 where !(goesOn.exists && goesOn.isHittable) { app.swipeUp() }
        shot("28-demo-kuendigungsfrist")
        find(goesOn).tap()
        let decided = expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: goesOn)
        wait(for: [decided], timeout: 10)
        app.swipeUp()
        shot("22-demo-unten")
        let left = app.staticTexts["Was übrig blieb"]
        for _ in 0..<5 where !(left.exists && left.isHittable) { app.swipeUp() }
        app.swipeUp()
        find(left)
        shot("27-demo-was-uebrig-blieb")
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
        app.buttons["Kategorien"].tap()
        find(app.staticTexts["Ist das dasselbe?"])
        shot("55-demo-kategorien")
        app.buttons["Als „Lebensmittel“ zusammenlegen"].tap()
        find(app.buttons["Zusammenlegen"])
        shot("56-demo-zusammenlegen")
        app.buttons["Zusammenlegen"].tap()
        gone(app.staticTexts["Ist das dasselbe?"])
        // The model hardly ever works in a simulator, but its search has to come to an end.
        let search = app.buttons["Dopplungen suchen"]
        if find(search).isEnabled {
            search.tap()
            XCTAssertTrue(search.waitForExistence(timeout: 90))
        }
        shot("57-demo-dopplungen-gesucht")
        let eatingOut = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Auswärts essen'")).firstMatch
        find(eatingOut).tap()
        find(app.textFields["Name"])
        shot("58-demo-kategorie")
        app.buttons["Mit anderer Kategorie zusammenlegen"].tap()
        find(app.navigationBars["Zusammenlegen mit"])
        let restaurants = app.buttons["Restaurant & Lieferdienst"].firstMatch
        for _ in 0..<4 where !(restaurants.exists && restaurants.isHittable) { app.swipeUp() }
        find(restaurants).tap()
        find(app.buttons["Zusammenlegen"]).tap()
        gone(app.textFields["Name"])
        gone(eatingOut)
        app.buttons["Anlegen"].tap()
        type("Garten", into: app.textFields["Name"])
        type("50", into: app.textFields["keins"])
        app.buttons["Sichern"].tap()
        gone(app.textFields["Name"])
        let garden = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Garten'")).firstMatch
        for _ in 0..<4 where !(garden.exists && garden.isHittable) { app.swipeUp() }
        XCTAssertTrue(find(garden).label.contains("50"), garden.label)
        app.navigationBars.buttons["Mehr"].tap()
        app.buttons["Urlaube und Tags"].tap()
        find(app.buttons.matching(NSPredicate(format: "label CONTAINS 'Urlaub am See'")).firstMatch).tap()
        find(app.staticTexts["Davor oder danach gebucht"])
        shot("26-demo-urlaub")
        app.tabBars.buttons["Übersicht"].tap()
        for _ in 0..<8 where !(app.buttons["Beenden"].exists && app.buttons["Beenden"].isHittable) { app.swipeDown() }
        find(app.buttons["Beenden"]).tap()
        find(app.staticTexts["Adresse deines Servers"])
    }

    /// The same in English, more quickly
    @MainActor
    func testEnglish() {
        continueAfterFailure = false
        app.launchArguments = ["-AppleLanguages", "(en)", "-AppleLocale", "en_GB"]
        app.launch()
        find(app.staticTexts["Address of your server"])
        app.buttons["Try it without a server"].tap()
        find(app.staticTexts["Demo with invented data"])
        find(app.staticTexts["What was this?"])
        shot("30-english-overview")
        app.swipeUp()
        shot("31-english-below")
        app.tabBars.buttons["Transactions"].tap()
        find(app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'Market Stall'")).firstMatch).tap()
        find(app.navigationBars["Transaction"])
        shot("32-english-transaction")
        app.tabBars.buttons["Contracts"].tap()
        find(app.staticTexts["Running costs"])
        shot("33-english-contracts")
        app.tabBars.buttons["Accounts"].tap()
        find(app.staticTexts["Bank accounts"])
        shot("34-english-accounts")
        app.tabBars.buttons["More"].tap()
        find(app.buttons["Trips and tags"])
        shot("35-english-more")
        app.buttons["Categories"].tap()
        find(app.staticTexts["Is this the same?"])
        shot("37-english-categories")
        app.navigationBars.buttons["More"].tap()
        app.buttons["Trips and tags"].tap()
        find(app.buttons.matching(NSPredicate(format: "label CONTAINS 'Lake Holiday'")).firstMatch).tap()
        find(app.staticTexts["Booked before or after"])
        shot("36-english-trip")
    }

    /// On an iPad there is room for two columns and for the list beside the booking.
    @MainActor
    func testPad() throws {
        try XCTSkipUnless(UIDevice.current.userInterfaceIdiom == .pad)
        continueAfterFailure = true  // so that one run shows everything that is wrong
        app.launchArguments = ["-AppleLanguages", "(de)", "-AppleLocale", "de_DE"]
        XCUIDevice.shared.orientation = .landscapeLeft
        app.launch()
        find(app.buttons["Ohne Server ausprobieren"])
        shot("40-ipad-anmeldung")
        app.buttons["Ohne Server ausprobieren"].tap()
        // Both columns at once, without any scrolling
        find(app.staticTexts["Was war das?"])
        XCTAssertTrue(find(app.staticTexts["Wohin es ging"]).isHittable)
        shot("41-ipad-uebersicht")
        flow("47-ipad-geldfluss")
        app.buttons["Schließen"].tap()
        XCUIDevice.shared.orientation = .portrait
        sleep(2)
        XCTAssertTrue(find(app.staticTexts["Wohin es ging"]).isHittable)
        shot("42-ipad-uebersicht-hoch")
        XCUIDevice.shared.orientation = .landscapeLeft
        tab("Umsätze")
        find(app.staticTexts["Wähle einen Umsatz aus"])
        let line = app.cells.containing(NSPredicate(format: "label CONTAINS 'Marktstand'")).firstMatch
        find(line).tap()
        find(app.staticTexts["Von der Bank"])
        XCTAssertTrue(line.isHittable)
        shot("43-ipad-umsatz")
        XCUIDevice.shared.orientation = .portrait
        sleep(2)
        XCTAssertTrue(line.isHittable && app.staticTexts["Von der Bank"].isHittable)
        shot("44-ipad-umsatz-hoch")
        XCUIDevice.shared.orientation = .landscapeLeft
        for (name, there) in [("Verträge", "Laufende Kosten"), ("Konten", "Bankkonten"), ("Mehr", "KI auf dem Gerät")] {
            tab(name)
            find(app.staticTexts[there])
            shot("45-ipad-\(name.lowercased())")
        }
        app.buttons["Kategorien"].tap()
        find(app.buttons["Als „Supermarkt“ zusammenlegen"]).tap()
        find(app.buttons["Zusammenlegen"])
        shot("48-ipad-kategorien")
        app.buttons["Zusammenlegen"].tap()
        gone(app.staticTexts["Ist das dasselbe?"])
        app.navigationBars.buttons["Mehr"].tap()
        find(app.buttons["Urlaube und Tags"]).tap()
        find(app.buttons.matching(NSPredicate(format: "label CONTAINS 'Urlaub am See'")).firstMatch).tap()
        find(app.staticTexts["Davor oder danach gebucht"])
        shot("46-ipad-urlaub")
    }

    /// On an iPad the tabs are at the top when it is held upright, otherwise they are the lines of a sidebar.
    @MainActor
    private func tab(_ name: String) {
        let line = app.cells.matching(NSPredicate(format: "label == %@", name)).firstMatch
        (line.waitForExistence(timeout: 5) ? line : app.buttons[name].firstMatch).tap()
    }

    @MainActor
    func testWholeApp() {
        continueAfterFailure = false
        app.launchArguments = ["-AppleLanguages", "(de)", "-AppleLocale", "de_DE"]
        app.launch()

        let address = app.textFields["192.168.1.10:8000"]
        type("127.0.0.1:8766", into: address)
        app.buttons["Weiter"].tap()
        let name = app.textFields["Name"]
        find(name)
        XCTAssertTrue(app.buttons["Mit Heim-Login anmelden"].exists)
        type("demo", into: name)
        type("falsch", into: app.secureTextFields["Passwort"])
        app.buttons["Anmelden"].tap()
        find(app.staticTexts["Name oder Passwort stimmt nicht."])
        shot("01-anmeldung")
        type("demo-passwort", into: app.secureTextFields["Passwort"])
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
        type("geschenke", into: app.searchFields.firstMatch)
        find(app.buttons["Geschenke & Spenden"].firstMatch).tap()
        let sorted = expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: app.staticTexts["Marktstand"])
        wait(for: [sorted], timeout: 10)
        app.swipeUp()
        shot("04-uebersicht-unten")

        app.tabBars.buttons["Umsätze"].tap()
        type("geschenk", into: app.searchFields.firstMatch)
        let found = app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'Oma'")).firstMatch
        find(found)
        // The one from above, sorted by hand
        find(app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'Marktstand' AND label CONTAINS 'Geschenke & Spenden'")).firstMatch)
        shot("05-suche")
        found.tap()
        find(app.navigationBars["Umsatz"])
        // Money that comes in as a present is recognised by itself.
        XCTAssertTrue(app.buttons.matching(NSPredicate(format: "label CONTAINS 'Geldgeschenke'")).firstMatch.exists)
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
        type("654321", into: app.textFields["TAN oder Code"])
        shot("10-tan")
        app.buttons["Weiter"].tap()
        find(app.staticTexts["Alles auf dem neuesten Stand."])
        shot("11-abgerufen")
        app.buttons["Fertig"].tap()

        app.tabBars.buttons["Mehr"].tap()
        find(app.staticTexts["KI auf dem Gerät"])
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
        type("Italien", into: app.textFields["Name"])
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
        shot("13-neu-gestartet")
        app.tabBars.buttons["Mehr"].tap()
        find(app.buttons["Abmelden"]).tap()
        shot("14-abmelden")
        app.buttons.matching(identifier: "Abmelden").allElementsBoundByIndex.last { $0.isHittable }?.tap()
        find(app.staticTexts["Adresse deines Servers"])
    }

    @MainActor
    private func isWide(_ wanted: Bool, line: UInt = #line) {
        for _ in 0..<20 where (app.frame.width > app.frame.height) != wanted { usleep(250_000) }
        XCTAssertEqual(app.frame.width > app.frame.height, wanted, line: line)
    }

    /// app.swipeRight() ends up beside the screen while that is turned and the phone is not. Places given like this do not.
    @MainActor
    private func swipeFlow(from: Double, to: Double) {
        let start = app.coordinate(withNormalizedOffset: CGVector(dx: from, dy: 0.5))
        start.press(forDuration: 0, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: to, dy: 0.5)), withVelocity: .fast, thenHoldForDuration: 0)
    }

    @MainActor
    private func flow(_ picture: String? = nil) {
        find(app.buttons["Geldfluss anzeigen"]).tap()
        find(app.buttons["Schließen"])
        sleep(1)  // until it has turned
        if let picture { shot(picture) }
    }

    /// On a slow Mac the keyboard takes some seconds to come up, and typing before that fails.
    @MainActor
    private func type(_ text: String, into field: XCUIElement, line: UInt = #line) {
        find(field, line: line).tap()
        _ = app.keyboards.firstMatch.waitForExistence(timeout: 20)
        field.typeText(text)
    }

    @MainActor @discardableResult
    private func find(_ element: XCUIElement, line: UInt = #line) -> XCUIElement {
        let there = element.waitForExistence(timeout: 20)
        if !there { shot("fehler") }
        XCTAssertTrue(there, "\(element) fehlt", line: line)
        return element
    }

    @MainActor
    private func gone(_ element: XCUIElement, line: UInt = #line) {
        let away = expectation(for: NSPredicate(format: "exists == false"), evaluatedWith: element)
        let result = XCTWaiter().wait(for: [away], timeout: 10)
        if result != .completed { shot("fehler") }
        XCTAssertEqual(result, .completed, "\(element) ist noch da", line: line)
    }

    @MainActor
    private func shot(_ name: String) {
        let picture = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        picture.name = name
        picture.lifetime = .keepAlways
        add(picture)
    }
}
