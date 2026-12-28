import BankGuruKit
import SwiftUI

struct TripLink: Hashable {
    let id: Int
    let name: String
}

struct TripsLink: Hashable {}

extension View {
    /// Every tab can lead to a booking and from there to its holiday, and back. Links always carry a value:
    /// from a screen that was opened by a link with a view, those with a value lead nowhere.
    func bookingLinks() -> some View {
        navigationDestination(for: Booking.self) { BookingScreen(booking: $0) }
            .navigationDestination(for: TripLink.self) { TripScreen(link: $0) }
            .navigationDestination(for: TripsLink.self) { _ in TripsScreen() }
    }
}

struct TripsScreen: View {
    @Environment(Store.self) private var store
    @State private var adding = false

    var body: some View {
        Loaded(key: "trips") { try await $0.trips() } content: { all in
            List {
                if all.isEmpty {
                    Text("Was zu einem Urlaub oder Projekt gehört, steht in der Übersicht als eigener Posten. Dein normaler Monat und deine Limits bleiben davon unberührt.")
                }
                list("Urlaube und Projekte", all.filter(\.separate))
                list("Tags", all.filter { !$0.separate })
            }
        }
        .toolbar { Button("Anlegen", systemImage: "plus") { adding = true } }
        .navigationTitle("Urlaube und Tags")
        .navigationBarTitleDisplayMode(.inline)
        .sheet(isPresented: $adding) { NewTrip() }
    }

    @ViewBuilder private func list(_ title: String, _ trips: [Trip]) -> some View {
        if !trips.isEmpty {
            Section(title) {
                ForEach(trips) { t in
                    NavigationLink(value: TripLink(id: t.id, name: t.name)) {
                        Line(amount: Format.euro(t.total)) { TripName(trip: t) }.accessibilityElement(children: .combine)
                    }
                }
            }
        }
    }
}

private struct TripName: View {
    let trip: Trip
    @Environment(Store.self) private var store

    var body: some View {
        let home = (store.me?.spaces.count ?? 0) > 1 ? store.spaceName(trip.spaceId) ?? "" : ""
        VStack(alignment: .leading, spacing: 2) {
            Text(trip.name)
            Text([trip.period, home].filter { !$0.isEmpty }.joined(separator: ", ")).font(.footnote).foregroundStyle(.secondary)
        }
    }
}

struct TripScreen: View {
    let link: TripLink
    @Environment(Store.self) private var store
    @State private var searching = false
    @State private var problem: String?

    var body: some View {
        Loaded(key: "\(link.id)") { try await $0.trip(link.id) } content: { trip, detail in
            let most = Double(max(1, detail.categories.first?.amount ?? 1))
            List {
                Section {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(Format.euro(trip.total)).font(.largeTitle.weight(.semibold)).monospacedDigit()
                        TripName(trip: trip)
                    }
                    .accessibilityElement(children: .combine)
                    if let problem { Text(problem).foregroundStyle(.red) }
                }
                if !detail.suggested.isEmpty {
                    Suggestions(trip: trip, items: detail.suggested, during: true, change: change).id(detail.suggested)
                }
                if !detail.around.isEmpty {
                    Suggestions(trip: trip, items: detail.around, during: false, change: change).id(detail.around)
                }
                if !detail.categories.isEmpty {
                    Section("Wofür") {
                        ForEach(detail.categories, id: \.self) { c in
                            VStack(alignment: .leading, spacing: 8) {
                                Line(amount: Format.euro(c.amount)) { Text(c.name) }
                                Bar(part: Double(c.amount) / most)
                            }
                            .accessibilityElement(children: .combine)
                        }
                    }
                }
                Section {
                    ForEach(detail.items) { b in
                        NavigationLink(value: b) { BookingRow(booking: b) }
                            .swipeActions { Button("Entfernen", role: .destructive) { change([], [], [b.id]) } }
                    }
                    Button("Umsatz hinzufügen", systemImage: "plus") { searching = true }
                } header: {
                    Text("Umsätze")
                } footer: {
                    Text("Auch Zahlungen von davor und danach gehören dazu, zum Beispiel der Flug oder eine Anzahlung.")
                }
            }
            .sheet(isPresented: $searching) { BookingSearch(trip: trip) { change([$0], [], []) } }
        }
        .navigationTitle(link.name)
        .navigationBarTitleDisplayMode(.inline)
    }

    private func change(_ add: [Int], _ skip: [Int], _ remove: [Int]) {
        guard let server = store.server else { return }
        Task {
            do {
                try await server.change(trip: link.id, add: add, skip: skip, remove: remove)
                problem = nil
                store.refresh()
            } catch {
                problem = store.check(error)
            }
        }
    }
}

