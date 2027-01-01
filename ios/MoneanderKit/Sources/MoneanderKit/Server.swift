import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

public struct ServerError: LocalizedError, Equatable {
    public let message: String
    public let status: Int
    public var errorDescription: String? { message }
    /// The session has ended, the user has to log in again.
    public var needsLogin: Bool { status == 401 }
}

/// Talks to the user's own server and to nobody else.
public final class Server: @unchecked Sendable {
    static let cookie = "moneander"

    public let address: URL
    /// The session, kept in the keychain by the app.
    public let token: String?
    private let session: URLSession
    private let demo: DemoServer?
    /// Invented data from inside the app; there is no server and no connection.
    public var isDemo: Bool { demo != nil }

    public convenience init(demoOn today: Date) {
        self.init(address: URL(string: "https://demo.invalid")!, token: nil, demo: DemoServer(today: today))
    }

    public convenience init(address: URL, token: String? = nil) { self.init(address: address, token: token, demo: nil) }

    private init(address: URL, token: String?, demo: DemoServer?) {
        self.address = address
        self.token = token
        self.demo = demo
        let setup = URLSessionConfiguration.ephemeral
        setup.httpShouldSetCookies = false
        setup.httpCookieAcceptPolicy = .never
        setup.urlCache = nil
        setup.timeoutIntervalForRequest = 30
        session = URLSession(configuration: setup, delegate: NoRedirects(), delegateQueue: nil)
    }

    deinit { session.finishTasksAndInvalidate() }

    // MARK: login

    public func status() async throws -> ServerStatus { try await get("status") }

    /// Returns the token of the new session.
    public func login(username: String, password: String) async throws -> String {
        try await openSession("login", ["username": username, "password": password])
    }

    public func login(code: String, verifier: String) async throws -> String {
        try await openSession("oidc/app", ["code": code, "verifier": verifier])
    }

    public func logout() async throws { _ = try await send("POST", "logout") }

    /// Where the browser starts the login at the identity provider.
    public func providerLogin(challenge: String) -> URL { url("oidc/app", ["challenge": challenge]) }

    /// What the provider's login brought back: moneander://anmeldung?code=… or ?fehler=…
    public static func code(from callback: URL) throws -> String {
        let items = URLComponents(url: callback, resolvingAgainstBaseURL: false)?.queryItems ?? []
        if let code = items.first(where: { $0.name == "code" })?.value, !code.isEmpty { return code }
        let problem = items.first { $0.name == "fehler" }?.value
        throw ServerError(message: problem ?? tr("Die Anmeldung hat nicht geklappt."), status: 400)
    }

    private func openSession(_ path: String, _ body: [String: String]) async throws -> String {
        let (_, answer) = try await send("POST", path, body: body)
        let headers = ["Set-Cookie": answer.value(forHTTPHeaderField: "Set-Cookie") ?? ""]
        let cookies = HTTPCookie.cookies(withResponseHeaderFields: headers, for: address)
        guard let token = cookies.first(where: { $0.name == Self.cookie })?.value, !token.isEmpty else {
            throw ServerError(message: tr("Unter dieser Adresse antwortet kein Moneander."), status: 0)
        }
        return token
    }

    // MARK: reading

    public func me() async throws -> Me { try await get("me") }

    public func overview(space: Int?, month: String) async throws -> Overview {
        try await get("overview", ["space": name(space), "month": month])
    }

    public func group(space: Int?, month: String, side: String, slice: Slice) async throws -> [Booking] {
        var query = ["space": name(space), "month": month, "side": side, "name": slice.name]
        query["tag"] = slice.tag.map(String.init)
        return try await get("overview/group", query)
    }

    public func transactions(space: Int?, search: String = "", onlyOpen: Bool = false, offset: Int = 0) async throws
        -> BookingPage
    {
        try await get("transactions", [
            "space": name(space), "q": String(search.prefix(100)), "show": onlyOpen ? "open" : "all",
            "offset": String(offset),
        ])
    }

