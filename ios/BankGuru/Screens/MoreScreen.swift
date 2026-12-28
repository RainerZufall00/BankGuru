import BankGuruKit
import SwiftUI

struct MoreScreen: View {
    @Environment(Store.self) private var store
    @State private var reminders = Reminders.isOn
    @State private var refused = false
    @State private var leaving = false

    var body: some View {
        @Bindable var ideas = store.ideas
        NavigationStack {
            Form {
                Section {
                    NavigationLink("Urlaube und Tags", value: TripsLink())
                }
                Section {
                    Toggle("Kategorien vorschlagen", isOn: $ideas.isOn).disabled(ideas.obstacle != nil)
                    if ideas.isOn, ideas.obstacle == nil {
                        Text(ideas.report).accessibilityIdentifier("ideas").font(.footnote).foregroundStyle(.secondary)
                    }
                } header: {
                    Text("KI auf dem iPhone")
                } footer: {
                    Text(ideas.obstacle ?? "Das Modell läuft auf diesem iPhone, deine Umsätze gehen dafür an keinen Dienst. Du entscheidest bei jedem Vorschlag selbst.")
                }
                if store.server?.isDemo == true {
                    DemoNote()
                } else {
                    reminding
                    account
                }
                Section { Link("Datenschutz", destination: privacyPolicy) }
            }
            .bookingLinks()
            .navigationTitle("Mehr")
            .onChange(of: reminders) { _, on in
                if !on {
                    Reminders.isOn = false
                    Reminders.forget()
                } else if !Reminders.isOn {
                    Task {
                        refused = !(await Reminders.turnOn())
                        reminders = Reminders.isOn
                    }
                }
            }
            .confirmationDialog("Abmelden?", isPresented: $leaving) {
                Button("Abmelden", role: .destructive) { Task { await store.leave() } }
            }
        }
    }

    private var reminding: some View {
        Section {
            Toggle("An offene Umsätze und Limits erinnern", isOn: $reminders)
        } footer: {
            Text(refused
                ? "Erlaube BankGuru zuerst Mitteilungen in den Einstellungen des iPhones."
                : "Wann die App im Hintergrund nachsieht, entscheidet iOS. Dein Server muss dafür erreichbar sein.")
        }
    }

    private var account: some View {
        Section {
            LabeledContent("Angemeldet als", value: store.me?.username ?? "")
            LabeledContent("Server", value: store.server?.address.host() ?? "")
            if let address = store.server?.address { Link("Im Browser öffnen", destination: address) }
            Button("Abmelden", role: .destructive) { leaving = true }
        } footer: {
            Text("Regeln, Importe und neue Bankzugänge verwaltest du im Browser.")
        }
    }
}
