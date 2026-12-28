import Foundation

// What the server answers. Only the fields that the app shows; amounts are cents.

public struct ServerStatus: Decodable, Sendable {
    public let ready: Bool
    public let oidc: String?
    public let passwordLogin: Bool
}

public struct Space: Decodable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let name: String
}

public struct Me: Decodable, Sendable {
    public let username: String
    public let spaces: [Space]
}

public struct Slice: Decodable, Sendable, Identifiable, Hashable {
    public let name: String
    public let amount: Int
    public let normal: Int?
    public let above: Bool
    public let open: Bool
    /// The holiday or project behind it; it may be named like a category.
    public let tag: Int?
    public var id: String { tag.map { "#\($0)" } ?? name }
}

public struct Limit: Decodable, Sendable, Hashable {
    public let spaceId: Int
    public let categoryId: Int?
    public let name: String?
    public let limit: Int
    public let spent: Int
    public var isOver: Bool { spent > limit }
    public var title: String { name ?? "Alle Ausgaben" }
}

public struct Due: Decodable, Sendable, Identifiable {
    public let id: Int
    public let name: String
    public let amount: Int
    public let steady: Bool
    public let next: String
}

/// Bookings that may belong to a holiday.
public struct Waiting: Decodable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let name: String
    public let count: Int
}

/// A holiday or project (separate) or a plain tag.
public struct Trip: Decodable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let spaceId: Int
    public let name: String
    public let separate: Bool
    public let start, end, first, last: String?
    public let total, count: Int

    public var period: String {
        guard let from = start ?? first else { return "" }
        guard let to = end ?? (start == nil ? last : nil) else { return "seit \(Format.fullDay(from))" }
        if from == to { return Format.fullDay(from) }
        return "\(from.prefix(4) == to.prefix(4) ? Format.day(from) : Format.fullDay(from)) bis \(Format.fullDay(to))"
    }
}

public struct TripDetail: Decodable, Sendable {
    public struct Part: Decodable, Sendable, Hashable {
        public let name: String
        public let amount: Int
    }

    public let categories: [Part]
    /// suggested: from the time of the holiday; around: before and after
    public let items, suggested, around: [Booking]
}

public struct Overview: Decodable, Sendable {
    public let month: String
    public let income, expense, saving: [Slice]
    public let earned, spent, saved, left: Int
    public let limits: [Limit]
    public let coming: [Due]
    public let trips: [Waiting]
    public let firstMonth, lastMonth: String?
    public let review: [Booking]
    public let reviewCount: Int
}

public struct Named: Decodable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let name: String
}

public struct Booking: Decodable, Sendable, Identifiable, Hashable {
    public struct Shared: Decodable, Sendable, Hashable {
        public let by: String?
    }

    public struct Split: Decodable, Sendable, Hashable {
        public let category: String?
        public let amount: Int
        public let note: String
    }

    public let id: Int
    public let date: String
    public let amount: Int
    public let payee, rawPayee, purpose, notes: String
    public let bookingText: String?
    public let account: String
    public let spaceId: Int
    public let categoryId: Int?
    public let category: String?
    public let catReason: String?
    public let flow: String
    public let transferAccount: String?
    public let open: Bool
    public let splits: [Split]
    public let shared: Shared?
    public let tags: [Named]
    public let suggestions: [Named]
    public let shownAmount: Int?

    public var title: String { [payee, purpose].first { !$0.isEmpty } ?? "Ohne Namen" }
    /// Bookings that others have shared can be seen, not changed; the same goes for divided ones and transfers.
    public var canSort: Bool { shared == nil && splits.isEmpty && flow == "normal" }
    public var place: String {
        if !splits.isEmpty { return "Aufgeteilt" }
        if flow == "transfer" { return transferAccount.map { "Umbuchung, \($0)" } ?? "Umbuchung" }
        if flow == "opening" { return "Anfangsbestand" }
        return category ?? "Noch offen"
    }
}

public struct BookingPage: Decodable, Sendable {
    public let items: [Booking]
    public let total: Int
}

public struct BookingCategory: Decodable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let spaceId: Int
    public let name: String
    public let kind: String
    public let hidden: Int
}

public struct Holding: Decodable, Sendable, Hashable {
    public let isin, name, quantity: String
    public let value: Int
    public let cost: Int?
    public let asOf: String?
}

public struct Account: Decodable, Sendable, Identifiable {
    public let id: Int
    public let name, kind, space: String
    public let balance: Int
    public let balanceAt, lastSync, newest: String?
    public let closed: Bool
    public let holdings: [Holding]
    public var isDepot: Bool { kind == "depot" }
}

public struct Contract: Decodable, Sendable, Identifiable {
    public struct Change: Decodable, Sendable {
        public let since: String
        public let before: Int
    }

    public let id: Int
    public let name: String
    public let category: String?
    public let amount, months, monthly: Int
    public let steady: Bool
    public let next: String?
    public let last: String
    public let change: Change?
    public let ended, hidden: Bool
}

public struct WealthPoint: Decodable, Sendable, Identifiable {
    public let date: String
    public let accounts, depots, total: Int
    public var id: String { date }
}

public struct Wealth: Decodable, Sendable {
    public let points: [WealthPoint]
}

public struct BankConnection: Decodable, Sendable, Identifiable {
    public let id: Int
    public let name: String
    public let lastSync: String?
    public let error: String?
}

/// A running bank fetch and what it wants to know.
public struct Job: Decodable, Sendable {
    public struct Prompt: Decodable, Sendable, Identifiable, Equatable {
        public struct Option: Decodable, Sendable, Equatable {
            public let value, label: String
        }

        public let id, kind, text: String
        public let image: String?
        public let options: [Option]?
    }

    public struct Result: Decodable, Sendable {
        public let new: Int?
        public let unsure: Int?
    }

    public let id, state, message: String
    public let prompt: Prompt?
    public let notes: [String]
    public let result: Result
    public var isOver: Bool { state == "done" || state == "error" }
}
