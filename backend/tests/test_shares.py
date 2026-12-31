"""Limits, contracts over the API and single bookings shared with the family."""

from datetime import date

from test_api import account, anna, ben, book, category, client, space  # noqa: F401

from moneander.stats import FROM_OTHER, OPEN, TO_OTHER

TODAY = str(date.today())
MONTH = TODAY[:7]


def family(anna, ben):  # noqa: F811
    return anna.ok("POST", "/spaces", json={"name": "Family", "members": [ben.ok("GET", "/me")["id"]]})["id"]


def of(c, space_id, side="expense"):
    return {g["name"]: g["amount"] for g in c.ok("GET", f"/overview?space={space_id}&month={MONTH}")[side]}


def shared_booking(anna, ben):  # noqa: F811
    fam = family(anna, ben)
    tx = book(anna, account(anna), TODAY, -50, "REWE Markt", notes="geheime Notiz")["id"]
    anna.ok(
        "PUT",
        f"/transactions/{tx}/share",
        json={"space_id": fam, "category_id": category(anna, "Haushalt & Möbel", fam)},
    )
    return fam, tx


def test_shared_booking_counts_once(anna, ben):  # noqa: F811
    fam, tx = shared_booking(anna, ben)
    assert of(anna, space(anna)) == {TO_OTHER: 5000}
    assert of(anna, fam) == of(ben, fam) == {"Haushalt & Möbel": 5000}
    assert of(ben, fam, "income") == {FROM_OTHER: 5000}
    assert of(anna, "all") == {"Lebensmittel": 5000} and of(anna, "all", "income") == {}
    assert of(ben, "all") == {"Haushalt & Möbel": 5000}
    [g] = ben.ok("GET", f"/overview/group?space={fam}&month={MONTH}&side=expense&name=Haushalt %26 Möbel")
    assert (g["id"], g["shown_amount"]) == (tx, -5000)
    anna.ok("DELETE", f"/transactions/{tx}/share")
    assert of(anna, space(anna)) == {"Lebensmittel": 5000} and of(ben, fam) == {}


def test_others_see_only_what_was_shared(anna, ben):  # noqa: F811
    fam, tx = shared_booking(anna, ben)
    found = ben.ok("GET", f"/transactions?space={fam}")
    [t] = found["items"]
    assert (found["total"], found["sum"], t["payee"], t["category"]) == (
        1,
        -5000,
        "REWE Markt",
        "Haushalt & Möbel",
    )
    assert t["shared"] == {"by": "Anna", "mine": False}
    assert "geheim" not in str(found) and t["account_id"] is None and t["counter_iban"] is None
    # The private note cannot be guessed by searching either.
    assert ben.ok("GET", "/transactions?q=geheime")["total"] == 0
    assert anna.ok("GET", "/transactions?q=geheime")["total"] == 1
    assert ben.ok("GET", "/transactions?q=rewe")["total"] == 1
    acc = anna.ok("GET", "/accounts")[0]["id"]
    assert ben.ok("GET", f"/transactions?account={acc}")["total"] == 0
    single = ben.ok("GET", f"/transactions/{tx}")
    assert "geheim" not in str(single) and single["shared"]["by"] == "Anna"
    ben.fails("PATCH", f"/transactions/{tx}", 404, json={"notes": "x"})
    ben.fails("DELETE", f"/transactions/{tx}/share", 404)
    # The owner sees it once in the whole view, with all details.
    [t] = anna.ok("GET", "/transactions")["items"]
    assert t["notes"] == "geheime Notiz" and t["share"]["space"] == "Family" and t["shared"] is None
    assert anna.ok("GET", f"/transactions?space={fam}")["items"][0]["shared"]["mine"]


