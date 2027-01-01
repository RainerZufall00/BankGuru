import MoneanderKit
import SwiftUI

struct OverviewScreen: View {
    @Environment(Store.self) private var store
    @Environment(\.horizontalSizeClass) private var width
    @Environment(\.dynamicTypeSize) private var size
    @State private var path = NavigationPath()
    @State private var showsFlow = false
    /// Counts how often to go back up
    @State private var top = 0

    var body: some View {
        NavigationStack(path: $path) {
            let space = store.space, month = store.month
            Loaded(key: "\(space ?? 0) \(month)", keeps: true) { try await $0.overview(space: space, month: month) } content: { o in
                Group {
                    if width == .regular, !size.isAccessibilitySize {
                        HStack(spacing: 0) {
                            List { news(o); outlook(o) }
                            List { spending(o) }
                        }
                    } else {
                        List { news(o); spending(o); outlook(o) }
                    }
                }
                .id(top)
                .ideas(for: o.review)
                .toolbar {
                    ToolbarItemGroup(placement: .topBarTrailing) {
                        MonthArrow(o: o, by: -1)
                        MonthMenu(o: o, short: true)
                        MonthArrow(o: o, by: 1)
                    }
                }
                .fullScreenCover(isPresented: $showsFlow) {
                    FlowScreen(o: o) { side in
                        if let side { still { path.append(side) } } else { flow(false) }
                    }
                }
            }
            .toolbar { SpaceMenu() }
            .navigationBarTitleDisplayMode(.inline)
            .navigationDestination(for: Side.self) { SliceScreen(side: $0) }
            .bookingLinks()
        }
        // What was tapped in the flow of money opens behind it, and only then that closes. The other way round,
        // the screen is still turning back when the page opens, and that could stop half way between the two.
        .onChange(of: path) { if showsFlow { flow(false) } }
    }

    private func flow(_ shows: Bool) {
        if !shows { Sideways.turn(false) }
        still { showsFlow = shows }
    }

    /// Without the usual animation, because the screen turns at the same time.
    private func still(_ change: () -> Void) {
        var still = Transaction()
        still.disablesAnimations = true
        withTransaction(still, change)
    }

