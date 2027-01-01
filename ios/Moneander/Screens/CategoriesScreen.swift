import MoneanderKit
import SwiftUI

struct CategoriesLink: Hashable {}

private let kinds = [("expense", tr("Ausgaben")), ("income", tr("Einnahmen")), ("saving", tr("Sparen & Anlegen"))]

struct CategoriesScreen: View {
    private struct Edited: Identifiable {
        var category: BookingCategory?
        var id: Int { category?.id ?? 0 }
    }

    @Environment(Store.self) private var store
    @State private var chosen: Int?
    @State private var editing: Edited?

    var body: some View {
        let space = chosen ?? store.space ?? store.me?.spaces.first?.id ?? 0
        Loaded(key: "categories \(space)", keeps: true) { server in
            // A server from before this page does not know what looks alike.
            (try await server.categories(), try? await server.tidy(space: space))
        } content: { all, tidy in
            let own = all.filter { $0.spaceId == space }
            List {
                if let spaces = store.me?.spaces, spaces.count > 1 {
                    Picker(tr("Bereich"), selection: Binding { space } set: { chosen = $0 }) {
                        ForEach(spaces) { Text($0.name).tag($0.id) }
                    }
                }
                if let tidy { Alike(tidy: tidy, categories: own) }
                ForEach(kinds, id: \.0) { kind, title in
                    let list = own.filter { $0.kind == kind }
                    if !list.isEmpty {
                        Section(title) { ForEach(list) { c in row(c) } }
                    }
                }
            }
            .readable()
        }
        .toolbar { Button(tr("Anlegen"), systemImage: "plus") { editing = Edited() } }
        .navigationTitle(tr("Kategorien"))
        .navigationBarTitleDisplayMode(.inline)
        .sheet(item: $editing) { CategoryForm(category: $0.category, space: $0.category?.spaceId ?? space) }
    }

    private func row(_ c: BookingCategory) -> some View {
        Button { editing = Edited(category: c) } label: {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(c.name).foregroundStyle(c.hidden == 0 ? .primary : .secondary)
                    if let limit = c.monthLimit {
                        Text(tr("Limit \(Format.euro(limit, whole: true))")).font(.footnote).foregroundStyle(.secondary)
                    }
                }
                Spacer(minLength: 12)
                Text(c.use).font(.footnote).foregroundStyle(.secondary)
            }
        }
        .tint(.primary)
    }
}

private extension BookingCategory {
    var use: String {
        if hidden != 0 { return tr("ausgeblendet") }
        return used == 0 ? tr("nicht benutzt") : used.map { Format.count($0, "Umsatz", "Umsätze") } ?? ""
    }
}

// MARK: tidying up

/// Pairs that may be the same: what the server notices, and what the model on this phone finds.
private struct Alike: View {
    let tidy: Tidy
    let categories: [BookingCategory]
    @Environment(Store.self) private var store

    var body: some View {
        let tidier = store.tidier, ideas = store.ideas
        let mine = tidier.found.filter { !tidy.settles($0.keep, $0.drop) }
        ForEach(tidy.pairs + mine) { pair in
            if let keep = categories.first(where: { $0.id == pair.keep }), let drop = categories.first(where: { $0.id == pair.drop }) {
                Section { PairCard(pair: pair, both: [keep, drop], tidy: tidy, isIdea: mine.contains(pair)) }
                    .listRowBackground(Color.peach)
            }
        }
        // The ones that come with the app differ from each other, there is nothing to look for.
        if tidy.categories.contains(where: \.own), ideas.isOn || ideas.obstacle != nil {
            Section {
                if let p = tidier.progress {
                    ProgressView(value: Double(p.done), total: Double(max(p.total, 1))) {
                        Text(tr("\(p.done) von \(p.total) verglichen")).font(.footnote)
                    }
                } else {
                    Button(tr("Dopplungen suchen"), systemImage: "apple.intelligence") { tidier.look(at: tidy, categories: categories) }
                        .disabled(ideas.obstacle != nil)
                }
                if let report = tidier.report { Text(report).font(.footnote).foregroundStyle(.secondary) }
            } footer: {
                Text(ideas.obstacle ?? tr("Das Modell auf diesem Gerät vergleicht die Namen und die häufigsten Empfänger. Zusammengelegt wird nur, was du bestätigst."))
            }
        }
    }
}

private struct PairCard: View {
    let pair: Tidy.Pair
    let both: [BookingCategory]
    let tidy: Tidy
    let isIdea: Bool
    @Environment(Store.self) private var store
    @State private var busy = false
    @State private var keeping: BookingCategory?
    @State private var problem: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(tr("Ist das dasselbe?")).font(.headline)
            ForEach(both) { c in
                VStack(alignment: .leading, spacing: 2) {
                    Line(amount: c.use) { Text(c.name) }
                    let payees = tidy.payees(of: c.id)
                    if !payees.isEmpty {
                        Text(payees.joined(separator: ", ")).font(.footnote).foregroundStyle(.secondary).lineLimit(2)
                    }
                }
                .accessibilityElement(children: .combine)
            }
            if isIdea {
                Label(pair.reason, systemImage: "apple.intelligence").font(.footnote)
            } else {
                Text(pair.reason).font(.footnote)
            }
            VStack(alignment: .leading, spacing: 8) {
                ForEach(both) { c in Button(tr("Als „\(c.name)“ zusammenlegen")) { keeping = c } }
                Button(tr("Sind verschieden")) { run { await store.change { try await $0.keepApart(pair.keep, pair.drop) } } }
            }
            .buttonStyle(ChoiceStyle())
            .disabled(busy)
            if let problem { Text(problem).font(.footnote).foregroundStyle(.red) }
        }
        .padding(.vertical, 6)
        .merging(other(than: keeping), into: $keeping) { drop, keep in run { await store.remove(category: drop, into: keep) } }
    }

    private func other(than c: BookingCategory?) -> BookingCategory? { both.first { $0.id != c?.id } }

    private func run(_ work: @escaping @MainActor () async -> String?) {
        Task {
            busy = true
            problem = await work()
            busy = false
        }
    }
}

