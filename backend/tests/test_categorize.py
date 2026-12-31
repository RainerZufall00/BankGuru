import json
import random
import time

import pytest

from moneander.categorize import engine, learner, merchants, rules
from moneander.categorize.text import clean_payee, normalize
from moneander.ingest import Booking, ingest


@pytest.mark.parametrize(
    "raw, purpose, shown",
    [
        ("REWE.Markt.GmbH//KOELN/DE", "", "REWE Markt GmbH"),
        ("PayPal Europe S.a.r.l. et Cie S.C.A", "1041/PP.6712.PP/. Etsy Ireland, Ihr Einkauf bei Etsy Ireland", "Etsy Ireland"),
        ("SumUp *Cafe Blau", "", "Cafe Blau"),
        ("Rewe (DE12 XXX 3456)", "", "Rewe"),
        ("STADTWERKE MUSTERSTADT", "", "Stadtwerke Musterstadt"),
        ("DKB", "", "DKB"),
    ],
)  # fmt: skip
def test_clean_payee(raw, purpose, shown):
    assert clean_payee(raw, purpose) == shown


@pytest.mark.parametrize(
    "payee, purpose, amount, key",
    [
        ("REWE Markt GmbH", "", -100, "groceries"),
        ("EDEKA.Nord", "", -100, "groceries"),
        ("dm-drogerie markt", "", -100, "drugstore"),
        ("Müller, Thomas", "Danke", -100, None),
        ("DB Vertrieb GmbH", "", -100, "transit"),
        ("Muster GmbH", "Lohn/Gehalt 12/2026", 350000, "salary"),
        ("Bundesagentur für Arbeit - Familienkasse", "KG123", 25000, "child_benefit"),
        ("Zalando SE", "Rückzahlung", 4000, "refund"),
        ("Zalando SE", "", 4000, "clothing"),
        ("Hausverwaltung Klein", "Miete", -100, "housing"),
        ("Anna Beispiel", "Miete Dezember", -100, "housing"),
        ("Anna Beispiel", "tk eni jet", -100, None),
        ("Trade Republic Bank GmbH", "", -100, "saving"),
        ("ARD ZDF Deutschlandradio Beitragsservice", "", -100, "telecom"),
        ("Unbekannt", "", -100, None),
    ],
)
def test_merchants(payee, purpose, amount, key):
    hit = merchants.lookup(payee, purpose, amount)
    assert (hit and hit[0]) == key


def test_merchant_list_is_consistent():
    from moneander.categorize.defaults import DEFAULTS

    out, incoming, _ = merchants._index()
    assert set(out.values()) | set(incoming.values()) <= {d[0] for d in DEFAULTS}
    assert all(name == normalize(name) for name in out | incoming)


def rule(conditions, actions, op="and", stage=None, rid=1):
    r = {"id": rid, "stage": stage, "conditions_op": op, "conditions": conditions, "actions": actions}
    rules.check(r)
    return r


TX = {
    "payee": "Rewe Markt", "imported_payee": "REWE MARKT 12", "notes": "Einkauf #essen", "amount": -5423,
    "date": "2026-12-05", "account": 1, "category": None,
}  # fmt: skip


@pytest.mark.parametrize(
    "cond, expected",
    [
        ({"field": "payee", "op": "is", "value": "rewe markt"}, True),
        ({"field": "payee", "op": "isNot", "value": "Rewe Markt"}, False),
        ({"field": "payee", "op": "oneOf", "value": ["Aldi", "REWE Markt"]}, True),
        ({"field": "imported_payee", "op": "contains", "value": "markt 1"}, True),
        ({"field": "imported_payee", "op": "doesNotContain", "value": "aldi"}, True),
        ({"field": "imported_payee", "op": "matches", "value": "^rewe.*\\d+$"}, True),
        ({"field": "notes", "op": "hasTags", "value": "#essen"}, True),
        ({"field": "notes", "op": "hasTags", "value": "#ess"}, False),
        ({"field": "notes", "op": "hasAnyTag", "value": "#x #essen"}, True),
        ({"field": "amount", "op": "is", "value": -5423}, True),
        ({"field": "amount", "op": "is", "value": 5423, "options": {"outflow": True}}, True),
        ({"field": "amount", "op": "gt", "value": 0, "options": {"inflow": True}}, False),
        ({"field": "amount", "op": "isapprox", "value": -5100}, True),
        ({"field": "amount", "op": "isapprox", "value": -5000}, False),
        ({"field": "amount", "op": "isbetween", "value": {"num1": -5000, "num2": -6000}}, True),
        ({"field": "date", "op": "is", "value": "2026-12"}, True),
        ({"field": "date", "op": "isapprox", "value": "2026-12-07"}, True),
        ({"field": "date", "op": "lt", "value": "2026-12-05"}, False),
        ({"field": "account", "op": "oneOf", "value": [2, 3]}, False),
        ({"field": "account", "op": "notOneOf", "value": [2, 3]}, True),
    ],
)
def test_conditions(cond, expected):
    assert rules.matches(rule([cond], [{"op": "set", "field": "category", "value": 1}]), TX) is expected


