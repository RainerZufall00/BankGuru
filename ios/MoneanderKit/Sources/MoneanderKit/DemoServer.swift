import Foundation

/// A server inside the app with invented data, to look around without an own one.
/// It counts like the real one. Nothing is saved, and nothing leaves the phone.
actor DemoServer {
    private var data: DemoData

    init(today: Date) { data = DemoData(today: today) }

    func answer(_ method: String, _ path: String, _ query: [String: String], _ body: Data?) throws -> Data {
        try data.answer(method, path, query, body)
    }
}

private struct DemoData {
    private struct Entry {
        var id = 0
        let date: String
        let amount: Int
        let payee, purpose: String
        let account: Int
        var category: Int?
        var reason = ""
        var flow = "normal"
        /// Where a transfer goes to
        var other: Int?
        var guesses: [Int] = []
        var trips: [Int] = []
        var skipped: [Int] = []
    }

    private struct Place {
        let id: Int
        let name, kind: String
        let space: Int
    }

    private struct Category {
        let id, space: Int
        var name, kind: String
        var hidden = false
        var limit: Int?
        /// Does not come with the app
        var own = false
    }

    private struct Holiday {
        let id, space: Int
        let name: String
        let separate: Bool
        let start, end: String?
    }

    /// Paid every month on the same day
    private struct Regular {
        let day, amount: Int
        let payee, purpose, category: String
        let account: Int
        var before: Int?
    }

    private struct Key: Hashable {
        var isSaving = false
        let name: String
        var tag: Int?
    }

    private static let names: [(kind: String, names: [String])] = [
        ("income", [
            tr("Gehalt"), tr("Nebeneinkünfte"), tr("Rente & Sozialleistungen"), tr("Kindergeld & Elterngeld"), tr("Zinsen & Dividenden"), tr("Mieteinnahmen"),
            tr("Verkäufe"), tr("Geldgeschenke"), tr("Von Familie & Freunden"), tr("Erstattungen"), tr("Steuererstattung"), tr("Sonstige Einnahmen"),
        ]),
        ("expense", [
            tr("Miete & Wohnen"), tr("Strom, Gas & Wasser"), tr("Lebensmittel"), tr("Restaurant & Lieferdienst"), tr("Drogerie"), tr("Auto & Tanken"),
            tr("Bahn & ÖPNV"), tr("Internet & Handy"), tr("Versicherungen"), tr("Gesundheit"), tr("Abos & Streaming"), tr("Kleidung"),
            tr("Haushalt & Möbel"), tr("Freizeit & Sport"), tr("Urlaub & Reisen"), tr("Kinder"), tr("Geschenke & Spenden"), tr("Sonstiges"),
        ]),
        ("saving", [tr("Sparen & Anlegen")]),
    ]
    /// Two that mean the same as others, as after an import. The names of the first pair are known, the second is for the model.
    private static let own = [(tr("Supermarkt"), tr("Bäckerei Sonnenschein")), (tr("Auswärts essen"), tr("Café Morgenrot"))]
    private static let regular = [
        Regular(day: 1, amount: 284_000, payee: tr("Muster & Söhne GmbH"), purpose: tr("Lohn/Gehalt"), category: tr("Gehalt"), account: 1),
        Regular(day: 1, amount: -6300, payee: tr("Stadtbahn"), purpose: tr("Monatskarte"), category: tr("Bahn & ÖPNV"), account: 1),
        Regular(day: 2, amount: -89_000, payee: tr("Hausverwaltung Birkenweg"), purpose: tr("Miete"), category: tr("Miete & Wohnen"), account: 1),
        Regular(day: 4, amount: -9200, payee: tr("Stadtwerke"), purpose: tr("Abschlag Strom"), category: tr("Strom, Gas & Wasser"), account: 4),
        Regular(day: 8, amount: -3999, payee: tr("Glasfaser Nord"), purpose: tr("Internet"), category: tr("Internet & Handy"), account: 1),
        Regular(day: 14, amount: -1399, payee: tr("Filmabend Plus"), purpose: tr("Abo"), category: tr("Abos & Streaming"), account: 1, before: -1199),
        Regular(day: 21, amount: -5890, payee: tr("Sicher Versicherung"), purpose: tr("Haftpflicht und Hausrat"), category: tr("Versicherungen"), account: 1),
        Regular(day: 27, amount: -2490, payee: tr("Sportverein"), purpose: tr("Beitrag"), category: tr("Freizeit & Sport"), account: 1),
    ]
    /// payee, category, from, to (cents), times a month, account
    private static let often: [(String, String, Int, Int, Int, Int)] = [
        (tr("Markt am Eck"), tr("Lebensmittel"), 1800, 6400, 6, 1), (tr("Bäckerei Sonnenschein"), tr("Lebensmittel"), 320, 1150, 5, 1),
        (tr("Trattoria Limone"), tr("Restaurant & Lieferdienst"), 2800, 6100, 2, 1), (tr("Café Morgenrot"), tr("Restaurant & Lieferdienst"), 450, 1600, 3, 1),
        (tr("Drogerie Klee"), tr("Drogerie"), 700, 2600, 2, 1), (tr("Tankstelle Süd"), tr("Auto & Tanken"), 4800, 8200, 1, 1),
        (tr("Großmarkt"), tr("Lebensmittel"), 7000, 14_000, 2, 4), (tr("Möbelhaus"), tr("Haushalt & Möbel"), 3000, 11_000, 1, 4),
    ]
    private static let toOther = tr("Übertrag in anderen Bereich"), fromOther = tr("Übertrag aus anderem Bereich")
    private static let open = tr("Noch offen"), openIncome = tr("Noch offene Eingänge")

