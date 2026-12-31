# BankGuru

Fetches, recognises and sorts your income and expenses by itself. Free, open source, on your own server and without cloud AI. Made for banks in Germany, in German and English.

![Start page on the desktop](docs/desktop.png)

<img src="docs/phone.png" alt="Start page on the phone" width="300">

- **Overview:** where the money came from and went to this month, what was different from usual, what is really free until the end of the month and what is on the accounts
- **Automatic categories:** your own rules, a list of known merchants and a small model on your server that learns from your decisions
- **Bank access:** FinTS (DKB, Volksbank and others), the comdirect API and Enable Banking. BankGuru only reads, it cannot make transfers.
- **Contracts:** finds running costs, shows the next payments and price increases, and reminds you in time to cancel
- **Portfolios and wealth:** holdings from the bank or from a CSV file (Trade Republic, finanzen.net zero), and how they develop over time
- **Moving from Actual Budget** with accounts, categories, rules and history, and import of CSV, CAMT and MT940
- **Several people and spaces:** share a joint account directly with the people who should see it, or a single private transaction. Spaces such as "Family" can have monthly limits.
- **Trips and projects** with their total cost, kept apart from the normal month, and free tags
- **Reserves and yearly costs** that do not distort a single month
- **Backup and open export:** everything in one encrypted file, also every night by itself, or as CSV and JSON for other programs
- **iPhone app** with suggestions from Apple's AI model, which runs on the iPhone itself
- **Light and dark**, following the device or as you choose
- **Sign-in** with a password or through your own identity provider (OIDC)

**Status:** early version. All bank connections are tested against imitated banks, not yet with real accounts. The iPhone app is tested in the simulator. Its AI suggestions are not tested at all, because the model does not answer there. The [plan](PLAN.md) (in German) lists what comes next.

## Getting started

You need Docker with Compose, on a PC, a NAS or a Raspberry Pi with a 64-bit system. All you have to fetch is [docker-compose.yml](docker-compose.yml):

```sh
mkdir bankguru && cd bankguru
curl -O https://raw.githubusercontent.com/RainerZufall00/BankGuru/main/docker-compose.yml
docker compose up -d
```

**In Dockhand, Portainer or Dockge:** create a new stack named `bankguru`, paste the content of that file and start it. It runs without any changes. To set something, for example another port, paste [.env.example](.env.example) into the environment variables of the stack and fill in what you need. On the command line, save it as `.env` next to `docker-compose.yml`.

Open `http://<address-of-the-server>:8000`. The first account you create there manages BankGuru.

Do not open the port to the internet without protection. A VPN is a good way to get in from outside. If you use a reverse proxy with https, it has to set `X-Forwarded-Proto`. With https you can also add BankGuru to the home screen of a phone like an app.

**Language:** BankGuru follows the language of the browser. You can choose German or English on the sign-in page and under "More" → "My login".

**Just looking around:** this command fills an empty installation with invented data (name `demo`, password `demo-passwort`, and `mia` with the same password as a second person). To clean up, `docker compose down -v` deletes everything again.

```sh
docker exec bankguru python -m bankguru.demo
```

## Moving from Actual Budget

1. In Actual, export your data under "Settings". You get a ZIP file.
2. In BankGuru, choose it under "More" → "Import".
3. Decide for each account which space it belongs to.

BankGuru then compares the account balances with Actual. Every import can be undone. Budgets and scheduled transactions are not taken over.

**Connecting the bank afterwards:** when BankGuru asks where the accounts of the bank should go, choose the one from Actual, not a new one. It then only fetches the last week before the end of the import and everything after it. What is already there is recognised by amount, day and text and keeps its category.

## Connecting a bank

Under "Accounts" → "Connect a bank". BankGuru guides you through it step by step, with the advantages and disadvantages of each way for your bank. If a bank wants your approval for every update, BankGuru only updates at the push of a button, otherwise several times a day by itself.

