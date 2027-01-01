import MoneanderKit
import SwiftUI

extension Color {
    static let petrol = Color("Petrol")  // lighter in dark mode, for text and controls
    static let marked = Color("Marked")  // behind white text, where petrol is too light in dark mode
    static let hero = Color(red: 0.051, green: 0.231, blue: 0.267)
    static let teal = Color(red: 0.353, green: 0.588, blue: 0.6)
    static let mint = Color(red: 0.561, green: 0.769, blue: 0.761)
    static let above = Color(red: 0.918, green: 0.443, blue: 0.227)
    static let peach = Color("Peach")
}

/// Loads something from the server and shows it; keeps the old while the new is on its way.
struct Loaded<Value: Sendable, Content: View>: View {
    let key: String
    /// Also what belongs to another key stays until then, only paler. Its page has to say itself what it shows.
    var keeps = false
    let load: (Server) async throws -> Value
    @ViewBuilder let content: (Value) -> Content

    @Environment(Store.self) private var store
    @State private var value: Value?
    @State private var shown = ""
    @State private var problem: String?

    var body: some View {
        ZStack {
            if let value, shown == key || keeps && problem == nil {
                content(value)
                    .animation(.easeIn(duration: 0.3)) { $0.opacity(shown == key ? 1 : 0.4) }
                    .allowsHitTesting(shown == key)
                    .refreshable { await run() }
                    .safeAreaInset(edge: .top) { if let problem { Banner(text: problem) } }
            } else if let problem {
                ContentUnavailableView {
                    Label(tr("Das hat nicht geklappt"), systemImage: "wifi.exclamationmark")
                } description: {
                    Text(problem)
                } actions: {
                    Button(tr("Noch einmal versuchen")) { store.refresh() }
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
            // Another space or month was chosen meanwhile, and its answer may already be here.
            guard !Task.isCancelled else { return }
            value = new
            shown = wanted
            problem = nil
        } catch {
            if !Task.isCancelled, let text = store.check(error) { problem = text }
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
    @Environment(\.dynamicTypeSize) private var size

    var body: some View {
        if size.isAccessibilitySize {
            VStack(alignment: .leading) {
                left
                Text(amount).monospacedDigit()
            }
        } else {
            HStack(alignment: .firstTextBaseline) {
                left
                Spacer(minLength: 12)
                Text(amount).monospacedDigit().fixedSize()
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
                Capsule().fill(.quaternary).frame(height: 10)
                Capsule().fill(color).frame(width: max(4, width * min(1, max(0, part))), height: 10)
                if let mark {
                    Rectangle().fill(.primary).frame(width: 2, height: 14).offset(x: (width - 2) * min(1, max(0, mark)))
                }
            }
        }
        .frame(height: 14)
        .accessibilityHidden(true)
    }
}

extension View {
    /// On an iPad a list stays narrow enough for the eye to get from the name to the amount.
    /// A large title would then stand at the edge, away from the list.
    @ViewBuilder func readable() -> some View {
        if UIDevice.current.userInterfaceIdiom == .pad {
            modifier(Readable()).toolbarTitleDisplayMode(.inline)
        } else {
            modifier(Readable())
        }
    }
}

private struct Readable: ViewModifier {
    @State private var sides: EdgeInsets?

    func body(content: Content) -> some View {
        content
            .contentMargins(.leading, sides?.leading, for: .scrollContent)
            .contentMargins(.trailing, sides?.trailing, for: .scrollContent)
            .onGeometryChange(for: EdgeInsets?.self) { room in
                let side = (room.size.width - 700) / 2, covered = room.safeAreaInsets
                // The margins count from the edge of the screen, and on the left the sidebar may lie on top of the list
                return side > 20 ? EdgeInsets(top: 0, leading: covered.leading + side, bottom: 0, trailing: covered.trailing + side) : nil
            } action: { sides = $0 }
    }
}

/// What a toolbar menu shows while it is closed.
struct MenuTitle: View {
    let text: String

    var body: some View {
        HStack(spacing: 4) {
            Text(text)
            Image(systemName: "chevron.down").font(.caption2.weight(.semibold))
        }
        .fixedSize()
    }
}

/// Stands out on the coloured card, where the usual grey looks dirty.
struct ChoiceStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .foregroundStyle(Color.petrol)
            .padding(.horizontal, 14)
            .frame(minHeight: 44)
            .background(Color(.systemBackground), in: .capsule)
            .opacity(configuration.isPressed ? 0.6 : 1)
    }
}

struct SpaceMenu: ToolbarContent {
    @Environment(Store.self) private var store

    var body: some ToolbarContent {
        ToolbarItem(placement: .topBarLeading) {
            @Bindable var store = store
            if let spaces = store.me?.spaces, spaces.count > 1 {
                Menu {
                    Picker(tr("Bereich"), selection: $store.space) {
                        ForEach(spaces) { Text($0.name).tag(Int?.some($0.id)) }
                        Text(tr("Alles")).tag(Int?.none)
                    }
                } label: {
                    MenuTitle(text: store.space.flatMap(store.spaceName) ?? tr("Alles"))
                }
            }
        }
    }
}