/// During the holiday most things belong to it, before and after only some.
private struct Suggestions: View {
    let trip: Trip
    let items: [Booking]
    let during: Bool
    let change: ([Int], [Int], [Int]) -> Void
    @State private var chosen: Set<Int>
    @State private var sent = false

    init(trip: Trip, items: [Booking], during: Bool, change: @escaping ([Int], [Int], [Int]) -> Void) {
        (self.trip, self.items, self.during, self.change) = (trip, items, during, change)
        _chosen = State(initialValue: during ? Set(items.map(\.id)) : [])
    }

    var body: some View {
        Section {
            ForEach(items) { b in
                let on = chosen.contains(b.id)
                Button { chosen.formSymmetricDifference([b.id]) } label: {
                    HStack {
                        Image(systemName: on ? "checkmark.circle.fill" : "circle").foregroundStyle(on ? Color.petrol : .secondary)
                        BookingRow(booking: b).foregroundStyle(.primary)
                    }
                }
                .accessibilityAddTraits(on ? .isSelected : [])
            }
            Button(chosen.isEmpty ? "Nichts davon gehört dazu" : "\(Format.count(chosen.count, "Umsatz", "Umsätze")) zuordnen") {
                sent = true
                change(items.map(\.id).filter(chosen.contains), items.map(\.id).filter { !chosen.contains($0) }, [])
            }
            .disabled(sent)
        } header: {
            Text(during ? "Gehört das dazu?" : "Davor oder danach gebucht")
        } footer: {
            Text(items.contains { $0.spaceId != trip.spaceId }
                ? "Was du nicht auswählst, wird nicht mehr vorgeschlagen. Was ein anderer Bereich bezahlt hat, wird für diesen freigegeben: Dort sind dann Name, Tag und Betrag zu sehen."
                : "Was du nicht auswählst, wird nicht mehr vorgeschlagen.")
        }
    }
}