    private let spaces = [Space(id: 1, name: tr("Privat")), Space(id: 2, name: tr("Family"))]
    private let places = [
        Place(id: 1, name: tr("Girokonto"), kind: "giro", space: 1), Place(id: 2, name: tr("Tagesgeld"), kind: "savings", space: 1),
        Place(id: 3, name: tr("Depot"), kind: "depot", space: 1), Place(id: 4, name: tr("Haushaltskonto"), kind: "giro", space: 2),
    ]
    private static let limits = [(1, tr("Lebensmittel"), 32_000), (1, tr("Restaurant & Lieferdienst"), 11_000), (2, tr("Lebensmittel"), 30_000)]
    private var categories: [Category]
    private var apart: [[Int]] = []
    private let today: String
    /// Oldest first; the last one is running.
    private let months: [String]
    private var entries: [Entry] = []
    private var trips: [Holiday]
    private var lastFetch: String
    private var job = Job(id: "demo", state: "done", message: "", prompt: nil, notes: [], result: .init(new: 0, unsure: nil))
    private var hasFetched = false
    /// What was answered to the one deadline: cancelled, or goes on
    private var isCancelled: Bool?
    /// Always the same sequence, so that the demo looks the same every time.
    private var seed: UInt64 = 11

    init(today now: Date) {
        let today = Format.iso(now), month = Format.month(of: now)
        self.today = today
        lastFetch = today
        months = (0..<7).reversed().map { Format.shift(month: month, by: -$0) }
        categories = [1, 2].flatMap { space in
            Self.names.flatMap { kind, names in names.map { (kind, $0) } }.enumerated().map { n, c in
                Category(
                    id: space * 100 + n, space: space, name: c.1, kind: c.0,
                    limit: Self.limits.first { $0.0 == space && $0.1 == c.1 }?.2)
            }
        } + Self.own.enumerated().map { n, c in Category(id: 300 + n, space: 1, name: c.0, kind: "expense", own: true) }
        let away = Format.shift(month: month, by: -1)
        trips = [Holiday(id: 1, space: 1, name: tr("Urlaub am See"), separate: true, start: "\(away)-08", end: "\(away)-15")]
        fill(away: away)
    }

    // MARK: invented bookings

