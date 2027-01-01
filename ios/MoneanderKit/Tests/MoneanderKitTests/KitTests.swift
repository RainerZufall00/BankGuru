import Foundation
import XCTest

@testable import MoneanderKit

func fixture<T: Decodable>(_ name: String, _: T.Type = T.self) throws -> T {
    let url = try XCTUnwrap(Bundle.module.url(forResource: name, withExtension: "json", subdirectory: "Fixtures"))
    return try Server.decoder.decode(T.self, from: Data(contentsOf: url))
}

/// Both sides fill the trunk, and nothing overlaps or leaves the picture.
func check(_ flow: MoneyFlow, _ height: Double, isWhole: Bool = true, line: UInt = #line) {
    for side in [flow.from, flow.to] {
        if isWhole { XCTAssertEqual(side.reduce(0) { $0 + $1.thickness }, flow.thickness, accuracy: 0.01, line: line) }
        XCTAssertEqual(side.first?.trunk ?? -1, flow.top, accuracy: 0.01, line: line)
        XCTAssertGreaterThanOrEqual(side.first?.top ?? -1, -0.01, line: line)
        XCTAssertLessThanOrEqual(side.last.map { $0.top + $0.height } ?? 9999, height + 0.01, line: line)
        for (one, next) in zip(side, side.dropFirst()) {
            XCTAssertEqual(one.top + one.height, next.top, accuracy: 0.01, line: line)
            XCTAssertEqual(one.trunk + one.thickness, next.trunk, accuracy: 0.01, line: line)
            XCTAssertLessThan(one.edge + one.thickness, next.edge, line: line)
        }
    }
}

final class KitTests: XCTestCase {
    func testAnswersOfTheServer() throws {
        XCTAssertTrue(try fixture("status", ServerStatus.self).passwordLogin)
        XCTAssertEqual(try fixture("me", Me.self).spaces.map(\.name), ["Privat", "Family"])
        let o: Overview = try fixture("overview")
        XCTAssertEqual(o.review.first?.suggestions.count, 3)
        XCTAssertEqual(o.limits.map(\.isOver), [true, false])
        XCTAssertEqual(o.history?.map(\.left), [-18763, 6758, 10023])
        XCTAssertEqual(o.shifted?.first?.transferAccount, "Tagesgeld")
        if Texts.isGerman {
            let day = Date(timeIntervalSince1970: 1_798_200_000)
            XCTAssertEqual(Format.balance(o, now: day), "Auf deinen Alltagskonten sind jetzt 1.497\u{a0}€, 1.400\u{a0}€ weniger als am Monatsanfang.")
        }
        XCTAssertEqual(try fixture("transactions", BookingPage.self).items.count, 4)
        XCTAssertNotNil(try fixture("group", [Booking].self)[0].shownAmount)
        XCTAssertEqual(try fixture("accounts", [Account].self).filter(\.isDepot).first?.holdings.count, 2)
        let contracts: [Contract] = try fixture("contracts")
        XCTAssertEqual(contracts.map { $0.term?.remind }, [nil, true, nil])
        XCTAssertEqual(o.forecast?.free, 2724)
        XCTAssertEqual(o.coming.map(\.title), ["Spotify AB", "Autoversicherung", tr("Übertrag: \("Tagesgeld")")])
        XCTAssertEqual(try fixture("wealth", Wealth.self).points.count, 4)
    }

    func testTrips() throws {
        let o: Overview = try fixture("overview")
        // A trip may be named like a category and is still an entry of its own.
        let same = o.expense.filter { $0.name == "Lebensmittel" }
        XCTAssertEqual(same.map(\.id), ["#1", "Lebensmittel"])
        XCTAssertTrue(Format.compare(same[0]).contains(tr("zählt extra, nicht zum normalen Monat")))
        guard Texts.isGerman else { return }
        let trip = try XCTUnwrap(fixture("trips", [Trip].self).first)
        XCTAssertEqual([trip.period, trip.name], ["08.11. bis 15.11.2026", "Urlaub Gardasee"])
        let detail: TripDetail = try fixture("trip")
        XCTAssertEqual([detail.suggested.count, detail.around.count, detail.items.count], [1, 1, 3])
        XCTAssertEqual(detail.items[0].tags.map(\.name), ["Urlaub Gardasee"])
        XCTAssertEqual(Format.iso(Date(timeIntervalSince1970: 0), calendar: Calendar(identifier: .gregorian)).count, 10)
    }