private extension View {
    /// Asks before two categories become one.
    func merging(_ drop: BookingCategory?, into keep: Binding<BookingCategory?>, yes: @escaping (Int, Int) -> Void) -> some View {
        let isAsking = Binding { keep.wrappedValue != nil && drop != nil } set: { if !$0 { keep.wrappedValue = nil } }
        return confirmationDialog(
            tr("„\(drop?.name ?? "")“ geht in „\(keep.wrappedValue?.name ?? "")“ auf"), isPresented: isAsking, titleVisibility: .visible
        ) {
            if let drop, let keep = keep.wrappedValue {
                Button(tr("Zusammenlegen"), role: .destructive) { yes(drop.id, keep.id) }
            }
        } message: {
            Text(tr("Umsätze, Regeln und Limit ziehen mit um. Das lässt sich nicht rückgängig machen."))
        }
    }
}

// MARK: one category

private struct CategoryForm: View {
    let category: BookingCategory?
    let space: Int
    @Environment(Store.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var name: String
    @State private var kind: String
    @State private var limit: String
    @State private var isOffered: Bool
    @State private var target: BookingCategory?
    @State private var removing = false
    @State private var busy = false
    @State private var problem: String?

    init(category: BookingCategory?, space: Int) {
        self.category = category
        self.space = space
        _name = State(initialValue: category?.name ?? "")
        _kind = State(initialValue: category?.kind ?? "expense")
        _limit = State(initialValue: category?.monthLimit.map(Format.typed) ?? "")
        _isOffered = State(initialValue: category?.hidden != 1)
    }

    var body: some View {
        let amount = Format.cents(limit), hasLimit = !limit.trimmingCharacters(in: .whitespaces).isEmpty
        NavigationStack {
            Form {
                Section {
                    TextField(tr("Name"), text: $name)
                    Picker(tr("Zählt als"), selection: $kind) { ForEach(kinds, id: \.0) { Text($0.1).tag($0.0) } }
                    if kind == "expense" {
                        LabeledContent(tr("Limit im Monat")) {
                            TextField(tr("keins"), text: $limit).keyboardType(.decimalPad).multilineTextAlignment(.trailing)
                        }
                    }
                }
                if let category {
                    Section {
                        Toggle(tr("Zur Auswahl anbieten"), isOn: $isOffered)
                    } footer: {
                        Text(tr("Ausgeblendete Kategorien vergibt Moneander auch nicht mehr von selbst."))
                    }
                    Section {
                        NavigationLink(tr("Mit anderer Kategorie zusammenlegen")) { MergeTargets(category: category) { target = $0 } }
                        Button(tr("Löschen"), role: .destructive) { removing = true }
                            .confirmationDialog(tr("„\(category.name)“ löschen?"), isPresented: $removing, titleVisibility: .visible) {
                                Button(tr("Löschen"), role: .destructive) { run { await store.remove(category: category.id, into: nil) } }
                            } message: {
                                Text(category.used == 0
                                    ? tr("Die Kategorie wird nicht benutzt.")
                                    : tr("Ihre Umsätze sind danach wieder offen, und ihre Regeln werden gelöscht. Beim Zusammenlegen bleibt beides erhalten."))
                            }
                    }
                }
                if let problem { Text(problem).foregroundStyle(.red) }
            }
            .merging(category, into: $target) { drop, keep in run { await store.remove(category: drop, into: keep) } }
            .navigationTitle(category == nil ? tr("Kategorie anlegen") : tr("Kategorie bearbeiten"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(tr("Abbrechen")) { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(tr("Sichern")) {
                        run {
                            await store.change {
                                try await $0.save(
                                    category: category?.id, name: name, kind: kind, hidden: !isOffered,
                                    limit: amount == 0 ? nil : amount, space: space)
                            }
                        }
                    }
                    .disabled(busy || name.trimmingCharacters(in: .whitespaces).isEmpty || kind == "expense" && hasLimit && amount == nil)
                }
            }
        }
    }

    private func run(_ work: @escaping @MainActor () async -> String?) {
        Task {
            busy = true
            problem = await work()
            busy = false
            if problem == nil { dismiss() }
        }
    }
}

private struct MergeTargets: View {
    let category: BookingCategory
    let pick: (BookingCategory) -> Void
    @Environment(Store.self) private var store
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        List(store.categories.filter { $0.spaceId == category.spaceId && $0.kind == category.kind && $0.id != category.id }) { c in
            Button(c.name) {
                dismiss()
                pick(c)
            }
            .tint(.primary)
        }
        .navigationTitle(tr("Zusammenlegen mit"))
        .navigationBarTitleDisplayMode(.inline)
    }
}
