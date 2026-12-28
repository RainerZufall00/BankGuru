import Foundation
import XCTest

@testable import BankGuruKit

func fixture<T: Decodable>(_ name: String, _: T.Type = T.self) throws -> T {
    let url = try XCTUnwrap(Bundle.module.url(forResource: name, withExtension: "json", subdirectory: "Fixtures"))
    return try Server.decoder.decode(T.self, from: Data(contentsOf: url))
}

final class KitTests: XCTestCase {
    func testAnswersOfTheServer() throws {
        XCTAssertTrue(try fixture("status", ServerStatus.self).passwordLogin)
        XCTAssertEqual(try fixture("me", Me.self).spaces.map(\.name), ["Privat", "Family"])
        let o: Overview = try fixture("overview")
        XCTAssertEqual(o.review.first?.suggestions.count, 3)
        XCTAssertEqual(o.limits.map(\.isOver), [true, false])
        XCTAssertEqual(try fixture("transactions", BookingPage.self).items.count, 4)
        XCTAssertNotNil(try fixture("group", [Booking].self)[0].shownAmount)
        XCTAssertEqual(try fixture("accounts", [Account].self).filter(\.isDepot).first?.holdings.count, 2)
        XCTAssertEqual(try fixture("contracts", [Contract].self).count, 3)
        XCTAssertEqual(try fixture("wealth", Wealth.self).points.count, 4)
    }

    func testAmounts() {
        let cases: [(Int, String, String)] = [
            (0, "0,00", "0"), (-5423, "−54,23", "−54"), (100_000, "1.000,00", "1.000"), (-49, "−0,49", "0"),
            (123_456_789, "1.234.567,89", "1.234.568"), (99_999, "999,99", "1.000"),
        ]
        for (cents, exact, whole) in cases {
            XCTAssertEqual(Format.euro(cents), exact + "\u{a0}€")
            XCTAssertEqual(Format.euro(cents, whole: true), whole + "\u{a0}€")
        }
        XCTAssertEqual(Format.fullDay("2026-12-04"), "04.12.2026")
        XCTAssertEqual(Format.month("2026-03"), "März 2026")
        XCTAssertEqual(Format.shift(month: "2026-01", by: -1), "2025-12")
        XCTAssertEqual(Format.shift(month: "2026-12", by: 1), "2027-01")
    }

    func testAddresses() throws {
        for (typed, url) in [
            "192.168.1.5:8000": "http://192.168.1.5:8000", "guru.example.de": "https://guru.example.de",
            " https://guru.example.de/mehr/ ": "https://guru.example.de", "nas.local:8000": "http://nas.local:8000",
            "http://100.70.1.2:8000/": "http://100.70.1.2:8000",
        ] {
            XCTAssertEqual(try ServerAddress.parse(typed).absoluteString, url)
        }
        for wrong in ["", "http://guru.example.de", "http://8.8.8.8", "ftp://192.168.1.5", "http://10.0.0.1.example.de", "https://a:b@guru.de"] {
            XCTAssertThrowsError(try ServerAddress.parse(wrong), wrong)
        }
    }

    func testCallback() throws {
        XCTAssertEqual(try Server.code(from: URL(string: "bankguru://anmeldung?code=abc")!), "abc")
        XCTAssertThrowsError(try Server.code(from: URL(string: "bankguru://anmeldung?fehler=Nicht%20verkn%C3%BCpft")!)) {
            XCTAssertEqual($0.localizedDescription, "Nicht verknüpft")
        }
    }

    func testQuestionForTheModel() throws {
        let t = try XCTUnwrap(fixture("overview", Overview.self).review.first)
        let categories: [BookingCategory] = try fixture("categories")
        let q = try XCTUnwrap(SortingQuestion(t, categories: categories))
        XCTAssertTrue(q.prompt.contains("SUMUP *MARKTSTAND") && q.prompt.contains("31,40"))
        XCTAssertEqual(q.choices.last, SortingQuestion.unsure)
        XCTAssertNil(q.category(for: SortingQuestion.unsure))
        let idea = try XCTUnwrap(q.category(for: q.choices[0]))
        XCTAssertEqual(buttons(idea: idea, server: t.suggestions).first, idea)
        XCTAssertEqual(buttons(idea: t.suggestions[1], server: t.suggestions).map(\.id), [8, 9, 16])
        XCTAssertNil(SortingQuestion(t, categories: []))
    }

    func testNoticesComeOnce() throws {
        let o: Overview = try fixture("overview")
        var notices = Notices()
        XCTAssertEqual(notices.update(with: o).map(\.id), ["offen", "limit"])
        XCTAssertEqual(notices.update(with: o), [])
        XCTAssertFalse(Notices().openCount > 0)
    }
}

/// Runs against "e2e/server.py --demo" after prepare.py: BANKGURU_TEST_SERVER=http://127.0.0.1:8766 swift test
final class ServerTests: XCTestCase {
    func testWholeRound() async throws {
        guard let text = ProcessInfo.processInfo.environment["BANKGURU_TEST_SERVER"] else {
            throw XCTSkip("BANKGURU_TEST_SERVER ist nicht gesetzt")
        }
        let address = try ServerAddress.parse(text)
        let nobody = Server(address: address)
        let ready = try await nobody.status().ready
        XCTAssertTrue(ready)
        do {
            _ = try await nobody.me()
            XCTFail("needs a login")
        } catch let e as ServerError { XCTAssertTrue(e.needsLogin) }
        do {
            _ = try await nobody.login(username: "demo", password: "falsch")
            XCTFail("wrong password")
        } catch let e as ServerError { XCTAssertEqual(e.message, "Name oder Passwort stimmt nicht.") }

        let server = Server(address: address, token: try await nobody.login(username: "demo", password: "demo-passwort"))
        let me = try await server.me()
        let space = me.spaces[0].id
        let o = try await server.overview(space: space, month: Format.month(of: Date()))
        for g in o.expense { _ = try await server.group(space: space, month: o.month, side: "expense", name: g.name) }
        let found = try await server.transactions(space: nil, search: "rewe + 1").total
        XCTAssertEqual(found, 0)
        let shops = try await server.transactions(space: nil, search: "rewe")
        XCTAssertGreaterThan(shops.total, 0)
        let t = shops.items[0], old = t.categoryId
        let opened = try await server.sort(t.id, into: nil)
        XCTAssertNil(opened.categoryId)
        let sorted = try await server.sort(t.id, into: old)
        XCTAssertEqual(sorted.categoryId, old)
        let categories = try await server.categories()
        XCTAssertFalse(categories.isEmpty)
        let accounts = try await server.accounts()
        XCTAssertEqual(accounts.count, 6)
        _ = try await server.contracts(space: nil)
        _ = try await server.wealth(space: nil)
        let banks = try await server.connections()
        var job = try await server.startFetch(banks[0].id)
        var answered = 0
        for _ in 0..<100 where !job.isOver {
            if let prompt = job.prompt {
                XCTAssertEqual(prompt.kind, "tan")
                try await server.answer(job.id, prompt: prompt.id, value: "654321")
                answered += 1
            }
            try await Task.sleep(nanoseconds: 100_000_000)
            job = try await server.job(job.id)
        }
        XCTAssertEqual(job.state, "done", job.message)
        XCTAssertEqual(answered, 1)
        XCTAssertEqual(job.result.new, 0)
        try await server.logout()
        do {
            _ = try await server.me()
            XCTFail("logged out")
        } catch let e as ServerError { XCTAssertTrue(e.needsLogin) }
    }
}