    private mutating func fill(away: String) {
        for (account, amount) in [(1, 240_000), (2, 620_000), (4, 45_000)] {
            add("\(months[0])-01", amount, tr("Anfangsbestand"), "", account, flow: "opening")
        }
        for (n, month) in months.enumerated() {
            for r in Self.regular {
                add(Self.day(month, r.day), n < 5 ? r.before ?? r.amount : r.amount, r.payee, r.purpose, r.account, r.category)
            }
            add("\(month)-03", -30_000, tr("Tagesgeld"), tr("Sparen"), 1, tr("Sparen & Anlegen"))
            add("\(month)-03", 30_000, tr("Girokonto"), tr("Sparen"), 2, flow: "transfer", other: 1)
            add("\(month)-05", -65_000, tr("Haushaltskonto"), tr("Haushaltsgeld"), 1, flow: "transfer", other: 4)
            add("\(month)-05", 65_000, tr("Girokonto"), tr("Haushaltsgeld"), 4, flow: "transfer", other: 1)
            for (payee, usual, low, high, times, account) in Self.often {
                let category = n < 2 ? Self.own.first { $0.1 == payee }?.0 ?? usual : usual
                for _ in 0..<times {
                    var day = random(2, 28)
                    // Nobody goes to the supermarket at home while on holiday.
                    if month == away, (8...18).contains(day) { day = 2 + day % 6 }
                    add(Self.day(month, day), -random(low, high), payee, tr("Kartenzahlung"), account, category)
                }
            }
        }
        // Reserves only change the account, not the month.
        add("\(months[6])-01", -120_000, tr("Tagesgeld"), tr("Rücklagen"), 1, flow: "transfer", other: 2)
        add("\(months[6])-01", 120_000, tr("Girokonto"), tr("Rücklagen"), 2, flow: "transfer", other: 1)
        let before = Format.shift(month: away, by: -1)
        let holiday: [(String, Int, Int, String, String, String)] = [
            (before, 6, -11_800, tr("Fernbahn"), tr("Fahrkarten"), tr("Bahn & ÖPNV")), (away, 8, -48_000, tr("Ferienwohnung Seeblick"), tr("Restzahlung"), tr("Urlaub & Reisen")),
            (away, 9, -4260, tr("Seeterrasse"), tr("Kartenzahlung"), tr("Restaurant & Lieferdienst")), (away, 11, -7800, tr("Bootsverleih"), tr("Kartenzahlung"), tr("Urlaub & Reisen")),
            (away, 13, -3100, tr("Bergbahn"), tr("Kartenzahlung"), tr("Urlaub & Reisen")),
        ]
        for (month, day, amount, payee, purpose, category) in holiday {
            add(Self.day(month, day), amount, payee, purpose, 1, category, trips: [1])
        }
        // These two wait to be assigned.
        add("\(away)-14", -2350, tr("Dorfladen am See"), tr("Kartenzahlung"), 1, tr("Lebensmittel"))
        add("\(before)-12", -12_000, tr("Ferienwohnung Seeblick"), tr("Anzahlung"), 1, tr("Urlaub & Reisen"))
        add("\(months[6])-10", -4900, tr("Spielwaren Kunterbunt"), tr("Geburtstag"), 1, tr("Geschenke & Spenden"))
        add(Self.shift(today, -1), -1850, tr("Marktstand"), tr("Kartenzahlung"), 1, guesses: [tr("Lebensmittel"), tr("Restaurant & Lieferdienst"), tr("Geschenke & Spenden")])
        add(Self.shift(today, -2), -3490, tr("Bezahldienst"), tr("Ihr Einkauf bei Wollwerk"), 1, guesses: [tr("Kleidung"), tr("Freizeit & Sport"), tr("Geschenke & Spenden")])
        add(Self.shift(today, -4), 8640, tr("Krankenkasse"), tr("Erstattung Zahnreinigung"), 1, guesses: [tr("Erstattungen"), tr("Sonstige Einnahmen")])
        entries = entries.filter { $0.date <= today }.sorted { ($0.date, $0.payee, $0.amount) < ($1.date, $1.payee, $1.amount) }
        for n in entries.indices { entries[n].id = n + 1 }
    }

    private mutating func add(
        _ date: String, _ amount: Int, _ payee: String, _ purpose: String, _ account: Int, _ category: String? = nil,
        flow: String = "normal", other: Int? = nil, guesses: [String] = [], trips: [Int] = []
    ) {
        let space = place(account).space
        entries.append(Entry(
            date: date, amount: amount, payee: payee, purpose: purpose, account: account,
            category: category.flatMap { self.category($0, space)?.id }, reason: category == nil ? "" : tr("Am Empfänger erkannt"),
            flow: flow, other: other, guesses: guesses.compactMap { self.category($0, space)?.id }, trips: trips))
    }

    private mutating func random(_ from: Int, _ to: Int) -> Int {
        seed = seed &* 6_364_136_223_846_793_005 &+ 1_442_695_040_888_963_407
        return from + Int((seed >> 33) % UInt64(to - from + 1))
    }

    private static func day(_ month: String, _ day: Int) -> String { month + String(format: "-%02d", day) }

    private static func shift(_ iso: String, _ days: Int) -> String {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(secondsFromGMT: 0)!
        let p = iso.split(separator: "-").compactMap { Int($0) }
        let date = calendar.date(from: DateComponents(year: p[0], month: p[1], day: p[2] + days, hour: 12))!
        return Format.iso(date, calendar: calendar)
    }

    // MARK: answers

