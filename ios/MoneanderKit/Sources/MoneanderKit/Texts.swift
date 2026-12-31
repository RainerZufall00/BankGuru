import Foundation

/// The language of the app. The German text in the code is the key, English.swift has the translations,
/// and check-texts.py finds what is missing there.
public enum Texts {
    /// "de" or "en". iOS picks it from the languages of the phone or from the app's own setting.
    public static let language: String = {
        #if os(iOS)
        let first = Bundle.main.preferredLocalizations.first ?? "en"
        #else
        let first = ProcessInfo.processInfo.environment["MONEANDER_LANGUAGE"] ?? "de"
        #endif
        return first.hasPrefix("de") ? "de" : "en"
    }()
    public static var isGerman: Bool { language == "de" }
    public static let locale = Locale(identifier: isGerman ? "de_DE" : "en_GB")

    static func translate(_ key: String) -> String { isGerman ? key : english[key] ?? key }
}

/// A text with values in it: "Stand \(day)" is looked up as "Stand {0}".
public struct Phrase: ExpressibleByStringInterpolation {
    let key: String
    var values: [String] = []

    public init(stringLiteral value: String) { key = value }
    public init(stringInterpolation parts: Parts) { (key, values) = (parts.key, parts.values) }

    public struct Parts: StringInterpolationProtocol {
        var key = "", values: [String] = []
        public init(literalCapacity _: Int, interpolationCount _: Int) {}
        public mutating func appendLiteral(_ literal: String) { key += literal }
        public mutating func appendInterpolation(_ value: some CustomStringConvertible) {
            key += "{\(values.count)}"
            values.append(value.description)
        }
    }
}

public func tr(_ phrase: Phrase) -> String {
    let pieces = Texts.translate(phrase.key).components(separatedBy: "{")
    // Piece by piece, so that braces inside a value stay what they are.
    return pieces.dropFirst().reduce(into: pieces[0]) { text, piece in
        let parts = piece.split(separator: "}", maxSplits: 1, omittingEmptySubsequences: false)
        guard parts.count == 2, let n = Int(parts[0]), n < phrase.values.count else { return text += "{" + piece }
        text += phrase.values[n] + parts[1]
    }
}
