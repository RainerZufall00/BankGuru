"""Uses a real export, made with the official Actual package (see fixtures/make_actual_export.cjs)."""

import io
import json
import sqlite3
import sys
import zipfile
from pathlib import Path

import pytest

from moneander.categorize import engine, rules
from moneander.importers import actual
from moneander.ingest import Booking, ingest

EXPORT = (Path(__file__).parent / "fixtures/actual-export.zip").read_bytes()


def new_import(conn, user):
    return conn.execute("INSERT INTO imports (user_id, source) VALUES (?, 'actual')", (user,)).lastrowid


def import_all(conn, world, cutoff=None, **changes):
    p = actual.preview(EXPORT)
    accounts = [
        {"id": a["id"], "action": "create", "space_id": world.anna_space, "name": a["name"], "kind": a["kind"]}
        | changes.get(a["name"], {})
        for a in p["accounts"]
    ]
    import_id = new_import(conn, world.anna)
    summary = actual.run(conn, EXPORT, import_id, accounts, cutoff, {r["id"] for r in p["rules"]})
    ids = {r["name"]: r["id"] for r in conn.execute("SELECT * FROM accounts")}
    return summary, ids, import_id


def test_preview():
    p = actual.preview(EXPORT)
    kinds = {a["name"]: (a["kind"], a["offbudget"], a["balance"]) for a in p["accounts"]}
    # Balances as printed by Actual itself when the export was made.
    assert kinds == {
        "DKB Giro": ("giro", False, 189269),
        "Tagesgeld": ("savings", False, 520000),
        "Trade Republic": ("depot", True, 265000),
    }
    assert p["schedules"] == 1 and p["splits"] == 1 and p["broken_splits"] == 0
    assert len(p["rules"]) == 6
    assert {r["reason"] for r in p["refused_rules"]} == {
        "Formeln und Vorlagen unterstützt Moneander nicht.",
        "Budget-Konten unterscheidet Moneander nicht.",
    }
    texts = {r["text"]: r["result"] for r in p["rules"]}
    assert texts["Empfänger ist „Rewe Markt“"] == "Lebensmittel"
    assert "Konto ist „DKB Giro“ und Betrag zwischen -985,00 € und -975,00 €" in texts


def test_import_matches_actual(conn, world):
    summary, ids, _ = import_all(conn, world)
    assert summary["rules"] == 6
    assert all(b["actual"] == b["moneander"] for b in summary["balances"])
    assert {b["name"]: b["moneander"] for b in summary["balances"]}["DKB Giro"] == 189269

    giro = {(t["date"], t["amount"]): t for t in world.txs(ids["DKB Giro"])}
    # Merged payee and redirected category are followed.
    assert giro["2026-10-12", -4210]["payee"] == "Rewe Markt"
    assert giro["2026-10-12", -4210]["category"] == "Lebensmittel"
    # Not decided in Actual, so it is up for review here, not silently guessed.
    assert giro["2026-10-21", -1999]["category"] is None
    assert giro["2026-12-28", 100000]["flow"] == "opening"
    saving = giro["2026-10-03", -20000]
    assert saving["flow"] == "transfer" and saving["transfer_account_id"] == ids["Tagesgeld"]
    # Categorised in Actual although it is a transfer to an off-budget depot: stays an expense.
    depot = giro["2026-10-04", -15000]
    assert depot["flow"] == "normal" and depot["category"] == "Tanken"  # "Freizeit" was merged into it
    split = conn.execute(
        """SELECT c.name, s.amount, s.note FROM splits s JOIN categories c ON c.id = s.category_id
           WHERE transaction_id = ?""",
        (giro["2026-11-07", -10000]["id"],),
    ).fetchall()
    assert [tuple(s) for s in split] == [("Lebensmittel", -7000, "Essen"), ("Hund", -3000, "Futter")]


def test_rules_work_for_new_bank_bookings(conn, world):
    _, ids, _ = import_all(conn, world)
    ingest(
        conn,
        ids["DKB Giro"],
        [
            Booking("2026-12-01", -98000, "Hausverwaltung Klein GmbH", "Miete Dezember"),
            Booking("2026-12-02", -3310, "REWE SAGT DANKE 4711", "Kartenzahlung"),
            Booking("2026-12-03", -5000, "ARAL Station 99"),
            Booking("2026-12-04", -10001, "Kaufhaus", "Einkauf"),
        ],
        "fints",
    )
    new = {t["date"]: t for t in world.txs(ids["DKB Giro"]) if t["source"] == "fints"}
    assert new["2026-12-01"]["category"] == "Miete & Wohnen"
    assert new["2026-12-02"]["payee"] == "Rewe Markt" and new["2026-12-02"]["category"] == "Lebensmittel"
    assert new["2026-12-02"]["cat_reason"] == "Regel: Empfänger ist „Rewe Markt“"
    assert new["2026-12-03"]["category"] == "Tanken" and new["2026-12-03"]["notes"].endswith("#auto")
    parts = conn.execute(
        "SELECT amount FROM splits WHERE transaction_id = ? ORDER BY id", (new["2026-12-04"]["id"],)
    ).fetchall()
    assert [p[0] for p in parts] == [-3000, -7001]
    # Doing it again changes nothing, in particular no second "#auto".
    engine.recategorize_open(conn, world.anna_space)
    again = {t["date"]: t for t in world.txs(ids["DKB Giro"]) if t["source"] == "fints"}
    assert again["2026-12-03"]["notes"] == new["2026-12-03"]["notes"]


