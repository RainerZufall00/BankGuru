import MoneanderKit
import Charts
import SwiftUI

struct AccountsScreen: View {
    @Environment(Store.self) private var store
    @State private var fetching: BankConnection?

    private struct Content: Sendable {
        let accounts: [Account]
        let wealth: [WealthPoint]
        let connections: [BankConnection]
    }

    var body: some View {
        NavigationStack {
            let space = store.space
            Loaded(key: "\(space ?? 0)") { server in
                async let accounts = server.accounts()
                async let wealth = server.wealth(space: space)
                async let connections = server.connections()
                return Content(accounts: try await accounts, wealth: try await wealth.points, connections: try await connections)
            } content: { c in
                let open = c.accounts.filter { !$0.closed && (space == nil || $0.spaceId == space) }
                List {
                    if let last = c.wealth.last, !open.isEmpty { WealthSection(points: c.wealth, last: last) }
                    section(tr("Bankkonten"), open.filter { !$0.isDepot })
                    section(tr("Depots"), open.filter(\.isDepot))
                    if !c.connections.isEmpty {
                        Section(tr("Bankzugänge")) {
                            ForEach(c.connections) { bank in
                                VStack(alignment: .leading, spacing: 6) {
                                    HStack {
                                        Text(bank.name)
                                        Spacer()
                                        Button(tr("Abrufen")) { fetching = bank }.buttonStyle(.bordered)
                                    }
                                    if let last = bank.lastSync { Text(tr("Zuletzt \(Format.day(last))")).font(.footnote).foregroundStyle(.secondary) }
                                    if let error = bank.error { Text(error).font(.footnote).foregroundStyle(Color.above) }
                                }
                            }
                        }
                    }
                }
                .readable()
                .overlay { if open.isEmpty { ContentUnavailableView(tr("Noch keine Konten"), systemImage: "building.columns", description: Text(tr("Verbinde deine Bank im Browser."))) } }
            }
            .toolbar { SpaceMenu() }
            .navigationTitle(tr("Konten"))
            .sheet(item: $fetching) { FetchScreen(bank: $0) }
        }
    }

    @ViewBuilder private func section(_ title: String, _ accounts: [Account]) -> some View {
        if !accounts.isEmpty {
            Section(title) {
                ForEach(accounts) { a in
                    if a.holdings.isEmpty {
                        row(a)
                    } else {
                        DisclosureGroup { ForEach(a.holdings, id: \.self) { HoldingRow(h: $0) } } label: { row(a) }
                    }
                }
            }
        }
    }

    private func row(_ a: Account) -> some View {
        Line(amount: Format.euro(a.balance)) {
            VStack(alignment: .leading, spacing: 2) {
                Text(a.name)
                let day = a.lastSync ?? a.balanceAt ?? a.newest
                Text([a.space, day.map { tr("Stand \(Format.day($0))") }].compactMap { $0 }.joined(separator: ", "))
                    .font(.footnote).foregroundStyle(.secondary)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

private struct HoldingRow: View {
    let h: Holding

    var body: some View {
        Line(amount: Format.euro(h.value)) {
            VStack(alignment: .leading, spacing: 2) {
                Text(h.name)
                let shares = (Double(h.quantity) ?? 0).formatted(.number.precision(.fractionLength(0...4)).locale(Texts.locale))
                let gain = h.cost.map { h.value < $0 ? tr("\(Format.euro($0 - h.value)) Verlust") : tr("\(Format.euro(h.value - $0)) Gewinn") }
                Text([tr("\(shares) Stück"), gain].compactMap { $0 }.joined(separator: ", ")).font(.footnote).foregroundStyle(.secondary)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

private struct WealthSection: View {
    let points: [WealthPoint]
    let last: WealthPoint
    @State private var picked: String?

    var body: some View {
        let shown = points.first { $0.date == picked } ?? last
        Section(tr("Vermögen")) {
            VStack(alignment: .leading, spacing: 4) {
                Text(Format.euro(shown.total)).font(.largeTitle.weight(.semibold)).monospacedDigit()
                Text((shown.date == last.date ? "" : "\(Format.fullDay(shown.date)): ")
                    + tr("\(Format.euro(shown.accounts, whole: true)) auf Konten, \(Format.euro(shown.depots, whole: true)) in Depots"))
                    .font(.footnote).foregroundStyle(.secondary)
                if points.count > 1 { chart(shown).frame(height: 160).padding(.top, 8) }
            }
        }
    }

    private func chart(_ shown: WealthPoint) -> some View {
        Chart {
            ForEach(points) { p in
                LineMark(x: .value(tr("Datum"), p.date), y: .value(tr("Vermögen"), Double(p.total) / 100))
                    .foregroundStyle(Color.teal)
                    .accessibilityLabel(Format.fullDay(p.date))
                    .accessibilityValue(Format.euro(p.total, whole: true))
            }
            if picked != nil { RuleMark(x: .value(tr("Datum"), shown.date)).foregroundStyle(.secondary) }
            PointMark(x: .value(tr("Datum"), shown.date), y: .value(tr("Vermögen"), Double(shown.total) / 100)).foregroundStyle(Color.teal)
        }
        .chartXSelection(value: $picked)
        .chartXAxis {
            AxisMarks(values: [points[0].date, last.date]) { v in
                // Since iOS 27 the other days come along, too, and their names would lie on top of each other.
                if let date = v.as(String.self), date == points[0].date || date == last.date {
                    AxisValueLabel(anchor: date == last.date ? .topTrailing : .topLeading) { Text(Format.month(date)) }
                }
            }
        }
        .chartYAxis {
            AxisMarks(values: .automatic(desiredCount: 3)) { v in
                AxisGridLine()
                if let euros = v.as(Double.self) { AxisValueLabel { Text(Format.euro(Int(euros * 100), whole: true)) } }
            }
        }
    }
}
