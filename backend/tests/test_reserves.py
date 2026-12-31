"""Reserves, the balance beside the month, yearly costs in monthly parts, and accounts shared with people."""

import pytest
from test_api import account, anna, ben, book, category, space  # noqa: F401

MONTHS = ("2026-08", "2026-09", "2026-10", "2026-11")


@pytest.fixture
def home(anna):  # noqa: F811
    """A normal month: 3000 in, 1000 out, so 2000 are left."""
    giro = account(anna, balance=500000)
    save = account(anna, name="Tagesgeld", kind="savings", balance=1000000)
    for month in (*MONTHS, "2026-12"):
        book(anna, giro, f"{month}-02", 3000, "Muster GmbH", category_id=category(anna, "Gehalt"))
        book(anna, giro, f"{month}-03", -1000, "Vermieter", category_id=category(anna, "Miete & Wohnen"))
    return anna, giro, save


def move(c, source, target, day, euros):
    """Both sides of a transfer; returns the one that leaves."""
    out = book(c, source, day, -euros, "Übertrag")["id"]
    into = book(c, target, day, euros, "Übertrag")["id"]
    c.ok("PATCH", f"/transactions/{out}", json={"transfer": True, "transfer_account_id": target})
    c.ok("PATCH", f"/transactions/{into}", json={"transfer": True, "transfer_account_id": source})
    return out


def month(c, name="2026-12"):
    return c.ok("GET", f"/overview?space={space(c)}&month={name}")


def test_reserves_do_not_break_the_month(home):
    c, giro, save = home
    big = move(c, giro, save, "2026-12-10", 8000)
    o = month(c)
    assert (o["earned"], o["spent"], o["saved"], o["left"]) == (300000, 100000, 0, 200000)
    assert {x["amount"] for x in o["shifted"]} == {-800000}
    assert c.ok("GET", f"/transactions/{big}")["reserves"] is True
    # Said by hand, it counts as saved in this month, and back again.
    assert c.ok("PATCH", f"/transactions/{big}", json={"reserves": False})["reserves"] is False
    o = month(c)
    assert o["saved"] == 800000 and o["shifted"] == [] and o["left"] >= 0
    c.ok("PATCH", f"/transactions/{big}", json={"reserves": True})
    assert month(c)["saved"] == 0


def test_a_normal_savings_plan_counts(home):
    c, giro, save = home
    small = move(c, giro, save, "2026-12-10", 500)
    o = month(c)
    assert (o["saved"], o["left"], o["shifted"]) == (50000, 150000, [])
    assert c.ok("GET", f"/transactions/{small}")["reserves"] is False


def test_saving_more_than_is_left(home):
    c, giro, save = home
    move(c, giro, save, "2026-12-10", 1900)
    move(c, giro, save, "2026-12-11", 300)
    o = month(c)
    assert (o["saved"], o["left"], o["from_balance"]) == (220000, 0, 20000)
    # Beside the balance, this month took something away.
    assert o["history"][-1]["left"] == -20000 == o["balance"] - o["balance_before"]


def test_money_from_the_savings_covers_what_is_missing(home):
    c, giro, save = home
    book(c, giro, "2026-12-15", -4000, "Autohaus", category_id=category(c, "Auto & Tanken"))
    move(c, save, giro, "2026-12-14", 2500)
    o = month(c)
    assert o["earned"] == 300000 and o["spent"] == 500000
    assert o["from_savings"] == 200000 and o["returned"] == 50000 and o["from_balance"] == 0


def test_balance_and_what_was_left(home):
    c, _, _ = home
    o = month(c)
    # Only accounts for everyday money, the savings account is not in it.
    assert o["balance"] - o["balance_before"] == 200000
    assert [h["month"] for h in o["history"]][-5:] == [*MONTHS, "2026-12"]
    assert all(h["left"] == 200000 and h["saved"] == 0 for h in o["history"][-5:])
    assert o["history"][-1]["balance"] == o["balance"]


