# BankGuru

Einnahmen und Ausgaben automatisch abrufen, erkennen und einordnen. Kostenlos, Open Source, auf deinem eigenen Server und ohne Cloud-KI.

![Startseite am Desktop](docs/desktop.png)

<img src="docs/handy.png" alt="Startseite am Handy" width="300">

- **Übersicht:** wohin das Geld im Monat ging und was anders war als sonst
- **Automatische Kategorien:** eigene Regeln, eine Liste bekannter Händler und ein kleines Modell, das auf deinem Server aus deinen Entscheidungen lernt
- **Bankabruf:** FinTS (DKB, Volksbank und andere), comdirect-Schnittstelle und Enable Banking. BankGuru liest nur, Überweisungen sind nicht eingebaut.
- **Verträge:** erkennt laufende Kosten, zeigt die nächsten Abbuchungen und Preiserhöhungen
- **Depots und Vermögen:** Bestände von der Bank oder aus einer CSV-Datei (Trade Republic, finanzen.net zero), dazu der Verlauf über die Zeit
- **Umzug aus Actual Budget** mit Konten, Kategorien, Regeln und Historie, dazu Import von CSV, CAMT und MT940
- **Mehrere Personen und Bereiche:** zum Beispiel „Privat“ für jeden und „Family“ für alle, mit Monatslimits und Freigabe einzelner privater Umsätze
- **iPhone-App** mit Vorschlägen von Apples KI-Modell, das auf dem iPhone selbst läuft
- **Anmeldung** mit Passwort oder über deinen eigenen Anmeldedienst (OIDC)

**Stand:** frühe Version. Alle Abrufe sind gegen nachgebaute Banken getestet, noch nicht mit echten Konten. Die iPhone-App ist im Simulator getestet, ihre KI-Vorschläge noch gar nicht, weil das Modell dort nicht antwortet. Was als Nächstes kommt, steht im [Plan](PLAN.md).

## Starten

Du brauchst Docker mit Compose.

```sh
git clone https://github.com/RainerZufall00/BankGuru.git
cd BankGuru
docker compose up -d --build
```

Öffne `http://<adresse-des-servers>:8000`. Das erste Konto, das du dort anlegst, verwaltet BankGuru.

Öffne den Port nicht ungeschützt zum Internet. Für den Zugriff von unterwegs eignet sich ein VPN. Verwendest du einen Reverse-Proxy mit https, muss er `X-Forwarded-Proto` setzen. Mit https lässt sich BankGuru auf dem Handy auch wie eine App zum Startbildschirm hinzufügen.

**Erst einmal umsehen:** Dieser Befehl füllt eine leere Installation mit erfundenen Daten (Name `demo`, Passwort `demo-passwort`). Zum Aufräumen löscht `docker compose down -v` alles wieder.

```sh
docker compose exec bankguru python -m bankguru.demo
```

## Aus Actual Budget umziehen

1. Exportiere in Actual unter „Einstellungen“ deine Daten. Du bekommst eine ZIP-Datei.
2. Wähle sie in BankGuru unter „Mehr“, „Import“ aus.
3. Entscheide für jedes Konto, in welchen Bereich es gehört.

Danach vergleicht BankGuru die Kontosummen mit Actual. Jeder Import lässt sich rückgängig machen. Budgets und geplante Buchungen werden nicht übernommen.

## Bank verbinden

Unter „Konten“, „Bank verbinden“. Braucht eine Bank bei jedem Abruf deine Freigabe, ruft BankGuru sie nur auf Knopfdruck ab, sonst mehrmals am Tag von selbst.

