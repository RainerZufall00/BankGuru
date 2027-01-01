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
    @Environment(\.horizontalSizeClass) private var width

    var body: some View {
        if store.server == nil {
            LoginView()
        } else {
            TabView {
                Tab(tr("Übersicht"), systemImage: "chart.bar.xaxis") { OverviewScreen().tint(.petrol) }
                Tab(tr("Umsätze"), systemImage: "list.bullet") { BookingsScreen().tint(.petrol) }
                Tab(tr("Verträge"), systemImage: "repeat") { ContractsScreen().tint(.petrol) }
                Tab(tr("Konten"), systemImage: "building.columns") { AccountsScreen().tint(.petrol) }
                Tab(tr("Mehr"), systemImage: "ellipsis") { MoreScreen().tint(.petrol) }
            }
            .tabViewStyle(.sidebarAdaptable)  // a sidebar on the iPad, if wanted; the same as ever on the iPhone
            .tint(width == .regular ? Color.marked : .petrol)  // the sidebar writes in white on it
        }
    }
}