def test_specific_rule_wins():
    cat = lambda v: [{"op": "set", "field": "category", "value": v}]
    general = rule([{"field": "imported_payee", "op": "contains", "value": "rewe"}], cat(1), rid=9)
    exact = rule([{"field": "payee", "op": "is", "value": "Rewe Markt"}], cat(2), rid=1)
    assert rules.apply(rules.rank([exact, general]), TX)["category"] == 2
    last = rule([{"field": "imported_payee", "op": "contains", "value": "rewe"}], cat(3), stage="post", rid=2)
    assert rules.apply(rules.rank([last, exact, general]), TX)["category"] == 3


def test_split_that_does_not_add_up_is_skipped():
    r = rule(
        [{"field": "payee", "op": "contains", "value": "rewe"}],
        [{"op": "set-split-amount", "value": -1000, "options": {"method": "fixed-amount", "splitIndex": 1}}],
    )
    assert rules.apply([r], TX)["splits"] == []


def test_broken_rules_are_refused():
    ok = [{"op": "set", "field": "category", "value": 1}]
    for conditions, actions in (
        ([], ok),
        ([{"field": "payee", "op": "matches", "value": "("}], ok),
        ([{"field": "amount", "op": "is", "value": "12"}], ok),
        ([{"field": "date", "op": "is", "value": "gestern"}], ok),
        ([{"field": "payee", "op": "contains", "value": ""}], ok),
        ([{"field": "payee", "op": "contains", "value": "x"}], []),
        ([{"field": "payee", "op": "contains", "value": "x"}], [{"op": "delete-transaction"}]),
    ):
        with pytest.raises(rules.RuleError):
            rule(conditions, actions)


def test_transfer_between_own_accounts(conn, world):
    giro = world.account(world.anna_space, iban="DE02120300000000202051")
    save = world.account(world.anna_space, "Tagesgeld", "savings", iban="DE02500105170137075030")
    ingest(conn, giro, [Booking("2026-12-01", -20000, "Anna", "Sparen", "DE02500105170137075030")], "a")
    (t,) = world.txs(giro)
    assert t["flow"] == "transfer" and t["transfer_account_id"] == save and t["transfer_id"] is None
    # The other side comes later and without an account number.
    ingest(conn, save, [Booking("2026-12-02", 20000, "Anna", "Sparen")], "b")
    a, b = world.txs()
    assert (a["transfer_id"], b["transfer_id"]) == (b["id"], a["id"]) and b["flow"] == "transfer"


def test_same_amount_alone_is_no_transfer(conn, world):
    giro, card = world.account(world.anna_space), world.account(world.anna_space, "Visa", "card")
    ingest(conn, giro, [Booking("2026-12-01", -5000, "Ben", "Kino")], "a")
    ingest(conn, card, [Booking("2026-12-01", 5000, "Hotel", "Storno")], "b")
    assert {t["flow"] for t in world.txs()} == {"normal"}
    # A credit card bill is recognised by its text.
    ingest(conn, giro, [Booking("2026-12-10", -7000, "DKB", "Kreditkartenabrechnung")], "a")
    ingest(conn, card, [Booking("2026-12-10", 7000, "Ausgleich Kreditkarte gem. Abrechnung")], "b")
    assert [t["flow"] for t in world.txs() if abs(t["amount"]) == 7000] == ["transfer"] * 2


