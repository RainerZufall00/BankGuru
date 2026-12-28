import BankGuruKit
import SwiftUI

struct ContractsScreen: View {
    @Environment(Store.self) private var store

    var body: some View {
        NavigationStack {
            let space = store.space
            Loaded(key: "\(space ?? 0)") { try await $0.contracts(space: space) } content: { all in
                let active = all.filter { !$0.hidden && !$0.ended }
                let costs = active.filter { $0.amount < 0 }.sorted { $0.monthly < $1.monthly }
                let income = active.filter { $0.amount > 0 }.sorted { $0.monthly > $1.monthly }
                let monthly = -costs.reduce(0) { $0 + $1.monthly }
                List {
                    if costs.isEmpty {
                        Text("Noch keine Verträge erkannt. BankGuru findet sie, sobald eine Zahlung einige Male regelmäßig vorkommt.")
                    } else {
                        Section {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(Format.euro(monthly)).font(.largeTitle.weight(.semibold)).monospacedDigit()
                                Text("im Monat für \(Format.count(costs.count, "Vertrag", "Verträge")), \(Format.euro(monthly * 12, whole: true)) im Jahr")
                                    .foregroundStyle(.secondary)
                            }
                            .accessibilityElement(children: .combine)
                        }
                        Section("Laufende Kosten") { ForEach(costs) { ContractRow(c: $0) } }
                    }
                    if !income.isEmpty { Section("Regelmäßige Eingänge") { ForEach(income) { ContractRow(c: $0) } } }
                }
            }
            .toolbar { SpaceMenu() }
            .navigationTitle("Verträge")
        }
    }
}

private struct ContractRow: View {
    let c: Contract

    var body: some View {
        let when = c.next.map { "nächste \(Format.day($0))" } ?? "zuletzt \(Format.fullDay(c.last))"
        Line(amount: (c.steady ? "" : "etwa ") + Format.euro(abs(c.amount))) {
            VStack(alignment: .leading, spacing: 2) {
                Text(c.name)
                Text([Format.rhythm(c.months), when, c.category].compactMap { $0 }.joined(separator: ", "))
                    .font(.footnote).foregroundStyle(.secondary)
                if let change = c.change {
                    let more = c.amount < change.before
                    Text("seit \(Format.fullDay(change.since)) \(Format.euro(abs(c.amount - change.before))) \(more ? "teurer" : "günstiger")")
                        .font(.footnote).foregroundStyle(more ? Color.above : Color.secondary)
                }
            }
        }
        .accessibilityElement(children: .combine)
    }
}