    func testFlowOfMoney() throws {
        let o: Overview = try fixture("overview")
        let flow = MoneyFlow(o, height: 300, line: 30)
        XCTAssertEqual(flow.from.map(\.entry.amount), [342_000, 8640])
        XCTAssertEqual(flow.to.map(\.entry.kind), [.expense, .expense, .expense, .expense, .expense, .saving, .due, .left])
        XCTAssertEqual(flow.to.suffix(2).map(\.entry.amount), [7299, 2724])
        XCTAssertEqual(Set(flow.to.map(\.id)).count, 8)  // also with a trip that is named like a category
        check(flow, 300, isWhole: false)  // the file leaves out some expenses

        // Many small categories become one entry.
        func slice(_ name: String, _ amount: Int) -> Slice { .init(name: name, amount: amount, normal: nil, above: false, open: false, tag: nil) }
        let many = (1...20).map { slice("\($0)", 10_000 / $0) }, sum = many.reduce(0) { $0 + $1.amount }
        func month(income: [Slice], used: Int) -> Overview {
            Overview(
                month: "2026-11", income: income, expense: many, saving: [], earned: sum - used, spent: sum, saved: 0, left: 0, limits: [], coming: [], trips: [],
                firstMonth: "2026-06", lastMonth: "2026-12", review: [], reviewCount: 0, fromBalance: used)
        }
        let short = MoneyFlow(month(income: (1...6).map { slice("\($0)", (sum - 3000) / 6) }, used: 3000 + (sum - 3000) % 6), height: 300, line: 30)
        XCTAssertEqual(short.from.map(\.entry.name), ["1", "2", "3", tr("Weitere Eingänge")])
        XCTAssertEqual(short.to.count, 8)
        XCTAssertEqual(short.to.last?.entry.name, tr("Weitere Kategorien"))
        XCTAssertNil(short.to.last?.entry.slice)
        check(short, 300)
        let onlySpent = MoneyFlow(month(income: [], used: sum), height: 700, line: 30)
        XCTAssertEqual(onlySpent.from.map(\.entry.kind), [.used])
        XCTAssertEqual(onlySpent.to.count, 14)
        check(onlySpent, 700)
    }

    func testNextMonth() throws {
        let o: Overview = try fixture("overview")  // 2026-06 to 2026-12
        XCTAssertEqual(o.month(from: "2026-12", by: -1, today: "2026-12"), "2026-11")
        XCTAssertNil(o.month(from: "2026-12", by: 1, today: "2026-12"))
        XCTAssertEqual(o.month(from: "2026-12", by: 1, today: "2027-01"), "2027-01")
        XCTAssertNil(o.month(from: "2026-06", by: -1, today: "2026-12"))
        // Before the first month of another space there is only the way ahead.
        XCTAssertEqual(o.month(from: "2026-02", by: 1, today: "2026-12"), "2026-03")
        XCTAssertNil(o.month(from: "2026-02", by: -1, today: "2026-12"))
    }