    public func categories() async throws -> [BookingCategory] { try await get("categories") }
    public func tidy(space: Int) async throws -> Tidy { try await get("categories/tidy", ["space": "\(space)"]) }
    public func accounts() async throws -> [Account] { try await get("accounts") }
    public func contracts(space: Int?) async throws -> [Contract] { try await get("contracts", ["space": name(space)]) }
    public func wealth(space: Int?) async throws -> Wealth { try await get("wealth", ["space": name(space), "months": "24"]) }
    public func connections() async throws -> [BankConnection] { try await get("connections") }

    public func transaction(_ id: Int) async throws -> Booking { try await get("transactions/\(id)") }
    /// From all spaces: a family holiday also matters to whoever paid for it privately.
    public func trips() async throws -> [Trip] { try await get("tags") }
    public func trip(_ id: Int) async throws -> (Trip, TripDetail) {
        let data = try await send("GET", "tags/\(id)").0
        return (try decode(data), try decode(data))
    }

    private func name(_ space: Int?) -> String { space.map(String.init) ?? "all" }

    // MARK: changing

    public func sort(_ transaction: Int, into category: Int?) async throws -> Booking {
        // An explicit null opens the booking again.
        try decode(try await send("PATCH", "transactions/\(transaction)", body: ["category_id": category]).0)
    }

    /// Is this booking the same as its twin? Then it goes away.
    public func answer(duplicate transaction: Int, isSame: Bool) async throws {
        _ = try await send("PATCH", "transactions/\(transaction)", body: ["duplicate": isSame])
    }

    /// The answer to a deadline: cancelled, or it may go on.
    public func decide(contract: Int, cancelled: Bool) async throws {
        _ = try await send("POST", "contracts/\(contract)/decision", body: ["cancelled": cancelled])
    }

    /// Returns the id. Days are written as 2027-05-31.
    public func addTrip(name: String, separate: Bool, start: String?, end: String?, space: Int) async throws -> Int {
        struct New: Encodable { let name: String, separate: Bool, start, end: String?, space_id: Int }
        struct Made: Decodable { let id: Int }
        let new = New(name: name, separate: separate, start: start, end: end, space_id: space)
        return try (decode(try await send("POST", "tags", body: new).0) as Made).id
    }

    /// skip: does not belong to it, and is not suggested again
    public func change(trip: Int, add: [Int] = [], skip: [Int] = [], remove: [Int] = []) async throws {
        _ = try await send("POST", "tags/\(trip)/bookings", body: ["add": add, "skip": skip, "remove": remove])
    }

    /// Without an id it is a new one.
    public func save(category: Int?, name: String, kind: String, hidden: Bool, limit: Int?, space: Int) async throws {
        struct New: Encodable { let name, kind: String, hidden: Bool, space_id: Int }
        struct Made: Decodable { let id: Int }
        struct Limit: Encodable { let space_id, category_id: Int, amount: Int? }
        let new = New(name: name, kind: kind, hidden: hidden, space_id: space)
        var id = category
        if let id {
            _ = try await send("PUT", "categories/\(id)", body: new)
        } else {
            id = (try decode(try await send("POST", "categories", body: new).0) as Made).id
        }
        if kind == "expense", let id { _ = try await send("PUT", "limits", body: Limit(space_id: space, category_id: id, amount: limit)) }
    }

    /// Bookings, rules and the limit move to the other category; without one the bookings are open again.
    public func remove(category: Int, into other: Int?) async throws {
        _ = try await send("DELETE", "categories/\(category)", query: other.map { ["move_to": "\($0)"] } ?? [:])
    }

    public func keepApart(_ a: Int, _ b: Int) async throws { _ = try await send("POST", "categories/apart", body: ["a": a, "b": b]) }

    public func startFetch(_ connection: Int) async throws -> Job {
        try decode(try await send("POST", "connections/\(connection)/sync").0)
    }

    public func job(_ id: String) async throws -> Job { try await get("jobs/\(id)") }

    public func answer(_ job: String, prompt: String, value: String) async throws {
        _ = try await send("POST", "jobs/\(job)/answer", body: ["prompt_id": prompt, "value": value])
    }

    public func cancel(_ job: String) async throws { _ = try await send("POST", "jobs/\(job)/cancel") }

