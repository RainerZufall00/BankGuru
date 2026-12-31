import MoneanderKit
import SwiftUI

/// Follows a running bank fetch and puts the bank's questions to the user.
struct FetchScreen: View {
    let bank: BankConnection
    @Environment(Store.self) private var store
    @Environment(\.dismiss) private var dismiss
    @State private var job: Job?
    @State private var problem: String?
    @State private var text = ""
    @State private var answered = ""

    private var isOver: Bool { problem != nil || job?.isOver == true }

    var body: some View {
        NavigationStack {
            Form {
                if let problem {
                    Text(problem)
                } else if let job, job.state == "error" {
                    Text(job.message)
                } else if let job, job.state == "done" {
                    let new = job.result.new ?? 0
                    Text(new > 0 ? Format.count(new, "neuer Umsatz", "neue Umsätze") + "." : tr("Alles auf dem neuesten Stand."))
                    if let unsure = job.result.unsure, unsure > 0 {
                        Text(tr("\(Format.count(unsure, "Umsatz ist", "Umsätze sind")) möglicherweise doppelt. Prüfe das bitte im Browser."))
                    }
                } else if let job, let prompt = job.prompt, prompt.id != answered {
                    question(prompt, job.id)
                } else {
                    HStack(spacing: 12) {
                        ProgressView()
                        Text(job?.message ?? tr("Abruf startet"))
                    }
                }
                ForEach(job?.notes ?? [], id: \.self) { Text($0).font(.footnote).foregroundStyle(.secondary) }
            }
            .navigationTitle(bank.name)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button(isOver ? tr("Fertig") : tr("Abbrechen")) {
                        if let job, !isOver, let server = store.server { Task { try? await server.cancel(job.id) } }
                        store.refresh()
                        dismiss()
                    }
                }
            }
            .interactiveDismissDisabled(!isOver)
        }
        .task { await follow() }
    }

    @ViewBuilder private func question(_ prompt: Job.Prompt, _ job: String) -> some View {
        switch prompt.kind {
        case "approve":
            Section {
                Label(prompt.text, systemImage: "iphone.gen3.badge.checkmark")
            } footer: {
                Text(tr("Wechsle dafür in die App deiner Bank und komm danach hierher zurück."))
            }
        case "choose":
            Section(prompt.text) {
                ForEach(prompt.options ?? [], id: \.value) { o in Button(o.label) { send(o.value, prompt, job) } }
            }
        case "accounts":
            Text(tr("Die Bank meldet ein neues Konto. Ordne es im Browser zu und rufe dort einmal ab."))
        default:
            Section(prompt.text) {
                if let image = prompt.image.flatMap(Self.picture) { image.resizable().scaledToFit().frame(maxWidth: 280) }
                if prompt.kind == "pin" {
                    SecureField("PIN", text: $text)
                } else {
                    TextField(prompt.kind == "tan" ? tr("TAN oder Code") : tr("Nummer"), text: $text)
                        .keyboardType(.numberPad).textContentType(.oneTimeCode)
                }
                Button(tr("Weiter")) { send(text, prompt, job) }.disabled(text.isEmpty)
            }
            .autocorrectionDisabled()
            .textInputAutocapitalization(.never)
        }
    }

    private static func picture(_ address: String) -> Image? {
        guard let comma = address.firstIndex(of: ","), let data = Data(base64Encoded: String(address[address.index(after: comma)...])),
              let image = UIImage(data: data)
        else { return nil }
        return Image(uiImage: image)
    }

    private func send(_ value: String, _ prompt: Job.Prompt, _ job: String) {
        guard let server = store.server else { return }
        answered = prompt.id
        text = ""
        Task {
            do { try await server.answer(job, prompt: prompt.id, value: value) } catch { problem = store.check(error) }
        }
    }

    private func follow() async {
        guard let server = store.server else { return }
        do {
            var now = try await server.startFetch(bank.id)
            job = now
            var misses = 0
            while !now.isOver, problem == nil {
                try await Task.sleep(for: .milliseconds(700))
                do {
                    now = try await server.job(now.id)
                    job = now
                    misses = 0
                } catch let e as ServerError where e.status == 0 && misses < 20 {
                    misses += 1  // switching to the bank's app and back interrupts the network
                }
            }
            store.refresh()
        } catch {
            problem = store.check(error)
        }
    }
}