    func testForecastAndTerms() throws {
        try XCTSkipUnless(Texts.isGerman)
        XCTAssertEqual(
            Format.forecast(.init(now: 10_000, income: 0, costs: 2500, free: 7500)), "Stand heute 100\u{a0}€, es gehen noch etwa 25\u{a0}€ ab.")
        XCTAssertEqual(
            Format.forecast(.init(now: -10_000, income: 50_000, costs: 0, free: 40_000)), "Stand heute −100\u{a0}€, es kommen noch etwa 500\u{a0}€ dazu.")
        func term(_ renews: Int, end: String = "2027-02-20", stops: Bool = false, cancelled: Bool = false) -> String {
            Format.term(.init(until: "2027-02-20", end: end, deadline: stops ? nil : "2027-01-20", renews: renews, stops: stops, cancelled: cancelled, remind: false))
        }
        XCTAssertEqual(term(12), "kündbar bis 20.01.2027")
        XCTAssertEqual(term(1), "kündbar bis 20.01.2027")
        XCTAssertEqual(term(1, end: "2027-04-20"), "monatlich kündbar")
        XCTAssertEqual(term(0, stops: true), "endet am 20.02.2027")
        XCTAssertEqual(term(12, stops: true, cancelled: true), "gekündigt zum 20.02.2027")
        let texts = [1, 6, 24].map { Format.deadline(.init(id: 1, name: "", deadline: "2027-01-20", end: "2027-02-20", renews: $0)) }
        XCTAssertTrue(texts[0].contains("jeden Monat kündbar"))
        XCTAssertTrue(texts[1].hasSuffix("am 20.02.2027 um 6 Monate.") && texts[2].hasSuffix("um 2 Jahre."))
        XCTAssertEqual(Format.problem(.init(id: 1, name: "DKB", kind: "expiring", days: 1)), "Die Erlaubnis bei „DKB“ endet in 1 Tag. Erneuere sie im Browser.")
        XCTAssertEqual(Set(["expired", "expiring", "failing", "forgotten"].map { Format.problem(.init(id: 1, name: "DKB", kind: $0, days: 0)) }).count, 4)
    }

