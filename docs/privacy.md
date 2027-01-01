# Privacy policy of the Moneander app

> **Draft.** Before the app is published in the App Store, this still needs the person responsible with contact details, and the date. This text is not legal advice. The [German version](datenschutz.md) is the original.

The app runs on iPhone and iPad. What is said here about the iPhone also applies to the iPad.

**In short:** the app shows data from your own Moneander server. The provider of the app receives no data from you through it. The app has no advertising, no analytics and no tracking.

## Responsible

[Name]
[Address]
[E-mail]

Whoever runs a Moneander server is responsible for the data on it. Usually that is you or somebody in your family. The provider of the app has no access to it.

## What the app processes

| Data | What for | Where it goes |
|---|---|---|
| Name and password | signing in | only to your server. The app does not store the password. |
| Address of your server and session key | so that you stay signed in | stay in the keychain of this iPhone |
| Transactions, accounts, contracts, portfolios | showing them in the app | come from your server and are not stored permanently on the iPhone |
| TAN or PIN when updating from the bank | approval at your bank | to your server, which passes it on to the bank. The app does not store it. |
| Settings, the space you chose last, number of open transactions and exceeded limits | use of the app and reminders | stay on this iPhone |

If you sign in through your own identity provider, its page opens in a browser window. The app does not get to see your password there.

As far as the General Data Protection Regulation applies, the legal basis is Art. 6(1)(b): the app needs this data to do what you use it for.

## AI on the iPhone

The suggestions for categories come from Apple's language model on your iPhone. If you ask for it, the same model looks for duplicate categories and compares their names and most frequent payees. No transactions are sent to any service for either, not even to Apple's servers. You can turn the suggestions off under "More".

## Reminders

Reminders are optional. The app asks your server in the background and creates the notification on the iPhone. No notification service is involved.

## Demo

The demo uses invented data from inside the app. It makes no connection and does not store your changes.

## Your server

Moneander only connects to banks and services that are set up on your server:

- **FinTS and comdirect:** directly with your bank
- **Enable Banking:** your account data passes through this service provider.
- **Trade Republic:** directly with Trade Republic, through an unofficial interface
- **OIDC:** with the identity provider you entered

Their own privacy policies apply to them.

## Apple

If you download the app through the App Store or TestFlight, Apple processes data for this under its own responsibility. If you have agreed in the settings of the iPhone to share analytics with developers, or if you use TestFlight, Apple may give the provider crash reports and usage numbers. With TestFlight this includes feedback that you send yourself. [Apple's privacy policy](https://www.apple.com/legal/privacy/) says more.

## Deleting

- **On the iPhone:** sign out under "More". This removes the address and the session key from the keychain. Delete the app only after that, because iOS otherwise keeps entries in the keychain.
- **On the server:** you delete transactions, accounts and people there yourself, or the person who runs it does it for you.

## Your rights

You have the right of access, rectification, erasure, restriction of processing, data portability and objection. You can also complain to a data protection authority. As the provider of the app stores no data about you, please ask the person who runs a server about the data on it.

As of: [Date]
