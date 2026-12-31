/// The flow of money through one month as a diagram: on the left where it came from, on the right where it went.
/// The same as in the web interface. Only the measures, drawing is up to the app.
public struct MoneyFlow: Sendable {
    public enum Kind: String, Sendable { case income, used, expense, saving, due, left }

    public struct Entry: Identifiable, Sendable, Equatable {
        public let kind: Kind
        public let name: String
        public let amount: Int
        /// The category behind it, if there are bookings to show
        public let slice: Slice?
        public var id: String { "\(kind.rawValue) \(slice?.id ?? name)" }
    }

    /// An entry with its place: its line at the edge, and its band, which leaves the edge and reaches the trunk.
    public struct Band: Identifiable, Sendable, Equatable {
        public let entry: Entry
        public let top, height: Double
        public let edge, trunk, thickness: Double
        public var id: String { entry.id }
    }

    public let from, to: [Band]
    /// The trunk in the middle, which everything flows through
    public let top, thickness: Double

    /// line: how high a line of text needs to be; the lines on the left hold two.
    public init(_ o: Overview, height: Double, line: Double) {
        let expenses = o.expense.map { Entry(kind: .expense, name: $0.name, amount: $0.amount, slice: $0) }, rest = Self.rest(o)
        let from = Self.short(Self.sources(o), to: 4, .income, tr("Weitere Eingänge"))
        let to = Self.short(expenses, to: max(6, min(14, Int(height / (line + 6)))) - rest.count, .expense, tr("Weitere Kategorien")) + rest
        let total = Double(max(1, max(Self.sum(from), Self.sum(to))))
        func room(_ e: Entry, _ least: Double, _ body: Double) -> Double { max(Double(e.amount) / total * body + 5, least) }
        func needed(_ body: Double) -> Double {
            max(from.reduce(0) { $0 + room($1, line * 1.6, body) }, to.reduce(0) { $0 + room($1, line, body) })
        }
        // As thick as fits: small entries take more room than they are worth.
        var body = height
        while needed(body) > height, body > height / 5 { body *= 0.97 }
        let top = (height - body) / 2

        func place(_ entries: [Entry], _ least: Double) -> [Band] {
            var y = (height - entries.reduce(0) { $0 + room($1, least, body) }) / 2, trunk = top
            return entries.map { e in
                let high = room(e, least, body), thick = Double(e.amount) / total * body
                defer { (y, trunk) = (y + high, trunk + thick) }
                return Band(entry: e, top: y, height: high, edge: y + (high - thick) / 2, trunk: trunk, thickness: thick)
            }
        }
        self.from = place(from, line * 1.6)
        self.to = place(to, line)
        self.top = top
        thickness = body
    }

    private static func sources(_ o: Overview) -> [Entry] {
        var all = o.income.map { Entry(kind: .income, name: $0.name, amount: $0.amount, slice: $0) }
        if let used = o.fromSavings, used > 0 { all.append(Entry(kind: .used, name: tr("Vom Ersparten"), amount: used, slice: nil)) }
        if let used = o.fromBalance, used > 0 { all.append(Entry(kind: .used, name: tr("Vom Kontostand"), amount: used, slice: nil)) }
        return all.sorted { $0.amount > $1.amount }
    }

    /// What went elsewhere than into expenses
    private static func rest(_ o: Overview) -> [Entry] {
        var all = o.saving.filter { $0.amount > 0 }.map { Entry(kind: .saving, name: $0.name, amount: $0.amount, slice: $0) }
        // With an income still to come, what is left now says little about what is free.
        let due = o.forecast.map { $0.income == 0 && $0.costs <= o.left ? $0.costs : 0 } ?? 0
        if due > 0 { all.append(Entry(kind: .due, name: tr("Geht noch ab"), amount: due, slice: nil)) }
        if o.left > due { all.append(Entry(kind: .left, name: due > 0 ? tr("Noch frei") : tr("Noch übrig"), amount: o.left - due, slice: nil)) }
        return all
    }

    /// Small ones would only be hairlines: the last ones become one entry.
    private static func short(_ all: [Entry], to most: Int, _ kind: Kind, _ name: String) -> [Entry] {
        let keep = max(most - 1, 1)
        guard all.count > keep + 1 else { return all }
        return all.prefix(keep) + [Entry(kind: kind, name: name, amount: sum(Array(all.dropFirst(keep))), slice: nil)]
    }

    private static func sum(_ all: [Entry]) -> Int { all.reduce(0) { $0 + $1.amount } }
}
