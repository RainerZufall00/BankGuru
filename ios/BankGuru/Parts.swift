import BankGuruKit
import SwiftUI

extension Color {
    static let petrol = Color("Petrol")  // lighter in dark mode, for text and controls
    static let hero = Color(red: 0.051, green: 0.231, blue: 0.267)
    static let teal = Color(red: 0.353, green: 0.588, blue: 0.6)
    static let mint = Color(red: 0.561, green: 0.769, blue: 0.761)
    static let above = Color(red: 0.918, green: 0.443, blue: 0.227)
    static let peach = Color("Peach")
}

/// Loads something from the server and shows it; keeps the old while the new is on its way.
struct Loaded<Value: Sendable, Content: View>: View {
    let key: String
    let load: (Server) async throws -> Value
    @ViewBuilder let content: (Value) -> Content

    @Environment(Store.self) private var store
    @State private var value: Value?
    @State private var shown = ""
    @State private var problem: String?

    var body: some View {
        ZStack {
            if let value, shown == key {
                content(value)
                    .refreshable { await run() }
                    .safeAreaInset(edge: .top) { if let problem { Banner(text: problem) } }
            } else if let problem {
                ContentUnavailableView {
                    Label("Das hat nicht geklappt", systemImage: "wifi.exclamationmark")
                } description: {
                    Text(problem)
                } actions: {
                    Button("Noch einmal versuchen") { Task { await run() } }
                }
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .task(id: "\(key) \(store.version)") { await run() }
    }

    private func run() async {
        guard let server = store.server else { return }
        let wanted = key
        do {
            let new = try await load(server)
            guard wanted == key else { return }
            value = new
            shown = wanted
            problem = nil
        } catch {
            if let text = store.check(error) { problem = text }
        }
    }
}

struct Banner: View {
    let text: String

    var body: some View {
        Text(text)
            .font(.footnote)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(12)
            .background(Color.peach, in: .rect(cornerRadius: 12))
            .padding(.horizontal)
    }
}

/// Name on the left, amount on the right; below each other when the text is large.
struct Line<Left: View>: View {
    let amount: String
    @ViewBuilder let left: Left

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .firstTextBaseline) {
                left
                Spacer(minLength: 12)
                Text(amount).monospacedDigit()
            }
            VStack(alignment: .leading) {
                left
                Text(amount).monospacedDigit()
            }
        }
    }
}

struct Bar: View {
    let part: Double
    var color = Color.teal
    var mark: Double?

    var body: some View {
        GeometryReader { room in
            let width = room.size.width
            ZStack(alignment: .leading) {
                Capsule().fill(.quaternary)
                Capsule().fill(color).frame(width: max(4, width * min(1, max(0, part))))
                if let mark {
                    Rectangle().fill(.primary).frame(width: 2, height: 14).offset(x: (width - 2) * min(1, max(0, mark)))
                }
            }
        }
        .frame(height: 10)
        .accessibilityHidden(true)
    }
}

struct SpaceMenu: ToolbarContent {
    @Environment(Store.self) private var store

    var body: some ToolbarContent {
        ToolbarItem(placement: .topBarLeading) {
            @Bindable var store = store
            if let spaces = store.me?.spaces, spaces.count > 1 {
                Picker("Bereich", selection: $store.space) {
                    ForEach(spaces) { Text($0.name).tag(Int?.some($0.id)) }
                    Text("Alles").tag(Int?.none)
                }
                .pickerStyle(.menu)
            }
        }
    }
}
