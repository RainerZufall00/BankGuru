-- 1 = shared only because it was put on a holiday or got a tag there; ends together with that.
ALTER TABLE shares ADD COLUMN for_tag INTEGER NOT NULL DEFAULT 0;
