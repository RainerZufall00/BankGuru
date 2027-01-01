# Changelog

What changes for people who use Moneander, called BankGuru up to version 0.4. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), the versions follow [Semantic Versioning](https://semver.org/). Before 1.0, a new second number can mean that you have to do something when updating, so read its notes first.

Every version says whether it changes the database. If it does, you can only go back with a backup from before.

## [Unreleased]

## [0.7.0] – 2027-01-01

Categories: manage them in the app too, and tidy up those that mean the same. This version extends the database when it starts, so make a backup before updating. Update the server before the app, which needs the new version for its suggestions. Nothing else has to be changed. What Apple's model suggests has not been tried on a real device yet.

### Added
- iPhone and iPad app: "More" → "Categories" shows all categories with the number of their transactions. Add, rename, hide, merge and delete them there, and set monthly limits.
- Categories that mean the same, which is usual after an import: Moneander notices them by their names or because both are used for the same shops, and suggests merging them, in the browser and in the app. You decide on each pair, and "They are different" settles it.
- iPhone and iPad app: "Look for duplicates" lets Apple's model on the device compare your own categories with the others. It sees their names and most frequent payees, and nothing leaves the device.

### Fixed
- Merging a category into another one kept its transactions and rules, but lost its monthly limit, and Moneander no longer recognised the merchants that belong to it. Both now go along, and so do conditions of rules that name the category.

## [0.6.0] – 2027-01-01

Mostly for the iPhone and the iPad: step through the months and see the flow of money, as in the browser. Nothing has to be changed when updating, and the database stays the same. From this version on, releases are no longer marked as pre-releases. That does not make it a 1.0: fetching works with a real comdirect account, the other banks are still only tested with imitated ones.

### Added
- iPhone and iPad app: arrows go to the month before and after, and so does swiping on the card at the top. The old month stays until the new one is there.
- iPhone and iPad app: "Show the flow of money" opens the diagram that the web interface has. An iPhone turns the screen sideways for it, even when it is locked upright. Tap a category to see its transactions.

### Changed
- The project is now at [github.com/RainerZufall00/Moneander](https://github.com/RainerZufall00/Moneander). Old links lead there. The address of the image stays the same.
- The app is built with Xcode 27.2, as App Store Connect asks for from April 2027 on. It still runs on iOS 26.

### Fixed
- iPad in dark mode: the marked transaction and the marked page in the sidebar were hard to read.

## [0.5.0] – 2026-12-31

A new name and logo, and the app for the iPad. When updating, one line in your stack has to be changed, see below. The database does not change. Fetching from comdirect now works with a real account, the other banks are still only tested with imitated ones.

### Changed

- **New name:** BankGuru is now called Moneander and has a new logo. The image has moved to `ghcr.io/rainerzufall00/moneander`, the old address gets no more updates.
- In the export, `bankguru_id` is now `moneander_id`, and the format of the JSON file is `moneander-export`. Files from before can still be imported.

### Added

- **iPad:** the app now fills the screen of an iPad. The overview has two columns, a transaction opens beside the list, and the tabs can become a sidebar.

### Updating

- **Change one line in your stack:** `image: ghcr.io/rainerzufall00/moneander:latest`. Leave everything else as it is, above all the name of the stack, because the data belongs to it. The variables that start with `BANKGURU_`, the database, the key and all backups stay valid.
- Everyone has to sign in once more. If you added the app to a home screen, add it again to get the new name and picture.
- The database does not change.

## [0.4.0] – 2026-12-31

The overview in the browser of a phone. The database does not change, and nothing has to be done when updating. Bank connections are still only tested with imitated banks.

### Added

- **Months on the phone:** arrows beside the month, or a swipe across the top of the overview, go one month back or forward. A tap on the month still lists all of them.
- **Flow of money on the phone:** "Show the flow of money" puts the diagram sideways over the whole screen, even with the rotation lock on. A tap on a category leads to its payments. If you turn the phone instead, the overview shows the diagram as well.

### Fixed

- In English, the overview and the menu were slightly too wide for very narrow phones.

## [0.3.0] – 2026-12-31

Looks ahead: what is really free, what has to be cancelled soon, and which bank no longer delivers. Bank connections are still only tested with imitated banks.

### Added

- **Free until the end of the month:** the overview takes into account which contracts, standing orders and regular income are still to come, and lists them.
- **Notice periods:** enter the term of a contract, and BankGuru reminds you 30 days before the last day to cancel, in the browser and on the iPhone.
- **Banks that stopped delivering:** the overview and the iPhone app tell you when a permission expires, the automatic update fails or an account has not been updated for two weeks.

### Fixed

- When importing a file on a slow connection, the page briefly showed "New account" although the known account was chosen. The import itself went to the right one.

### Updating

- The database is converted at the start, so make a backup first.

## [0.2.0] – 2026-12-31

The first release. It is an early version: moving from Actual Budget has worked with a real export, but **no bank connection has been tested with a real account yet**, only with imitated banks.

### What it does

- **Overview** of what came in, where it went, what was different from usual, what was left and what is on the accounts
- **Automatic categories** from your own rules, a list of known merchants and a small model on your server that learns from your decisions. No cloud AI.
- **Banks:** FinTS, the comdirect API, Enable Banking and, unofficially, the portfolio at Trade Republic. BankGuru only reads.
- **Import** from Actual Budget with rules and history, from CSV, CAMT and MT940, and of portfolios at Trade Republic and finanzen.net zero
- **Several people:** joint accounts, spaces such as "Family" with monthly limits, and sharing of single transactions
- **Contracts, trips, tags, reserves and yearly costs**, so that a single month is not distorted
- **Backups** in one encrypted file, also every night by itself, and open export as CSV and JSON
- **Sign-in** with a password or through OIDC, in German and English, light and dark

### Not tested yet

- Real accounts at DKB, comdirect, Volksbank, Trade Republic and Enable Banking
- Real files from Trade Republic and finanzen.net zero
- The image for ARM, for example on a Raspberry Pi: it is built, but has never been started

### Updating

- If you already run an image from before this release, update as described in the [README](https://github.com/RainerZufall00/Moneander#updating). The database is converted at the start, so make a backup first.
- `latest` now only moves with a release. Every change that passed the tests is in `edge`.

The name BankGuru is not final. If it changes before 1.0, the address of the image changes with it.
