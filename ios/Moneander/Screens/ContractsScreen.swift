import MoneanderKit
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
                        Text(tr("Noch keine Verträge erkannt. Moneander findet sie, sobald eine Zahlung einige Male regelmäßig vorkommt."))
                    } else {
                        Section {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(Format.euro(monthly)).font(.largeTitle.weight(.semibold)).monospacedDigit()
                                Text(tr("im Monat für \(Format.count(costs.count, "Vertrag", "Verträge")), \(Format.euro(monthly * 12, whole: true)) im Jahr"))
                                    .foregroundStyle(.secondary)
                            }
                            .accessibilityElement(children: .combine)
                        }
                        Section(tr("Laufende Kosten")) { ForEach(costs) { ContractRow(c: $0) } }
                    }
                    if !income.isEmpty { Section(tr("Regelmäßige Eingänge")) { ForEach(income) { ContractRow(c: $0) } } }
                }
                .readable()
            }
            .toolbar { SpaceMenu() }
            .navigationTitle(tr("Verträge"))
        }
    }
}

private struct ContractRow: View {
    let c: Contract

    var body: some View {
        let when = c.next.map { tr("nächste \(Format.day($0))") } ?? tr("zuletzt \(Format.fullDay(c.last))")
        Line(amount: c.steady ? Format.euro(abs(c.amount)) : tr("etwa \(Format.euro(abs(c.amount)))")) {
            VStack(alignment: .leading, spacing: 2) {
                Text(c.name)
                Text([Format.rhythm(c.months), when, c.category].compactMap { $0 }.joined(separator: ", "))
                    .font(.footnote).foregroundStyle(.secondary)
                if let term = c.term {
                    Text(Format.term(term)).font(.footnote).foregroundStyle(term.remind ? Color.above : Color.secondary)
                }
                if let change = c.change {
                    let more = c.amount < change.before
                    let since = Format.fullDay(change.since), by = Format.euro(abs(c.amount - change.before))
                    Text(more ? tr("seit \(since) \(by) teurer") : tr("seit \(since) \(by) günstiger"))
                        .font(.footnote).foregroundStyle(more ? Color.above : Color.secondary)
                }
            }
        }
        .accessibilityElement(children: .combine)
    }
}
