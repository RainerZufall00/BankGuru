"""Holidays and tags: an entry of their own, while the normal month stays what it is."""

from datetime import date, timedelta

import pytest
from test_api import account, anna, ben, category, space  # noqa: F401

TODAY = date.today()


def month(back: int = 0) -> str:
    y, m = divmod(TODAY.year * 12 + TODAY.month - 1 - back, 12)
    return f"{y}-{m + 1:02}"


def book(c, acc, day, amount, payee, cat=None, where=None):
    body = {"account_id": acc, "date": str(day), "amount": amount, "payee": payee}
    if cat:
        body["category_id"] = category(c, cat, where or space(c))
    return c.ok("POST", "/transactions", json=body)["id"]


def trip(c, name="Italien", where=None, **more):
    body = {"space_id": where or space(c), "name": name, "separate": True} | more
    return c.ok("POST", "/tags", json=body)["id"]


def put(c, tag, **ids):
    return c.ok("POST", f"/tags/{tag}/bookings", json=ids)


def groups(c, m, side="expense", where="all"):
    found = c.ok("GET", f"/overview?space={where}&month={m}")
    return {(g["name"], g["tag"]): g for g in found[side]}, found


def test_a_trip_leaves_the_normal_month_alone(anna):  # noqa: F811
    acc = account(anna)
    for back in (4, 3, 2, 1):
        book(anna, acc, month(back) + "-01", 300000, "Firma")
        book(anna, acc, month(back) + "-10", -40000, "REWE", "Lebensmittel")
    food = book(anna, acc, month(1) + "-12", -90000, "Supermercato", "Lebensmittel")
    anna.ok("PUT", "/limits", json={"space_id": space(anna), "amount": 50000})
    before, whole = groups(anna, month(1))
    assert before["Lebensmittel", None]["above"] and whole["limits"][0]["spent"] == 130000

    tag = trip(anna)
    put(anna, tag, add=[food])
    after, now = groups(anna, month(1))
    assert after["Lebensmittel", None]["amount"] == 40000 and not after["Lebensmittel", None]["above"]
    assert after["Italien", tag]["amount"] == 90000 and after["Italien", tag]["normal"] is None
    assert not after["Italien", tag]["above"]
    assert now["limits"][0]["spent"] == 40000
    # The money is gone all the same.
    assert (now["spent"], now["left"]) == (whole["spent"], whole["left"])
    # The next months are compared with ordinary ones, without the trip.
    _, current = groups(anna, month(0))
    assert current["normal_spent"] == 40000
    [line] = anna.ok("GET", f"/overview/group?month={month(1)}&side=expense&name=Italien&tag={tag}")
    assert (line["id"], line["shown_amount"]) == (food, -90000)
    assert [t["name"] for t in line["tags"]] == ["Italien"]


def test_a_trip_named_like_a_category_stays_apart(anna):  # noqa: F811
    acc = account(anna)
    a = book(anna, acc, TODAY, -1000, "Hotel", "Lebensmittel")
    b = book(anna, acc, TODAY, -500, "REWE", "Lebensmittel")
    tag = trip(anna, "Lebensmittel")
    put(anna, tag, add=[a])
    found, _ = groups(anna, month())
    assert found["Lebensmittel", None]["amount"] == 500 and found["Lebensmittel", tag]["amount"] == 1000
    rows = anna.ok("GET", f"/overview/group?month={month()}&side=expense&name=Lebensmittel")
    assert [r["id"] for r in rows] == [b]


