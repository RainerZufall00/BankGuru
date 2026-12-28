# BankGuru: grober Plan

Stand: 28.12.2026

## Ziel

Eine kostenlose Open-Source-App zum Selbsthosten, die Einnahmen und Ausgaben automatisch abruft, erkennt und kategorisiert. Die Leitfrage ist „Wo geht mein Geld hin?“, nicht „Wie viel darf ich noch ausgeben?“.

**Gehört dazu**
- Mehrere Bankkonten und Depots, Fokus Deutschland
- Automatische Kategorisierung ohne Cloud-KI
- Mehrere Nutzer mit privaten und gemeinsamen Bereichen (z. B. „Privat“ und „Family“)
- Betrieb als ein einzelner Docker-Container
- Später eine iOS-App

**Gehört bewusst nicht dazu**
- Umschlag-Budgetierung wie in Actual Budget. Es gibt nur optionale Monatslimits pro Kategorie.
- Überweisungen und Wertpapierhandel. Die App liest nur.

## Bleibt bei der iPhone-KI alles lokal?

**Ja, solange die App das On-Device-Modell benutzt.** Apple sagt dazu: „All of this runs on-device, so all data going into and out of the model stays private. That also means it can run offline!“ ([WWDC25](https://developer.apple.com/videos/play/wwdc2025/286))

**Die Einschränkung:** Entwickler können inzwischen auch ein größeres Modell auf Apples Servern ansprechen (Private Cloud Compute). Das ist eine eigene Klasse, die man im Code ausdrücklich auswählt. Einen automatischen Wechsel dorthin beschreibt Apple nicht. ([WWDC26](https://developer.apple.com/videos/play/wwdc2026/319))

So stellen wir es sicher:
1. Die App verwendet nur `SystemLanguageModel`, nie `PrivateCloudComputeLanguageModel`.
2. Die Berechtigung `com.apple.developer.private-cloud-compute` wird nicht beantragt. Eine automatische Prüfung im Repo schlägt an, falls Klasse oder Berechtigung auftauchen.
3. Test im Flugmodus: Die Kategorisierung muss ohne Netz funktionieren.

Umsätze und Ergebnisse laufen dann nur zwischen iPhone und eigenem Server.

## Bankanbindung

Das ist der schwierigste Teil. Kein Weg deckt alles ab, deshalb bekommt jede Quelle einen austauschbaren Connector.

| Weg | Wofür | Daten laufen über | Einschätzung |
|---|---|---|---|
| **FinTS** ([python-fints](https://pypi.org/project/fints/)) | Girokonten, teils Depots | direkt zur Bank | Erste Wahl. Braucht eine kostenlose Produkt-ID, und nicht jede Bank macht mit. |
| **Enable Banking** (PSD2) | Banken ohne FinTS | Drittanbieter in der EU | Zweite Wahl. Für Privatpersonen mit eigenen Konten kostenlos, aber keine Depots. |
| **Datei-Import** (CSV, CAMT) | alles andere, Altdaten | niemanden | Funktioniert immer und kommt deshalb zuerst. |
| **[pytr](https://pypi.org/project/pytr/)** | Trade Republic automatisch | direkt zu Trade Republic | Inoffizielle Schnittstelle, kann jederzeit brechen. Nur optional. |

- **Trade Republic:** Seit April 2026 gibt es einen [offiziellen CSV-Export](https://www.mobiflip.de/trade-republic-bekommt-neue-export-funktion-und-outbank-zieht-sofort-nach/) für Konto und Depot. Damit fangen wir an, automatischer Abruf folgt.
- **Freigaben laufen ab:** Bei Enable Banking gelten sie bei den meisten Banken maximal 180 Tage. Auch bei FinTS ist regelmäßig eine TAN nötig. Die App muss rechtzeitig daran erinnern.
- **Jeder Betreiber registriert sich selbst:** Die Gratis-Nutzung von Enable Banking gilt nur für selbst verknüpfte Konten. Ob das Familienmitglieder in derselben Installation einschließt, ist offen. Die FinTS-Produkt-ID kommt nicht ins öffentliche Repo.
- **GoCardless fällt weg:** Der früher übliche Gratis-Anbieter nimmt [Berichten zufolge](https://dev.to/johnfrandsen/gocardless-bank-account-data-alternatives-what-to-use-when-signups-are-disabled-326d) keine Neukunden mehr an.

## Automatische Kategorisierung

Mehrere Stufen, die erste sichere Antwort gewinnt:

1. **Eigene Regeln**, z. B. „Empfänger enthält REWE → Lebensmittel“
2. **Mitgelieferte Händlerliste** für Deutschland, von der Community erweiterbar
3. **Lernendes Modell auf dem Server**, klein und ohne GPU, trainiert mit den eigenen Korrekturen
4. **iPhone-KI** für den Rest, sobald es die App gibt
5. **„Bitte prüfen“**-Liste für alles Unsichere

Manuelle Korrekturen haben immer Vorrang, und die App zeigt an, warum eine Kategorie gewählt wurde. Stufe 1 bis 3 funktionieren komplett ohne iPhone.

Ebenfalls automatisch erkannt werden:
- **Umbuchungen** zwischen eigenen Konten und Sparpläne ins Depot. Sie zählen nicht als Ausgabe, sonst stimmen die Auswertungen nicht.
- **Verträge und Abos** anhand wiederkehrender Beträge
- **Dubletten**, wenn sich Import und Abruf überschneiden

## Nutzer und Bereiche

- Jede Person hat einen eigenen Login und einen privaten Bereich.
- Gemeinsame Bereiche wie „Family“ haben Mitglieder, eigene Kategorien und optionale Monatslimits.
- Jedes Konto gehört zu genau einem Bereich. Private Konten sieht sonst niemand in der App. Wer den Server verwaltet, kann technisch trotzdem an die Daten.
- Einzelne private Umsätze lassen sich für „Family“ freigeben, z. B. der Einkauf mit der eigenen Karte.
- Eine Gesamtansicht zeigt alle eigenen Bereiche zusammen.

Bereiche stecken von Anfang an im Datenmodell, weil sie sich nachträglich nur schwer einbauen lassen.

## Oberfläche

- **Übersicht:** Einnahmen, Ausgaben und Saldo des Monats, Vergleich zum Vormonat, größte Kategorien
- **Umsätze:** Suche, Filter, Kategorie mit einem Klick ändern und daraus eine Regel machen
- **Auswertung:** Verlauf je Kategorie und Händler
- **Verträge:** laufende Kosten und nächste Abbuchungen
- **Vermögen:** Kontostände, Depots, Gesamtverlauf

Die Weboberfläche ist auch fürs Handy gebaut und als PWA installierbar. So ist sie vor der iOS-App mobil nutzbar.

## Technik

| Teil | Vorschlag | Grund |
|---|---|---|
| Server | Python, FastAPI | Die Bibliotheken für FinTS und Trade Republic sind in Python |
| Datenbank | SQLite | Kein zweiter Container, Backup ist eine Datei |
| Oberfläche | React, TypeScript | Großes Ökosystem, leicht für Mitwirkende |
| iOS (später) | Swift, SwiftUI | Nötig für Apples On-Device-Modell |
| Lizenz | AGPL-3.0 | Auch gehostete Abwandlungen müssen offen bleiben |

**Sicherheit:** Bank-Zugangsdaten werden verschlüsselt gespeichert, der Schlüssel liegt getrennt von der Datenbank. Wahlweise wird die PIN bei jedem Abruf eingegeben. Die App ist fürs Heimnetz oder VPN gedacht, nicht fürs offene Internet. Keine Telemetrie.

## Phasen

**0. Machbarkeit klären**
- FinTS-Produkt-ID beantragen (dauert bis zu einigen Wochen)
- Mit den echten Banken testen, welcher Weg Umsätze und Depots liefert
- *Fertig, wenn* für jedes Konto feststeht, welcher Connector funktioniert

**1. Nutzbarer Kern**
- Docker-Container, Login, Bereiche im Datenmodell
- CSV- und CAMT-Import, inklusive Trade-Republic-Konto
- Kategorien, Regeln, Händlerliste, Umbuchungen
- Übersicht und Umsatzliste
- *Fertig, wenn* ein echter Monat stimmt und du Actual Budget nicht mehr brauchst

**2. Automatischer Abruf**
- FinTS, danach Enable Banking
- Täglicher Abruf, TAN-Eingabe, Erinnerung an ablaufende Freigaben
- Lernendes Modell

**3. Family**
- Einladungen, gemeinsamer Bereich, Monatslimits, Freigabe einzelner Umsätze
- Vertragserkennung

**4. Depots**
- Bestände per FinTS und Trade-Republic-Export, Vermögensverlauf
- Optional pytr

**5. iOS-App**
- Umsätze ansehen, lokale KI-Kategorisierung, Mitteilungen

## Gibt es das schon?

- **[Securo](https://github.com/securo-finance/securo)** (AGPL-3.0): am nächsten dran, mit Enable Banking, Regeln, Depotbeständen und gemeinsamen Bereichen. FinTS wird nicht erwähnt.
- **[SWEN](https://maltewinckler.github.io/swen)**: FinTS und lokal lernende Zuordnung, aber als doppelte Buchführung. Depots konnte ich nicht belegen.
- **[Sure](https://github.com/we-promise/sure)** (AGPL-3.0): Nachfolger von Maybe Finance, mit Investments und Enable Banking als Beta.

**Empfehlung:** Vor Phase 1 Securo kurz ausprobieren. Gefällt die Oberfläche, wäre ein FinTS-Connector dafür deutlich weniger Arbeit als eine eigene App. Wenn nicht, wissen wir genauer, was BankGuru besser machen muss.

## Risiken

| Risiko | Umgang damit |
|---|---|
| Eine Bank unterstützt FinTS nicht oder nur ohne Depot | In Phase 0 testen, sonst Enable Banking oder Datei-Import |
| Trade Republic ändert die inoffizielle Schnittstelle | CSV-Export bleibt der Standardweg |
| iOS erlaubt KI im Hintergrund nur begrenzt (nicht geklärt) | Kategorisierung beim Öffnen der App, der Server schafft das meiste allein |
| On-Device-Modell versteht deutsche Buchungstexte schlecht | Vor Phase 5 mit echten Umsätzen testen |
| Aktuelle Depotkurse brauchen eine externe Quelle | Zuerst die Kurse der Bank nutzen, externe Abfrage nur optional |

## Offene Fragen

1. Bei welchen Banken und Brokern liegen die Konten? Davon hängt Phase 0 ab.
2. Welches iPhone ist vorhanden? Das lokale Modell braucht ein Gerät mit Apple Intelligence (ab iPhone 15 Pro).
3. Worauf läuft der Container, z. B. NAS, Raspberry Pi oder Mini-PC?
4. Bleibt der Name? „BankGuru“ liegt nah an „Finanzguru“, und „Bank“ ist als Bezeichnung in Deutschland geschützt (§ 39 KWG). Vor einer Veröffentlichung klären.