    @ViewBuilder private func news(_ o: Overview) -> some View {
        if store.server?.isDemo == true { DemoNote() }
        Section {
            VStack(alignment: .leading, spacing: 12) {
                Hero(o: o)
                if !o.expense.isEmpty {
                    Button { flow(true) } label: {
                        HStack {  // not a label, whose picture gets the colour of the list
                            Image(systemName: "arrow.triangle.branch").rotationEffect(.degrees(90)).accessibilityHidden(true)
                            Text(tr("Geldfluss anzeigen"))
                        }
                    }
                    .buttonStyle(.bordered)
                    .tint(.white)
                    .padding(.bottom, 6)
                }
            }
            .swipes(through: o)
        }
        .listRowBackground(Color.hero)
        if let first = o.review.first {
            Section { ReviewCard(booking: first, count: o.reviewCount) }
                .listRowBackground(Color.peach)
        }
        ForEach(o.banks ?? []) { bank in
            Section { Label(Format.problem(bank), systemImage: "exclamationmark.triangle") }
                .listRowBackground(Color.peach)
        }
        ForEach(o.deadlines ?? []) { d in
            Section { DeadlineCard(deadline: d) }
                .listRowBackground(Color.peach)
        }
        if !o.trips.isEmpty {
            Section {
                ForEach(o.trips) { t in
                    NavigationLink(value: TripLink(id: t.id, name: t.name)) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(t.name)
                            Text(tr("\(Format.count(t.count, "Ausgabe", "Ausgaben")) zuordnen")).font(.footnote).foregroundStyle(.secondary)
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder private func spending(_ o: Overview) -> some View {
        Spending(o: o)
        if let moved = o.shifted, !moved.isEmpty { Shifted(moved: moved) }
        if !o.limits.isEmpty { Section(tr("Monatslimits")) { ForEach(o.limits, id: \.self) { LimitRow(limit: $0) } } }
    }

    @ViewBuilder private func outlook(_ o: Overview) -> some View {
        if !o.coming.isEmpty { Coming(due: o.coming) }
        if let history = o.history, history.count > 1 { WhatWasLeft(history: history.suffix(6).reversed()) { top += 1 } }
    }
}

/// Nobody should take the invented amounts for real ones.
struct DemoNote: View {
    @Environment(Store.self) private var store

    var body: some View {
        Section {
            HStack {
                Text(tr("Demo mit erfundenen Daten"))
                Spacer()
                Button(tr("Beenden")) { Task { await store.leave() } }.buttonStyle(.bordered)
            }
        }
    }
}

/// One category of one month, the way the screen behind it needs it.
struct Side: Hashable {
    let month: String
    let space: Int?
    let side: String
    let slice: Slice
}

struct MonthMenu: View {
    let o: Overview
    let short: Bool
    @Environment(Store.self) private var store

    private var months: [String] {
        let newest = max(store.month, o.lastMonth ?? store.month, Format.month(of: Date()))
        var list = [newest]
        while let m = list.last, m > min(o.firstMonth ?? m, store.month), list.count < 600 { list.append(Format.shift(month: m, by: -1)) }
        return list
    }

    var body: some View {
        @Bindable var store = store
        Menu {
            Picker(tr("Monat"), selection: $store.month) {
                ForEach(months, id: \.self) { Text(Format.month($0)).tag($0) }
            }
        } label: {
            // Always as wide, so that the arrows stay under the finger
            Text(Format.month(store.month, short: short)).monospacedDigit().fixedSize().frame(minWidth: short ? 78 : 140)
        }
    }
}

struct MonthArrow: View {
    let o: Overview
    let by: Int
    var size: CGFloat?
    @Environment(Store.self) private var store

    var body: some View {
        let next = o.month(from: store.month, by: by)
        Button { store.month = next ?? store.month } label: {
            Image(systemName: by < 0 ? "chevron.left" : "chevron.right").frame(minWidth: size, minHeight: size).contentShape(.rect)
        }
        .disabled(next == nil)
        .accessibilityLabel(by < 0 ? tr("Vorheriger Monat") : tr("Nächster Monat"))
    }
}

extension View {
    /// Swiping sideways goes through the months, too. Over buttons it has to win against them, which only works where nothing scrolls.
    func swipes(through o: Overview, overButtons: Bool = false) -> some View { modifier(Swipes(o: o, overButtons: overButtons)) }
}

private struct Swipes: ViewModifier {
    let o: Overview
    let overButtons: Bool
    @Environment(Store.self) private var store

    @ViewBuilder func body(content: Content) -> some View {
        if overButtons {
            content
                .contentShape(.rect)
                .highPriorityGesture(
                    DragGesture(minimumDistance: 30).onEnded { drag in
                        let way = drag.translation
                        if abs(way.width) > 2 * abs(way.height) { step(way.width < 0 ? 1 : -1) }
                    })
        } else {
            content
                .contentShape(.rect)
                .gesture(Swipe(direction: .left) { step(1) })
                .gesture(Swipe(direction: .right) { step(-1) })
        }
    }

    private func step(_ by: Int) { store.month = o.month(from: store.month, by: by) ?? store.month }

    /// The one of UIKit, which leaves scrolling up and down alone
    private struct Swipe: UIGestureRecognizerRepresentable {
        let direction: UISwipeGestureRecognizer.Direction
        let action: () -> Void

        func makeUIGestureRecognizer(context: Context) -> UISwipeGestureRecognizer {
            let swipe = UISwipeGestureRecognizer()
            swipe.direction = direction
            return swipe
        }

        func handleUIGestureRecognizerAction(_ recognizer: UISwipeGestureRecognizer, context: Context) { action() }
    }
}

/// The one number that matters in a month, and what it is called
extension Overview {
    var headline: String {
        if let f = forecast { return f.free < 0 ? tr("Bis Monatsende fehlen voraussichtlich") : tr("Noch frei bis Monatsende") }
        if left < 0 { return tr("Mehr ausgegeben, als hereinkam") }
        if missing > 0 { return tr("Mehr ausgegeben und gespart, als hereinkam") }
        return month == Format.month(of: Date()) ? tr("Noch übrig") : tr("Übrig geblieben")
    }

    var headlineAmount: String { Format.euro(forecast.map { abs($0.free) } ?? (missing > 0 ? missing : abs(left)), whole: true) }
}

private struct Hero: View {
    let o: Overview

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(o.headline).foregroundStyle(.white.opacity(0.85))
            Text(o.headlineAmount).font(.system(.largeTitle, weight: .semibold)).monospacedDigit()
            GeometryReader { room in
                let whole = Double(max(1, max(o.earned, o.spent + max(0, o.saved))))
                HStack(spacing: 2) {
                    Capsule().fill(Color.mint).frame(width: room.size.width * Double(o.spent) / whole)
                    if o.saved > 0 { Capsule().fill(Color.teal).frame(width: room.size.width * Double(o.saved) / whole) }
                    if due > 0 { Capsule().fill(.white.opacity(0.5)).frame(width: room.size.width * Double(due) / whole) }
                    if o.left > due { Capsule().fill(.white) }
                }
            }
            .frame(height: 12)
            .accessibilityHidden(true)
            ViewThatFits {
                HStack { legend }
                VStack(alignment: .leading) { legend }
            }
            .font(.footnote)
            if let f = o.forecast { Text(Format.forecast(f)).font(.footnote).foregroundStyle(.white.opacity(0.85)) }
            if let text = Format.balance(o) { Text(text).font(.footnote).foregroundStyle(.white.opacity(0.85)) }
        }
        .foregroundStyle(.white)
        .padding(.vertical, 6)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("card")
    }

    /// Of what is left, the part that is still to be paid
    private var due: Int { min(o.forecast?.costs ?? 0, max(o.left, 0)) }

    @ViewBuilder private var legend: some View {
        Label(tr("\(Format.euro(o.spent, whole: true)) ausgegeben"), systemImage: "circle.fill").labelStyle(Dot(color: .mint))
        Spacer(minLength: 0)
        if o.saved > 0 {
            Label(tr("\(Format.euro(o.saved, whole: true)) gespart"), systemImage: "circle.fill").labelStyle(Dot(color: .teal))
        }
        if due > 0 {
            Label(tr("\(Format.euro(due, whole: true)) gehen noch ab"), systemImage: "circle.fill").labelStyle(Dot(color: .white.opacity(0.5)))
        }
    }

    private struct Dot: LabelStyle {
        let color: Color
        func makeBody(configuration: Configuration) -> some View {
            HStack(spacing: 6) {
                Circle().fill(color).frame(width: 8, height: 8)
                configuration.title
            }
        }
    }
}

private struct Spending: View {
    let o: Overview

    var body: some View {
        let top = Double(max(1, o.expense.map { max($0.amount, $0.normal ?? 0) }.max() ?? 1))
        Section {
            if o.expense.isEmpty { Text(tr("In diesem Monat gibt es noch keine Ausgaben.")) }
            ForEach(o.expense) { g in
                NavigationLink(value: Side(month: o.month, space: store.space, side: "expense", slice: g)) {
                    VStack(alignment: .leading, spacing: 8) {
                        Line(amount: Format.euro(g.amount, whole: true)) { Text(g.name) }
                        Bar(part: Double(g.amount) / top, color: g.above ? .above : .teal,
                            mark: g.normal.flatMap { $0 > 0 ? Double($0) / top : nil })
                    }
                    .padding(.vertical, 2)
                    .accessibilityElement(children: .combine)
                    .accessibilityHint(Format.compare(g))
                }
            }
        } header: {
            Text(tr("Wohin es ging"))
        } footer: {
            if o.expense.contains(where: { $0.normal != nil }) { Text(tr("Der Strich zeigt deinen normalen Monat.")) }
        }
        if !o.income.isEmpty {
            Section(tr("Woher es kam")) {
                ForEach(o.income) { g in
                    NavigationLink(value: Side(month: o.month, space: store.space, side: "income", slice: g)) {
                        Line(amount: Format.euro(g.amount, whole: true)) { Text(g.name) }
                    }
                }
                if let used = o.fromSavings, used > 0 { Line(amount: Format.euro(used, whole: true)) { Text(tr("Vom Ersparten")) } }
                if let used = o.fromBalance, used > 0 { Line(amount: Format.euro(used, whole: true)) { Text(tr("Vom Kontostand")) } }
            }
        }
    }

    @Environment(Store.self) private var store
}

private struct LimitRow: View {
    let limit: Limit
    @Environment(Store.self) private var store

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Line(amount: tr("\(Format.euro(limit.spent, whole: true)) von \(Format.euro(limit.limit, whole: true))")) {
                Text(store.space == nil ? "\(limit.title), \(store.spaceName(limit.spaceId) ?? "")" : limit.title)
            }
            Bar(part: Double(limit.spent) / Double(max(1, limit.limit)), color: limit.isOver ? .above : .teal)
            Text(limit.isOver
                ? tr("\(Format.euro(limit.spent - limit.limit, whole: true)) über dem Limit")
                : tr("noch \(Format.euro(limit.limit - limit.spent, whole: true))"))
                .font(.footnote).foregroundStyle(.secondary)
        }
        .accessibilityElement(children: .combine)
    }
}

