import MoneanderKit
import SwiftUI

@main
struct MoneanderApp: App {
    @UIApplicationDelegateAdaptor private var sideways: Sideways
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

    var body: some View {
        if store.server == nil {
            LoginView()
        } else {
            TabView {
                Tab(tr("Übersicht"), systemImage: "chart.bar.xaxis") { OverviewScreen() }
                Tab(tr("Umsätze"), systemImage: "list.bullet") { BookingsScreen() }
                Tab(tr("Verträge"), systemImage: "repeat") { ContractsScreen() }
                Tab(tr("Konten"), systemImage: "building.columns") { AccountsScreen() }
                Tab(tr("Mehr"), systemImage: "ellipsis") { MoreScreen() }
            }
            .tabViewStyle(.sidebarAdaptable)  // a sidebar on the iPad, if wanted; the same as ever on the iPhone
        }
    }
}
