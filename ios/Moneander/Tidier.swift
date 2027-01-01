import MoneanderKit
import SwiftUI

/// Lets the model on this phone look for categories that mean the same. It goes on while other pages are open.
@MainActor @Observable
final class Tidier {
    struct Progress {
        let done, total: Int
    }

    private(set) var found: [Tidy.Pair] = []
    /// nil = not at work
    private(set) var progress: Progress?
    private(set) var report: String?
    private var round = 0

    func look(at tidy: Tidy, categories: [BookingCategory]) {
        guard progress == nil else { return }
        let questions = AlikeQuestion.all(tidy, categories: categories)
        found = []
        report = nil
        progress = Progress(done: 0, total: questions.count)
        let mine = round
        Task {
            var problem: String?
            for (n, question) in questions.enumerated() {
                do {
                    let twin = question.twin(for: try await Ideas.ask(question))
                    if let twin {
                        let same = SameQuestion(question.category, twin, tidy)
                        let isSame = same.isYes(try await Ideas.ask(same))
                        guard mine == round else { return }
                        if isSame { add(question.category, twin) }
                    }
                } catch {
                    problem = error.localizedDescription
                }
                guard mine == round else { return }
                progress = Progress(done: n + 1, total: questions.count)
            }
            progress = nil
            report = problem.map { tr("Nicht alles ließ sich vergleichen: \($0)") }
                ?? (found.isEmpty ? tr("Das Modell hat keine weiteren Dopplungen gefunden.") : nil)
        }
    }

    private func add(_ a: BookingCategory, _ b: BookingCategory) {
        let pair = Tidy.pair(a, b, reason: tr("Vorschlag deines Geräts"))
        if !found.contains(where: { Set([$0.keep, $0.drop]) == [a.id, b.id] }) { found.append(pair) }
    }

    /// What was said about the one that is gone now holds for the other.
    func merged(_ old: Int, into new: Int?) {
        found = found.compactMap { p in
            let keep = p.keep == old ? new : p.keep, drop = p.drop == old ? new : p.drop
            guard let keep, let drop, keep != drop else { return nil }
            return Tidy.Pair(keep: keep, drop: drop, reason: p.reason)
        }
    }

    func forget() {
        round += 1
        found = []
        progress = nil
        report = nil
    }
}
