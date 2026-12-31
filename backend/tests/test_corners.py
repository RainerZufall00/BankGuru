"""What rarely happens and must still come out right."""

import json
from datetime import date, timedelta

import pytest
from test_api import Client, account, anna, ben, book, category, space, upload  # noqa: F401
from test_shares import MONTH, family

from moneander.ingest import set_balance

TODAY = date.today()


def commit(c, data: str, **target):
    p = c.ok("POST", "/import/file", files={"file": ("a.csv", data.encode())})
    target = {"index": 0} | target
    return c.ok("POST", "/import/file/commit", json={"token": p["token"], "targets": [target]})["import_id"]


def test_very_long_numbers_can_be_searched(anna):  # noqa: F811
    book(anna, account(anna), TODAY, -5, "Rewe", notes="Ref 100200300400500600700800")
    assert anna.ok("GET", "/transactions?q=100200300400500600700800")["total"] == 1


def test_all_bookings_can_be_loaded(anna):  # noqa: F811
    anna.ok("GET", "/transactions?limit=1000")
    anna.fails("GET", "/transactions?limit=1001", 422)


@pytest.mark.parametrize("value", ["²", "0", "-1", "1.0", "", "x"])
def test_unknown_space(anna, value):  # noqa: F811
    anna.fails("GET", "/overview", 404, params={"space": value})


@pytest.mark.parametrize(("start", "end"), [("2026-07-01", "9999-12-31"), ("0001-01-01", "2026-12-31")])
def test_impossible_days_are_refused(anna, start, end):  # noqa: F811
    trip = {"space_id": space(anna), "name": "Italien", "separate": True, "start": start, "end": end}
    anna.fails("POST", "/tags", 422, json=trip)
    far = max(start, end) if end == "9999-12-31" else start
    body = {"account_id": account(anna), "date": far, "amount": -100, "payee": "x"}
    anna.fails("POST", "/transactions", 422, json=body)


def test_the_last_possible_day_breaks_nothing(anna):  # noqa: F811
    t = book(anna, account(anna), "2100-12-31", -5, "Rewe")["id"]
    anna.ok("PUT", f"/contracts/{t}", json={"months": 12})
    trip = {
        "space_id": space(anna),
        "name": "Italien",
        "separate": True,
        "start": "1900-01-01",
        "end": "2100-12-31",
    }
    anna.ok("GET", f"/tags/{anna.ok('POST', '/tags', json=trip)['id']}")
    assert anna.ok("GET", "/contracts")[0]["next"] == "2101-12-31"
    anna.ok("GET", "/overview")


def test_income_and_expense_with_the_same_name(anna):  # noqa: F811
    acc = account(anna)
    for kind, euros in (("expense", -10), ("income", -7)):
        c = anna.ok("POST", "/categories", json={"space_id": space(anna), "name": "Verein", "kind": kind})["id"]
        book(anna, acc, TODAY, euros, "x", category_id=c)
    found = anna.ok("GET", "/overview")
    assert found["spent"] == 1700 and [(g["name"], g["amount"]) for g in found["expense"]] == [("Verein", 1700)]
    behind = anna.ok("GET", f"/overview/group?month={MONTH}&side=expense&name=Verein")
    assert sum(t["shown_amount"] for t in behind) == -1700


def test_deleting_a_category_opens_split_bookings(anna):  # noqa: F811
    club = anna.ok("POST", "/categories", json={"space_id": space(anna), "name": "Verein", "kind": "expense"})[
        "id"
    ]
    t = book(anna, account(anna), TODAY, -10, "x")["id"]
    parts = [
        {"category_id": club, "amount": -400},
        {"category_id": category(anna, "Lebensmittel"), "amount": -600},
    ]
    anna.ok("PATCH", f"/transactions/{t}", json={"splits": parts})
    anna.ok("DELETE", f"/categories/{club}")
    found = anna.ok("GET", f"/transactions/{t}")
    assert found["open"] and found["splits"] == [] and anna.ok("GET", "/overview")["review_count"] == 1


def test_a_deleted_rule_no_longer_teaches(anna):  # noqa: F811
    acc = account(anna)
    pets = category(anna, "Haustiere")
    for n in range(20):  # enough for the model to speak up
        book(anna, acc, TODAY - timedelta(days=n), -5, "Quarzhandel Nord")
        book(anna, acc, TODAY - timedelta(days=n), -5, f"Tierladen {n % 4 * 'x'}", category_id=pets)
    rule = {
        "space_id": space(anna),
        "conditions": [{"field": "payee", "op": "contains", "value": "quarz"}],
        "actions": [{"op": "set", "field": "category", "value": category(anna, "Lebensmittel")}],
    }
    made = anna.ok("POST", "/rules", json=rule)
    assert made["changed"] == 20
    assert anna.ok("PATCH", f"/rules/{made['id']}", json={"enabled": False})["changed"] == 20
    assert anna.ok("PATCH", f"/rules/{made['id']}", json={"enabled": True})["changed"] == 20
    other = rule | {"actions": [{"op": "set", "field": "category", "value": pets}]}
    assert anna.ok("PUT", f"/rules/{made['id']}", json=other)["changed"] == 20
    assert anna.ok("DELETE", f"/rules/{made['id']}")["changed"] == 20
    assert {t["category"] for t in anna.ok("GET", "/transactions?q=quarz")["items"]} == {None}


