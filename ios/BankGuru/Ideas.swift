import BankGuruKit
import FoundationModels
import SwiftUI

/// Suggestions from Apple's model on this phone. Only SystemLanguageModel is used, which runs on the device and
/// works in flight mode; check-on-device.sh makes sure that the one on Apple's servers never gets in here.
@MainActor @Observable
final class Ideas {
    private(set) var found: [Int: Named] = [:]
    /// What went wrong last, for the settings.
    private(set) var problem: String?
    private var asked: Set<Int> = []
    private var running = false

    var isOn = UserDefaults.standard.object(forKey: "ideas") as? Bool ?? true {
        didSet { UserDefaults.standard.set(isOn, forKey: "ideas") }
    }

    /// Why there are no suggestions; nil when everything works.
    var obstacle: String? {
        let model = SystemLanguageModel.default
        switch model.availability {
        case .available:
            return model.supportsLocale(Locale(identifier: "de_DE")) ? nil : "Das Modell auf diesem iPhone kann noch kein Deutsch."
        case .unavailable(.deviceNotEligible):
            return "Dieses Gerät unterstützt Apple Intelligence nicht. Nötig ist mindestens ein iPhone 15 Pro."
        case .unavailable(.appleIntelligenceNotEnabled):
            return "Schalte Apple Intelligence in den Einstellungen des iPhones ein."
        case .unavailable(.modelNotReady):
            return "Das Modell wird gerade geladen. Versuche es später noch einmal."
        case .unavailable:
            return "Das Modell steht gerade nicht zur Verfügung."
        }
    }

    /// Goes through the bookings one by one; a second call joins in where the first is.
    func think(about bookings: [Booking], categories: [BookingCategory]) async {
        guard isOn, obstacle == nil, !running else { return }
        running = true
        defer { running = false }
        for b in bookings where !asked.contains(b.id) {
            guard !Task.isCancelled, let question = SortingQuestion(b, categories: categories) else { continue }
            do {
                let idea = try await answer(question)
                asked.insert(b.id)
                if let idea { found[b.id] = idea }
                problem = nil
            } catch {
                // Refused or too long: the suggestions of the server are still there.
                if error is CancellationError { return }
                asked.insert(b.id)
                problem = error.localizedDescription
            }
        }
    }

    private func answer(_ question: SortingQuestion) async throws -> Named? {
        let list = DynamicGenerationSchema(name: "Kategorie", anyOf: question.choices)
        let schema = try GenerationSchema(root: list, dependencies: [])
        // A new session each time, so that one booking does not colour the next.
        let session = LanguageModelSession(model: SystemLanguageModel.default, instructions: SortingQuestion.instructions)
        let answer = try await session.respond(
            to: question.prompt, schema: schema, options: GenerationOptions(sampling: .greedy))
        return question.category(for: try answer.content.value(String.self))
    }
}
