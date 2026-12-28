import Foundation

/// Decides what is worth a notification. Nothing is told twice.
public struct Notices: Codable, Equatable, Sendable {
    public struct Notice: Equatable, Sendable {
        public let id, title, text: String
    }

    var openCount = 0
    var overLimits: Set<String> = []

    public init() {}

    /// Amounts and names stay out of the text, because it is shown on the locked screen.
    public mutating func update(with o: Overview) -> [Notice] {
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
        return result
    }
}