    // MARK: transport

    private func url(_ path: String, _ query: [String: String] = [:]) -> URL {
        var parts = URLComponents(url: address.appendingPathComponent("api/\(path)"), resolvingAgainstBaseURL: false)!
        if !query.isEmpty {
            parts.queryItems = query.sorted { $0.key < $1.key }.map { URLQueryItem(name: $0.key, value: $0.value) }
            // URLComponents leaves + alone, but servers read it as a space.
            parts.percentEncodedQuery = parts.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
        }
        return parts.url!
    }

    private func get<T: Decodable>(_ path: String, _ query: [String: String] = [:]) async throws -> T {
        try decode(try await send("GET", path, query: query).0)
    }

    private func decode<T: Decodable>(_ data: Data) throws -> T {
        do {
            return try Self.decoder.decode(T.self, from: data)
        } catch {
            throw ServerError(message: tr("Die Antwort des Servers passt nicht zu dieser App. Aktualisiere beide auf den neuesten Stand."), status: 0)
        }
    }

    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()

    private func send(_ method: String, _ path: String, query: [String: String] = [:], body: (any Encodable)? = nil)
        async throws -> (Data, HTTPURLResponse)
    {
        if let demo {
            let data = try await demo.answer(method, path, query, try body.map { try JSONEncoder().encode($0) })
            return (data, HTTPURLResponse(url: address, statusCode: 200, httpVersion: nil, headerFields: nil)!)
        }
        var request = URLRequest(url: url(path, query))
        request.httpMethod = method
        request.httpShouldHandleCookies = false
        request.setValue("moneander", forHTTPHeaderField: "X-Requested-With")
        request.setValue(Texts.language, forHTTPHeaderField: "Accept-Language")
        if let token { request.setValue("\(Self.cookie)=\(token)", forHTTPHeaderField: "Cookie") }
        if let body {
            request.httpBody = try JSONEncoder().encode(body)
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let data: Data, answer: URLResponse
        do {
            (data, answer) = try await session.data(for: request)
        } catch let error as URLError where error.code == .cancelled {
            throw CancellationError()
        } catch let error as URLError {
            throw ServerError(message: Self.explain(error), status: 0)
        }
        guard let answer = answer as? HTTPURLResponse else {
            throw ServerError(message: tr("Der Server ist nicht erreichbar."), status: 0)
        }
        if (300..<400).contains(answer.statusCode) {
            let target = answer.value(forHTTPHeaderField: "Location")
            let text = target.map { tr("Der Server ist unter einer anderen Adresse zu erreichen. Er verweist auf \($0).") }
            throw ServerError(message: text ?? tr("Der Server ist unter einer anderen Adresse zu erreichen."), status: answer.statusCode)
        }
        guard (200..<300).contains(answer.statusCode) else {
            struct Detail: Decodable { let detail: String }
            let detail = try? JSONDecoder().decode(Detail.self, from: data).detail
            throw ServerError(message: detail ?? tr("Der Server meldet Fehler \(answer.statusCode)."), status: answer.statusCode)
        }
        return (data, answer)
    }

    private static func explain(_ error: URLError) -> String {
        switch error.code {
        case .notConnectedToInternet: tr("Keine Verbindung. Bist du im WLAN zu Hause oder im VPN?")
        case .serverCertificateUntrusted, .serverCertificateHasBadDate, .serverCertificateHasUnknownRoot,
             .serverCertificateNotYetValid, .secureConnectionFailed:
            tr("Das Zertifikat des Servers wird nicht anerkannt.")
        case .appTransportSecurityRequiresSecureConnection: tr("Diese Adresse braucht https.")
        default: tr("Der Server ist nicht erreichbar. Bist du im WLAN zu Hause oder im VPN?")
        }
    }
}

/// The session must never follow to another address.
private final class NoRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(
        _: URLSession, task _: URLSessionTask, willPerformHTTPRedirection _: HTTPURLResponse, newRequest _: URLRequest,
        completionHandler: @escaping (URLRequest?) -> Void
    ) {
        completionHandler(nil)
    }
}
