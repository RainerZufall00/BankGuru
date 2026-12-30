import BankGuruKit
import SwiftUI

struct BookingRow: View {
    let booking: Booking
    var amount: Int?

    var body: some View {
        Line(amount: Format.signed(amount ?? booking.amount)) {
            VStack(alignment: .leading, spacing: 2) {
                Text(booking.title).lineLimit(1)
                Text(([Format.day(booking.date) + " " + booking.place] + booking.tags.map(\.name)).joined(separator: ", "))
                    .font(.footnote)
                    .foregroundStyle(booking.open ? Color.above : Color.secondary)
            }
        }
        .accessibilityElement(children: .combine)
    }
}

struct BookingsScreen: View {
    @Environment(Store.self) private var store
    @State private var search = ""
    @State private var items: [Booking] = []
    @State private var total: Int?
    @State private var problem: String?

    var body: some View {
        NavigationStack {
            List {
                if let problem { Banner(text: problem).listRowInsets(.init()).listRowBackground(Color.clear) }
                ForEach(items) { b in
                    NavigationLink(value: b) { BookingRow(booking: b) }
                        .task { if b.id == items.last?.id { await more() } }
                }
            }
            .overlay {
                if total == nil, problem == nil { ProgressView() }
                if total == 0, search.isEmpty { ContentUnavailableView(tr("Noch keine Umsätze"), systemImage: "tray") }
                if total == 0, !search.isEmpty { ContentUnavailableView.search(text: search) }
            }
            .searchable(text: $search, prompt: tr("Name, Zweck, Betrag oder Tag"))
            .task(id: "\(search) \(store.space ?? 0) \(store.version)") {
                // Waits for the end of typing; every further letter cancels this.
                if !search.isEmpty { try? await Task.sleep(for: .milliseconds(300)) }
                if !Task.isCancelled { await load() }
            }
            .refreshable { await load() }
            .toolbar { SpaceMenu() }
            .navigationTitle(tr("Umsätze"))
            .bookingLinks()
        }
    }

    private func load() async {
        guard let server = store.server else { return }
        do {
            let page = try await server.transactions(space: store.space, search: search)
            // The answer to an earlier search or space must not replace a newer one.
            guard !Task.isCancelled else { return }
            (items, total, problem) = (page.items, page.total, nil)
        } catch {
            if !Task.isCancelled, let text = store.check(error) { problem = text }
        }
    }

    private func more() async {
        guard let server = store.server, let total, items.count < total else { return }
        let before = items.count, wanted = search, space = store.space
        guard let page = try? await server.transactions(space: space, search: wanted, offset: before),
              items.count == before, wanted == search, space == store.space
        else { return }
        let known = Set(items.map(\.id))
        items += page.items.filter { !known.contains($0.id) }
    }
}

struct BookingScreen: View {
    @Environment(Store.self) private var store
    @State var booking: Booking
    @State private var choosing = false
    @State private var problem: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        List {
            if let twin = booking.duplicate {
                Section { TwinQuestion(booking: booking, twin: twin) { isSame in if isSame { dismiss() } else { reload() } } }
                    .listRowBackground(Color.peach)
            }
            Section {
                VStack(alignment: .leading, spacing: 4) {
                    Text(Format.signed(booking.amount)).font(.largeTitle.weight(.semibold)).monospacedDigit()
                    Text(booking.title)
                    Text(Format.fullDay(booking.date)).foregroundStyle(.secondary)
                }
                .accessibilityElement(children: .combine)
            }
            Section(tr("Kategorie")) {
                if booking.canSort {
                    Button { choosing = true } label: { LabeledContent(booking.place, value: tr("Ändern")) }
                } else {
                    Text(booking.place)
                }
                ForEach(booking.splits, id: \.self) { s in Line(amount: Format.euro(s.amount)) { Text(s.category ?? tr("Noch offen")) } }
                if let why = booking.catReason, !why.isEmpty { Text(why).font(.footnote).foregroundStyle(.secondary) }
                if let problem { Text(problem).foregroundStyle(.red) }
            }
            if booking.flow == "normal" { TagSection(booking: $booking) }
            if let shared = booking.shared {
                Section { Text(shared.by.map { tr("Freigegeben von \($0)") } ?? tr("Freigegeben von einer Person, die es nicht mehr gibt")) }
            } else {
                Section(tr("Von der Bank")) {
                    detail(tr("Empfänger"), booking.rawPayee)
                    detail(tr("Zweck"), booking.purpose)
                    detail(tr("Art"), booking.bookingText ?? "")
                    detail(tr("Konto"), booking.account)
                    detail(tr("Notiz"), booking.notes)
                }
            }
        }
        .navigationTitle(tr("Umsatz"))
        .navigationBarTitleDisplayMode(.inline)
        .sheet(isPresented: $choosing) { CategoryPicker(booking: booking) { sort($0) } }
    }

    @ViewBuilder private func detail(_ name: String, _ value: String) -> some View {
        if !value.isEmpty {
            VStack(alignment: .leading, spacing: 2) {
                Text(name).font(.footnote).foregroundStyle(.secondary)
                Text(value).textSelection(.enabled)
            }
        }
    }

    private func reload() {
        guard let server = store.server else { return }
        Task {
            do { booking = try await server.transaction(booking.id) } catch { problem = store.check(error) }
        }
    }

    private func sort(_ category: Int) {
        guard let server = store.server else { return }
        Task {
            do {
                booking = try await server.sort(booking.id, into: category)
                problem = nil
                store.refresh()
            } catch {
                problem = store.check(error)
            }
        }
    }
}
