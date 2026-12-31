import MoneanderKit
import SwiftUI

/// Who is logged in where, and what every screen needs.
@MainActor @Observable
final class Store {
    private(set) var server: Server?
    private(set) var me: Me?
    private(set) var categories: [BookingCategory] = []
    /// nil = everything
    var space = UserDefaults.standard.object(forKey: "space") as? Int {
        didSet { UserDefaults.standard.set(space, forKey: "space") }
    }
    var month = Format.month(of: Date())
    /// Shown on the login screen, for example after the session has ended.
    var notice = ""
    /// Counts up whenever something may have changed; the screens then load again.
    private(set) var version = 0
    let ideas = Ideas()

    init() {
        if let saved = Saved.load() { server = Server(address: saved.address, token: saved.token) }
    }

    func start() async {
        guard let server else { return }
        do {
            me = try await server.me()
            categories = try await server.categories()
            // The space may be gone since the last time.
            if let space, me?.spaces.contains(where: { $0.id == space }) != true { self.space = nil }
        } catch {
            check(error)
        }
    }

    func enter(address: URL, token: String) async {
        ideas.forget()
        Saved(address: address, token: token).store()
        server = Server(address: address, token: token)
        notice = ""
        await start()
        space = me?.start ?? me?.spaces.first?.id
    }

    /// Invented data from inside the app. It is gone when the app is closed.
    func enterDemo() async {
        ideas.forget()
        server = Server(demoOn: Date())
        notice = ""
        month = Format.month(of: Date())
        await start()
        space = me?.start ?? me?.spaces.first?.id
    }

    func leave(_ why: String = "") async {
        let old = server
        server = nil
        me = nil
        categories = []
        ideas.forget()
        space = nil
        notice = why
        Saved.delete()
        Reminders.forget()
        if why.isEmpty { try? await old?.logout() }
    }

    func refresh() {
        version += 1
        Task { await start() }
    }

    /// Returns the words for the user, or nothing if there is nothing to say.
    @discardableResult
    func check(_ error: any Error) -> String? {
        if error is CancellationError { return nil }
        if let e = error as? ServerError, e.needsLogin {
            Task { await leave(tr("Deine Anmeldung ist abgelaufen. Bitte melde dich noch einmal an.")) }
            return nil
        }
        return error.localizedDescription
    }

    func spaceName(_ id: Int) -> String? { me?.spaces.first { $0.id == id }?.name }
}

/// Address and session. The keychain keeps them on this device only.
struct Saved: Codable {
    let address: URL
    let token: String

    private static let query: [CFString: Any] = [
        kSecClass: kSecClassGenericPassword, kSecAttrService: "Moneander", kSecAttrAccount: "session",
    ]

    static func load() -> Saved? {
        var found: CFTypeRef?
        let q = query.merging([kSecReturnData: true, kSecMatchLimit: kSecMatchLimitOne]) { $1 }
        guard SecItemCopyMatching(q as CFDictionary, &found) == errSecSuccess, let data = found as? Data else { return nil }
        return try? JSONDecoder().decode(Saved.self, from: data)
    }

    func store() {
        Self.delete()
        guard let data = try? JSONEncoder().encode(self) else { return }
        let q = Self.query.merging([
            kSecValueData: data, kSecAttrAccessible: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]) { $1 }
        SecItemAdd(q as CFDictionary, nil)
    }

    static func delete() { SecItemDelete(query as CFDictionary) }
}
