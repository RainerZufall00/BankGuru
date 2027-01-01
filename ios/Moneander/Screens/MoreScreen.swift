import MoneanderKit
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
                    NavigationLink(tr("Kategorien"), value: CategoriesLink())
                    NavigationLink(tr("Urlaube und Tags"), value: TripsLink())
                }
                Section {
                    Toggle(tr("Kategorien vorschlagen"), isOn: $ideas.isOn).disabled(ideas.obstacle != nil)
                    if ideas.isOn, ideas.obstacle == nil {
                        Text(ideas.report).accessibilityIdentifier("ideas").font(.footnote).foregroundStyle(.secondary)
                    }
                } header: {
                    Text(tr("KI auf dem Gerät"))
                } footer: {
                    Text(ideas.obstacle ?? tr("Das Modell läuft auf diesem Gerät, deine Umsätze gehen dafür an keinen Dienst. Du entscheidest bei jedem Vorschlag selbst."))
                }
                if store.server?.isDemo == true {
                    DemoNote()
                } else {
                    reminding
                    account
                }
                Section { Link(tr("Datenschutz"), destination: privacyPolicy) }
            }
            .readable()
            .bookingLinks()
            .navigationTitle(tr("Mehr"))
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
        }
    }

    private var reminding: some View {
        Section {
            Toggle(tr("An offene Umsätze und Limits erinnern"), isOn: $reminders)
        } footer: {
            Text(refused
                ? tr("Erlaube Moneander zuerst Mitteilungen in den Einstellungen des Geräts.")
                : tr("Wann die App im Hintergrund nachsieht, entscheidet iOS. Dein Server muss dafür erreichbar sein."))
        }
    }

    private var account: some View {
        Section {
            LabeledContent(tr("Angemeldet als"), value: store.me?.username ?? "")
            LabeledContent(tr("Server"), value: store.server?.address.host() ?? "")
            if let address = store.server?.address { Link(tr("Im Browser öffnen"), destination: address) }
            Button(tr("Abmelden"), role: .destructive) { leaving = true }
                .confirmationDialog(tr("Abmelden?"), isPresented: $leaving) {
                    Button(tr("Abmelden"), role: .destructive) { Task { await store.leave() } }
                }
        } footer: {
            Text(tr("Regeln, Importe und neue Bankzugänge verwaltest du im Browser."))
        }
    }
}