def test_total_over_months_with_refund_and_split(anna):  # noqa: F811
    acc = account(anna)
    flight = book(anna, acc, month(3) + "-05", -60000, "Airline", "Lebensmittel")
    hotel = book(anna, acc, month(1) + "-05", -50000, "Hotel")
    back = book(anna, acc, month(1) + "-09", 20000, "Ben", "Lebensmittel")
    food, home = category(anna, "Lebensmittel"), category(anna, "Haushalt & Möbel")
    parts = [{"category_id": food, "amount": -10000}, {"category_id": home, "amount": -40000}]
    anna.ok("PATCH", f"/transactions/{hotel}", json={"splits": parts})
    tag = trip(anna)
    put(anna, tag, add=[flight, hotel, back])
    shown = anna.ok("GET", f"/tags/{tag}")
    assert (shown["total"], shown["count"]) == (90000, 3)
    assert (shown["first"], shown["last"]) == (month(3) + "-05", month(1) + "-09")
    assert {c["name"]: c["amount"] for c in shown["categories"]} == {"Lebensmittel": 50000, "Haushalt & Möbel": 40000}
    assert [t["id"] for t in shown["items"]] == [back, hotel, flight]
    found, _ = groups(anna, month(1))
    assert found["Italien", tag]["amount"] == 30000
    assert groups(anna, month(1), "income")[0] == {}
    assert anna.ok("GET", "/transactions?q=ital")["total"] == 3
    # Without the trip everything is as before.
    anna.ok("DELETE", f"/tags/{tag}")
    assert groups(anna, month(3))[0]["Lebensmittel", None]["amount"] == 60000
    assert anna.ok("GET", f"/transactions/{flight}")["tags"] == []


def test_suggestions(anna):  # noqa: F811
    acc = account(anna)
    start, end = TODAY - timedelta(days=12), TODAY - timedelta(days=4)
    for n in range(6):  # paid every month, also during the holiday
        book(anna, acc, end - timedelta(days=round(30.44 * n)), -4999, "Fitnessclub")
    dinner = book(anna, acc, start + timedelta(days=2), -5000, "Trattoria")
    late = book(anna, acc, end + timedelta(days=2), -3000, "Autogrill")
    book(anna, acc, end + timedelta(days=4), -2000, "REWE")
    book(anna, acc, start - timedelta(days=1), -2000, "REWE")
    book(anna, acc, start + timedelta(days=1), 7000, "Firma")
    moved = book(anna, acc, start + timedelta(days=1), -7000, "Tagesgeld")
    anna.ok("PATCH", f"/transactions/{moved}", json={"transfer": True})
    tag = trip(anna, start=str(start), end=str(end))
    ids = lambda: [t["id"] for t in anna.ok("GET", f"/tags/{tag}")["suggested"]]
    assert ids() == [late, dinner]
    waiting = anna.ok("GET", "/overview")["trips"]
    assert waiting == [{"id": tag, "name": "Italien", "count": 2}]
    put(anna, tag, add=[dinner], skip=[late])
    assert ids() == [] and anna.ok("GET", "/overview")["trips"] == []
    # What was taken out is not suggested again, and can still be added.
    put(anna, tag, remove=[dinner])
    assert ids() == [] and anna.ok("GET", f"/tags/{tag}")["count"] == 0
    put(anna, tag, add=[dinner])
    assert anna.ok("GET", f"/tags/{tag}")["total"] == 5000


def test_suggestions_from_before_and_after(anna):  # noqa: F811
    acc = account(anna)
    start, end = TODAY - timedelta(days=40), TODAY - timedelta(days=30)
    hotel = book(anna, acc, start, -50000, "Residence Lago")
    deposit = book(anna, acc, start - timedelta(days=90), -10000, "RESIDENCE LAGO")
    flight = book(anna, acc, start - timedelta(days=200), -30000, "Luftweg", "Urlaub & Reisen")
    fee = book(anna, acc, end + timedelta(days=20), -900, "Maut Italien")
    for n in range(6):
        book(anna, acc, start - timedelta(days=3 * n), -3000 - n * 700, "REWE", "Lebensmittel")
    book(anna, acc, start - timedelta(days=400), -30000, "Luftweg", "Urlaub & Reisen")
    tag = trip(anna, "Urlaub Italien", start=str(start), end=str(end))
    found = lambda: [[t["id"] for t in anna.ok("GET", f"/tags/{tag}")[k]] for k in ("suggested", "around")]
    during, around = found()
    assert hotel in during and around == [fee, flight]
    # Once the hotel belongs to it, so does probably what else was paid there; never the supermarket.
    put(anna, tag, add=during)
    assert found() == [[], [fee, deposit, flight]]
    assert anna.ok("GET", "/overview")["trips"][0]["count"] == 3
    put(anna, tag, add=[flight, deposit], skip=[fee])
    assert found() == [[], []]
    # A trip that is only planned already collects what is paid for it.
    book(anna, acc, TODAY, -20000, "Luftweg", "Urlaub & Reisen")
    trip(anna, "Japan", start=str(TODAY + timedelta(days=100)), end=str(TODAY + timedelta(days=110)))
    assert ("Japan", 1) in [(t["name"], t["count"]) for t in anna.ok("GET", "/overview")["trips"]]