    func testEnglish() throws {
        try XCTSkipIf(Texts.isGerman, "MONEANDER_LANGUAGE=en")
        XCTAssertEqual([-5423, 123_456_789, -49, 0].map { Format.euro($0) }, ["−€54.23", "€1,234,567.89", "−€0.49", "€0.00"])
        XCTAssertEqual([-49, 99_999].map { Format.euro($0, whole: true) }, ["€0", "€1,000"])
        XCTAssertEqual(Format.fullDay("2026-12-04"), "4 Dec 2026")
        XCTAssertEqual(Format.month("2026-03"), "March 2026")
        XCTAssertEqual([1, 3].map { Format.count($0, "neuer Umsatz", "neue Umsätze") }, ["1 new transaction", "3 new transactions"])
        XCTAssertEqual(tr("\("{1}") von \("}{0}")"), "{1} of }{0}")
        let trip = try XCTUnwrap(fixture("trips", [Trip].self).first)
        XCTAssertEqual(trip.period, "8 Nov to 15 Nov 2026")
    }

    func testAmounts() throws {
        try XCTSkipUnless(Texts.isGerman)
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
        XCTAssertEqual(Format.month("2026-12", short: true), "Dez 2026")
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
        XCTAssertEqual(try Server.code(from: URL(string: "moneander://anmeldung?code=abc")!), "abc")
        XCTAssertThrowsError(try Server.code(from: URL(string: "moneander://anmeldung?fehler=Nicht%20verkn%C3%BCpft")!)) {
            XCTAssertEqual($0.localizedDescription, "Nicht verknüpft")
        }
    }

    func testQuestionForTheModel() throws {
        let t = try XCTUnwrap(fixture("overview", Overview.self).review.first)
        let categories: [BookingCategory] = try fixture("categories")
        let q = try XCTUnwrap(SortingQuestion(t, categories: categories))
        XCTAssertTrue(q.prompt.contains("SUMUP *MARKTSTAND") && q.prompt.contains(Texts.isGerman ? "31,40" : "31.40"))
        XCTAssertEqual(q.choices.last, SortingQuestion.unsure)
        XCTAssertNil(q.category(for: SortingQuestion.unsure))
        let idea = try XCTUnwrap(q.category(for: q.choices[0]))
        XCTAssertEqual(buttons(idea: idea, server: t.suggestions).first, idea)
        XCTAssertEqual(buttons(idea: t.suggestions[1], server: t.suggestions).map(\.id), [8, 9, 16])
        XCTAssertNil(SortingQuestion(t, categories: []))
    }

    func testWhatSomeoneTypes() {
        for (text, cents) in [
            ("300", 30_000), ("12,5", 1250), ("12.50", 1250), ("1.250", 125_000), ("1.250,50 €", 125_050), ("1,250.5", 125_050), (",99", 99), ("7,", 700),
        ] { XCTAssertEqual(Format.cents(text), cents, text) }
        for text in ["", " ", "abc", "-5", "12a", ",", "1234567890123"] { XCTAssertNil(Format.cents(text), text) }
        for cents in [30_000, 1250, 5, 123_456] { XCTAssertEqual(Format.cents(Format.typed(cents)), cents) }
    }

    func testQuestionsAboutCategories() throws {
        func c(_ id: Int, _ name: String, _ kind: String = "expense", hidden: Int = 0, used: Int = 0) -> BookingCategory {
            BookingCategory(id: id, spaceId: 1, name: name, kind: kind, hidden: hidden, used: used, monthLimit: nil)
        }
        let all = [
            c(1, "Lebensmittel", used: 9), c(2, "Restaurant", used: 3), c(3, "Gehalt", "income"), c(4, "Food", used: 5), c(5, "Essen gehen", used: 7),
            c(6, "Alt", hidden: 1), c(7, "Dining"),
        ]
        let tidy = Tidy(
            pairs: [.init(keep: 5, drop: 7, reason: "")], apart: [[2, 4]],
            categories: all.filter { $0.hidden == 0 }.map { .init(id: $0.id, own: $0.id > 3, payees: $0.id == 4 ? ["Rewe", "Lidl"] : []) })
        let questions = AlikeQuestion.all(tidy, categories: all)
        // Only for the own ones, and never about what is settled already, hidden or of another kind.
        XCTAssertEqual(questions.map(\.category.id), [4, 5])
        XCTAssertEqual(questions[0].choices, ["Lebensmittel", "Essen gehen", "Dining", AlikeQuestion.none])
        XCTAssertEqual(questions[1].choices, ["Lebensmittel", "Restaurant", "Food", AlikeQuestion.none])
        XCTAssertTrue(questions[0].prompt.contains("Food (Rewe, Lidl)\n"))
        XCTAssertNil(questions[0].twin(for: AlikeQuestion.none))
        let twin = try XCTUnwrap(questions[0].twin(for: "Lebensmittel")), pair = Tidy.pair(questions[0].category, twin, reason: "")
        XCTAssertEqual([pair.keep, pair.drop], [1, 4])
        let same = SameQuestion(questions[0].category, twin, tidy)
        XCTAssertEqual(same.choices.map(same.isYes), [true, false])
        XCTAssertTrue(tidy.settles(4, 2) && tidy.settles(7, 5) && !tidy.settles(4, 1))
        XCTAssertEqual(pair.merging(4, into: 2).map { [$0.keep, $0.drop] }, [1, 2])
        XCTAssertEqual(pair.merging(3, into: 2), pair)
        XCTAssertNil(pair.merging(1, into: 4))
        XCTAssertNil(pair.merging(4, into: nil))
    }

    func testPossibleDuplicate() throws {
        let url = try XCTUnwrap(Bundle.module.url(forResource: "categories", withExtension: "json", subdirectory: "Fixtures"))
        let categories = try Server.decoder.decode([BookingCategory].self, from: Data(contentsOf: url))
        let page = try XCTUnwrap(Bundle.module.url(forResource: "transactions", withExtension: "json", subdirectory: "Fixtures"))
        var json = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: page)) as? [String: Any])
        var items = try XCTUnwrap(json["items"] as? [[String: Any]])
        items[0]["duplicate"] = ["date": "2026-12-24", "payee": "", "purpose": "Kartenzahlung"]
        json["items"] = items
        let bookings = try Server.decoder.decode(BookingPage.self, from: JSONSerialization.data(withJSONObject: json)).items
        XCTAssertEqual(bookings[0].duplicate?.title, "Kartenzahlung")
        XCTAssertEqual(bookings[0].place, tr("Doppelt?"))
        XCTAssertNil(SortingQuestion(bookings[0], categories: categories))
        XCTAssertNil(bookings[1].duplicate)
    }

    func testNoticesComeOnce() throws {
        let o: Overview = try fixture("overview")
        var notices = Notices()
        let day = Date(timeIntervalSince1970: 1_798_200_000)  // 2026-12-25
        let told = notices.update(with: o, now: day)
        XCTAssertEqual(told.map(\.id), ["offen", "limit", "bank", "frist"])
        XCTAssertFalse(told.contains { $0.text.contains("DKB") || $0.text.contains("Autoversicherung") })
        XCTAssertEqual(notices.update(with: o, now: day), [])
        // The deadline once more in its last week
        let late = day.addingTimeInterval(20 * 86_400)
        XCTAssertEqual(notices.update(with: o, now: late).map(\.id), ["frist"])
        XCTAssertEqual(notices.update(with: o, now: late), [])
        // An older server knows neither.
        var old = o
        (old.banks, old.deadlines, old.forecast) = (nil, nil, nil)
        XCTAssertEqual(notices.update(with: old, now: late), [])
        XCTAssertFalse(Notices().openCount > 0)
    }
}