    mutating func answer(_ method: String, _ path: String, _ query: [String: String], _ body: Data?) throws -> Data {
        let parts = path.split(separator: "/").map(String.init)
        let id = parts.count > 1 ? Int(parts[1]) ?? 0 : 0
        let space = query["space"].flatMap { Int($0) }
        switch (method, parts[0], parts.count) {
        case ("GET", "me", 1): return try json(Me(username: tr("Demo"), spaces: spaces))
        case ("POST", "logout", 1): return Data("{}".utf8)
        case ("GET", "categories", 1): return try json(list)
        case ("GET", "categories", 2): return try json(tidy(space ?? 1))
        case ("POST", "categories", 1): return try json(["id": save(nil, read(NewCategory.self, body))])
        case ("PUT", "categories", 2): return try json(["id": save(id, read(NewCategory.self, body))])
        case ("DELETE", "categories", 2):
            remove(id, into: query["move_to"].flatMap { Int($0) })
            return Data("{}".utf8)
        case ("POST", "categories", 2):
            apart.append(try read([String: Int].self, body).values.sorted())
            return Data("{}".utf8)
        case ("PUT", "limits", 1):
            struct New: Decodable { let categoryId: Int, amount: Int? }
            let new = try read(New.self, body)
            if let n = categories.firstIndex(where: { $0.id == new.categoryId }) { categories[n].limit = new.amount }
            return Data("{}".utf8)
        case ("GET", "overview", 1): return try json(overview(space, query["month"] ?? months[6]))
        case ("GET", "overview", 2):
            let tag = query["tag"].flatMap { Int($0) }, seen = visible(space)
            return try json(newest.filter { e in
                guard e.date.hasPrefix(query["month"] ?? ""), let key = key(e, seen) else { return false }
                return key.name == query["name"] && key.tag == tag && key.isSaving == (query["side"] == "saving")
            }.map(booking))
        case ("GET", "transactions", 1): return try json(search(space, query))
        case ("GET", "transactions", 2): return try json(booking(entries[index(id)]))
        case ("PATCH", "transactions", 2):
            struct Change: Decodable { let categoryId: Int? }
            let n = try index(id)
            entries[n].category = try read(Change.self, body).categoryId
            entries[n].reason = entries[n].category == nil ? "" : tr("Von dir eingeordnet")
            return try json(booking(entries[n]))
        case ("GET", "accounts", 1): return try json(places.map(account))
        case ("GET", "contracts", 1): return try json(contracts(space))
        case ("POST", "contracts", 3):
            isCancelled = try read([String: Bool].self, body)["cancelled"]
            return Data("{}".utf8)
        case ("GET", "wealth", 1): return try json(Wealth(points: months.indices.map { wealth(space, $0) }))
        case ("GET", "connections", 1): return try json([BankConnection(id: 1, name: tr("Demo-Bank"), lastSync: lastFetch, error: nil)])
        case ("POST", "connections", 3), ("GET", "jobs", 2), ("POST", "jobs", 3): return try json(fetch(parts.last ?? ""))
        case ("GET", "tags", 1): return try json(trips.reversed().map(summary))
        case ("GET", "tags", 2): return try json(detail(id))
        case ("POST", "tags", 1): return try json(["id": addTrip(read(NewTrip.self, body))])
        case ("POST", "tags", 3):
            try assign(id, read(Assignment.self, body))
            return Data("{}".utf8)
        default: throw missing
        }
    }

    private var missing: ServerError { ServerError(message: tr("Das gibt es in der Demo nicht."), status: 404) }
    private var newest: [Entry] { entries.sorted { ($0.date, $0.id) > ($1.date, $1.id) } }

    private func json(_ value: some Encodable) throws -> Data {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        return try encoder.encode(value)
    }

    private func read<T: Decodable>(_: T.Type, _ body: Data?) throws -> T { try Server.decoder.decode(T.self, from: body ?? Data()) }

    private func index(_ id: Int) throws -> Int {
        guard let n = entries.firstIndex(where: { $0.id == id }) else { throw missing }
        return n
    }

    private func place(_ id: Int) -> Place { places.first { $0.id == id }! }
    private func category(_ name: String, _ space: Int) -> Category? { categories.first { $0.name == name && $0.space == space } }
    private func category(_ id: Int?) -> Category? { categories.first { $0.id == id } }

    private func visible(_ space: Int?) -> Set<Int> { Set(places.filter { space == nil || $0.space == space }.map(\.id)) }

