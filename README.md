# BankGuru

Einnahmen und Ausgaben automatisch abrufen, erkennen und einordnen. Kostenlos, Open Source, auf deinem eigenen Server und ohne Cloud-KI.

![Startseite am Desktop](docs/desktop.png)

<img src="docs/handy.png" alt="Startseite am Handy" width="300">

- **Übersicht:** wohin das Geld im Monat ging und was anders war als sonst
- **Automatische Kategorien:** eigene Regeln, eine Liste bekannter Händler und ein kleines Modell, das auf deinem Server aus deinen Entscheidungen lernt
- **Bankabruf:** FinTS (DKB, Volksbank und andere), comdirect-Schnittstelle und Enable Banking. BankGuru liest nur, Überweisungen sind nicht eingebaut.
- **Umzug aus Actual Budget** mit Konten, Kategorien, Regeln und Historie, dazu Import von CSV, CAMT und MT940
- **Mehrere Personen und Bereiche:** zum Beispiel „Privat“ für jeden und „Family“ für alle

**Stand:** frühe Version. Alle Abrufe sind gegen nachgebaute Banken getestet, noch nicht mit echten Konten. Was als Nächstes kommt, steht im [Plan](PLAN.md).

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
| **Enable Banking** | Konto und Anwendung auf [enablebanking.com](https://enablebanking.com/) anlegen | zusätzlich Enable Banking |

**DKB mit beidem:** Verbinde die DKB über FinTS und danach über Enable Banking. Enable Banking übernimmt das Girokonto und ruft es im Hintergrund ab, das Depot bleibt bei FinTS.

**Enable Banking ohne https:** Trage bei Enable Banking und in BankGuru `https://localhost/eb` als Rücksprung-Adresse ein. Nach der Anmeldung zeigt der Browser dann eine Fehlerseite. Kopiere deren Adresse in das Feld bei BankGuru. Ob Enable Banking diese Adresse annimmt, ist noch nicht geprüft.

**comdirect:** Lehne Freigaben nicht mehrmals hintereinander ab. Nach fünf offenen TAN-Anfragen sperrt die Bank das Verfahren. BankGuru warnt nach drei.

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
- Nach außen verbindet sich BankGuru nur mit den Banken und Diensten, die du einrichtest.

## Entwickeln

```sh
python3 -m venv .venv && .venv/bin/pip install -e "./backend[dev]"
(cd frontend && npm ci && npm run build)
(cd backend && ../.venv/bin/pytest)
node e2e/run.cjs                                              # klickt die App im Browser durch, braucht Playwright
.venv/bin/uvicorn bankguru.app:app --app-dir backend --reload # Server auf Port 8000
(cd frontend && npm run dev)                                  # Oberfläche mit Neuladen
```

## Lizenz

[AGPL-3.0](LICENSE)