/// Runs against "e2e/server.py --demo" after prepare.py: MONEANDER_TEST_SERVER=http://127.0.0.1:8766 swift test
final class ServerTests: XCTestCase {
    /// The demo has to work on any day, also on the first of a month and in January.
    func testDemoOnEveryDay() async throws {
        for day in stride(from: 0, to: 420, by: 13) {
            let now = Date(timeIntervalSince1970: 1_798_800_000 + Double(day) * 86_400), today = Format.iso(now)
            let demo = Server(demoOn: now)
            for space in [nil, 1, 2] {
                let o = try await demo.overview(space: space, month: Format.month(of: now))
                XCTAssertEqual(o.history?.last?.left, o.earned - o.spent - o.saved, today)
                XCTAssertEqual(max(o.left, 0) - (o.fromBalance ?? 0), o.earned - o.spent - o.saved, today)
                XCTAssertEqual(o.history?.last?.balance, o.balance, today)
                XCTAssertEqual(o.shifted?.count, space == 2 ? 0 : 1, today)
                XCTAssertFalse(o.income.isEmpty && space != 2, today)
                // The forecast is what the list says, and the list only looks ahead.
                XCTAssertEqual(o.forecast == nil, o.coming.isEmpty, today)
                XCTAssertTrue(o.coming.allSatisfy { $0.next > today && $0.next.hasPrefix(o.month) }, today)
                if let f = o.forecast {
                    XCTAssertEqual(f.now, o.earned - o.spent - o.saved, today)
                    XCTAssertEqual(f.free - f.now, o.coming.reduce(0) { $0 + ($1.counts ?? $1.amount) }, today)
                }
                XCTAssertEqual(o.deadlines?.count, space == 2 ? 0 : 1, today)
                if !o.expense.isEmpty { check(MoneyFlow(o, height: 310, line: 30), 310) }
                for (side, slices) in [("income", o.income), ("expense", o.expense), ("saving", o.saving)] {
                    for slice in slices {
                        let sum = try await demo.group(space: space, month: o.month, side: side, slice: slice).reduce(0) { $0 + $1.amount }
                        XCTAssertEqual(abs(sum), slice.amount, "\(today) \(slice.name)")
                    }
                }
                let page = try await demo.transactions(space: space)
                XCTAssertTrue(page.items.allSatisfy { $0.date <= today })
                let wealth = try await demo.wealth(space: space).points
                let accounts = try await demo.accounts().filter { space == nil || $0.spaceId == space }
                XCTAssertEqual(wealth.last?.total, accounts.reduce(0) { $0 + $1.balance }, today)
            }
        }
    }