    private func booking(_ e: Entry) -> Booking {
        let place = place(e.account), isOpen = isOpen(e)
        return Booking(
            id: e.id, date: e.date, amount: e.amount, payee: e.payee, rawPayee: e.payee, purpose: e.purpose, notes: "", bookingText: nil,
            account: place.name, spaceId: place.space, categoryId: e.category, category: category(e.category)?.name,
            catReason: e.reason, flow: e.flow, transferAccount: e.other.map { self.place($0).name }, open: isOpen, splits: [], shared: nil,
            tags: trips.filter { e.trips.contains($0.id) }.map { Named(id: $0.id, name: $0.name) },
            suggestions: isOpen ? e.guesses.compactMap(category).map { Named(id: $0.id, name: $0.name) } : [],
            shownAmount: nil, duplicate: nil)
    }

    private func isOpen(_ e: Entry) -> Bool { e.flow == "normal" && e.category == nil }

    // MARK: overview

    /// Where a booking counts, seen from these accounts; nil when it only moves money between them.
    private func key(_ e: Entry, _ seen: Set<Int>) -> Key? {
        guard seen.contains(e.account), e.flow != "opening" else { return nil }
        if e.flow == "transfer" {
            if let other = e.other, seen.contains(other) { return nil }
            return Key(name: e.amount < 0 ? Self.toOther : Self.fromOther)
        }
        if let trip = trips.first(where: { $0.separate && e.trips.contains($0.id) }) { return Key(name: trip.name, tag: trip.id) }
        guard let c = category(e.category) else { return Key(name: e.amount > 0 ? Self.openIncome : Self.open) }
        return Key(isSaving: c.kind == "saving", name: c.name)
    }

    private func totals(_ month: String, _ seen: Set<Int>) -> [Key: Int] {
        var sums: [Key: Int] = [:]
        for e in entries where e.date.hasPrefix(month) { if let key = key(e, seen) { sums[key, default: 0] += e.amount } }
        return sums
    }

    private func overview(_ space: Int?, _ month: String) -> Overview {
        let seen = visible(space), now = totals(month, seen)
        let before = months.filter { $0 < month }.map { totals($0, seen) }
        func side(_ wanted: (Key, Int) -> Bool) -> [Slice] {
            now.filter { $0.value != 0 && wanted($0.key, $0.value) }.map { key, sum in
                let amount = abs(sum)
                let normal = before.count >= 2 && key.tag == nil ? Self.median(before.map { abs($0[key] ?? 0) }) : nil
                let isOpen = [Self.open, Self.openIncome].contains(key.name) && key.tag == nil
                let above = sum < 0 && !key.isSaving && !isOpen && normal.map { amount > max($0 * 5 / 4, $0 + 2000) } == true
                return Slice(name: key.name, amount: amount, normal: normal, above: above, open: isOpen, tag: key.tag)
            }
            .sorted { ($1.amount, $0.name) < ($0.amount, $1.name) }
        }
        let income = side { !$0.isSaving && $1 > 0 }, expense = side { !$0.isSaving && $1 < 0 }, saving = side { key, _ in key.isSaving }
        let (earned, spent, saved) = (Self.sum(income), Self.sum(expense), Self.sum(saving))
        let result = Self.settle(earned, spent, saved)
        let history = months.indices.filter { months[$0] <= month }.map { n in
            let sums = totals(months[n], seen)
            func sum(_ wanted: (Key, Int) -> Bool) -> Int { abs(sums.filter { wanted($0.key, $0.value) }.reduce(0) { $0 + $1.value }) }
            let saved = sum { key, _ in key.isSaving }
            let (left, missing) = Self.settle(sum { !$0.isSaving && $1 > 0 }, sum { !$0.isSaving && $1 < 0 }, saved)
            return Overview.Past(month: months[n], left: left > 0 ? left : -missing, saved: saved, balance: everyday(seen, n))
        }
        let moved = newest.filter { e in
            e.date.hasPrefix(month) && e.flow == "transfer" && e.amount < 0 && seen.contains(e.account) && e.other.map { seen.contains($0) && place($0).kind != "giro" } == true
        }
        let review = newest.filter { seen.contains($0.account) && isOpen($0) }
        let due = month == months[6] ? coming(space) : []
        let start = result.left > 0 ? result.left : -result.missing
        let plus = due.reduce(0) { $0 + max($1.amount, 0) }, minus = due.reduce(0) { $0 - min($1.amount, 0) }
        let forecast = due.isEmpty ? nil : Forecast(now: start, income: plus, costs: minus, free: start + plus - minus)
        return Overview(
            month: month, income: income, expense: expense, saving: saving, earned: earned, spent: spent, saved: saved,
            left: result.left,
            limits: categories.filter { $0.limit != nil && $0.kind == "expense" && (space == nil || $0.space == space) }.map { c in
                Limit(spaceId: c.space, categoryId: c.id, name: c.name, limit: c.limit!, spent: max(0, -(totals(month, visible(c.space))[Key(name: c.name)] ?? 0)))
            },
            coming: due,
            trips: trips.filter { $0.separate && (space == nil || $0.space == space) }.compactMap { t in
                let (during, around) = suggested(t)
                return during.isEmpty && around.isEmpty ? nil : Waiting(id: t.id, name: t.name, count: during.count + around.count)
            },
            firstMonth: months[0], lastMonth: months[6], review: review.prefix(5).map(booking), reviewCount: review.count,
            fromSavings: 0, fromBalance: result.missing, returned: 0, balance: history.last?.balance, balanceBefore: history.dropLast().last?.balance,
            history: history, shifted: moved.map(booking), forecast: forecast,
            deadlines: month != months[6] ? [] : contracts(space).compactMap { c in
                guard let t = c.term, t.remind else { return nil }
                return Deadline(id: c.id, name: c.name, deadline: t.deadline!, end: t.end, renews: t.renews)
            },
            banks: [])
    }