def test_yearly_costs_in_monthly_parts(home):
    c, giro, _ = home
    insurance = category(c, "Versicherungen")
    paid = book(c, giro, "2026-10-06", -600.05, "Kfz Direkt", category_id=insurance)["id"]
    c.ok("PUT", f"/contracts/{paid}", json={"name": "Auto", "months": 12, "hidden": False})
    (contract,) = [x for x in c.ok("GET", "/contracts") if x["name"] == "Auto"]
    assert contract["spread"] is None and contract["months"] == 12  # not asked yet
    before = {m: month(c, m) for m in ("2026-09", "2026-10", "2026-11")}
    assert before["2026-10"]["spent"] == 160005 and before["2026-11"]["spent"] == 100000

    c.ok("POST", "/contracts/spread", json={"ids": [contract["id"]], "spread": True})
    assert [x["spread"] for x in c.ok("GET", "/contracts") if x["name"] == "Auto"] == [True]
    assert c.ok("GET", f"/transactions/{paid}")["spread"] == 12
    after = {m: month(c, m) for m in before}
    assert after["2026-09"]["spent"] == 100000
    assert all(abs(after[m]["spent"] - 105000) <= 1 for m in ("2026-10", "2026-11"))
    # The balance keeps to what was really paid.
    assert all(after[m]["balance"] == before[m]["balance"] for m in before)
    (part,) = c.ok("GET", f"/overview/group?space={space(c)}&month=2026-11&side=expense&name=Versicherungen")
    assert part["id"] == paid and abs(part["shown_amount"] + 5000) <= 1 and part["amount"] == -60005

    # Renaming does not forget it, switching it off does.
    c.ok("PUT", f"/contracts/{paid}", json={"name": "Auto neu", "months": 12, "hidden": False})
    assert c.ok("GET", f"/transactions/{paid}")["spread"] == 12
    c.ok("POST", "/contracts/spread", json={"ids": [contract["id"]], "spread": False})
    assert month(c, "2026-10")["spent"] == 160005


def test_who_sees_an_account(home, ben):  # noqa: F811
    c, giro, _ = home
    users = {u["username"]: u["id"] for u in c.ok("GET", "/users")}
    rent = book(c, giro, "2026-12-04", -20, "Bäcker Klein")["id"]
    c.ok("PATCH", f"/transactions/{rent}", json={"category_id": category(c, "Lebensmittel")})
    c.ok("POST", f"/transactions/{rent}/always")
    assert ben.ok("GET", "/accounts") == []
    before = month(c)["spent"]
    body = {"name": "Giro", "kind": "giro", "space_id": space(c), "people": [users["Ben"]], "space_name": "Anna und Ben"}
    c.ok("PUT", f"/accounts/{giro}", json=body)

    (seen,) = ben.ok("GET", "/accounts")
    (own,) = [a for a in c.ok("GET", "/accounts") if a["id"] == giro]
    assert (seen["id"], seen["balance"], seen["space"]) == (giro, own["balance"], "Anna und Ben")
    shared = seen["space_id"]
    theirs, mine = (x.ok("GET", f"/overview?space={shared}&month=2026-12") for x in (ben, c))
    assert theirs == mine and theirs["spent"] == before
    # The rule went along, so a new booking is sorted the same way, whoever enters it.
    new = book(ben, giro, "2026-12-05", -3, "Bäcker Klein")["id"]
    assert ben.ok("GET", f"/transactions/{new}")["category"] == "Lebensmittel"

    # A second account for the same people goes to the same place.
    second = c.ok("POST", "/accounts", json=body | {"name": "Haushalt"})["id"]
    assert {a["id"]: a["space_id"] for a in ben.ok("GET", "/accounts")} == {giro: shared, second: shared}
    # And back: Ben no longer sees it.
    c.ok("PUT", f"/accounts/{giro}", json=body | {"people": []})
    assert [a["id"] for a in ben.ok("GET", "/accounts")] == [second]
    ben.fails("GET", f"/transactions/{new}", 404)


def test_sharing_with_nobody_known(home):
    c, giro, _ = home
    body = {"name": "Giro", "kind": "giro", "space_id": space(c), "people": [999]}
    c.fails("PUT", f"/accounts/{giro}", 400, json=body)
    assert len(c.ok("GET", "/me")["spaces"]) == 1
