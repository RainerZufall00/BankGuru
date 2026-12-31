import AuthenticationServices
import MoneanderKit
import CryptoKit
import SwiftUI

let privacyPolicy = URL(string: "https://github.com/RainerZufall00/Moneander/blob/HEAD/docs/\(Texts.isGerman ? "datenschutz" : "privacy").md")!

struct LoginView: View {
    @Environment(Store.self) private var store
    @Environment(\.webAuthenticationSession) private var browser
    @AppStorage("address") private var typed = ""
    @State private var found: (address: URL, status: ServerStatus)?
    @State private var name = ""
    @State private var password = ""
    @State private var problem = ""
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Form {
                if !store.notice.isEmpty { Text(store.notice) }
                if let found {
                    Section(tr("Server")) {
                        LabeledContent(found.address.host() ?? "") {
                            Button(tr("Ändern")) { self.found = nil }
                        }
                    }
                    if !found.status.ready {
                        Text(tr("Moneander ist dort noch nicht eingerichtet. Lege das erste Konto im Browser an."))
                    } else {
                        if found.status.passwordLogin { passwordForm(found.address) }
                        if let provider = found.status.oidc {
                            Section {
                                Button(tr("Mit \(provider) anmelden")) { run { try await logIn(found.address) } }
                            }
                        }
                    }
                } else {
                    Section {
                        TextField("192.168.1.10:8000", text: $typed)
                            .keyboardType(.URL)
                            .textContentType(.URL)
                            .onSubmit(connect)
                        Button(tr("Weiter"), action: connect).disabled(typed.isEmpty)
                    } header: {
                        Text(tr("Adresse deines Servers"))
                    } footer: {
                        Text(tr("Die Adresse, unter der du Moneander im Browser öffnest. Die App spricht nur mit diesem Server."))
                    }
                    Section {
                        Button(tr("Ohne Server ausprobieren")) { run { await store.enterDemo() } }
                    } footer: {
                        Text(tr("Zeigt die App mit erfundenen Daten."))
                    }
                    Section { Link(tr("Datenschutz"), destination: privacyPolicy) }
                }
                if !problem.isEmpty { Text(problem).foregroundStyle(.red) }
            }
            .readable()
            .textInputAutocapitalization(.never)
            .autocorrectionDisabled()
            .disabled(busy)
            .overlay { if busy { ProgressView() } }
            .navigationTitle("Moneander")
        }
    }

    private func passwordForm(_ address: URL) -> some View {
        Section(tr("Anmelden")) {
            TextField(tr("Name"), text: $name).textContentType(.username)
            SecureField(tr("Passwort"), text: $password).textContentType(.password)
            Button(tr("Anmelden")) {
                run {
                    let token = try await Server(address: address).login(username: name, password: password)
                    password = ""
                    await store.enter(address: address, token: token)
                }
            }
            .disabled(name.isEmpty || password.isEmpty)
        }
    }

    private func connect() {
        run {
            let address = try ServerAddress.parse(typed)
            found = (address, try await Server(address: address).status())
        }
    }

    /// The provider's page opens in Safari's sheet; the app never sees the password typed there.
    private func logIn(_ address: URL) async throws {
        let verifier = Data((0..<48).map { _ in UInt8.random(in: 0...255) }).base64Url
        let challenge = Data(SHA256.hash(data: Data(verifier.utf8))).base64Url
        let server = Server(address: address)
        let back = try await browser.authenticate(
            using: server.providerLogin(challenge: challenge), callbackURLScheme: "moneander")
        let token = try await server.login(code: Server.code(from: back), verifier: verifier)
        await store.enter(address: address, token: token)
    }

    private func run(_ work: @escaping () async throws -> Void) {
        Task {
            busy = true
            problem = ""
            defer { busy = false }
            do {
                try await work()
            } catch let e as ASWebAuthenticationSessionError where e.code == .canceledLogin {
                return
            } catch {
                problem = error.localizedDescription
            }
        }
    }
}

extension Data {
    fileprivate var base64Url: String {
        base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }
}