def test_partner_is_not_an_own_account(conn, world):
    """Anna's and Ben's private accounts share no space: money between them is real spending."""
    a = world.account(world.anna_space, iban="DE02120300000000202051")
    world.account(world.ben_space, iban="DE02500105170137075030")
    fam = world.account(world.family, "Family", iban="DE88100900001234567892")
    ingest(
        conn, a,
        [Booking("2026-12-01", -100, "Ben", "x", "DE02500105170137075030"),
         Booking("2026-12-01", -200, "Family", "x", "DE88100900001234567892")],
        "a",
    )  # fmt: skip
    first, second = world.txs(a)
    assert first["flow"] == "normal" and second["transfer_account_id"] == fam


def test_two_equal_coffees(conn, world):
    giro = world.account(world.anna_space)
    coffee = [Booking("2026-12-01", -350, "Cafe Blau"), Booking("2026-12-01", -350, "Cafe Blau")]
    assert len(ingest(conn, giro, coffee, "fints").new) == 2
    assert len(ingest(conn, giro, coffee, "fints").new) == 0
    assert len(ingest(conn, giro, coffee * 2, "fints").new) == 2
    # The same bookings from a CSV file, written differently.
    csv = [Booking("2026-12-01", -350, "CAFE BLAU//KOELN/DE", "VISA Debitkartenumsatz")] * 4
    assert len(ingest(conn, giro, csv, "csv").new) == 0


def test_possible_duplicate_is_flagged(conn, world):
    giro = world.account(world.anna_space)
    ingest(conn, giro, [Booking("2026-12-01", -1000, "Laden Eins")], "csv")
    result = ingest(conn, giro, [Booking("2026-12-01", -1000, "Geschaeft Zwei")], "fints")
    assert result.unsure == 1 and world.txs()[1]["dup_of"] == world.txs()[0]["id"]


def test_deleted_stays_deleted(conn, world):
    giro = world.account(world.anna_space)
    b = [Booking("2026-12-01", -1000, "X")]
    ingest(conn, giro, b, "fints")
    conn.execute("UPDATE transactions SET deleted = 1")
    assert ingest(conn, giro, b, "fints").new == [] and world.txs() == []


SHOPS = {
    "Sonstiges": ["Kiosk Yilmaz", "Trafik Eck", "Schreibwaren Lampe"],
    "Freizeit & Sport": ["Kletterwald Nord", "Bowlingcenter", "Tanzstudio Roth"],
    "Kinder": ["Kinderladen Pusteblume", "Bastelstube", "Krabbelgruppe Mond"],
}


def test_model_learns_and_stays_silent_when_unsure(conn, world):
    giro = world.account(world.anna_space)
    rnd = random.Random(1)
    for i in range(90):
        name = rnd.choice(list(SHOPS))
        b = Booking(f"2026-{i % 11 + 1:02}-{i % 28 + 1:02}", -rnd.randint(100, 9000), rnd.choice(SHOPS[name]), f"Beleg {i}")
        (new,) = ingest(conn, giro, [b], "csv").new
        conn.execute(
            "UPDATE transactions SET category_id = ?, cat_source = 'manual' WHERE id = ?",
            (world.category(world.anna_space, name), new),
        )
    ingest(
        conn, giro,
        [Booking("2026-12-01", -500, "TANZSTUDIO ROTH", "Kurs"), Booking("2026-12-02", -500, "Voellig Neu", "abc")],
        "csv",
    )  # fmt: skip
    known, unknown = world.txs(giro)[-2:]
    assert known["category"] == "Freizeit & Sport" and known["cat_source"] == "model"
    assert "Tanzstudio Roth" in known["cat_reason"]
    assert unknown["category"] is None