    func testDemoTakesChanges() async throws {
        let demo = Server(demoOn: Date(timeIntervalSince1970: 1_798_200_000)), month = "2026-12"
        XCTAssertTrue(demo.isDemo)
        let before = try await demo.overview(space: 1, month: month)
        XCTAssertEqual(before.reviewCount, 3)
        XCTAssertFalse(before.coming.isEmpty)
        let deadline = try XCTUnwrap(before.deadlines?.first)
        try await demo.decide(contract: deadline.id, cancelled: true)
        let decided = try await demo.overview(space: 1, month: month), contracts = try await demo.contracts(space: 1)
        XCTAssertEqual(decided.deadlines, [])
        XCTAssertEqual(contracts.compactMap { $0.term?.cancelled }, [true])
        let first = before.review[0], choice = first.suggestions[0]
        let sorted = try await demo.sort(first.id, into: choice.id)
        XCTAssertEqual(sorted.category, choice.name)
        let after = try await demo.overview(space: 1, month: month)
        XCTAssertEqual(after.reviewCount, 2)
        XCTAssertEqual(after.spent, before.spent)
        let reopened = try await demo.sort(first.id, into: nil)
        XCTAssertTrue(reopened.open)

        let (trip, detail) = try await demo.trip(before.trips[0].id)
        XCTAssertEqual([detail.suggested.count, detail.around.count], [1, 1])
        try await demo.change(trip: trip.id, add: detail.suggested.map(\.id), skip: detail.around.map(\.id))
        let (fuller, rest) = try await demo.trip(trip.id)
        XCTAssertEqual(fuller.total, trip.total - detail.suggested[0].amount)
        XCTAssertTrue(rest.suggested.isEmpty && rest.around.isEmpty)
        let id = try await demo.addTrip(name: "Umbau", separate: true, start: nil, end: nil, space: 2)
        try await demo.change(trip: id, add: [detail.suggested[0].id])
        let trips = try await demo.trips()
        XCTAssertEqual(trips.map(\.count), [1, trip.count])

        // Two categories for the same are merged, and nothing is lost.
        let tidy = try await demo.tidy(space: 1), old = try await demo.categories()
        let same = try XCTUnwrap(tidy.pairs.first)
        XCTAssertEqual(tidy.pairs.count, 1)
        XCTAssertEqual(AlikeQuestion.all(tidy, categories: old.filter { $0.spaceId == 1 }).map(\.category.name), [tr("Auswärts essen")])
        try await demo.remove(category: same.keep, into: same.drop)
        let merged = try await demo.categories(), left = try await demo.tidy(space: 1), kept = merged.first { $0.id == same.drop }
        XCTAssertEqual(merged.count, old.count - 1)
        XCTAssertEqual(kept?.used, old.filter { [same.keep, same.drop].contains($0.id) }.reduce(0) { $0 + ($1.used ?? 0) })
        XCTAssertEqual(kept?.monthLimit, 32_000)
        XCTAssertEqual(left.pairs, [])
        try await demo.save(category: same.drop, name: tr("Lebensmittel"), kind: "expense", hidden: true, limit: nil, space: 1)
        try await demo.save(category: nil, name: "Garten", kind: "expense", hidden: false, limit: 5000, space: 1)
        let changed = try await demo.categories()
        XCTAssertEqual(changed.first { $0.id == same.drop }.map { [$0.hidden, $0.monthLimit ?? 0] }, [1, 0])
        XCTAssertEqual(changed.first { $0.name == "Garten" }?.monthLimit, 5000)
        do {
            try await demo.save(category: nil, name: "Garten ", kind: "expense", hidden: false, limit: nil, space: 1)
            XCTFail("the name is taken")
        } catch let e as ServerError { XCTAssertEqual(e.status, 400) }
        try await demo.keepApart(301, 100)
        let apart = try await demo.tidy(space: 1)
        XCTAssertTrue(apart.settles(100, 301))

        let found = try await demo.transactions(space: nil, search: Texts.isGerman ? "seeblick 480" : "lakeview 480")
        XCTAssertEqual(found.total, 1)
        let all = try await demo.transactions(space: nil), next = try await demo.transactions(space: nil, offset: 60)
        XCTAssertEqual(all.items.count, 60)
        XCTAssertTrue(Set(all.items.map(\.id)).isDisjoint(with: next.items.map(\.id)))

        for new in [1, 0] {
            let job = try await demo.startFetch(1)
            try await demo.answer(job.id, prompt: job.prompt!.id, value: "1")
            let done = try await demo.job(job.id)
            XCTAssertEqual(done.result.new, new)
        }
        let more = try await demo.transactions(space: nil)
        XCTAssertEqual(more.total, all.total + 1)
        try await demo.logout()
    }

