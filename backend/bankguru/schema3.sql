-- The list of providers now lives in the code, so that a new one needs no new table.
-- Foreign keys are off while migrations run (db.py), so dropping the old table leaves its children alone.
CREATE TABLE connections_new (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  provider TEXT NOT NULL,
  name TEXT NOT NULL,
  config TEXT NOT NULL DEFAULT '{}',
  secrets TEXT,
  state TEXT,
  auto INTEGER NOT NULL DEFAULT 0,
  needs_approval INTEGER,
  valid_until TEXT,
  last_sync TEXT,
  last_try TEXT,
  last_error TEXT,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO connections_new (id, user_id, provider, name, config, secrets, state, auto, needs_approval,
    valid_until, last_sync, last_try, last_error, created_at)
  SELECT id, user_id, provider, name, config, secrets, state, auto, needs_approval,
    valid_until, last_sync, last_try, last_error, created_at FROM connections;
DROP TABLE connections;
ALTER TABLE connections_new RENAME TO connections