def test_one_trip_but_many_tags(anna):  # noqa: F811
    tx = book(anna, account(anna), TODAY, -1000, "Hotel", "Lebensmittel")
    a, b = trip(anna, "Italien"), trip(anna, "Umzug")
    plain = anna.ok("POST", "/tags", json={"space_id": space(anna), "name": "Steuer"})["id"]
    for tag in (a, plain, b):
        put(anna, tag, add=[tx])
    assert [t["name"] for t in anna.ok("GET", f"/transactions/{tx}")["tags"]] == ["Umzug", "Steuer"]
    assert set(groups(anna, month())[0]) == {("Umzug", b)}
    # The plain tag cannot become a second holiday of the same booking.
    body = {"name": "Steuer", "separate": True}
    assert "schon zu einem anderen" in anna.fails("PUT", f"/tags/{plain}", json=body)
    # A plain tag changes nothing in the overview, but has a total.
    put(anna, b, remove=[tx])
    assert set(groups(anna, month())[0]) == {("Lebensmittel", None)}
    assert anna.ok("GET", f"/tags/{plain}")["total"] == 1000
    anna.ok("PUT", f"/tags/{plain}", json=body)
    assert set(groups(anna, month())[0]) == {("Steuer", plain)}


def test_family_trip_paid_privately(anna, ben):  # noqa: F811
    people = {u["username"].lower(): u["id"] for u in anna.ok("GET", "/users")}
    fam = anna.ok("POST", "/spaces", json={"name": "Family", "members": [people["ben"]]})["id"]
    acc = account(anna)
    day = TODAY - timedelta(days=1)
    tx = book(anna, acc, day, -8000, "Hotel Roma", "Lebensmittel")
    anna.ok("PATCH", f"/transactions/{tx}", json={"notes": "geheim"})
    bens = book(ben, account(ben), day, -2000, "Gelateria", "Lebensmittel")
    tag = trip(anna, where=fam, start=str(day), end=str(day))
    # Everyone is offered only what is their own.
    assert [t["id"] for t in anna.ok("GET", f"/tags/{tag}")["suggested"]] == [tx]
    assert [t["id"] for t in ben.ok("GET", f"/tags/{tag}")["suggested"]] == [bens]
    ben.fails("POST", f"/tags/{tag}/bookings", 404, json={"add": [tx]})
    put(anna, tag, add=[tx])
    put(ben, tag, add=[bens])
    shown = ben.ok("GET", f"/tags/{tag}")
    assert shown["total"] == 10000 and "geheim" not in str(shown)
    assert shown["categories"] == [{"name": "Lebensmittel", "amount": 10000}]
    # It is the trip in the family and in Anna's own space, where it is out of the ordinary as well. It counts once.
    assert {k[0]: g["amount"] for k, g in groups(ben, month_of(day), where=fam)[0].items()} == {"Italien": 10000}
    own = groups(anna, month_of(day), where=space(anna))[0]
    assert {k[0]: g["amount"] for k, g in own.items()} == {"Italien": 8000}
    assert groups(anna, month_of(day))[1]["spent"] == 10000
    # Ben may take a shared booking out; ending the sharing takes it out as well.
    put(ben, tag, remove=[tx])
    assert anna.ok("GET", f"/tags/{tag}")["total"] == 2000
    put(anna, tag, add=[tx])
    anna.ok("DELETE", f"/transactions/{tx}/share")
    assert anna.ok("GET", f"/transactions/{tx}")["tags"] == []
    assert ben.ok("GET", f"/tags/{tag}")["total"] == 2000


