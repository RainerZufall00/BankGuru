import Foundation

/// Decides what is worth a notification. Nothing is told twice.
public struct Notices: Codable, Equatable, Sendable {
    public struct Notice: Equatable, Sendable {
        public let id, title, text: String
    }

    var openCount = 0
    var overLimits: Set<String> = []
    var banks: Set<String> = []
    var deadlines: Set<String> = []

    public init() {}

    /// Amounts and names stay out of the text, because it is shown on the locked screen.
    public mutating func update(with o: Overview, now: Date = Date()) -> [Notice] {
        var result: [Notice] = []
        if o.reviewCount > openCount {
            result.append(Notice(
                id: "offen", title: tr("Was war das?"),
                text: tr("\(Format.count(o.reviewCount, "Umsatz wartet", "Umsätze warten")) auf eine Kategorie.")))
        }
        openCount = o.reviewCount
        let over = o.limits.filter(\.isOver)
        let keys = Set(over.map { "\(o.month)-\($0.spaceId)-\($0.categoryId ?? 0)" })
        let new = over.filter { !overLimits.contains("\(o.month)-\($0.spaceId)-\($0.categoryId ?? 0)") }
        if !new.isEmpty {
            result.append(Notice(
                id: "limit", title: tr("Monatslimit erreicht"),
                text: tr("Über dem Limit: \(new.map(\.title).joined(separator: ", "))")))
        }
        overLimits = keys
        let stuck = o.banks ?? []
        if let first = stuck.first(where: { !banks.contains("\($0.id)-\($0.kind)") }) {
            result.append(Notice(id: "bank", title: tr("Bankabruf"), text: Self.text(first.kind)))
        }
        banks = Set(stuck.map { "\($0.id)-\($0.kind)" })
        // Told when it comes up, and once more in the last week
        let week = Format.iso(now.addingTimeInterval(7 * 86_400))
        let due = (o.deadlines ?? []).map { (last: $0.deadline, key: "\($0.id)-\($0.deadline)\($0.deadline <= week ? "!" : "")") }
        if let first = due.first(where: { !deadlines.contains($0.key) }) {
            result.append(Notice(
                id: "frist", title: tr("Kündigungsfrist"), text: tr("Einen Vertrag kannst du nur noch bis \(Format.fullDay(first.last)) kündigen.")))
        }
        deadlines = Set(due.map(\.key))
        return result
    }

    private static func text(_ kind: String) -> String {
        switch kind {
        case "expired": tr("Eine Erlaubnis ist abgelaufen. Es kommen keine neuen Umsätze.")
        case "expiring": tr("Eine Erlaubnis läuft bald ab. Danach kommen keine neuen Umsätze.")
        case "failing": tr("Ein automatischer Abruf klappt nicht mehr.")
        default: tr("Ein Konto wurde lange nicht abgerufen.")
        }
    }
}
