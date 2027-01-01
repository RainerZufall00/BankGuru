import MoneanderKit
import SwiftUI

struct BookingRow: View {
    let booking: Booking
    var amount: Int?
    var marked = false

    var body: some View {
        Line(amount: Format.signed(amount ?? booking.amount)) {
            VStack(alignment: .leading, spacing: 2) {
                Text(booking.title).lineLimit(1)
                Text(([Format.day(booking.date) + " " + booking.place] + booking.tags.map(\.name)).joined(separator: ", "))
                    .font(.footnote)
                    .foregroundStyle(marked ? AnyShapeStyle(.primary) : AnyShapeStyle(booking.open ? Color.above : Color.secondary))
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
    // Only on an iPad: the line that is marked, and its booking, which stays when a search hides the line
    @State private var marked: Int?
    @State private var open: Booking?
    @State private var columns = NavigationSplitViewVisibility.all
    @Environment(\.horizontalSizeClass) private var width

    var body: some View {
        if width == .regular {
            NavigationSplitView(columnVisibility: $columns) {
                list(selection: $marked) { BookingRow(booking: $0, marked: $0.id == marked) }
                    .listStyle(.insetGrouped)
                    .navigationSplitViewColumnWidth(min: 300, ideal: 380, max: 460)
                    .toolbar(removing: .sidebarToggle)
            } detail: {
                NavigationStack {
                    if let open {
                        BookingScreen(booking: open) { (marked, self.open) = (nil, nil) }.bookingLinks()
                    } else {
                        ContentUnavailableView(tr("Wähle einen Umsatz aus"), systemImage: "list.bullet")
                    }
                }
                .id(open?.id)
            }
            .navigationSplitViewStyle(.balanced)
            .onChange(of: marked) { _, id in if let b = items.first(where: { $0.id == id }) { open = b } }
            .onChange(of: store.space) { (marked, open) = (nil, nil) }
        } else {
            NavigationStack {
                list(selection: nil) { b in NavigationLink(value: b) { BookingRow(booking: b) } }.bookingLinks()
            }
        }
    }

    private func list(selection: Binding<Int?>?, @ViewBuilder row: @escaping (Booking) -> some View) -> some View {
        List(selection: selection) {
            if let problem { Banner(text: problem).listRowInsets(.init()).listRowBackground(Color.clear) }
            ForEach(items) { b in
                row(b).task { if b.id == items.last?.id { await more() } }
            }
        }
        .tint(selection == nil ? Color.petrol : .marked)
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
    var removed: () -> Void = {}
    @State private var choosing = false
    @State private var problem: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        List {
            if let twin = booking.duplicate {
                Section { TwinQuestion(booking: booking, twin: twin) { isSame in
                    guard isSame else { return reload() }
                    removed()
                    dismiss()
                } }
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
        .readable()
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
