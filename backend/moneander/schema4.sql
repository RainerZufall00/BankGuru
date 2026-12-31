-- Holidays, projects and plain tags. They belong to a space, like categories.
CREATE TABLE tags (
  id INTEGER PRIMARY KEY,
  space_id INTEGER NOT NULL REFERENCES spaces ON DELETE CASCADE,
  name TEXT NOT NULL COLLATE NOCASE,
  separate INTEGER NOT NULL DEFAULT 0, -- 1 = holiday or project: an entry of its own, outside the normal month
  start TEXT,                          -- YYYY-MM-DD; bookings from this time are suggested
  end TEXT,
  UNIQUE (space_id, name)
);
CREATE TABLE tagged (
  transaction_id INTEGER NOT NULL REFERENCES transactions ON DELETE CASCADE,
  tag_id INTEGER NOT NULL REFERENCES tags ON DELETE CASCADE,
  skipped INTEGER NOT NULL DEFAULT 0,  -- 1 = the user said it does not belong here; is not suggested again
  PRIMARY KEY (transaction_id, tag_id)
);
CREATE INDEX tagged_by_tag ON tagged (tag_id);
