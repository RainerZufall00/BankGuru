import BackgroundTasks
import MoneanderKit
import UserNotifications

/// iOS lets the app look at the server now and then; the notification is made on the phone itself.
enum Reminders {
    static let task = "io.github.rainerzufall00.moneander.refresh"

    static var isOn: Bool {
        get { UserDefaults.standard.bool(forKey: "reminders") }
        set { UserDefaults.standard.set(newValue, forKey: "reminders") }
    }

    /// False when the user has not allowed notifications.
    static func turnOn() async -> Bool {
        let allowed = (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])) ?? false
        isOn = allowed
        if allowed { schedule() }
        return allowed
    }

    static func forget() {
        UserDefaults.standard.removeObject(forKey: "notices")
        BGTaskScheduler.shared.cancelAllTaskRequests()
        UNUserNotificationCenter.current().removeAllDeliveredNotifications()
    }

    static func schedule() {
        guard isOn else { return }
        let request = BGAppRefreshTaskRequest(identifier: task)
        request.earliestBeginDate = Date(timeIntervalSinceNow: 4 * 3600)
        try? BGTaskScheduler.shared.submit(request)
    }

    static func run() async {
        guard isOn, let saved = Saved.load() else { return }
        schedule()
        let server = Server(address: saved.address, token: saved.token)
        guard let overview = try? await server.overview(space: nil, month: Format.month(of: Date())) else { return }
        let stored = UserDefaults.standard.data(forKey: "notices")
        var notices = stored.flatMap { try? JSONDecoder().decode(Notices.self, from: $0) } ?? Notices()
        for n in notices.update(with: overview) {
            let content = UNMutableNotificationContent()
            content.title = n.title
            content.body = n.text
            try? await UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: n.id, content: content, trigger: nil))
        }
        UserDefaults.standard.set(try? JSONEncoder().encode(notices), forKey: "notices")
    }
}