| Way | Preparation | Who sees the transactions? |
|---|---|---|
| **FinTS** (DKB, Volksbank and others) | Request a free product ID at [fints.org](https://www.fints.org/de/hersteller/produktregistrierung), which can take some weeks | only you and the bank |
| **comdirect** | Activate API access in your personal area, you get a client ID and a client secret | only you and the bank |
| **Trade Republic** (unofficial) | none, just phone number and PIN | only you and Trade Republic |
| **Enable Banking** | Create an account and an application at [enablebanking.com](https://enablebanking.com/) | Enable Banking, too |

**DKB with both:** connect DKB through FinTS and then through Enable Banking. Enable Banking takes over the current account and updates it in the background, the portfolio stays with FinTS.

**Enable Banking without https:** enter `https://localhost/eb` as the redirect address at Enable Banking and in BankGuru. After signing in, the browser shows an error page. Copy its address into the field in BankGuru. Whether Enable Banking accepts this address has not been checked yet.

**Trade Republic:** there is no official interface. BankGuru uses the free library [pytr](https://pypi.org/project/pytr/) and only reads holdings, prices and cash. You confirm the sign-in in their app, then BankGuru updates the portfolio by itself for up to 24 hours. Purchases, sales and dividends still come from the CSV file.

- Access can fail at any time, and Trade Republic could forbid it or restrict your account because of it.
- If BankGuru says that the version is no longer accepted, an update usually helps. If you know the current version number of the web app, you can set it as `BANKGURU_TR_APP_VERSION` for the time being.
- BankGuru does not get around the protection against automatic access. If Trade Republic asks for it, only the CSV file is left.

**comdirect:** do not reject approvals several times in a row. After five open TAN requests the bank locks the method. BankGuru warns you after three.

## Portfolio at Trade Republic or finanzen.net zero

Export all transactions from the broker as a CSV file, if possible for the whole time, and choose it under "More" → "Import". A later, longer file only adds what is new.

- **Prices:** the files contain no current ones. BankGuru uses the price of your last purchase or sale until you enter a newer one under "Accounts" or connect Trade Republic as a bank. It deliberately looks up no prices on the internet.
- **Trade Republic:** the layout of the file comes from the [description of another project](https://github.com/aritzmmartinez/libtraderepublic), not from a real file.
- **finanzen.net zero:** we found no description of the layout. BankGuru looks for common columns such as date, ISIN, quantity and price. If that fails, the error message names the columns it found.

## Backup and restore

**In the browser:** "More" → "Backup and export" makes one file with everything: all transactions of all people, settings and the key to the stored bank logins. It is encrypted with a password that you choose. Without this password nobody can open it, not even you. Only the person who manages BankGuru can do this.

**Restoring:** at the same place, or on the first page of an empty installation. The backup replaces everything that is there. The previous state stays on the server as `before-restore.sqlite` in `/data` and `before-restore.key` in `/config` until the next restore. Everyone has to sign in again.

**By itself:** switch on "Automatic backup" at the same place. You choose every night or once a week, how many files to keep, and a password. The first backup is made at once, the others at 3 am; if the server was off, BankGuru catches up. BankGuru does not keep the password, only a key made from it. If a backup fails, the overview says so, and the older files stay.

With `docker-compose.yml` the files go to the volume `backups`. That does not help when the disk breaks, so better use another disk or a network drive: set `BACKUP_FOLDER=/mnt/nas/bankguru` in `.env` or as a variable of the stack. The user with the number 1000 needs to be able to write there (`sudo chown 1000 /mnt/nas/bankguru`). Try restoring a backup now and then.

**With your own script:** this writes a backup to a file. The password comes from the environment.

```sh
docker exec -e BANKGURU_BACKUP_PASSWORD bankguru python -m bankguru.backup create - > bankguru.backup
```

**Without BankGuru:** `python -m bankguru.backup unpack FILE FOLDER` turns a backup into a plain SQLite database.

## Working with other programs

**Export:** under "More" → "Backup and export", for the space you are looking at or for all of yours:

| File | For |
|---|---|
| CSV | spreadsheets, scripts and other finance apps |
| CSV for German Excel | opens there with a double click |
| JSON | everything in detail: also accounts, categories, rules, trips, tags, portfolios and prices |

These files are not encrypted. The fields are described in [docs/export.md](docs/export.md) and stay the same in later versions.

**Import:** under "More" → "Import", BankGuru reads its own CSV and files from other finance apps with columns for date, amount, payee, category, account and notes. If you like, it takes over the categories, too. We tested this with files we made ourselves after common column names, not with real exports of each app.

## Signing in through OIDC

BankGuru works with Authentik, Keycloak, Pocket ID, Authelia and other providers of OpenID Connect. The provider has to be reachable through https.

1. Create an application there with the redirect address `https://<your-address>/api/oidc/callback`.
2. Put the values into the environment variables of the stack or into the file `.env` (see [.env.example](.env.example)), and restart with `docker compose up -d`:

```sh
BANKGURU_PUBLIC_URL=https://bankguru.example.com
BANKGURU_OIDC_ISSUER=https://sso.example.com/application/o/bankguru/
BANKGURU_OIDC_CLIENT_ID=...
BANKGURU_OIDC_CLIENT_SECRET=...
BANKGURU_OIDC_NAME=Authentik
```

3. Sign in with your password and choose "More" → "My login" → "Link with …". BankGuru deliberately does not link equal names by itself.

| Optional | Effect |
|---|---|
| `BANKGURU_OIDC_AUTO_CREATE=1` | Whoever signs in through the provider for the first time gets an account. In an empty installation the first person manages BankGuru. |
| `BANKGURU_PASSWORD_LOGIN=0` | Turns off signing in with a password. Link your account first. |

BankGuru only checks at sign-in whether somebody may still use the provider. If you take away someone's access there, delete the person in BankGuru, too.

## Until the end of the month

The overview shows what is really free: what is left today, minus the payments that are still to come this month, plus regular income such as a salary at the end of the month. "Still to come this month" lists all of them.

- **What counts:** contracts and standing orders that BankGuru has recognised, so usually from the third payment on, or as soon as you mark a payment as a contract. Groceries and other everyday spending are not estimated.
- **Yearly costs that you spread** count with the share of one month only.
- **Payments that were due in the last days** still count until they show up, because the bank may book them later or the account has not been updated yet.

## Contracts and notice periods

BankGuru cannot see in the transactions how long a contract runs. Enter the end of the current term and the notice period at the contract, and the overview reminds you 30 days before the last day to cancel. "I have cancelled it" and "Let it go on" end the reminder. After a renewal BankGuru continues with the next term by itself.

BankGuru cancels nothing for you, and it only counts with what you entered. If in doubt, your contract applies.

## When a bank stops delivering

The overview tells you if a permission expires within two weeks or has expired, if the automatic update has failed for a day or longer, and if an account that only updates at the push of a button has not been updated for two weeks. The iPhone app tells you, too.

## Joint accounts, reserves and yearly costs

- **Joint accounts:** choose at the account who else sees it. These people then see the same balance and the same transactions as you. Only the person who connected the bank can update it.
- **Reserves:** a transfer to your savings that is larger than what a normal month leaves over counts as "moved around". It changes the account, but not the month. You can decide this for each transfer yourself.
- **Taking money back from savings** only fills what is missing in the month. It never counts as income.
- **What was left:** the overview shows it for the last months, together with the balance of your everyday accounts (current accounts, credit cards and cash).
- **Yearly costs:** under "Contracts" you can spread a payment such as the car insurance over its months. This changes only the statistics, never the balance.

## Trips and tags

Under "More" → "Trips and tags" you add a trip or a project, with a period if you like. What belongs to it has its own entry in the overview. It counts neither in the comparison with the normal month nor in the monthly limits. The page of the trip shows the total cost over all months.

- **During the trip** BankGuru suggests all expenses except your contracts.
- **Up to a year before and 60 days after** it suggests what could fit: a travel category, the name of the trip in the text or the same place to stay as during the trip.
- **Everything else** you assign at the transaction or with "Add transactions", whatever its date. Refunds lower the cost.
- **A trip in "Family":** what was paid privately can be assigned, too. It is shared for this, and the others see name, day and amount. It stays shared when you take the transaction out of the trip again, and you can end that at the transaction.

A **tag** is only a label, for example for taxes. It changes nothing in the overview.

## iPhone app

The app in the folder `ios` shows overview, transactions, trips, contracts and accounts, starts bank updates and reminds you of open transactions, monthly limits, notice periods and banks that stopped delivering. You still manage rules, imports and new bank connections in the browser. It needs iOS 26 and speaks German and English like the iPhone.

<img src="docs/iphone.png" alt="Overview in the iPhone app" width="300">

**Trying it out:** "Try it without a server" shows the app with invented data. It needs no connection for this, and changes are gone when you leave.

**AI on the iPhone:** Apple's model suggests a category for open transactions, you confirm it with one tap. The model runs on the device and needs an iPhone with Apple Intelligence, so at least an iPhone 15 Pro. Everything else works without it. The app does not use the larger model on Apple's servers, `ios/check-on-device.sh` checks that in every build. Under "More" you can see whether the model is working or why not.

**Installing with a Mac:** open `ios/BankGuru.xcodeproj` in Xcode 26 or later. Under "Signing & Capabilities", choose your team and enter a bundle ID of your own, for example `com.yourname.bankguru`. Connect the iPhone and press "Run". With a free Apple ID the app works for 7 days, then you install it again. With a paid developer membership it lasts a year.

**Installing through TestFlight:** the easiest way if you have a paid Apple developer account. A version works for 90 days. This is prepared, but not yet tested with a real account.

1. **Create the app:** register the bundle ID from the Xcode project with Apple and use it for a new app in App Store Connect. The bundle ID cannot be changed after the first upload.
2. **Create a key:** in App Store Connect under "Users and Access" → "Integrations", a team key with the role "Admin". The file can only be downloaded once.
3. **Enter the secrets:** on GitHub under "Settings" → "Secrets and variables" → "Actions": `APPSTORE_KEY` (content of the `.p8` file), `APPSTORE_KEY_ID`, `APPSTORE_ISSUER_ID` and `APPLE_TEAM_ID`.
4. **Send it:** "Actions" → "iOS-App" → "Run workflow" with the box for TestFlight ticked.

**Installing without a Mac and without a developer account:** GitHub builds and tests the app on a Mac with every pull request that changes `ios`. That is free in a public repository, in a private one it counts tenfold towards your free minutes. It is only signed with your own Apple ID:

1. **Publish a version:** on GitHub under "Actions" → "iOS-App" → "Run workflow", tick the box for a release. If all tests pass, the app is then under "Releases". To try it out, the file `BankGuru-unsigniert` at the end of every run is enough.
2. **Set up SideStore:** once with a computer, for example with the program iloader on Windows, macOS or Linux.
3. **Add the source:** in SideStore under "Sources", `https://github.com/RainerZufall00/BankGuru/releases/latest/download/apps.json`. From there you install the app and get updates.

With a free Apple ID the app works for 7 days. SideStore renews it on the iPhone itself, without a computer. AltStore and Sideloadly work, too, but need one regularly.

**Connecting:** enter the address where you open BankGuru in the browser. Without https this only works in the home network or VPN, with the IP address or a name ending in `.local`.

## Updating

Make a backup first, because a new version can change the database. That is also why automatic updates of the container are not a good idea.

```sh
docker compose pull
docker compose up -d
```

The [releases](https://github.com/RainerZufall00/BankGuru/releases) say what is new and whether the database changes. You choose what to get with the end of the image name in `docker-compose.yml`:

| Image | What you get |
|---|---|
| `latest` | the newest release |
| `0.4` | the newest release that starts with 0.4, so only fixes |
| `0.4.0` | exactly this release |
| `edge` | every change in `main` that passed all tests, renewed once a week. For trying things out. |

"More" → "My login" shows the version that is running.

## Security

- BankGuru only stores PINs if you want it to, and then encrypted with AES-256. The key lies apart from the database. Whoever has full access to the server can still get at both.
- Transactions are not encrypted in the database. Protect the server, and best encrypt its disk.
- Whoever shares a single transaction with another space shows name, day and amount there, nothing else.
- BankGuru only connects to the banks and services you set up.
- Do not put BankGuru on the open internet. Use a VPN from outside, for example WireGuard or Tailscale. On a rented server, set `BIND_ADDRESS=127.0.0.1`, because Docker otherwise opens the port past the firewall.
- Create the first account right after starting. Until then, anyone who reaches the address can do it.
- The container runs without special rights and can only write to `/data`, `/config` and `/backups`.
- Dependabot proposes new versions of the packages once a week. Small updates are merged by themselves once all tests pass, except for the packages that talk to banks. They reach your server with the next release.
- Found a hole? Please report it as described in [SECURITY.md](SECURITY.md), not in a public issue.

The [draft of the privacy policy](docs/privacy.md) ([German](docs/datenschutz.md)) says what the iPhone app does with data.

## Development

```sh
python3 -m venv .venv && .venv/bin/pip install -e "./backend[dev]"
(cd frontend && npm ci && npm run build)
(cd backend && ../.venv/bin/pytest)
node e2e/run.cjs                                              # clicks through the app in a browser, needs Playwright
.venv/bin/uvicorn bankguru.app:app --app-dir backend --reload # server on port 8000
(cd frontend && npm run dev)                                  # interface that reloads
(cd ios/BankGuruKit && swift test)                            # the part of the iPhone app without screens, also on Linux
```

**Your own image:** `docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build` builds it from this folder.

**Changes** go to `main` through a pull request. It can be merged when the check "CI passed" is green. What users notice goes into [CHANGELOG.md](CHANGELOG.md) under "Unreleased".

**Releasing a version:**

1. In a pull request, set the new version in `backend/bankguru/__init__.py` and give what is under "Unreleased" in the changelog a heading of its own with version and date.
2. After merging it: "Actions" → "Server" → "Run workflow", and enter the version. If all tests pass, GitHub publishes the image and the release.

**Texts:** the German text in the code is the key, the English one is in `backend/bankguru/texts.py`, `frontend/src/english.ts` and `ios/BankGuruKit/Sources/BankGuruKit/English.swift`. The tests and builds report what is missing.

## Licence

[AGPL-3.0](LICENSE)