    func testWholeRound() async throws {
        guard let text = ProcessInfo.processInfo.environment["MONEANDER_TEST_SERVER"] else {
            throw XCTSkip("MONEANDER_TEST_SERVER ist nicht gesetzt")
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
        } catch let e as ServerError { XCTAssertEqual(e.message, Texts.isGerman ? "Name oder Passwort stimmt nicht." : "The name or password is wrong.") }

        let server = Server(address: address, token: try await nobody.login(username: "demo", password: "demo-passwort"))
        let me = try await server.me()
        let space = me.spaces[0].id
        let o = try await server.overview(space: space, month: Format.month(of: Date()))
        for g in o.expense { _ = try await server.group(space: space, month: o.month, side: "expense", slice: g) }
        let found = try await server.transactions(space: nil, search: "rewe + 1").total
        XCTAssertEqual(found, 0)
        let shops = try await server.transactions(space: nil, search: "rewe")
        XCTAssertGreaterThan(shops.total, 0)
        let t = shops.items[0], old = t.categoryId
        let opened = try await server.sort(t.id, into: nil)
        XCTAssertNil(opened.categoryId)
        let sorted = try await server.sort(t.id, into: old)
        XCTAssertEqual(sorted.categoryId, old)
        // The trip of the demo data, and one of our own
        let trips = try await server.trips()
        XCTAssertTrue(trips.contains { $0.name == "Urlaub Gardasee" })
        let made = try await server.addTrip(name: "Test \(Date().timeIntervalSince1970)", separate: true, start: "2020-01-01", end: "2020-01-05", space: t.spaceId)
        try await server.change(trip: made, add: [t.id])
        let (trip, detail) = try await server.trip(made)
        XCTAssertEqual(trip.total, -t.amount)
        XCTAssertEqual(detail.items.map(\.id), [t.id])
        let month = try await server.overview(space: t.spaceId, month: String(t.date.prefix(7)))
        let slice = try XCTUnwrap(month.expense.first { $0.tag == made })
        let inside = try await server.group(space: t.spaceId, month: month.month, side: "expense", slice: slice)
        XCTAssertEqual(inside.map(\.id), [t.id])
        try await server.change(trip: made, remove: [t.id])
        let free = try await server.transaction(t.id)
        XCTAssertEqual(free.tags, [])
        // A category that means the same as another one, merged, then one that is deleted
        func own(_ name: String) async throws -> BookingCategory? { try await server.categories().first { $0.name == name && $0.spaceId == space } }
        try await server.save(category: nil, name: "Supermarkt", kind: "expense", hidden: false, limit: 1250, space: space)
        let extra = try await own("Supermarkt"), tidy = try await server.tidy(space: space)
        XCTAssertEqual(extra?.monthLimit, 1250)
        let same = try XCTUnwrap(tidy.pairs.first { $0.drop == extra?.id })
        XCTAssertFalse(tidy.payees(of: same.keep).isEmpty)
        try await server.keepApart(same.drop, same.keep)
        let settled = try await server.tidy(space: space)
        XCTAssertTrue(settled.pairs.isEmpty && settled.settles(same.keep, same.drop))
        try await server.save(category: same.drop, name: "Markt", kind: "expense", hidden: true, limit: nil, space: space)
        let renamed = try await own("Markt")
        XCTAssertEqual(renamed.map { [$0.hidden, $0.used ?? -1, $0.monthLimit ?? 0] }, [1, 0, 0])
        try await server.remove(category: same.drop, into: same.keep)
        try await server.save(category: nil, name: "Markt", kind: "income", hidden: false, limit: nil, space: space)
        if let second = try await own("Markt") { try await server.remove(category: second.id, into: nil) }
        let gone = try await own("Markt")
        XCTAssertNil(gone)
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