    /// Contracts and standing orders that are not paid yet this month
    private func coming(_ space: Int?) -> [Due] {
        var due = contracts(space).filter { $0.next?.hasPrefix(months[6]) == true }.map {
            Due(id: $0.id, name: $0.name, amount: $0.amount, steady: true, next: $0.next!, counts: $0.amount, transfer: false)
        }
        func standing(_ id: Int, _ day: Int, _ amount: Int, _ name: String) {
            let next = Self.day(months[6], day)
            if next > today { due.append(Due(id: id, name: name, amount: amount, steady: true, next: next, counts: amount, transfer: true)) }
        }
        if space != 2 { standing(101, 3, -30_000, tr("Tagesgeld")) }
        // Within the view this only moves money between the accounts.
        if space == 1 { standing(102, 5, -65_000, tr("Haushaltskonto")) }
        if space == 2 { standing(103, 5, 65_000, tr("Girokonto")) }
        return due.sorted { ($0.next, $0.name) < ($1.next, $1.name) }
    }

    /// Whoever saves or spends more than is left takes it from the balance.
    private static func settle(_ earned: Int, _ spent: Int, _ saved: Int) -> (left: Int, missing: Int) {
        let missing = saved + spent - earned
        return missing < 0 ? (-missing, 0) : (-min(missing, max(spent - earned, 0)), missing)
    }

    /// What was on the accounts for everyday money at the end of a month
    private func everyday(_ seen: Set<Int>, _ month: Int) -> Int {
        entries.filter { seen.contains($0.account) && place($0.account).kind == "giro" && $0.date.prefix(7) <= months[month] }.reduce(0) { $0 + $1.amount }
    }

    private static func sum(_ slices: [Slice]) -> Int { slices.reduce(0) { $0 + $1.amount } }

    private static func median(_ values: [Int]) -> Int {
        let sorted = values.sorted(), half = sorted.count / 2
        return sorted.count % 2 == 1 ? sorted[half] : (sorted[half - 1] + sorted[half]) / 2
    }

    // MARK: lists

    private func search(_ space: Int?, _ query: [String: String]) -> BookingPage {
        let seen = visible(space), words = (query["q"] ?? "").split(separator: " ")
        let found = newest.filter { e in
            guard seen.contains(e.account), query["show"] != "open" || isOpen(e) else { return false }
            let names = trips.filter { e.trips.contains($0.id) }.map(\.name)
            let text = ([e.payee, e.purpose, category(e.category)?.name ?? "", Format.euro(abs(e.amount))] + names).joined(separator: " ")
            return words.allSatisfy { text.range(of: $0, options: [.caseInsensitive, .diacriticInsensitive]) != nil }
        }
        return BookingPage(items: found.dropFirst(Int(query["offset"] ?? "") ?? 0).prefix(60).map(booking), total: found.count)
    }

    private func contracts(_ space: Int?) -> [Contract] {
        Self.regular.enumerated().filter { space == nil || place($1.account).space == space }.map { n, r in
            let now = Self.day(months[6], r.day), isPaid = now <= today
            return Contract(
                id: n + 1, name: r.payee, category: category(entries.last { $0.payee == r.payee }?.category)?.name, amount: r.amount, months: 1, monthly: r.amount, steady: true,
                next: isPaid ? Self.day(Format.shift(month: months[6], by: 1), r.day) : now,
                last: isPaid ? now : Self.day(months[5], r.day),
                change: r.before.map { .init(since: Self.day(months[5], r.day), before: $0) }, ended: false, hidden: false,
                term: r.payee == tr("Sicher Versicherung") ? term : nil)
        }
    }

