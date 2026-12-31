CREATE TABLE users (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  display_name TEXT NOT NULL,
  pw_hash TEXT NOT NULL,
  is_admin INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  expires_at INTEGER NOT NULL
);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE user_secrets (
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  key TEXT NOT NULL,
  value TEXT NOT NULL,               -- encrypted
  PRIMARY KEY (user_id, key)
);

CREATE TABLE spaces (id INTEGER PRIMARY KEY, name TEXT NOT NULL, shared INTEGER NOT NULL DEFAULT 0);
CREATE TABLE members (
  space_id INTEGER NOT NULL REFERENCES spaces ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  PRIMARY KEY (space_id, user_id)
);

CREATE TABLE imports (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  source TEXT NOT NULL,
  filename TEXT NOT NULL DEFAULT '',
  summary TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  undone_at TEXT
);

CREATE TABLE categories (
  id INTEGER PRIMARY KEY,
  space_id INTEGER NOT NULL REFERENCES spaces ON DELETE CASCADE,
  key TEXT,                          -- links default categories to the merchant list
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('expense', 'income', 'saving')),
  sort INTEGER NOT NULL DEFAULT 0,
  hidden INTEGER NOT NULL DEFAULT 0,
  import_id INTEGER REFERENCES imports ON DELETE SET NULL,
  UNIQUE (space_id, kind, name)
);

CREATE TABLE connections (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  provider TEXT NOT NULL CHECK (provider IN ('fints', 'comdirect', 'enablebanking')),
  name TEXT NOT NULL,
  config TEXT NOT NULL DEFAULT '{}', -- not secret: bank code, address, ...
  secrets TEXT,                      -- encrypted: login name, PIN, ...
  state TEXT,                        -- encrypted: what the provider wants to remember
  auto INTEGER NOT NULL DEFAULT 0,
  needs_approval INTEGER,            -- NULL until the first fetch has shown it
  valid_until TEXT,
  last_sync TEXT,
  last_try TEXT,
  last_error TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE accounts (
  id INTEGER PRIMARY KEY,
  space_id INTEGER NOT NULL REFERENCES spaces ON DELETE CASCADE,
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('giro', 'savings', 'card', 'depot', 'cash')),
  iban TEXT,
  currency TEXT NOT NULL DEFAULT 'EUR',
  balance INTEGER,                   -- cents as told by the bank; NULL = sum of transactions
  balance_at TEXT,
  balance_import_id INTEGER REFERENCES imports ON DELETE SET NULL,
  in_stats INTEGER NOT NULL DEFAULT 1,
  closed INTEGER NOT NULL DEFAULT 0,
  sync_from TEXT,
  import_id INTEGER REFERENCES imports ON DELETE SET NULL
);
-- Which bank account feeds which account. account_id NULL = the user does not want it.
CREATE TABLE bank_accounts (
  connection_id INTEGER NOT NULL REFERENCES connections ON DELETE CASCADE,
  external_id TEXT NOT NULL,
  name TEXT NOT NULL,
  iban TEXT,
  kind TEXT NOT NULL,
  account_id INTEGER REFERENCES accounts ON DELETE SET NULL,
  PRIMARY KEY (connection_id, external_id)
);
-- One active source per account, otherwise every booking would arrive twice.
CREATE UNIQUE INDEX one_source ON bank_accounts (account_id) WHERE account_id IS NOT NULL;
CREATE TABLE holdings (
  account_id INTEGER NOT NULL REFERENCES accounts ON DELETE CASCADE,
  isin TEXT NOT NULL,
  name TEXT NOT NULL,
  quantity TEXT NOT NULL,
  value INTEGER NOT NULL,
  as_of TEXT,
  PRIMARY KEY (account_id, isin)
);

CREATE TABLE rules (
  id INTEGER PRIMARY KEY,
  space_id INTEGER NOT NULL REFERENCES spaces ON DELETE CASCADE,
  stage TEXT CHECK (stage IN ('pre', 'post')),
  conditions_op TEXT NOT NULL DEFAULT 'and' CHECK (conditions_op IN ('and', 'or')),
  conditions TEXT NOT NULL,
  actions TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  import_id INTEGER REFERENCES imports ON DELETE SET NULL
);

CREATE TABLE transactions (
  id INTEGER PRIMARY KEY,
  account_id INTEGER NOT NULL REFERENCES accounts ON DELETE CASCADE,
  date TEXT NOT NULL,                -- booking day, YYYY-MM-DD
  amount INTEGER NOT NULL,           -- cents, negative = money out
  payee TEXT NOT NULL DEFAULT '',    -- shown, may be cleaned up or renamed
  raw_payee TEXT NOT NULL DEFAULT '',-- as sent by the bank
  purpose TEXT NOT NULL DEFAULT '',
  notes TEXT NOT NULL DEFAULT '',
  counter_iban TEXT,
  creditor_id TEXT,
  booking_text TEXT,
  source TEXT NOT NULL,
  import_id INTEGER REFERENCES imports ON DELETE SET NULL,
  category_id INTEGER REFERENCES categories ON DELETE SET NULL,
  cat_source TEXT CHECK (cat_source IN ('manual', 'import', 'rule', 'merchant', 'model')),
  cat_reason TEXT NOT NULL DEFAULT '',
  rule_id INTEGER REFERENCES rules ON DELETE SET NULL,
  suggestions TEXT NOT NULL DEFAULT '[]',
  flow TEXT NOT NULL DEFAULT 'normal' CHECK (flow IN ('normal', 'transfer', 'opening')),
  transfer_account_id INTEGER REFERENCES accounts ON DELETE SET NULL,
  transfer_id INTEGER REFERENCES transactions ON DELETE SET NULL,
  dup_of INTEGER REFERENCES transactions ON DELETE SET NULL,
  deleted INTEGER NOT NULL DEFAULT 0 -- kept, so that the next fetch does not bring it back
);
CREATE INDEX tx_by_account ON transactions (account_id, date);
CREATE INDEX tx_by_amount ON transactions (account_id, amount);
CREATE INDEX tx_by_import ON transactions (import_id);
CREATE INDEX tx_by_transfer ON transactions (transfer_id);
CREATE INDEX tx_by_dup ON transactions (dup_of);
-- Fingerprints per source, so that the same booking is recognised in every format.
CREATE TABLE tx_keys (
  transaction_id INTEGER NOT NULL REFERENCES transactions ON DELETE CASCADE,
  source TEXT NOT NULL,
  key TEXT NOT NULL,
  import_id INTEGER REFERENCES imports ON DELETE CASCADE,
  PRIMARY KEY (transaction_id, source)
);
CREATE INDEX keys_by_key ON tx_keys (key);
CREATE TABLE splits (
  id INTEGER PRIMARY KEY,
  transaction_id INTEGER NOT NULL REFERENCES transactions ON DELETE CASCADE,
  category_id INTEGER REFERENCES categories ON DELETE SET NULL,
  amount INTEGER NOT NULL,
  note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX splits_by_tx ON splits (transaction_id);
