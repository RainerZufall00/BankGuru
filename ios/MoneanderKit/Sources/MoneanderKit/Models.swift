import Foundation

// What the server answers. Only the fields that the app shows; amounts are cents.

public struct ServerStatus: Codable, Sendable {
    public let ready: Bool
    public let oidc: String?
    public let passwordLogin: Bool
}

public struct Space: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let name: String
}

public struct Me: Codable, Sendable {
    public let username: String
    public let spaces: [Space]
    /// The space to show first; older servers do not send it.
    public var start: Int?
}

public struct Slice: Codable, Sendable, Identifiable, Hashable {
    public let name: String
    public let amount: Int
    public let normal: Int?
    public let above: Bool
    public let open: Bool
    /// The holiday or project behind it; it may be named like a category.
    public let tag: Int?
    public var id: String { tag.map { "#\($0)" } ?? name }
}

public struct Limit: Codable, Sendable, Hashable {
    public let spaceId: Int
    public let categoryId: Int?
    public let name: String?
    public let limit: Int
    public let spent: Int
    public var isOver: Bool { spent > limit }
    public var title: String { name ?? tr("Alle Ausgaben") }
}

/// Still to be paid or received this month
public struct Due: Codable, Sendable, Hashable {
    public let id: Int
    public let name: String
    public let amount: Int
    public let steady: Bool
    public let next: String
    // Older servers do not send these.
    /// What it changes in the month, less than the amount when it is spread
    public var counts: Int?
    public var transfer: Bool?

    public var title: String { transfer == true ? tr("Übertrag: \(name)") : name }
}

/// What of the month is really free, with everything that is still to come
public struct Forecast: Codable, Sendable, Equatable {
    public let now, income, costs, free: Int
}

/// A contract that goes on unless it is cancelled soon
public struct Deadline: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let name, deadline, end: String
    public let renews: Int
}

/// A bank that has stopped delivering, or will soon: expired, expiring, failing or forgotten
public struct BankProblem: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let name, kind: String
    public let days: Int
}

/// Bookings that may belong to a holiday.
public struct Waiting: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let name: String
    public let count: Int
}

/// A holiday or project (separate) or a plain tag.
public struct Trip: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let spaceId: Int
    public let name: String
    public let separate: Bool
    public let start, end, first, last: String?
    public let total, count: Int

    public var period: String {
        guard let from = start ?? first else { return "" }
        guard let to = end ?? (start == nil ? last : nil) else { return tr("seit \(Format.fullDay(from))") }
        if from == to { return Format.fullDay(from) }
        return tr("\(from.prefix(4) == to.prefix(4) ? Format.day(from) : Format.fullDay(from)) bis \(Format.fullDay(to))")
    }
}

public struct TripDetail: Codable, Sendable {
    public struct Part: Codable, Sendable, Hashable {
        public let name: String
        public let amount: Int
    }

    public let categories: [Part]
    /// suggested: from the time of the holiday; around: before and after
    public let items, suggested, around: [Booking]
}

public struct Overview: Codable, Sendable {
    /// What a month left over, and where the accounts stood after it.
    public struct Past: Codable, Sendable, Identifiable {
        public let month: String
        public let left, saved: Int
        public let balance: Int?
        public var id: String { month }
    }

    public let month: String
    public let income, expense, saving: [Slice]
    public let earned, spent, saved, left: Int
    public let limits: [Limit]
    public let coming: [Due]
    public let trips: [Waiting]
    public let firstMonth, lastMonth: String?
    public let review: [Booking]
    public let reviewCount: Int
    // Older servers do not send these.
    public var fromSavings, fromBalance, returned, balance, balanceBefore: Int?
    public var history: [Past]?
    /// Reserves that moved between accounts, without counting in the month
    public var shifted: [Booking]?
    // Only for the current month
    public var forecast: Forecast?
    public var deadlines: [Deadline]?
    public var banks: [BankProblem]?

    /// The month that comes by months after this one, unless there is nothing any more in that direction.
    public func month(from now: String, by: Int, today: String = Format.month(of: Date())) -> String? {
        let next = Format.shift(month: now, by: by)
        return by < 0 ? (next >= firstMonth ?? now ? next : nil) : (next <= max(lastMonth ?? now, today) ? next : nil)
    }