    /// Two weeks are left to cancel this one.
    private var term: Contract.Term {
        let last = Self.shift(today, 14), end = Self.shift(today, 44)
        return .init(
            until: end, end: end, deadline: isCancelled == true ? nil : last, renews: 12, stops: isCancelled == true,
            cancelled: isCancelled == true, remind: isCancelled == nil)
    }

    /// Four shares are bought every month.
    private func price(_ month: Int) -> Int { 10_430 + month * 170 - (month == 4 ? 600 : 0) }

    private func account(_ p: Place) -> Account {
        let own = entries.filter { $0.account == p.id }, shares = 4 * months.count, value = shares * price(6)
        let depot = [Holding(
            isin: "XX0000000001", name: tr("Weltweit Aktien ETF"), quantity: String(shares), value: value,
            cost: months.indices.reduce(0) { $0 + 4 * price($1) }, asOf: today)]
        return Account(
            id: p.id, name: p.name, kind: p.kind, space: spaces[p.space - 1].name, spaceId: p.space,
            balance: p.kind == "depot" ? value : own.reduce(0) { $0 + $1.amount }, balanceAt: today, lastSync: nil,
            newest: own.map(\.date).max(), closed: false, holdings: p.kind == "depot" ? depot : [])
    }

    private func wealth(_ space: Int?, _ n: Int) -> WealthPoint {
        let day = n == 6 ? today : Self.shift("\(months[n + 1])-01", -1), seen = visible(space)
        let accounts = entries.filter { seen.contains($0.account) && $0.date <= day }.reduce(0) { $0 + $1.amount }
        let depots = space == 2 ? 0 : 4 * (n + 1) * price(n)
        return WealthPoint(date: day, accounts: accounts, depots: depots, total: accounts + depots)
    }

    // MARK: categories

    private struct NewCategory: Decodable {
        let name, kind: String
        let hidden: Bool
        let spaceId: Int
    }

    private var list: [BookingCategory] {
        let used = Dictionary(grouping: entries.compactMap(\.category)) { $0 }.mapValues(\.count)
        return categories.sorted { ($0.space, $0.name.lowercased()) < ($1.space, $1.name.lowercased()) }.map {
            BookingCategory(
                id: $0.id, spaceId: $0.space, name: $0.name, kind: $0.kind, hidden: $0.hidden ? 1 : 0, used: used[$0.id] ?? 0, monthLimit: $0.limit)
        }
    }

    private mutating func save(_ id: Int?, _ new: NewCategory) throws -> Int {
        let id = id ?? categories.map(\.id).max()! + 1, name = new.name.trimmingCharacters(in: .whitespaces)
        if categories.contains(where: { $0.space == new.spaceId && $0.kind == new.kind && $0.name == name && $0.id != id }) {
            throw ServerError(message: tr("Eine Kategorie mit diesem Namen gibt es schon."), status: 400)
        }
        if !categories.contains(where: { $0.id == id }) { categories.append(Category(id: id, space: new.spaceId, name: name, kind: new.kind, own: true)) }
        let n = categories.firstIndex { $0.id == id }!
        (categories[n].name, categories[n].kind, categories[n].hidden) = (name, new.kind, new.hidden)
        return id
    }

    private mutating func remove(_ id: Int, into other: Int?) {
        for n in entries.indices {
            if entries[n].category == id { entries[n].category = other }
            entries[n].guesses = entries[n].guesses.compactMap { $0 == id ? other : $0 }
        }
        if let old = category(id), let n = categories.firstIndex(where: { $0.id == other }) {
            categories[n].own = categories[n].own && old.own
            if let limit = old.limit { categories[n].limit = limit + (categories[n].limit ?? 0) }
        }
        categories.removeAll { $0.id == id }
        apart.removeAll { $0.contains(id) }
    }

    private func tidy(_ space: Int) -> Tidy {
        let seen = list.filter { $0.spaceId == space && $0.hidden == 0 }
        let same = [Self.own[0].0, tr("Lebensmittel")].compactMap { name in seen.first { $0.name == name } }
        let pairs = same.count == 2 ? [Tidy.pair(same[0], same[1], reason: tr("Die Namen meinen dasselbe."))] : []
        return Tidy(
            pairs: pairs.filter { !apart.contains([$0.keep, $0.drop].sorted()) }, apart: apart,
            categories: seen.map { c in
                let payees = Dictionary(grouping: entries.filter { $0.category == c.id }, by: \.payee).mapValues(\.count)
                return Tidy.Facts(
                    id: c.id, own: category(c.id)?.own == true,
                    payees: payees.sorted { ($1.value, $0.key) < ($0.value, $1.key) }.prefix(3).map(\.key))
            })
    }