| Weg | Vorbereitung | Wer sieht die Umsätze? |
|---|---|---|
| **FinTS** (DKB, Volksbank und andere) | Kostenlose Produkt-ID auf [fints.org](https://www.fints.org/de/hersteller/produktregistrierung) beantragen, das kann einige Wochen dauern | nur du und die Bank |
| **comdirect** | API-Zugang im persönlichen Bereich freischalten, du bekommst Client-ID und Client-Secret | nur du und die Bank |
| **Trade Republic** (inoffiziell) | keine, nur Handynummer und PIN | nur du und Trade Republic |
| **Enable Banking** | Konto und Anwendung auf [enablebanking.com](https://enablebanking.com/) anlegen | zusätzlich Enable Banking |

**DKB mit beidem:** Verbinde die DKB über FinTS und danach über Enable Banking. Enable Banking übernimmt das Girokonto und ruft es im Hintergrund ab, das Depot bleibt bei FinTS.

**Enable Banking ohne https:** Trage bei Enable Banking und in BankGuru `https://localhost/eb` als Rücksprung-Adresse ein. Nach der Anmeldung zeigt der Browser dann eine Fehlerseite. Kopiere deren Adresse in das Feld bei BankGuru. Ob Enable Banking diese Adresse annimmt, ist noch nicht geprüft.

**Trade Republic:** Es gibt keine offizielle Schnittstelle. BankGuru nutzt dafür die freie Bibliothek [pytr](https://pypi.org/project/pytr/) und liest nur Bestand, Kurse und Guthaben. Du bestätigst die Anmeldung in der App, danach ruft BankGuru das Depot bis zu 24 Stunden von selbst ab. Käufe, Verkäufe und Dividenden kommen weiter aus der CSV-Datei.

- Der Zugang kann jederzeit ausfallen, und Trade Republic könnte ihn untersagen oder dein Konto deswegen einschränken.
- Meldet BankGuru, dass die Version nicht mehr angenommen wird, hilft meist ein Update. Wer die aktuelle Versionsnummer der Web-App kennt, kann sie übergangsweise als `BANKGURU_TR_APP_VERSION` setzen.
- Den Schutz vor automatischen Zugriffen umgeht BankGuru nicht. Verlangt Trade Republic ihn, bleibt nur die CSV-Datei.

**comdirect:** Lehne Freigaben nicht mehrmals hintereinander ab. Nach fünf offenen TAN-Anfragen sperrt die Bank das Verfahren. BankGuru warnt nach drei.

## Depot von Trade Republic oder finanzen.net zero

Exportiere beim Broker alle Transaktionen als CSV-Datei, möglichst über den ganzen Zeitraum, und wähle sie unter „Mehr“, „Import“, „Depot“ aus. Eine spätere, längere Datei ergänzt nur, was neu ist.

- **Kurse:** Die Dateien enthalten keine aktuellen. BankGuru rechnet mit dem Kurs deines letzten Kaufs oder Verkaufs, bis du unter „Konten“ einen neueren einträgst oder Trade Republic als Bank verbindest. Eine Kursabfrage im Internet gibt es bewusst nicht.
- **Trade Republic:** Der Aufbau der Datei stammt aus der [Beschreibung eines anderen Projekts](https://github.com/aritzmmartinez/libtraderepublic), nicht aus einer echten Datei.
- **finanzen.net zero:** Für den Aufbau habe ich keine Beschreibung gefunden. BankGuru sucht nach üblichen Spalten wie Datum, ISIN, Anzahl und Kurs. Klappt das nicht, nennt die Fehlermeldung die gefundenen Spalten.

## Anmeldung über OIDC

BankGuru lässt sich an Authentik, Keycloak, Pocket ID, Authelia und andere Anmeldedienste mit OpenID Connect anschließen. Der Dienst muss über https erreichbar sein.

1. Lege dort eine Anwendung an, mit der Weiterleitungs-Adresse `https://<deine-adresse>/api/oidc/callback`.
2. Trage die Werte in eine Datei `.env` neben der `docker-compose.yml` ein und starte mit `docker compose up -d` neu:

```sh
BANKGURU_PUBLIC_URL=https://bankguru.example.de
BANKGURU_OIDC_ISSUER=https://sso.example.de/application/o/bankguru/
BANKGURU_OIDC_CLIENT_ID=...
BANKGURU_OIDC_CLIENT_SECRET=...
BANKGURU_OIDC_NAME=Authentik
```

3. Melde dich mit deinem Passwort an und wähle „Mehr“, „Mein Zugang“, „Verknüpfen“. Gleiche Namen verknüpft BankGuru absichtlich nicht von selbst.

| Freiwillig | Wirkung |
|---|---|
| `BANKGURU_OIDC_AUTO_CREATE=1` | Wer sich zum ersten Mal über den Dienst anmeldet, bekommt ein eigenes Konto. In einer leeren Installation verwaltet die erste Person BankGuru. |
| `BANKGURU_PASSWORD_LOGIN=0` | Schaltet die Anmeldung mit Passwort ab. Verknüpfe vorher dein Konto. |

Ob jemand den Dienst noch benutzen darf, prüft BankGuru nur bei der Anmeldung. Entziehst du jemandem dort den Zugang, lösche die Person auch in BankGuru.

## iPhone-App

Die App im Ordner `ios` zeigt Übersicht, Umsätze, Verträge und Konten, startet Bankabrufe und erinnert an offene Umsätze und Monatslimits. Regeln, Importe und neue Bankzugänge verwaltest du weiter im Browser. Sie braucht iOS 26.

<img src="docs/iphone.png" alt="Übersicht in der iPhone-App" width="300">

**KI auf dem iPhone:** Für offene Umsätze schlägt Apples Modell eine Kategorie vor, du bestätigst sie mit einem Tipp. Das Modell läuft auf dem Gerät und braucht ein iPhone mit Apple Intelligence, also mindestens ein iPhone 15 Pro. Alles andere funktioniert auch ohne. Das größere Modell auf Apples Servern benutzt die App nicht. `ios/check-on-device.sh` prüft das bei jedem Bau. Unter „Mehr“ siehst du, ob das Modell gerade arbeitet oder woran es scheitert.

**Installieren mit einem Mac:** Öffne `ios/BankGuru.xcodeproj` in Xcode 26 oder neuer. Wähle unter „Signing & Capabilities“ dein Team und trage eine eigene Bundle-ID ein, zum Beispiel `de.deinname.bankguru`. Schließe das iPhone an und drücke auf „Run“. Mit einer kostenlosen Apple-ID läuft die App 7 Tage, danach installierst du sie neu. Mit einer bezahlten Entwickler-Mitgliedschaft hält sie ein Jahr.

**Installieren ohne Mac:** GitHub baut die App bei jeder Änderung in `ios`. Die Datei `BankGuru-unsigniert` findest du auf GitHub unter „Actions“ beim letzten Lauf von „iOS-App“. Werkzeuge wie AltStore oder Sideloadly signieren sie mit deiner Apple-ID und installieren sie, ebenfalls für 7 Tage. In einem privaten Repo zählt der Bau auf dem Mac zehnfach gegen deine freien Actions-Minuten.

**Verbinden:** Gib die Adresse ein, unter der du BankGuru im Browser öffnest. Ohne https geht das nur im Heimnetz oder VPN, über die IP-Adresse oder einen Namen, der auf `.local` endet.

## Sichern und zurückspielen

```sh
docker compose stop
docker compose run --rm -T bankguru tar c -C / data config > bankguru-sicherung.tar
docker compose start
```

Die Datei enthält alle Umsätze und den Schlüssel zu den gespeicherten Bankzugängen. Bewahre sie an einem sicheren Ort auf. Zurückspielen in eine leere Installation:

```sh
docker compose run --rm -T bankguru tar x -C / < bankguru-sicherung.tar
docker compose up -d
```

## Aktualisieren

```sh
git pull
docker compose up -d --build
```

## Sicherheit

- PINs speichert BankGuru nur, wenn du es willst, und dann verschlüsselt. Der Schlüssel liegt getrennt von der Datenbank. Wer vollen Zugriff auf den Server hat, kommt trotzdem an beides.
- Umsätze liegen unverschlüsselt in der Datenbank. Schütze den Server und verschlüssele am besten seine Festplatte.
- Wer einen einzelnen Umsatz für einen anderen Bereich freigibt, zeigt dort Name, Tag und Betrag, sonst nichts.
- Nach außen verbindet sich BankGuru nur mit den Banken und Diensten, die du einrichtest.

## Entwickeln

```sh
python3 -m venv .venv && .venv/bin/pip install -e "./backend[dev]"
(cd frontend && npm ci && npm run build)
(cd backend && ../.venv/bin/pytest)
node e2e/run.cjs                                              # klickt die App im Browser durch, braucht Playwright
.venv/bin/uvicorn bankguru.app:app --app-dir backend --reload # Server auf Port 8000
(cd frontend && npm run dev)                                  # Oberfläche mit Neuladen
(cd ios/BankGuruKit && swift test)                            # Teil der iPhone-App ohne Oberfläche, auch unter Linux
```

## Lizenz

[AGPL-3.0](LICENSE)