private struct BookingSearch: View {
    let trip: Trip
    let add: (Int) -> Void
    @Environment(Store.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var search = ""
    @State private var found: [Booking] = []

    var body: some View {
        NavigationStack {
            List(found) { b in
                Button { add(b.id); dismiss() } label: { BookingRow(booking: b).foregroundStyle(.primary) }
            }
            .overlay { if found.isEmpty { ContentUnavailableView("Suche den Umsatz", systemImage: "magnifyingglass", description: Text("Das Datum spielt keine Rolle.")) } }
            .searchable(text: $search, placement: .navigationBarDrawer(displayMode: .always), prompt: "Name, Zweck oder Betrag")
            .task(id: search) {
                try? await Task.sleep(for: .milliseconds(300))
                guard !Task.isCancelled, let server = store.server else { return }
                let items = search.isEmpty ? [] : (try? await server.transactions(space: nil, search: search))?.items ?? []
                if !Task.isCancelled {
                    found = items.filter { b in
                        b.flow == "normal" && !b.tags.contains { $0.id == trip.id } && (b.shared == nil || b.spaceId == trip.spaceId)
                    }
                }
            }
            .navigationTitle("Umsatz hinzufügen")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Abbrechen") { dismiss() } } }
        }
    }
}

struct NewTrip: View {
    @Environment(Store.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var name = ""
    @State private var separate = true
    @State private var dated = true
    @State private var start = Date()
    @State private var end = Date()
    @State private var space = 0
    @State private var busy = false
    @State private var problem: String?

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Picker("Art", selection: $separate) {
                        Text("Urlaub oder Projekt").tag(true)
                        Text("Tag").tag(false)
                    }
                    .pickerStyle(.segmented)
                    TextField("Name", text: $name)
                } footer: {
                    Text(separate
                        ? "Zählt extra und lässt deinen normalen Monat unverändert."
                        : "Fasst Umsätze zusammen. In der Übersicht ändert sich nichts.")
                }
                if separate {
                    Section {
                        Toggle("Zeitraum", isOn: $dated)
                        if dated {
                            DatePicker("Erster Tag", selection: $start, displayedComponents: .date)
                            DatePicker("Letzter Tag", selection: $end, in: start..., displayedComponents: .date)
                        }
                    } footer: {
                        Text("BankGuru schlägt dann passende Ausgaben vor, auch von davor und danach.")
                    }
                }
                if let spaces = store.me?.spaces, spaces.count > 1 {
                    Picker("Bereich", selection: $space) { ForEach(spaces) { Text($0.name).tag($0.id) } }
                }
                if let problem { Text(problem).foregroundStyle(.red) }
            }
            .onAppear { if space == 0 { space = store.space ?? store.me?.spaces.first?.id ?? 0 } }
            .onChange(of: start) { if end < start { end = start } }
            .navigationTitle("Urlaub oder Tag")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Abbrechen") { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Anlegen", action: save).disabled(busy || name.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
        }
    }

    private func save() {
        guard let server = store.server else { return }
        let days = separate && dated
        busy = true
        Task {
            do {
                _ = try await server.addTrip(
                    name: name, separate: separate, start: days ? Format.iso(start) : nil, end: days ? Format.iso(end) : nil, space: space)
                store.refresh()
                dismiss()
            } catch {
                problem = store.check(error)
            }
            busy = false
        }
    }
}

/// In the details of a booking: what it belongs to besides its category.
struct TagSection: View {
    @Binding var booking: Booking
    @Environment(Store.self) private var store
    @State private var choosing = false
    @State private var problem: String?

    var body: some View {
        Section {
            ForEach(booking.tags) { t in
                NavigationLink(t.name, value: TripLink(id: t.id, name: t.name))
                    .swipeActions { Button("Entfernen", role: .destructive) { run { try await $0.change(trip: t.id, remove: [booking.id]) } } }
            }
            Button("Zuordnen") { choosing = true }
            if let problem { Text(problem).foregroundStyle(.red) }
        } header: {
            Text("Urlaub oder Tag")
        }
        .sheet(isPresented: $choosing) {
            TagPicker(booking: booking) { id in run { try await $0.change(trip: id, add: [booking.id]) } }
        }
    }

    private func run(_ action: @escaping (Server) async throws -> Void) {
        guard let server = store.server else { return }
        Task {
            do {
                try await action(server)
                booking = try await server.transaction(booking.id)
                problem = nil
                store.refresh()
            } catch {
                problem = store.check(error)
            }
        }
    }
}

private struct TagPicker: View {
    let booking: Booking
    let pick: (Int) -> Void
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            Loaded(key: "tags") { try await $0.trips() } content: { all in
                // Someone else's booking can only get a tag of the space it is shared with.
                let free = all.filter { t in
                    !booking.tags.contains { $0.id == t.id } && (booking.shared == nil || t.spaceId == booking.spaceId)
                }
                List {
                    Section {
                        ForEach(free) { t in
                            Button { pick(t.id); dismiss() } label: { TripName(trip: t).foregroundStyle(.primary) }
                        }
                        if free.isEmpty { Text("Lege unter „Mehr“ zuerst einen Urlaub oder Tag an.") }
                    } footer: {
                        if free.contains(where: { $0.spaceId != booking.spaceId }) {
                            Text("Wählst du etwas aus einem anderen Bereich, wird der Umsatz dafür freigegeben. Zu sehen sind dort Name, Tag und Betrag.")
                        }
                    }
                }
            }
            .navigationTitle("Urlaub oder Tag")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("Abbrechen") { dismiss() } } }
        }
    }
}