def test_sharing_needs_the_right_places(anna, ben):  # noqa: F811
    fam, tx = shared_booking(anna, ben)
    own = category(anna, "Lebensmittel", space(anna))
    anna.fails("PUT", f"/transactions/{tx}/share", json={"space_id": fam, "category_id": own})
    anna.fails("PUT", f"/transactions/{tx}/share", json={"space_id": space(anna), "category_id": own})
    bens = category(ben, "Lebensmittel", space(ben))
    anna.fails("PUT", f"/transactions/{tx}/share", 404, json={"space_id": space(ben), "category_id": bens})
    # Members of the family may sort it, into the family's categories.
    ben.ok("PATCH", f"/shares/{tx}", json={"category_id": category(ben, "Lebensmittel", fam)})
    ben.fails("PATCH", f"/shares/{tx}", json={"category_id": bens})
    assert of(anna, fam) == {"Lebensmittel": 5000}
    # Without its category it is open, as a transfer it is no longer shared.
    ben.ok("DELETE", f"/categories/{category(ben, 'Lebensmittel', fam)}")
    assert of(ben, fam) == {OPEN: 5000}
    anna.ok("PATCH", f"/transactions/{tx}", json={"transfer": True})
    assert of(ben, fam) == {} and ben.ok("GET", f"/transactions?space={fam}")["total"] == 0


def test_someone_who_left_sees_nothing(anna, ben):  # noqa: F811
    fam, tx = shared_booking(anna, ben)
    anna.ok("PUT", f"/spaces/{fam}", json={"name": "Family", "members": []})
    assert ben.ok("GET", "/transactions")["total"] == 0
    ben.fails("PATCH", f"/shares/{tx}", 404, json={"category_id": 1})


def test_moving_the_account_ends_sharing(anna, ben):  # noqa: F811
    fam, _ = shared_booking(anna, ben)
    a = anna.ok("GET", "/accounts")[0]
    anna.ok("PUT", f"/accounts/{a['id']}", json={"name": "Giro", "kind": "giro", "space_id": fam})
    [t] = ben.ok("GET", "/transactions")["items"]
    assert t["share"] is None and of(ben, fam) == {"Lebensmittel": 5000}


def test_limits(anna, ben):  # noqa: F811
    fam, _ = shared_booking(anna, ben)
    home = category(anna, "Haushalt & Möbel", fam)
    ben.ok("PUT", "/limits", json={"space_id": fam, "category_id": home, "amount": 4000})
    ben.ok("PUT", "/limits", json={"space_id": fam, "amount": 20000})
    food = category(anna, "Lebensmittel", space(anna))
    anna.ok("PUT", "/limits", json={"space_id": space(anna), "category_id": food, "amount": 30000})
    limits = anna.ok("GET", "/overview")["limits"]
    # Shared bookings use up the family's limit, not the private one.
    assert [(x["name"], x["limit"], x["spent"]) for x in limits] == [
        (None, 20000, 5000), ("Haushalt & Möbel", 4000, 5000), ("Lebensmittel", 30000, 0),
    ]  # fmt: skip
    assert len(ben.ok("GET", "/overview")["limits"]) == 2
    ben.fails("PUT", "/limits", 404, json={"space_id": space(anna), "amount": 1})
    anna.fails("PUT", "/limits", json={"space_id": fam, "category_id": category(anna, "Gehalt", fam), "amount": 1})
    anna.fails("PUT", "/limits", 422, json={"space_id": fam, "amount": 0})
    ben.ok("PUT", "/limits", json={"space_id": fam, "category_id": home, "amount": None})
    assert len(ben.ok("GET", "/overview")["limits"]) == 1


def test_contracts_over_the_api(anna, ben):  # noqa: F811
    from moneander.contracts import add_months

    acc = account(anna)
    today = date.today()
    ids = [book(anna, acc, str(add_months(today, -n)), -9.99, "Spotify")["id"] for n in (3, 2, 1)]
    single = book(anna, acc, TODAY, -120, "Vereinsbeitrag SV")["id"]
    [c] = anna.ok("GET", "/contracts")
    assert (c["id"], c["name"], c["monthly"]) == (ids[-1], "Spotify", -999)
    assert ben.ok("GET", "/contracts") == []
    ben.fails("PUT", f"/contracts/{ids[0]}", 404, json={"hidden": True})
    anna.ok("PUT", f"/contracts/{c['id']}", json={"name": "Musik", "hidden": True})
    [c] = anna.ok("GET", "/contracts")
    assert (c["name"], c["hidden"]) == ("Musik", True)
    # Told by the user, although one payment proves nothing.
    anna.ok("PUT", f"/contracts/{single}", json={"months": 12})
    c = next(c for c in anna.ok("GET", "/contracts") if c["id"] == single)
    assert (c["months"], c["monthly"], c["next"]) == (12, -1000, str(add_months(today, 12)))