def test_what_was_taught_beats_the_merchant_list(conn, world):
    giro = world.account(world.anna_space)
    pets, food = world.category(world.anna_space, "Haustiere"), world.category(world.anna_space, "Lebensmittel")
    for i in range(20):
        a, b = ingest(
            conn, giro,
            [Booking(f"2026-10-{i + 1:02}", -100 - i, "Amazon", "Futter"), Booking(f"2026-10-{i + 1:02}", -900 - i, "Lidl", "Karte")],
            "csv",
        ).new  # fmt: skip
        conn.execute("UPDATE transactions SET category_id = ?, cat_source = 'manual' WHERE id = ?", (pets, a))
        conn.execute("UPDATE transactions SET category_id = ?, cat_source = 'manual' WHERE id = ?", (food, b))
    ingest(conn, giro, [Booking("2026-12-01", -500, "Amazon", "Futter")], "csv")
    assert world.txs(giro)[-1]["category"] == "Haustiere"


def test_no_model_from_too_little():
    assert learner.train([]) is None


def test_rule_with_missing_category_does_no_harm(conn, world):
    giro = world.account(world.anna_space)
    conn.execute(
        "INSERT INTO rules (space_id, conditions, actions) VALUES (?, ?, ?)",
        (
            world.anna_space,
            json.dumps([{"field": "payee", "op": "contains", "value": "rewe"}]),
            json.dumps([{"op": "set", "field": "category", "value": 99999}]),
        ),
    )
    ingest(conn, giro, [Booking("2026-12-01", -500, "Rewe")], "csv")
    assert world.txs()[0]["category"] == "Lebensmittel"
    assert engine.recategorize_open(conn, world.anna_space) == 0


def test_a_slow_pattern_does_not_stop_everything():
    cond = {"field": "payee", "op": "matches", "value": "(a+)+$"}
    start = time.monotonic()
    assert not any(rules._match(cond, {"payee": "a" * 40 + "!"}) for _ in range(1000))
    assert time.monotonic() - start < 2


NONSENSE = (None, True, 5, -1, 10**400, 1.5, float("nan"), float("inf"), "", "x", "#", "2026-13-01", "2026-W01-1",
            [], [1], ["x"], [None], [{"a": 1}], {}, {"a": 1}, {"num1": "a", "num2": 3}, {"num1": True, "num2": 3})  # fmt: skip


def test_nonsense_is_refused_or_harmless():
    """Whatever check() lets through must work everywhere afterwards."""
    fine = {"field": "payee", "op": "contains", "value": "rewe"}
    set_it = {"op": "set", "field": "category", "value": 1}
    fields = (*rules.FIELDS, "x", None, ["payee"], {})
    ops = (*sorted(set().union(*rules.OPS.values())), "x", None, ["is"], {})
    candidates = [([{"field": f, "op": o, "value": v}], [set_it]) for f in fields for o in ops for v in NONSENSE]
    candidates += [([fine | {"options": v}], [set_it]) for v in NONSENSE]
    for op in ("set", "append-notes", "prepend-notes", "set-split-amount", "x", None, {}):
        for v in NONSENSE:
            candidates += [([fine], [{"op": op, "field": f, "value": v}]) for f in ("category", "payee", "notes", v)]
            candidates.append(([fine], [set_it | {"options": v}]))
            for part in NONSENSE:
                for method in ("fixed-amount", "fixed-percent", "remainder", part):
                    options = {"method": method, "splitIndex": part}
                    candidates.append(([fine], [{"op": op, "field": "category", "value": v, "options": options}]))
    passed = 0
    for conditions, actions in candidates:
        try:
            r = rule(conditions, actions)
        except rules.RuleError:
            continue
        passed += 1
        done = rules.apply([r], TX)
        assert isinstance(done["payee"], str) and isinstance(done["notes"], str)
        assert all(isinstance(p["amount"], int) for p in done["splits"])
        assert isinstance(rules.describe(r, {}) + rules.effect(r, {}), str)
    assert 100 < passed < len(candidates) / 2


def test_transfers_are_found_by_their_amount(conn):
    """Without this index, the import of ten years takes half a minute instead of a second."""
    seen = []
    conn.set_trace_callback(seen.append)
    engine._counterpart(conn, {"id": 1, "amount": -5, "date": "2026-12-01"}, [1, 2])
    conn.set_trace_callback(None)
    plan = " ".join(r["detail"] for r in conn.execute("EXPLAIN QUERY PLAN " + seen[-1]))
    assert "tx_by_amount (account_id=? AND amount=?)" in plan
