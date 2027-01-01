-- The keys of default categories that were merged into this one besides its own, for the merchant list
ALTER TABLE categories ADD COLUMN also TEXT NOT NULL DEFAULT '';

-- Two categories that look alike, and the user said that they are not the same; a < b
CREATE TABLE kept_apart (
  a INTEGER NOT NULL REFERENCES categories ON DELETE CASCADE,
  b INTEGER NOT NULL REFERENCES categories ON DELETE CASCADE,
  PRIMARY KEY (a, b)
) WITHOUT ROWID;