    // MARK: fetching

    /// Asks for a TAN like a real bank; the first time there is something new.
    private mutating func fetch(_ step: String) -> Job {
        if step == "answer" {
            if !hasFetched {
                add(today, -480, tr("Bäckerei Sonnenschein"), tr("Kartenzahlung"), 1, tr("Lebensmittel"))
                entries[entries.count - 1].id = entries.count
            }
            job = Job(id: "demo", state: "done", message: "", prompt: nil, notes: [], result: .init(new: hasFetched ? 0 : 1, unsure: nil))
            hasFetched = true
        } else if step == "sync" {
            let ask = Job.Prompt(id: "tan", kind: "tan", text: tr("Das ist nur eine Demo. Gib irgendeine Zahl als TAN ein."), image: nil, options: nil)
            job = Job(id: "demo", state: "waiting", message: "", prompt: ask, notes: [], result: .init(new: nil, unsure: nil))
        }
        return job
    }

    // MARK: holidays

    private struct NewTrip: Decodable {
        let name: String
        let separate: Bool
        let start, end: String?
        let spaceId: Int
    }

    private struct Assignment: Decodable { let add, skip, remove: [Int] }

    /// Both in one object, like the real server.
    private struct TripAnswer: Encodable {
        let trip: Trip
        let detail: TripDetail

        func encode(to encoder: any Encoder) throws {
            try trip.encode(to: encoder)
            try detail.encode(to: encoder)
        }
    }

    private mutating func addTrip(_ new: NewTrip) -> Int {
        let id = trips.count + 1
        trips.append(Holiday(id: id, space: new.spaceId, name: new.name, separate: new.separate, start: new.start, end: new.end))
        return id
    }

    private mutating func assign(_ trip: Int, _ change: Assignment) throws {
        guard let t = trips.first(where: { $0.id == trip }) else { throw missing }
        // A booking belongs to one holiday at most, but to any number of tags.
        let others = t.separate ? trips.filter(\.separate).map(\.id) : [trip]
        for n in entries.indices {
            let id = entries[n].id
            if change.remove.contains(id) { entries[n].trips.removeAll { $0 == trip } }
            if change.skip.contains(id) { entries[n].skipped.append(trip) }
            if change.add.contains(id) { entries[n].trips = entries[n].trips.filter { !others.contains($0) } + [trip] }
        }
    }

    private func summary(_ t: Holiday) -> Trip {
        let own = entries.filter { $0.trips.contains(t.id) }
        return Trip(
            id: t.id, spaceId: t.space, name: t.name, separate: t.separate, start: t.start, end: t.end, first: own.map(\.date).min(),
            last: own.map(\.date).max(), total: -own.reduce(0) { $0 + $1.amount }, count: own.count)
    }

    private func detail(_ id: Int) throws -> TripAnswer {
        guard let t = trips.first(where: { $0.id == id }) else { throw missing }
        let own = newest.filter { $0.trips.contains(id) }, (during, around) = suggested(t)
        let sums = Dictionary(grouping: own) { category($0.category)?.name ?? Self.open }.mapValues { -$0.reduce(0) { $0 + $1.amount } }
        let parts = sums.map { TripDetail.Part(name: $0.key, amount: $0.value) }.sorted { ($1.amount, $0.name) < ($0.amount, $1.name) }
        return TripAnswer(
            trip: summary(t),
            detail: TripDetail(categories: parts, items: own.map(booking), suggested: during.map(booking), around: around.map(booking)))
    }

    /// Spent during the holiday, and travel expenses from up to a year before and 60 days after.
    private func suggested(_ t: Holiday) -> (during: [Entry], around: [Entry]) {
        guard let start = t.start else { return ([], []) }
        let end = t.end ?? today, regular = Set(Self.regular.map(\.payee)), separate = Set(trips.filter(\.separate).map(\.id))
        let free = newest.filter { e in
            e.flow == "normal" && e.amount < 0 && category(e.category)?.kind != "saving" && !regular.contains(e.payee)
                && !e.skipped.contains(t.id) && !e.trips.contains(t.id) && separate.isDisjoint(with: e.trips)
        }
        let late = Self.shift(end, 3), from = Self.shift(start, -365), to = Self.shift(end, 60)
        return (
            free.filter { start <= $0.date && $0.date <= late },
            free.filter { e in
                (from <= e.date && e.date < start || late < e.date && e.date <= to) && category(e.category)?.name == tr("Urlaub & Reisen")
            })
    }
}