private struct Shifted: View {
    let moved: [Booking]

    var body: some View {
        Section {
            ForEach(moved) { b in NavigationLink(value: b) { BookingRow(booking: b) } }
        } header: {
            Text(tr("Umgeschichtet"))
        } footer: {
            Text(tr("Das ändert nur, wo dein Geld liegt. Im Monat zählt es weder als Ausgabe noch als gespart."))
        }
    }
}

private struct WhatWasLeft: View {
    let history: [Overview.Past]
    let goUp: () -> Void
    @Environment(Store.self) private var store

    var body: some View {
        Section {
            ForEach(history) { past in
                Button {
                    store.month = past.month
                    goUp()
                } label: {
                    Line(amount: Format.euro(past.left, whole: true)) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(Format.month(past.month))
                            if let text = past.month == Format.month(of: Date()) ? tr("bisher") : past.balance.map({ tr("Konten danach \(Format.euro($0, whole: true))") }) {
                                Text(text).font(.footnote).foregroundStyle(Color.secondary)
                            }
                        }
                    }
                    .foregroundStyle(past.left < 0 ? Color.above : .primary)
                }
                .accessibilityElement(children: .combine)
            }
        } header: {
            Text(tr("Was übrig blieb"))
        } footer: {
            Text(tr("Was übrig bleibt, liegt auf deinen Alltagskonten, also Girokonto, Kreditkarte und Bargeld. Gespartes ist schon abgezogen."))
        }
    }
}

