# Moneander: grober Plan

Stand: 31.12.2026. Bis Version 0.4 hieß die App BankGuru.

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

Kein Weg deckt alles ab, deshalb bekommt jede Quelle einen austauschbaren Connector.

### Deine Konten

| Bank | Was | Weg | Stand der Recherche |
|---|---|---|---|
| **DKB** | Girokonto, Depot | FinTS | Umsätze und Depotbestand funktionieren laut Nutzerberichten. Depotumsätze liefert die DKB nur für die [letzten 14 Tage](https://github.com/littleyoda/hibiscus.depotviewer/blob/master/banken.md). Visa-Kreditkarte ungetestet. |
| **comdirect** | Girokonto, Depot | [offizielle API](https://www.comdirect.de/cms/kontakt-zugaenge-api.html) für Kunden | Kostenlos, mit Umsätzen und Depotübersicht. Besser als FinTS, das dort keine Depotumsätze liefert. |
| **Volksbank** | Girokonto, ggf. Depot | FinTS | Umsätze sollten gehen, Depot ist ungeklärt. Kann je nach Volksbank abweichen. |
| **Trade Republic** | nur Depot | CSV-Import | [Offizieller Export](https://www.mobiflip.de/trade-republic-bekommt-neue-export-funktion-und-outbank-zieht-sofort-nach/) seit April 2026. Automatisch nur inoffiziell über [pytr](https://pypi.org/project/pytr/). |
| **finanzen.net zero** | nur Depot | CSV-Import | Keine öffentliche Schnittstelle gefunden. Den CSV-Export beschreiben nur Drittseiten, bitte im Konto nachsehen. |

Trade Republic und Zero sind reine Depots. Dort reicht ein gelegentlicher Import, für das Ausgaben-Tracking zählen DKB, comdirect und Volksbank.

### Abruf per Knopfdruck oder vollautomatisch?

- **DKB über FinTS** verlangt [laut einem aktuellen Test](https://github.com/LaurinKerkloh/Tallune/issues/46) bei jedem Abruf eine Freigabe in der DKB-App.
- **comdirect** verlangt eine TAN pro Sitzung. Ohne Verlängerung endet sie [nach rund 20 Minuten](https://community.comdirect.de/t5/website-apps/rest-api-refresh-token/td-p/166426).
- **Enable Banking** (PSD2) kann Girokonten im Hintergrund abrufen, mit neuer Freigabe etwa alle 180 Tage. Dafür laufen die Umsätze über einen Drittanbieter, und Depots gibt es dort nicht.

**Entschieden:**
- Braucht ein Zugang bei jedem Abruf eine Bestätigung, wird er **nur auf Knopfdruck** aktualisiert. Moneander löst dort nie von selbst eine Freigabe aus.
- Alle anderen Zugänge laufen automatisch im Hintergrund.
- **Enable Banking ist fester Bestandteil**, nicht nur eine Notlösung. Pro Konto wählt man den Weg selbst.
- Jedes Konto hat genau eine aktive Quelle, damit keine Dubletten entstehen. Bei der DKB geht z. B. das Girokonto automatisch über Enable Banking und das Depot auf Knopfdruck über FinTS.

### Allgemein

- **Zugänge gehören nicht ins Repo:** FinTS-Produkt-ID, comdirect-API-Zugang und Enable-Banking-App richtet jeder Betreiber selbst ein. Die Produkt-ID ist kostenlos, dauert aber bis zu einigen Wochen.
- **Enable Banking** ist für Privatpersonen mit eigenen Konten kostenlos. Ob das Familienmitglieder in derselben Installation einschließt, ist offen.
- **GoCardless fällt weg:** Der früher übliche Gratis-Anbieter nimmt [Berichten zufolge](https://dev.to/johnfrandsen/gocardless-bank-account-data-alternatives-what-to-use-when-signups-are-disabled-326d) keine Neukunden mehr an.

## Umzug von Actual Budget

**Regeln und Historie lassen sich beide übernehmen.** Der Export aus Actual ist eine ZIP-Datei mit einer normalen SQLite-Datenbank, in der alles steht. Das Format habe ich am offiziellen Paket (Version 26.12) geprüft, noch nicht an einem echten Export.

| Aus Actual | In Moneander |
|---|---|
| Konten, Kategorien, Kategoriegruppen | wird übernommen, Konten ordnest du einem Bereich zu |
| Umsätze mit Notizen, Aufteilungen und Umbuchungen | komplette Historie |
| Empfänger, auch zusammengeführte | wird übernommen |
| Regeln, z. B. „Empfänger enthält … → Kategorie …“ | wird übernommen, inklusive Reihenfolge und Und/Oder |
| Geplante Buchungen | Vorschläge für Verträge |
| Regeln mit Formeln oder Bezug auf „On/Off Budget“ | werden aufgelistet, du entscheidest einzeln |
| Budgets, Zielvorgaben, Berichte | wird nicht übernommen |

**Der größte Vorteil:** Deine bereits kategorisierte Historie trainiert das lernende Modell. Es kennt deine Gewohnheiten damit vom ersten Tag an.

So läuft der Import:
1. ZIP hochladen und Vorschau ansehen: was wird übernommen, was nicht?
2. Konten zuordnen und pro Konto einen **Stichtag** festlegen. Davor gilt die Actual-Historie, danach der Bankabruf. So entstehen keine Dubletten.
3. Importieren. Die Kontostände werden mit Actual verglichen, und der ganze Import lässt sich rückgängig machen.

Alte Umsätze behalten ihre Kategorie, die Regeln gelten nur für neue. Deine Regeln passen eventuell nicht sofort perfekt, weil jeder Abrufweg Empfänger etwas anders schreibt. Die Vorschau zeigt deshalb, welche Regeln bei neuen Umsätzen nicht mehr greifen.

## Automatische Kategorisierung

Mehrere Stufen, die erste sichere Antwort gewinnt:

1. **Eigene Regeln**, z. B. „Empfänger enthält REWE → Lebensmittel“
2. **Mitgelieferte Händlerliste** für Deutschland, von der Community erweiterbar
3. **Lernendes Modell auf dem Server**, klein und ohne GPU, trainiert mit der Actual-Historie und den eigenen Korrekturen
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

**Entschieden** (Stil „Geldfluss“, siehe Mockups):
- **Startseite am Desktop:** Flussdiagramm von den Einnahmen zu den Kategorien
- **Startseite am Handy:** Restbetrag, offene Umsätze und Kategorien als Balken. Das Flussdiagramm liegt hinter einem Knopf und im Querformat, weil es Breite braucht
- **Umsätze:** Liste mit Suche, Filter und Detailbereich, der jede Kategorie begründet
- **„Was war das?“:** ungeklärte Umsätze mit einem Tipp einordnen

Seiten im Überblick:
- **Übersicht:** Einnahmen, Ausgaben und Saldo des Monats, Vergleich zum Vormonat, größte Kategorien
- **Umsätze:** Suche, Filter, Kategorie mit einem Klick ändern und daraus eine Regel machen
- **Auswertung:** Verlauf je Kategorie und Händler
- **Verträge:** laufende Kosten und nächste Abbuchungen
- **Vermögen:** Kontostände, Depots, Gesamtverlauf

Die Weboberfläche ist auch fürs Handy gebaut und als PWA installierbar. So ist sie vor der iOS-App mobil nutzbar.

## Technik

| Teil | Vorschlag | Grund |
|---|---|---|
| Server | Python, FastAPI | Für FinTS, comdirect, Trade Republic und Actual gibt es Python-Bibliotheken |
| Datenbank | SQLite | Kein zweiter Container, Backup ist eine Datei |
| Oberfläche | React, TypeScript | Großes Ökosystem, leicht für Mitwirkende |
| iOS | Swift, SwiftUI | Nötig für Apples On-Device-Modell |
| Lizenz | AGPL-3.0 | Auch gehostete Abwandlungen müssen offen bleiben |

**Sicherheit:** Bank-Zugangsdaten werden verschlüsselt gespeichert, der Schlüssel liegt getrennt von der Datenbank. Wahlweise wird die PIN bei jedem Abruf eingegeben. Die App ist fürs Heimnetz oder VPN gedacht, nicht fürs offene Internet. Keine Telemetrie.

## Phasen

**Stand 31.12.2026:** Phase 1 bis 8 sind gebaut und gegen nachgebaute Banken getestet. Der Umzug aus Actual hat mit echten Daten geklappt. Der Test mit echten Bankzugängen (Phase 0) steht aus und entscheidet, was noch angepasst werden muss.

**0. Machbarkeit klären** (offen)
- FinTS-Produkt-ID beantragen und comdirect-API freischalten
- Enable Banking einrichten und mit DKB, comdirect und Volksbank testen, auch die Rückleitung zu einem Server im Heimnetz
- Direkte Wege mit den echten Konten testen: DKB (auch Kreditkarte und Depot), comdirect, Volksbank
- CSV-Exporte von Trade Republic und Zero ansehen
- *Fertig, wenn* für jedes Konto feststeht, welcher Weg funktioniert

**1. Nutzbarer Kern** (gebaut, Actual-Import mit echten Daten bestätigt)
- Docker-Container, Login, Bereiche im Datenmodell
- **Actual-Import** mit Regeln und Historie
- CSV- und CAMT-Import für DKB, comdirect und Volksbank
- Kategorien, Regeln, Händlerliste, Umbuchungen
- Übersicht und Umsatzliste
- *Fertig, wenn* die Zahlen mit Actual übereinstimmen und du es nicht mehr brauchst

**2. Bankabruf** (gebaut, Test mit echten Banken offen)
- FinTS für DKB und Volksbank, API für comdirect
- Enable Banking für den Abruf im Hintergrund
- Auswahl der Quelle pro Konto, Abruf auf Knopfdruck oder automatisch
- Freigabe am Handy, Erinnerung an ablaufende Zugänge
- Lernendes Modell

**3. Family** (gebaut)
- Gemeinsame Bereiche, Monatslimits, Freigabe einzelner Umsätze
- Vertragserkennung
- Anmeldung über OIDC

**4. Depots** (gebaut, Test mit echten Dateien offen)
- DKB und comdirect: Bestand kommt schon mit dem Bankabruf, Käufe und Verkäufe fehlen noch
- Trade Republic und Zero per CSV, Kurse von Hand
- Vermögensverlauf
- Trade Republic über `pytr`: Bestand, Kurse und Guthaben, nach Freigabe bis zu 24 Stunden automatisch
- Noch offen: freiwillige Kursabfrage für finanzen.net zero

**5. iOS-App** (gebaut, Test auf einem echten iPhone und iPad offen)
- Übersicht, Umsätze, Verträge, Konten und Bankabruf
- Vorschläge vom lokalen KI-Modell für offene Umsätze, bestätigt wird von Hand
- Mitteilungen über offene Umsätze und Monatslimits, erzeugt auf dem iPhone und ohne Dienst dazwischen
- Auf dem iPad: Übersicht in zwei Spalten, Umsatzliste und Umsatz nebeneinander, Seitenleiste
- Noch offen: wie gut das Modell deutsche Buchungstexte versteht
- Bau und Tests laufen bei GitHub, veröffentlicht wird per Knopfdruck unter „Actions“, installiert über TestFlight oder SideStore
- Ziel ist der App Store. Offen sind dafür die Angaben zur verantwortlichen Person in der Datenschutzerklärung, Apples Zustimmung zur Demo statt eines Testzugangs und die Lizenz

**6. Urlaube und Tags** (gebaut)
- Urlaube und Projekte als eigener Posten mit Gesamtkosten, ohne den normalen Monat und die Limits zu verändern
- Vorschläge aus dem Zeitraum sowie von davor und danach, freie Tags als reine Etiketten

**7. Sprachen, Sicherung und Austausch** (gebaut)
- Weboberfläche und iPhone-App auf Deutsch und Englisch, README auf Englisch
- Verschlüsselte Sicherung in einer Datei, Wiederherstellen im Browser, auch beim ersten Start
- Export als CSV und JSON, Import von CSV-Dateien anderer Finanz-Apps
- Noch offen: Export anderer Apps mit echten Dateien prüfen
- Mögliche Erweiterungen: Zugang nur zum Lesen für Home Assistant oder Grafana, OFX und QIF

**8. Rückmeldungen aus dem ersten Test** (gebaut, Test mit echten Konten offen)
- Konten direkt mit einzelnen Personen teilen
- Rücklagen umschichten, ohne dass es den Monat verändert, dazu Kontostand und was in den letzten Monaten übrig blieb
- Jahreskosten auf Wunsch auf ihre Monate verteilen, nur in der Auswertung
- Eingänge mit eigenen Kategorien, anklickbar wie die Ausgaben
- Geführtes Verbinden von Banken mit Vor- und Nachteilen, dunkle Ansicht

**9. Vorausschau** (gebaut für Version 0.3.0)
- **Wirklich verfügbar bis Monatsende:** Die Übersicht zieht ab, was an erkannten Verträgen und Daueraufträgen noch kommt, und rechnet erwartetes Gehalt dazu. Alltagsausgaben wie Lebensmittel schätzt Moneander nicht.
- **Kündigungsfristen:** Laufzeit und Frist trägst du am Vertrag ein, denn aus den Umsätzen lassen sie sich nicht erkennen. 30 Tage vor dem letzten Tag kommt eine Erinnerung im Browser und auf dem iPhone.
- **Hinweis bei gestörtem Abruf:** Läuft eine Freigabe ab, klappt der automatische Abruf nicht oder wurde ein Konto zwei Wochen nicht abgerufen, steht das auf der Übersicht und kommt als Mitteilung aufs iPhone.

**10. Kategorien aufräumen** (gebaut, Modellvorschläge auf einem echten iPhone offen)
- Kategorien auch in der App verwalten: anlegen, umbenennen, ausblenden, Limit, zusammenlegen, löschen
- Der Server erkennt Dopplungen an Namen und gleichen Empfängern, das Modell auf dem iPhone sucht auf Wunsch weitere. Zusammengelegt wird nur nach Bestätigung.

## Gibt es das schon?

- **[Securo](https://github.com/securo-finance/securo)** (AGPL-3.0): am nächsten dran, mit Enable Banking, Regeln, Depotbeständen und gemeinsamen Bereichen. FinTS wird nicht erwähnt.
- **[SWEN](https://maltewinckler.github.io/swen)**: FinTS und lokal lernende Zuordnung, aber als doppelte Buchführung. Depots konnte ich nicht belegen.
- **[Sure](https://github.com/we-promise/sure)** (AGPL-3.0): Nachfolger von Maybe Finance, mit Investments und Enable Banking als Beta.

**Entscheidung:** Moneander wird eine eigene App mit eigener Oberfläche.

## Risiken

| Risiko | Umgang damit |
|---|---|
| Ein Konto lässt sich nicht wie erwartet abrufen, vor allem DKB-Kreditkarte und Volksbank-Depot | In Phase 0 testen, sonst Enable Banking (nur Zahlungskonten) oder Datei-Import |
| DKB-Depotumsätze haben Lücken, wenn länger als 14 Tage nicht abgerufen wird | Rechtzeitig erinnern, Bestand trotzdem immer aktuell halten |
| Trade Republic ändert die inoffizielle Schnittstelle | CSV-Export bleibt der Standardweg |
| iOS erlaubt KI im Hintergrund nur begrenzt (nicht geklärt) | Vorschläge entstehen beim Öffnen der App, der Server schafft das meiste allein |
| On-Device-Modell versteht deutsche Buchungstexte schlecht | Mit echten Umsätzen testen. Es macht nur Vorschläge und lässt sich abschalten |
| Apple lehnt die App ab, weil Finanz-Apps in der Regel von Firmen kommen sollen | Zuerst über TestFlight nutzen. Sie zeigt nur Daten vom eigenen Server |
| Aktuelle Depotkurse brauchen eine externe Quelle | Zuerst die Kurse der Bank nutzen, externe Abfrage nur optional |

## Offene Fragen

1. Welches iPhone ist vorhanden? Ein iPhone 15 Pro, das reicht für das lokale Modell.
2. Worauf läuft der Container, z. B. NAS, Raspberry Pi oder Mini-PC?
3. Ist der Name „Moneander“ frei? Eine Websuche fand keine gleichnamige App. Vor der Veröffentlichung im App Store und im Markenregister nachsehen.
