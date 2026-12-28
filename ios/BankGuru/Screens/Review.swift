import BankGuruKit
import SwiftUI

/// "Was war das?": one booking and the likeliest categories, one tap each.
struct ReviewCard: View {
    let booking: Booking
    let count: Int
    @State private var showsAll = false

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Was war das?").font(.headline)
                Spacer()
                if count > 1 { Button("Alle \(count)") { showsAll = true }.buttonStyle(.borderless) }
            }
            ReviewButtons(booking: booking)
        }
        .padding(.vertical, 6)
        .sheet(isPresented: $showsAll) { ReviewList() }
    }
}

private struct ReviewButtons: View {
    let booking: Booking
    @Environment(Store.self) private var store
    @State private var busy = false
    @State private var choosing = false
    @State private var problem: String?

    var body: some View {
        let idea = store.ideas.isOn ? store.ideas.found[booking.id] : nil
        VStack(alignment: .leading, spacing: 10) {
            Line(amount: Format.euro(booking.amount)) {
                Text(booking.title)
                Text(Format.day(booking.date)).foregroundStyle(.secondary)
            }
            if !booking.purpose.isEmpty, booking.purpose != booking.title {
                Text(booking.purpose).font(.footnote).foregroundStyle(.secondary).lineLimit(2)
            }
            VStack(alignment: .leading, spacing: 8) {
                ForEach(buttons(idea: idea, server: booking.suggestions)) { c in
                    Button { sort(c.id) } label: {
                        if c.id == idea?.id {
                            Label(c.name, systemImage: "apple.intelligence").accessibilityHint("Vorschlag deines iPhones")
                        } else {
                            Text(c.name)
                        }
                    }
                }
                Button("Andere …") { choosing = true }
            }
            .buttonStyle(ChoiceStyle())
            .disabled(busy)
            if let problem { Text(problem).font(.footnote).foregroundStyle(.red) }
        }
        .sheet(isPresented: $choosing) { CategoryPicker(booking: booking) { sort($0) } }
    }

    private func sort(_ category: Int) {
        guard let server = store.server else { return }
        Task {
            busy = true
            defer { busy = false }
            do {
                _ = try await server.sort(booking.id, into: category)
                store.refresh()
            } catch {
                problem = store.check(error)
            }
        }
    }
}

private struct ReviewList: View {
    @Environment(Store.self) private var store
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            let space = store.space
            Loaded(key: "open \(space ?? 0)") { try await $0.transactions(space: space, onlyOpen: true) } content: { page in
                List(page.items) { b in Section { ReviewButtons(booking: b) }.listRowBackground(Color.peach) }
                    .overlay { if page.items.isEmpty { ContentUnavailableView("Alles eingeordnet", systemImage: "checkmark.circle") } }
                    .task(id: page.items.map(\.id) + [store.categories.count]) { await store.ideas.think(about: page.items, categories: store.categories) }
            }
            .navigationTitle("Was war das?")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Fertig") { dismiss() } } }
        }
    }
}

struct CategoryPicker: View {
    let booking: Booking
    let pick: (Int) -> Void
    @Environment(Store.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var search = ""

    var body: some View {
        let income = [("income", "Einnahmen")], rest = [("expense", "Ausgaben"), ("saving", "Sparen & Anlegen")]
        let kinds = booking.amount > 0 ? income + rest : rest + income
        NavigationStack {
            List {
                ForEach(kinds, id: \.0) { kind, title in
                    let list = store.categories.filter {
                        $0.kind == kind && $0.spaceId == booking.spaceId && $0.hidden == 0
                            && (search.isEmpty || $0.name.localizedStandardContains(search))
                    }
                    if !list.isEmpty {
                        Section(title) {
                            ForEach(list) { c in
                                Button {
                                    dismiss()
                                    pick(c.id)
                                } label: {
                                    HStack {
                                        Text(c.name).foregroundStyle(Color.primary)
                                        Spacer()
                                        if c.id == booking.categoryId { Image(systemName: "checkmark") }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            .searchable(text: $search, prompt: "Kategorie suchen")
            .navigationTitle("Kategorie")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Abbrechen") { dismiss() } } }
        }
    }
}
