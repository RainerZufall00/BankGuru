-- Money put aside or handed to another space. 1 = reserves that only changed the account, 0 = saved
-- from this month's money, NULL = decided by its size.
ALTER TABLE transactions ADD COLUMN shifted INTEGER;
-- Over how many months the statistics spread a payment, for example 12 for a yearly insurance.
ALTER TABLE transactions ADD COLUMN spread INTEGER;
-- The same as a decision about the contract, so that it holds for its next payment, too. NULL = not asked yet
ALTER TABLE contract_choices ADD COLUMN spread INTEGER;
-- More ways money comes in; before, most of it ended up as "Sonstige Einnahmen".
INSERT INTO categories (space_id, key, name, kind, sort)
  SELECT s.id, n.key, n.name, 'income', 4 FROM spaces s JOIN (
    SELECT 'side_income' AS key, 'Nebeneinkünfte' AS name
    UNION ALL SELECT 'pension', 'Rente & Sozialleistungen'
    UNION ALL SELECT 'tax_refund', 'Steuererstattung'
    UNION ALL SELECT 'rental_income', 'Mieteinnahmen'
    UNION ALL SELECT 'sales', 'Verkäufe'
    UNION ALL SELECT 'money_gifts', 'Geldgeschenke'
    UNION ALL SELECT 'friends', 'Von Familie & Freunden') n
  WHERE NOT EXISTS (SELECT 1 FROM categories c WHERE c.space_id = s.id AND c.kind = 'income' AND c.name = n.name COLLATE NOCASE);
