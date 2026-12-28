-- Login through an identity provider
ALTER TABLE users ADD COLUMN has_password INTEGER NOT NULL DEFAULT 1;
CREATE TABLE oidc_links (
  issuer TEXT NOT NULL,
  subject TEXT NOT NULL,
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  PRIMARY KEY (issuer, subject)
);
CREATE INDEX oidc_by_user ON oidc_links (user_id);

-- Monthly limits in cents; NULL = none
ALTER TABLE categories ADD COLUMN month_limit INTEGER;
ALTER TABLE spaces ADD COLUMN month_limit INTEGER;

-- A single booking that also counts in another space, there with that space's category
CREATE TABLE shares (
  transaction_id INTEGER PRIMARY KEY REFERENCES transactions ON DELETE CASCADE,
  space_id INTEGER NOT NULL REFERENCES spaces ON DELETE CASCADE,
  category_id INTEGER REFERENCES categories ON DELETE SET NULL,
  user_id INTEGER REFERENCES users ON DELETE SET NULL
);
CREATE INDEX shares_by_space ON shares (space_id);

-- What the user said about a contract. The contract itself is found anew from the bookings each time;
-- the choice belongs to it as long as this booking is part of it.
CREATE TABLE contract_choices (
  transaction_id INTEGER PRIMARY KEY REFERENCES transactions ON DELETE CASCADE,
  name TEXT,
  months INTEGER,                    -- interval told by the user
  hidden INTEGER NOT NULL DEFAULT 0
);

-- Depots that are filled from files
CREATE TABLE trades (
  id INTEGER PRIMARY KEY,
  account_id INTEGER NOT NULL REFERENCES accounts ON DELETE CASCADE,
  import_id INTEGER REFERENCES imports ON DELETE CASCADE,
  key TEXT NOT NULL,
  date TEXT NOT NULL,
  isin TEXT NOT NULL,                -- or whatever identifies it, e.g. BTC
  name TEXT NOT NULL,
  shares TEXT NOT NULL,              -- decimal, negative = out
  price TEXT,                        -- euros per share
  amount INTEGER NOT NULL DEFAULT 0, -- cents including fees, negative = paid
  UNIQUE (account_id, key)
);
CREATE INDEX trades_by_import ON trades (import_id);
CREATE TABLE prices (
  account_id INTEGER NOT NULL REFERENCES accounts ON DELETE CASCADE,
  isin TEXT NOT NULL,
  date TEXT NOT NULL,
  price TEXT NOT NULL,
  PRIMARY KEY (account_id, isin, date)
);
ALTER TABLE holdings ADD COLUMN cost INTEGER;
-- Balances told by banks, for the course of wealth over time
CREATE TABLE balance_history (
  account_id INTEGER NOT NULL REFERENCES accounts ON DELETE CASCADE,
  date TEXT NOT NULL,
  balance INTEGER NOT NULL,
  import_id INTEGER REFERENCES imports ON DELETE CASCADE,
  PRIMARY KEY (account_id, date)
);
INSERT INTO balance_history (account_id, date, balance, import_id)
  SELECT id, balance_at, balance, balance_import_id FROM accounts WHERE balance IS NOT NULL AND balance_at IS NOT NULL
