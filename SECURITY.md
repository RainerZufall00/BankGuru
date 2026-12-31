# Security

Moneander holds bank transactions and, if you want, bank logins. Thank you for reporting problems responsibly.

## Reporting a vulnerability

**Please do not open a public issue.** Report it privately on GitHub: *Security* tab of this repository → *Report a vulnerability*. Say what an attacker can do, how to reproduce it and which version you tested. Please use invented data, never real account data or logins.

Fixes go into a new release. Older ones are not changed.

## What counts

For example:

- seeing or changing data without being signed in, or data of a space you do not belong to
- getting at stored PINs, the key in `/config`, sessions or the content of a backup without its password
- running code or scripts through imported files or the texts of transactions
- getting around the brakes against guessing passwords

Known and accepted:

- Whoever has full access to the server can read the database and the key.
- Until the first account exists, anyone who reaches the address can create it.
- Moneander is not meant to stand openly on the internet, see [README](README.md#security).
