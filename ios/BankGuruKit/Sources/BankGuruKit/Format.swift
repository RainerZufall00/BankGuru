import Foundation

/// German amounts and dates, the same as in the web interface.
public enum Format {
    /// Cents as euros: -5423 is "−54,23 €"; whole leaves the cents out.
    public static func euro(_ cents: Int, whole: Bool = false) -> String {
        let size = whole ? (abs(cents) + 50) / 100 : abs(cents)
        var euros = String(whole ? size : size / 100)
        var end = euros.endIndex
        while let dot = euros.index(end, offsetBy: -3, limitedBy: euros.startIndex), dot > euros.startIndex {
            euros.insert(".", at: dot)
            end = dot
        }
        if !whole { euros += "," + String(format: "%02d", size % 100) }
        return (cents < 0 && size > 0 ? "−" : "") + euros + "\u{a0}€"
    }

    public static func signed(_ cents: Int) -> String { (cents > 0 ? "+" : "") + euro(cents) }

    public static func day(_ iso: String) -> String {
        let p = iso.prefix(10).split(separator: "-")
        return p.count == 3 ? "\(p[2]).\(p[1])." : iso
    }

    public static func fullDay(_ iso: String) -> String { day(iso) + iso.prefix(4) }

    static let months = [
        "Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November",
        "Dezember",
    ]

    public static func month(_ m: String) -> String {
        guard let number = Int(m.dropFirst(5).prefix(2)), (1...12).contains(number) else { return m }
        return "\(months[number - 1]) \(m.prefix(4))"
    }

    public static func shift(month m: String, by: Int) -> String {
        guard let year = Int(m.prefix(4)), let number = Int(m.dropFirst(5).prefix(2)) else { return m }
        let n = year * 12 + number - 1 + by
        return String(format: "%04d-%02d", n / 12, n % 12 + 1)
    }

    public static func month(of date: Date, calendar: Calendar = Calendar(identifier: .gregorian)) -> String {
        let c = calendar.dateComponents([.year, .month], from: date)
        return String(format: "%04d-%02d", c.year ?? 0, c.month ?? 0)
    }

    /// A day as the server reads it: 2027-05-31
    public static func iso(_ date: Date, calendar: Calendar = Calendar(identifier: .gregorian)) -> String {
        month(of: date, calendar: calendar) + String(format: "-%02d", calendar.component(.day, from: date))
    }

    public static func rhythm(_ months: Int) -> String {
        switch months {
        case 1: "monatlich"
        case 3: "vierteljährlich"
        case 6: "halbjährlich"
        case 12: "jährlich"
        default: "alle \(months) Monate"
        }
    }

    public static func count(_ n: Int, _ one: String, _ many: String) -> String { "\(n) \(n == 1 ? one : many)" }

    public static func compare(_ g: Slice) -> String {
        if g.tag != nil { return "zählt extra, nicht zum normalen Monat" }
        guard let normal = g.normal, !g.open else { return "" }
        if normal == 0 { return "kommt in einem normalen Monat nicht vor" }
        let diff = g.amount - normal
        if abs(diff) < max(100, normal / 50) { return "wie in einem normalen Monat" }
        return "\(euro(abs(diff), whole: true)) \(diff > 0 ? "mehr" : "weniger") als in einem normalen Monat"
    }
}
