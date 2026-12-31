import Foundation

/// The address of the user's own server, as they type it.
public enum ServerAddress {
    public struct Problem: LocalizedError, Equatable {
        public let errorDescription: String?
    }

    public static func parse(_ typed: String) throws -> URL {
        var text = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        if !text.contains("://") {
            let host = text.split(separator: "/").first.map(String.init) ?? ""
            text = (isHome(host: withoutPort(host)) ? "http://" : "https://") + text
        }
        guard let parts = URLComponents(string: text), let scheme = parts.scheme?.lowercased(),
              ["http", "https"].contains(scheme), let host = parts.host, !host.isEmpty, parts.user == nil
        else { throw Problem(errorDescription: tr("Diese Adresse ist nicht vollständig.")) }
        // iOS itself only lets plain http through to addresses in the home network.
        if scheme == "http", !isHome(host: host) {
            throw Problem(errorDescription: tr("Ohne https geht es nur im Heimnetz, über die IP-Adresse oder einen Namen, der auf .local endet."))
        }
        var clean = URLComponents()
        clean.scheme = scheme
        clean.host = host
        clean.port = parts.port
        guard let url = clean.url else { throw Problem(errorDescription: tr("Diese Adresse ist nicht vollständig.")) }
        return url
    }

    private static func withoutPort(_ host: String) -> String {
        host.split(separator: ":", omittingEmptySubsequences: false).first.map(String.init) ?? host
    }

    static func isHome(host: String) -> Bool {
        let host = host.lowercased()
        if host == "localhost" || host.hasSuffix(".local") { return true }
        let p = host.split(separator: ".", omittingEmptySubsequences: false).map { UInt8($0) }
        guard p.count == 4, let a = p[0], let b = p[1], p[2] != nil, p[3] != nil else { return false }
        // Private networks; 100.64/10 is what VPNs like Tailscale use.
        return a == 10 || a == 127 || (a == 192 && b == 168) || (a == 172 && (16...31).contains(b))
            || (a == 100 && (64...127).contains(b))
    }
}