private struct Coming: View {
    let due: [Due]

    var body: some View {
        Section(tr("Kommt noch diesen Monat")) {
            ForEach(due, id: \.self) { d in
                Line(amount: d.steady ? Format.signed(d.amount) : tr("etwa \(Format.signed(d.amount))")) {
                    Text(Format.day(d.next)).foregroundStyle(.secondary)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(d.title).lineLimit(1)
                        if let part = d.counts, part != d.amount {
                            Text(tr("zählt mit \(Format.euro(abs(part)))")).font(.footnote).foregroundStyle(.secondary)
                        }
                    }
                }
            }
        }
    }
}

/// Cancel in time, or let it go on: the answer ends the reminder.
private struct DeadlineCard: View {
    let deadline: Deadline
    @Environment(Store.self) private var store
    @State private var problem: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(deadline.name).font(.headline)
            Text(Format.deadline(deadline))
            ViewThatFits {
                HStack { answers }
                VStack(alignment: .leading) { answers }
            }
            .buttonStyle(.bordered)
            if let problem { Text(problem).foregroundStyle(.red) }
        }
        .padding(.vertical, 4)
    }

    @ViewBuilder private var answers: some View {
        Button(tr("Ich habe gekündigt")) { decide(true) }
        Button(tr("Weiterlaufen lassen")) { decide(false) }
    }

    private func decide(_ cancelled: Bool) {
        guard let server = store.server else { return }
        Task {
            do {
                try await server.decide(contract: deadline.id, cancelled: cancelled)
                store.refresh()
            } catch {
                problem = store.check(error)
            }
        }
    }
}

private struct SliceScreen: View {
    let side: Side

    var body: some View {
        Loaded(key: side.slice.id) {
            // Of a holiday all bookings, whatever the month.
            guard let trip = side.slice.tag else { return try await $0.group(space: side.space, month: side.month, side: side.side, slice: side.slice) }
            return try await $0.trip(trip).1.items
        } content: { bookings in
            List {
                Section {
                    ForEach(bookings) { b in NavigationLink(value: b) { BookingRow(booking: b, amount: b.shownAmount) } }
                } header: {
                    Text(header(bookings)).textCase(nil)
                }
                if let trip = side.slice.tag {
                    NavigationLink(tr("Zuordnen und bearbeiten"), value: TripLink(id: trip, name: side.slice.name))
                }
            }
            .readable()
        }
        .navigationTitle(side.slice.name)
        .navigationBarTitleDisplayMode(.inline)
    }

    private func header(_ bookings: [Booking]) -> String {
        guard side.slice.tag != nil else { return [Format.euro(side.slice.amount), Format.compare(side.slice)].filter { !$0.isEmpty }.joined(separator: ", ") }
        let total = -bookings.reduce(0) { $0 + $1.amount }
        return tr("Insgesamt \(Format.euro(total)), davon \(Format.euro(side.slice.amount)) im \(Format.month(side.month)).")
    }
}
