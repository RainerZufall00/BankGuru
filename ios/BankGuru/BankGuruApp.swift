import SwiftUI

@main
struct BankGuruApp: App {
    @State private var store = Store()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(store)
                .tint(.petrol)
                .task { await store.start() }
        }
        .onChange(of: phase) { _, new in
            if new == .background { Reminders.schedule() }
            if new == .active { store.refresh() }
        }
        .backgroundTask(.appRefresh(Reminders.task)) { await Reminders.run() }
    }
}

struct RootView: View {
    @Environment(Store.self) private var store
    @State private var tab = ProcessInfo.processInfo.environment["BANKGURU_TAB"] ?? "start"

    var body: some View {
        if store.server == nil {
            LoginView()
        } else {
            TabView(selection: $tab) {
                Tab("Übersicht", systemImage: "chart.bar.xaxis", value: "start") { OverviewScreen() }
                Tab("Umsätze", systemImage: "list.bullet", value: "umsaetze") { BookingsScreen() }
                Tab("Verträge", systemImage: "repeat", value: "vertraege") { ContractsScreen() }
                Tab("Konten", systemImage: "building.columns", value: "konten") { AccountsScreen() }
                Tab("Mehr", systemImage: "ellipsis", value: "mehr") { MoreScreen() }
            }
        }
    }
}
