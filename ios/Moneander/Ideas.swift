import MoneanderKit
import FoundationModels
import SwiftUI

/// Suggestions from Apple's model on this phone. Only SystemLanguageModel is used, which runs on the device and
/// works in flight mode; check-on-device.sh makes sure that the one on Apple's servers never gets in here.
@MainActor @Observable
final class Ideas {
    private(set) var found: [Int: Named] = [:]
    private var problem: String?
    private var asked: Set<Int> = []
    private var isBusy = false
    private var waiting: [(Int, SortingQuestion)] = []

    var isOn = UserDefaults.standard.object(forKey: "ideas") as? Bool ?? true {
        didSet { UserDefaults.standard.set(isOn, forKey: "ideas") }
    }

    /// Why there are no suggestions; nil when everything works.
    var obstacle: String? {
        let model = SystemLanguageModel.default
        switch model.availability {
        case .available:
            return model.supportsLocale(Texts.locale) ? nil : tr("Das Modell auf diesem Gerät kann die Sprache der App noch nicht.")
        case .unavailable(.deviceNotEligible):
            return tr("Dieses Gerät unterstützt Apple Intelligence nicht. Nötig ist mindestens ein iPhone 15 Pro oder ein iPad mit M1 oder A17 Pro.")
        case .unavailable(.appleIntelligenceNotEnabled):
            return tr("Schalte Apple Intelligence in den Einstellungen des Geräts ein.")
        case .unavailable(.modelNotReady):
            return tr("Das Modell wird gerade geladen. Versuche es später noch einmal.")
        case .unavailable:
            return tr("Das Modell steht gerade nicht zur Verfügung.")
        }
    }

    /// Works through the bookings one by one and carries on when the screen changes; the newest list counts.
    func think(about bookings: [Booking], categories: [BookingCategory]) {
        guard isOn, obstacle == nil else { return }
        waiting = bookings.compactMap { b in SortingQuestion(b, categories: categories).map { (b.id, $0) } }
        guard !isBusy else { return }
        isBusy = true
        Task {
            while isOn, let (id, question) = waiting.first(where: { !asked.contains($0.0) }) {
                asked.insert(id)
                do {
                    let idea = question.category(for: try await Self.ask(question))
                    // Forgotten in the meantime: the number may now belong to another booking.
                    guard asked.contains(id) else { continue }
                    found[id] = idea
                    problem = nil
                } catch {
                    // Refused or too long: the suggestions of the server are still there.
                    if asked.contains(id) { problem = error.localizedDescription }
                }
            }
            isBusy = false
        }
    }

    /// Another server numbers its bookings anew, so nothing may be left of this one.
    func forget() {
        found = [:]
        asked = []
        waiting = []
        problem = nil
    }

    /// For the settings: what the model has done since the app was opened.
    var report: String {
        if isBusy { return tr("Das Modell denkt gerade nach.") }
        if let problem { return tr("Beim letzten Umsatz hat es nicht geklappt: \(problem)") }
        if asked.isEmpty { return tr("Noch kein offener Umsatz angesehen.") }
        return tr("Seit dem Öffnen: \(Format.count(asked.count, "Umsatz", "Umsätze")) angesehen, \(Format.count(found.count, "Vorschlag", "Vorschläge")).")
    }

    /// Returns one of the choices.
    static func ask<Q: ModelQuestion>(_ question: Q) async throws -> String {
        let list = DynamicGenerationSchema(name: Q.choice, anyOf: question.choices)
        let schema = try GenerationSchema(root: list, dependencies: [])
        // A new session each time, so that one answer does not colour the next.
        let session = LanguageModelSession(model: SystemLanguageModel.default, instructions: Q.instructions)
        let answer = try await session.respond(
            to: question.prompt, schema: schema, options: GenerationOptions(samplingMode: .greedy))
        return try answer.content.value(String.self)
    }
}

extension View {
    /// Lets the model look at these open bookings.
    func ideas(for bookings: [Booking]) -> some View { modifier(Thinking(bookings: bookings)) }
}

private struct Thinking: ViewModifier {
    let bookings: [Booking]
    @Environment(Store.self) private var store

    private struct Reason: Equatable {
        let bookings: [Int]
        let categories: Int
        let isReady: Bool
    }

    func body(content: Content) -> some View {
        // Categories may arrive after the bookings, and right after the start the model may not be ready yet.
        let isReady = store.ideas.isOn && store.ideas.obstacle == nil
        content.task(id: Reason(bookings: bookings.map(\.id), categories: store.categories.count, isReady: isReady)) {
            store.ideas.think(about: bookings, categories: store.categories)
        }
    }
}