def test_bank_overlap_is_not_doubled(conn, world):
    _, ids, _ = import_all(conn, world)
    before = len(world.txs(ids["DKB Giro"]))
    bank = [
        Booking("2026-11-02", -98000, "Hausverwaltung Klein", "Miete November"),
        Booking("2026-11-09", -10000, "KAUFHAUS SAGT DANKE", "Karte"),  # two days later than in Actual
        Booking("2026-11-10", -10000, "Ganz Anderer Laden", "Karte"),
    ]
    first = ingest(conn, ids["DKB Giro"], bank, "fints")
    assert (len(first.new), first.known) == (1, 2)
    second = ingest(conn, ids["DKB Giro"], bank, "fints")
    assert (len(second.new), second.known) == (0, 3)
    assert len(world.txs(ids["DKB Giro"])) == before + 1


def test_cutoff(conn, world):
    summary, _, _ = import_all(conn, world, cutoff="2026-10-31")
    assert summary["skipped_after_cutoff"] == 2
    assert all(b["actual"] == b["moneander"] for b in summary["balances"])
    assert conn.execute("SELECT sync_from FROM accounts WHERE name = 'DKB Giro'").fetchone()[0] == "2026-10-24"


def test_import_into_existing_account(conn, world):
    """Bank first, Actual later: bookings are joined and take over the category."""
    giro = world.account(world.anna_space)
    ingest(conn, giro, [Booking("2026-10-20", -2599, "FRESSNAPF FIL 12", "Karte")], "fints")
    assert world.txs(giro)[0]["category"] == "Haustiere"
    link = {"DKB Giro": {"action": "link", "account_id": giro}}
    import_all(conn, world, **link)
    match = [t for t in world.txs(giro) if t["amount"] == -2599]
    assert len(match) == 1 and match[0]["category"] == "Hund"
    count = len(world.txs(giro))
    import_all(conn, world, **link)  # once more by mistake
    assert len(world.txs(giro)) == count


def test_joining_an_account_respects_what_was_decided(conn, world):
    """The transfer to the savings account was already there and sorted by hand."""
    _, ids, _ = import_all(conn, world)
    t = next(t for t in world.txs(ids["DKB Giro"]) if t["flow"] == "transfer")
    giro = world.account(world.anna_space, "Bank")
    ingest(conn, giro, [Booking(t["date"], t["amount"], t["raw_payee"] or t["payee"], t["purpose"])], "fints")
    food = world.category(world.anna_space, "Lebensmittel")
    conn.execute("UPDATE transactions SET category_id = ?, cat_source = 'manual' WHERE account_id = ?", (food, giro))
    import_all(conn, world, **{"DKB Giro": {"action": "link", "account_id": giro}})
    [same] = [x for x in world.txs(giro) if (x["date"], x["amount"]) == (t["date"], t["amount"])]
    assert (same["flow"], same["category"]) == ("normal", "Lebensmittel")
    assert not [x for x in world.txs() if x["flow"] == "transfer" and x["category_id"]]


def test_same_category_name_in_two_groups(conn, world, monkeypatch, tmp_path):
    with zipfile.ZipFile(io.BytesIO(EXPORT)) as z:
        content = {i.filename: z.read(i) for i in z.infolist()}
    path = tmp_path / "db.sqlite"
    path.write_bytes(content["db.sqlite"])
    with sqlite3.connect(path) as db:
        living = "SELECT id FROM categories WHERE tombstone = 0 AND is_income = 0 LIMIT 3"
        db.execute(f"UPDATE categories SET name = 'Extras' WHERE id IN ({living})")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in (content | {"db.sqlite": path.read_bytes()}).items():
            z.writestr(name, data)
    monkeypatch.setattr(sys.modules[__name__], "EXPORT", out.getvalue())
    summary, _, _ = import_all(conn, world)
    assert all(b["actual"] == b["moneander"] for b in summary["balances"])
    assert conn.execute("SELECT count(*) FROM categories WHERE name = 'Extras'").fetchone()[0] == 1


def test_two_spaces(conn, world):
    import_all(conn, world, Tagesgeld={"space_id": world.family})
    spaces = {r["name"]: r["space_id"] for r in conn.execute("SELECT * FROM accounts")}
    assert spaces["Tagesgeld"] == world.family
    # The rule on "DKB Giro" cannot work in Family and is only placed in the private space.
    count = dict(conn.execute("SELECT space_id, count(*) FROM rules GROUP BY 1").fetchall())
    assert count == {world.anna_space: 6, world.family: 5}
    for row in conn.execute("SELECT * FROM rules"):
        rules.check(engine.rule_dict(row))


@pytest.mark.parametrize("data", [b"", b"PK\x03\x04kaputt", b"hallo"])
def test_wrong_files(data):
    with pytest.raises(actual.ActualError):
        actual.preview(data)


def test_garbage_rule_is_reported_not_fatal():
    class Fake:
        payee_map, transfer_payees = {}, set()

    with pytest.raises((rules.RuleError, KeyError, TypeError)):
        actual._convert_rule(Fake(), {"id": "x", "conditions": json.dumps([{}]), "actions": "[]"})
