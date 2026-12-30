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
                Text(tr("Was war das?")).font(.headline)
                Spacer()
                if count > 1 { Button(tr("Alle \(count)")) { showsAll = true }.buttonStyle(.borderless) }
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
            if let twin = booking.duplicate {
                TwinQuestion(booking: booking, twin: twin)
            } else {
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(buttons(idea: idea, server: booking.suggestions)) { c in
                        Button { sort(c.id) } label: {
                            if c.id == idea?.id {
                                Label(c.name, systemImage: "apple.intelligence").accessibilityHint(tr("Vorschlag deines iPhones"))
                            } else {
                                Text(c.name)
                            }
                        }
                    }
                    Button(tr("Andere …")) { choosing = true }
                }
                .buttonStyle(ChoiceStyle())
                .disabled(busy)
            }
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

/// The bank and an import may have brought the same booking: only the user can tell.
struct TwinQuestion: View {
    let booking: Booking
    let twin: Booking.Twin
    var done: (_ isSame: Bool) -> Void = { _ in }
    @Environment(Store.self) private var store
    @State private var busy = false
    @State private var problem: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(tr("Das könnte derselbe Umsatz sein wie „\(twin.title)“ vom \(Format.fullDay(twin.date)).")).font(.footnote)
            Button(tr("Ist doppelt")) { answer(true) }
            Button(tr("Sind zwei")) { answer(false) }
            if let problem { Text(problem).font(.footnote).foregroundStyle(.red) }
        }
        .buttonStyle(ChoiceStyle())
        .disabled(busy)
    }

    private func answer(_ isSame: Bool) {
        guard let server = store.server else { return }
        Task {
            busy = true
            defer { busy = false }
            do {
                try await server.answer(duplicate: booking.id, isSame: isSame)
                done(isSame)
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
                    .overlay { if page.items.isEmpty { ContentUnavailableView(tr("Alles eingeordnet"), systemImage: "checkmark.circle") } }
                    .ideas(for: page.items)
            }
            .navigationTitle(tr("Was war das?"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button(tr("Fertig")) { dismiss() } } }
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
        let income = [("income", tr("Einnahmen"))], rest = [("expense", tr("Ausgaben")), ("saving", tr("Sparen & Anlegen"))]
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
            .searchable(text: $search, prompt: tr("Kategorie suchen"))
            .navigationTitle(tr("Kategorie"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button(tr("Abbrechen")) { dismiss() } } }
        }
    }
}