def month_of(day) -> str:
    return str(day)[:7]


def test_limits_of_what_is_allowed(anna, ben):  # noqa: F811
    acc = account(anna)
    tx = book(anna, acc, TODAY, -1000, "Hotel")
    tag = trip(anna)
    for method, path, body in (
        ("GET", f"/tags/{tag}", None),
        ("PUT", f"/tags/{tag}", {"name": "x"}),
        ("DELETE", f"/tags/{tag}", None),
        ("POST", f"/tags/{tag}/bookings", {"add": [tx]}),
    ):
        ben.fails(method, path, 404, json=body)
    assert ben.ok("GET", "/tags") == [] and ben.ok("GET", "/transactions?q=ital")["total"] == 0
    ben.fails("POST", "/tags", 404, json={"name": "x", "space_id": space(anna)})
    assert "gibt es hier schon" in anna.fails("POST", "/tags", json={"name": "ITALIEN", "space_id": space(anna)})
    late = {"name": "x", "space_id": space(anna), "separate": True, "start": "2026-05-09", "end": "2026-05-01"}
    assert "vor dem ersten" in anna.fails("POST", "/tags", json=late)
    anna.ok("PATCH", f"/transactions/{tx}", json={"transfer": True})
    assert "Umbuchungen" in anna.fails("POST", f"/tags/{tag}/bookings", json={"add": [tx]})
    put(anna, tag)  # nothing to do is fine


@pytest.mark.parametrize("how", ["transfer", "delete"])
def test_a_booking_that_no_longer_counts(anna, how):  # noqa: F811
    tx = book(anna, account(anna), TODAY, -1000, "Hotel")
    tag = trip(anna)
    put(anna, tag, add=[tx])
    if how == "transfer":
        anna.ok("PATCH", f"/transactions/{tx}", json={"transfer": True})
    else:
        anna.ok("DELETE", f"/transactions/{tx}")
    assert anna.ok("GET", f"/tags/{tag}")["total"] == 0


def test_only_shared_for_the_trip(anna, ben):  # noqa: F811
    fam = anna.ok("POST", "/spaces", json={"name": "Family", "members": [ben.ok("GET", "/me")["id"]]})["id"]
    acc = account(anna)
    hotel, toys = (book(anna, acc, TODAY, -1000, name, "Lebensmittel") for name in ("Hotel", "Spielzeug"))
    by_hand = {"space_id": fam, "category_id": category(anna, "Lebensmittel", fam)}
    anna.ok("PUT", f"/transactions/{toys}/share", json=by_hand)

    def seen():
        return {t["payee"] for t in ben.ok("GET", "/transactions")["items"]}

    first = trip(anna, where=fam)
    for end in (lambda: put(anna, first, remove=[hotel, toys]), lambda: anna.ok("DELETE", f"/tags/{first}")):
        put(anna, first, add=[hotel, toys])
        assert seen() == {"Hotel", "Spielzeug"}
        end()
        assert seen() == {"Spielzeug"}  # what was shared by hand before stays shared
    # Another tag of the family still needs it.
    first, second = trip(anna, where=fam), trip(anna, "Belege", where=fam, separate=False)
    put(anna, first, add=[hotel])
    put(anna, second, add=[hotel])
    put(anna, first, remove=[hotel])
    assert "Hotel" in seen()
    # Shared by hand afterwards: now it is meant to stay.
    anna.ok("PUT", f"/transactions/{hotel}/share", json=by_hand)
    put(anna, second, remove=[hotel])
    assert "Hotel" in seen()