def test_undo_frees_the_other_side_of_a_transfer(anna):  # noqa: F811
    head = "date,amount,payee,purpose\n"
    commit(anna, f"{head}{TODAY},-200,Ich,Umbuchung Tagesgeld\n", action="link", account_id=account(anna))
    second = commit(
        anna, f"{head}{TODAY},200,Ich,Umbuchung\n",
        action="create", space_id=space(anna), name="Tagesgeld", kind="savings",
    )  # fmt: skip
    assert {t["flow"] for t in anna.ok("GET", "/transactions")["items"]} == {"transfer"}
    anna.ok("DELETE", f"/imports/{second}")
    [left] = anna.ok("GET", "/transactions")["items"]
    assert left["flow"] == "normal" and left["open"] and anna.ok("GET", "/overview")["spent"] == 20000


def test_undo_brings_the_older_balance_back(anna, conn):  # noqa: F811
    acc = account(anna)
    set_balance(conn, acc, 5000, str(TODAY - timedelta(days=5)))
    done = commit(
        anna,
        f"IBAN;DE02120300000000202051;\nKontostand vom {TODAY:%d.%m.%Y}:;99,00 €;\n\nBuchungsdatum;Status;"
        "Zahlungspflichtige*r;Zahlungsempfänger*in;Verwendungszweck;Umsatztyp;IBAN;Betrag (€)\n"
        f"{TODAY:%d.%m.%y};Gebucht;x;y;z;Ausgang;;-1,00\n",
        action="link", account_id=acc,
    )  # fmt: skip
    assert anna.ok("GET", "/accounts")[0]["balance"] == 9900
    anna.ok("DELETE", f"/imports/{done}")
    assert anna.ok("GET", "/accounts")[0]["balance"] == 5000


def test_undo_keeps_a_category_that_a_rule_needs(anna):  # noqa: F811
    data = f"date,amount,payee,category\n{TODAY},-5,Laden,Imkerei\n"
    p = anna.ok("POST", "/import/file", files={"file": ("a.csv", data.encode())})
    target = {"index": 0, "action": "link", "account_id": account(anna)}
    body = {"token": p["token"], "targets": [target], "categories": True}
    done = anna.ok("POST", "/import/file/commit", json=body)["import_id"]
    rule = {
        "space_id": space(anna),
        "conditions": [{"field": "payee", "op": "contains", "value": "honig"}],
        "actions": [{"op": "set", "field": "category", "value": category(anna, "Imkerei")}],
    }
    anna.ok("POST", "/rules", json=rule)
    anna.ok("DELETE", f"/imports/{done}")
    assert anna.ok("GET", "/rules")[0]["result"] == "Imkerei"


def test_only_the_latest_uploads_are_kept(anna):  # noqa: F811
    data = f"date,amount,payee\n{TODAY},-5,Laden\n".encode()
    tokens = [anna.ok("POST", "/import/file", files={"file": ("a.csv", data)})["token"] for _ in range(6)]
    target = {"index": 0, "action": "link", "account_id": account(anna)}
    assert "nicht mehr da" in anna.fails(
        "POST", "/import/file/commit", json={"token": tokens[0], "targets": [target]}
    )
    anna.ok("POST", "/import/file/commit", json={"token": tokens[1], "targets": [target]})


def test_names_of_private_accounts_stay_private(anna, ben):  # noqa: F811
    fam = family(anna, ben)
    shared, private = account(anna, name="Haushalt", space_id=fam), account(anna, name="Geheimdepot")
    t = book(anna, shared, TODAY, -100, "Anna")["id"]
    anna.ok("PATCH", f"/transactions/{t}", json={"transfer": True, "transfer_account_id": private})
    assert anna.ok("GET", f"/transactions/{t}")["transfer_account"] == "Geheimdepot"
    seen = ben.ok("GET", f"/transactions/{t}")
    assert seen["flow"] == "transfer" and "Geheim" not in json.dumps(seen)


def test_nobody_is_left_without_a_space(anna, ben):  # noqa: F811
    me = ben.ok("GET", "/me")
    fam = family(anna, ben)
    ben.ok("DELETE", f"/spaces/{me['spaces'][0]['id']}")
    anna.ok("PUT", f"/spaces/{fam}", json={"name": "Family", "members": []})
    [own] = ben.ok("GET", "/me")["spaces"]
    assert own["id"] != fam and not own["shared"] and category(ben, "Lebensmittel", own["id"])
