# Export formats

Under "More" → "Backup and export", or with a session cookie from `/api/export/transactions.csv` and `/api/export/all.json`. Both take `space=<id>` or `space=all`, and `lang=de` or `lang=en` for the names of categories that you have not renamed.

You only get what you can see in Moneander yourself. Column and field names stay the same in later versions, new ones may be added. One exception: up to version 0.4, when the app was called BankGuru, `moneander_id` was `bankguru_id`, and the format of the JSON file was `bankguru-export`.

## transactions.csv

UTF-8 with a byte order mark, comma between columns, dates like `2026-12-04`, amounts like `-54.23`. A transaction that is split into several categories has one line for each part, so sums by category are right.

| Column | Content |
|---|---|
| `date` | day of booking |
| `account` | name of the account |
| `payee` | who was paid or who paid |
| `purpose` | text from the bank |
| `notes` | your own note |
| `category` | empty if not sorted yet |
| `type` | `normal`, `transfer` (between own accounts) or `opening` (opening balance) |
| `amount` | negative for expenses |
| `currency` | usually `EUR` |
| `tags` | trips and tags, separated by commas |
| `space` | for example "Family" |
| `account_iban`, `counter_iban` | IBAN of the account and of the other side |
| `transfer_account` | the other account of a transfer |
| `booking_text` | kind of booking as the bank calls it |
| `moneander_id` | the same for all parts of a split transaction |

Texts that start with `=`, `+`, `-` or `@` get a `'` in front, because spreadsheets would run them as formulas.

With `style=excel` the file has German headings, semicolons and decimal commas, as a German Excel expects.

## all.json

One object with `format` (`moneander-export`), `version` (`1`), `created_at`, `created_by` and these lists. Amounts are numbers in euros, dates are texts like `2026-12-04`, and fields ending in `_id` point to an `id` in another list.

| List | Content |
|---|---|
| `spaces` | name, whether shared, monthly limit |
| `accounts` | name, kind, IBAN, balance, and for each account its earlier `balances`, `holdings`, `trades` and `prices` |
| `categories` | name, `kind` (`expense`, `income`, `saving`), monthly limit, and `key` for the default categories |
| `rules` | conditions and actions |
| `tags` | trips and projects (`separate`) and tags, with `start` and `end` |
| `transactions` | all details, with `splits`, `tag_ids` and `transfer_id` (the other side of a transfer) |
| `contracts` | what you changed about the recognised contracts |
| `shares` | transactions that also count in another space |

It contains no passwords, bank logins or other people. To move to another server, use the backup instead.
