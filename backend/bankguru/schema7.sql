-- What the user knows about the term of a contract; bookings do not tell it.
ALTER TABLE contract_choices ADD COLUMN term_until TEXT;   -- the day a term ends; later ones follow from renews
ALTER TABLE contract_choices ADD COLUMN renews INTEGER;    -- by how many months, 1 = then monthly, 0 = it just ends
ALTER TABLE contract_choices ADD COLUMN notice INTEGER;    -- how long before the end it has to be cancelled
ALTER TABLE contract_choices ADD COLUMN notice_unit TEXT;  -- days | weeks | months
ALTER TABLE contract_choices ADD COLUMN cancelled TEXT;    -- the day it ends, because the user has cancelled it
ALTER TABLE contract_choices ADD COLUMN kept TEXT;         -- the end of the term that the user decided to go beyond