    /// More was spent and saved than came in.
    public var missing: Int { left == 0 ? fromBalance ?? 0 : 0 }
}

public struct Named: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let name: String
}

public struct Booking: Codable, Sendable, Identifiable, Hashable {
    public struct Shared: Codable, Sendable, Hashable {
        public let by: String?
    }

    public struct Split: Codable, Sendable, Hashable {
        public let category: String?
        public let amount: Int
        public let note: String
    }

    /// The booking that this one may be a copy of
    public struct Twin: Codable, Sendable, Hashable {
        public let date, payee, purpose: String
        public var title: String { payee.isEmpty ? purpose : payee }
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
    public let duplicate: Twin?
    /// Counts in monthly parts, over this many months
    public var spread: Int?

    public var title: String { [payee, purpose].first { !$0.isEmpty } ?? tr("Ohne Namen") }
    /// Bookings that others have shared can be seen, not changed; the same goes for divided ones and transfers.
    public var canSort: Bool { shared == nil && splits.isEmpty && flow == "normal" }
    public var place: String {
        if duplicate != nil { return tr("Doppelt?") }
        if !splits.isEmpty { return tr("Aufgeteilt") }
        if flow == "transfer" { return transferAccount.map { tr("Umbuchung, \($0)") } ?? tr("Umbuchung") }
        if flow == "opening" { return tr("Anfangsbestand") }
        return category ?? tr("Noch offen")
    }
}

public struct BookingPage: Codable, Sendable {
    public let items: [Booking]
    public let total: Int
}

public struct BookingCategory: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let spaceId: Int
    public let name: String
    public let kind: String
    public let hidden: Int
    /// How many bookings it has
    public let used: Int?
    public let monthLimit: Int?
}

/// Categories that may be the same, and what there is to compare them by
public struct Tidy: Codable, Sendable {
    public struct Pair: Codable, Sendable, Hashable, Identifiable {
        public let keep, drop: Int
        public let reason: String
        public var id: String { "\(keep) \(drop)" }
    }

    public struct Facts: Codable, Sendable {
        public let id: Int
        /// Made by the user or an import, not one that comes with the app
        public let own: Bool
        /// Where it is used most
        public let payees: [String]
    }

    public let pairs: [Pair]
    public let apart: [[Int]]
    public let categories: [Facts]
}

public struct Holding: Codable, Sendable, Hashable {
    public let isin, name, quantity: String
    public let value: Int
    public let cost: Int?
    public let asOf: String?
}

public struct Account: Codable, Sendable, Identifiable {
    public let id: Int
    public let name, kind, space: String
    public let spaceId: Int
    public let balance: Int
    public let balanceAt, lastSync, newest: String?
    public let closed: Bool
    public let holdings: [Holding]
    public var isDepot: Bool { kind == "depot" }
}

public struct Contract: Codable, Sendable, Identifiable {
    public struct Change: Codable, Sendable {
        public let since: String
        public let before: Int
    }

    /// How long it runs; stops: it ends by itself or was cancelled
    public struct Term: Codable, Sendable {
        public let until, end: String
        public let deadline: String?
        public let renews: Int
        public let stops, cancelled, remind: Bool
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
    public var term: Term?
}

public struct WealthPoint: Codable, Sendable, Identifiable {
    public let date: String
    public let accounts, depots, total: Int
    public var id: String { date }
}

public struct Wealth: Codable, Sendable {
    public let points: [WealthPoint]
}

public struct BankConnection: Codable, Sendable, Identifiable {
    public let id: Int
    public let name: String
    public let lastSync: String?
    public let error: String?
}

/// A running bank fetch and what it wants to know.
public struct Job: Codable, Sendable {
    public struct Prompt: Codable, Sendable, Identifiable, Equatable {
        public struct Option: Codable, Sendable, Equatable {
            public let value, label: String
        }

        public let id, kind, text: String
        public let image: String?
        public let options: [Option]?
    }

    public struct Result: Codable, Sendable {
        public let new: Int?
        public let unsure: Int?
    }

    public let id, state, message: String
    public let prompt: Prompt?
    public let notes: [String]
    public let result: Result
    public var isOver: Bool { state == "done" || state == "error" }
}
