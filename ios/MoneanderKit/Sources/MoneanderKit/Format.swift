import Foundation

/// Amounts and dates, the same as in the web interface.
public enum Format {
    /// Cents as euros: -5423 is "−54,23 €" or "−€54.23"; whole leaves the cents out.
    public static func euro(_ cents: Int, whole: Bool = false) -> String {
        let size = whole ? (abs(cents) + 50) / 100 : abs(cents)
        var euros = String(whole ? size : size / 100)
        var end = euros.endIndex
        while let mark = euros.index(end, offsetBy: -3, limitedBy: euros.startIndex), mark > euros.startIndex {
            euros.insert(Texts.isGerman ? "." : ",", at: mark)
            end = mark
        }
        if !whole { euros += (Texts.isGerman ? "," : ".") + String(format: "%02d", size % 100) }
        return (cents < 0 && size > 0 ? "−" : "") + (Texts.isGerman ? euros + "\u{a0}€" : "€" + euros)
    }

    /// What someone types as an amount: "1.250,50", "1,250.50" and "1250,5" are the same.
    public static func cents(_ text: String) -> Int? {
        let t = text.filter { !$0.isWhitespace && $0 != "€" }
        guard t.contains(where: \.isNumber), t.count <= 12, t.allSatisfy({ "0123456789.,".contains($0) }) else { return nil }
        var whole = t[...], part = ""
        if let at = t.lastIndex(where: { !$0.isNumber }), t.distance(from: at, to: t.endIndex) <= 3 {
            whole = t[..<at]
            part = String(t[t.index(after: at)...])
        }
        return (Int(whole.filter(\.isNumber)) ?? 0) * 100 + (Int((part + "00").prefix(2)) ?? 0)
    }

    /// The same way round, for a field
    public static func typed(_ cents: Int) -> String {
        "\(cents / 100)" + (cents % 100 == 0 ? "" : (Texts.isGerman ? "," : ".") + String(format: "%02d", cents % 100))
    }

    public static func signed(_ cents: Int) -> String { (cents > 0 ? "+" : "") + euro(cents) }

    public static func day(_ iso: String) -> String {
        let p = iso.prefix(10).split(separator: "-")
        guard p.count == 3, let number = Int(p[1]), (1...12).contains(number), let day = Int(p[2]) else { return iso }
        return Texts.isGerman ? "\(p[2]).\(p[1])." : "\(day) \(months[number - 1].prefix(3))"
    }

    public static func fullDay(_ iso: String) -> String { day(iso) + (Texts.isGerman ? "" : " ") + iso.prefix(4) }

    static let months = [
        tr("Januar"), tr("Februar"), tr("März"), tr("April"), tr("Mai"), tr("Juni"), tr("Juli"), tr("August"), tr("September"), tr("Oktober"), tr("November"),
        tr("Dezember"),
    ]

    public static func month(_ m: String, short: Bool = false) -> String {
        guard let number = Int(m.dropFirst(5).prefix(2)), (1...12).contains(number) else { return m }
        return "\(months[number - 1].prefix(short ? 3 : 20)) \(m.prefix(4))"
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
        case 1: tr("monatlich")
        case 3: tr("vierteljährlich")
        case 6: tr("halbjährlich")
        case 12: tr("jährlich")
        default: tr("alle \(months) Monate")
        }
    }

    /// Translates the nouns itself. English ones lose the capital that they have on their own.
    public static func count(_ n: Int, _ one: String, _ many: String) -> String {
        let noun = Texts.translate(n == 1 ? one : many)
        return "\(n) \(Texts.isGerman ? noun : noun.prefix(1).lowercased() + noun.dropFirst())"
    }

    public static func compare(_ g: Slice) -> String {
        if g.tag != nil { return tr("zählt extra, nicht zum normalen Monat") }
        guard let normal = g.normal, !g.open else { return "" }
        if normal == 0 { return tr("kommt in einem normalen Monat nicht vor") }
        let diff = g.amount - normal
        if abs(diff) < max(100, normal / 50) { return tr("wie in einem normalen Monat") }
        let by = euro(abs(diff), whole: true)
        return diff > 0 ? tr("\(by) mehr als in einem normalen Monat") : tr("\(by) weniger als in einem normalen Monat")
    }

    /// What is on the accounts, beside what is left of the month.
    public static func balance(_ o: Overview, now: Date = Date()) -> String? {
        guard let balance = o.balance, let before = o.balanceBefore else { return nil }
        let diff = balance - before, by = euro(abs(diff), whole: true), all = euro(balance, whole: true)
        let change = abs(diff) < 50 ? tr("so viel wie am Monatsanfang")
            : diff > 0 ? tr("\(by) mehr als am Monatsanfang") : tr("\(by) weniger als am Monatsanfang")
        return o.month == month(of: now)
            ? tr("Auf deinen Alltagskonten sind jetzt \(all), \(change).") : tr("Am Monatsende waren \(all) auf deinen Alltagskonten, \(change).")
    }
    /// How the forecast comes about
    public static func forecast(_ f: Forecast) -> String {
        let now = euro(f.now, whole: true), income = euro(f.income, whole: true), costs = euro(f.costs, whole: true)
        if f.income == 0 { return tr("Stand heute \(now), es gehen noch etwa \(costs) ab.") }
        return f.costs == 0 ? tr("Stand heute \(now), es kommen noch etwa \(income) dazu.")
            : tr("Stand heute \(now), es kommen noch etwa \(income) dazu und etwa \(costs) gehen ab.")
    }

    public static func term(_ t: Contract.Term) -> String {
        if t.cancelled { return tr("gekündigt zum \(fullDay(t.end))") }
        guard !t.stops, let last = t.deadline else { return tr("endet am \(fullDay(t.end))") }
        return t.renews == 1 && t.end != t.until ? tr("monatlich kündbar") : tr("kündbar bis \(fullDay(last))")
    }

    public static func deadline(_ d: Deadline) -> String {
        let last = fullDay(d.deadline), end = fullDay(d.end)
        if d.renews == 1 { return tr("Bis \(last) kannst du zum \(end) kündigen. Danach läuft der Vertrag weiter und ist jeden Monat kündbar.") }
        let more = d.renews % 12 == 0 ? count(d.renews / 12, "Jahr", "Jahre") : count(d.renews, "Monat", "Monate")
        return tr("Bis \(last) kannst du kündigen, sonst verlängert sich der Vertrag am \(end) um \(more).")
    }

    /// Renewing a permission needs the browser, a fetch does not.
    public static func problem(_ b: BankProblem) -> String {
        let days = count(b.days, "Tag", "Tagen")
        return switch b.kind {
        case "expired": tr("Die Erlaubnis bei „\(b.name)“ ist abgelaufen. Erneuere sie im Browser.")
        case "expiring": b.days == 0 ? tr("Die Erlaubnis bei „\(b.name)“ endet heute. Erneuere sie im Browser.")
            : tr("Die Erlaubnis bei „\(b.name)“ endet in \(days). Erneuere sie im Browser.")
        case "failing": tr("Der automatische Abruf bei „\(b.name)“ klappt seit \(days) nicht. Den Grund siehst du im Browser unter „Konten“.")
        default: tr("„\(b.name)“ wurde seit \(days) nicht abgerufen. Das geht unter „Konten“.")
        }
    }
}
