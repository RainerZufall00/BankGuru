from datetime import date
from decimal import Decimal

import pytest
from test_api import anna, ben, book, category, space, upload  # noqa: F401

from moneander import depots
from moneander.importers import files
from moneander.ingest import set_balance

TR_HEAD = (
    "datetime,date,account_type,category,type,asset_class,name,symbol,shares,price,amount,fee,tax,currency,"
    "original_amount,original_currency,fx_rate,description,transaction_id,counterparty_name,counterparty_iban,"
    "payment_reference,mcc_code"
)
FIELDS = TR_HEAD.split(",")
WORLD, SAP = "IE00B4L5Y983", "DE0007164600"


def tr(**row):
    base = {"account_type": "DEFAULT", "currency": "EUR"} | row
    base.setdefault("datetime", base["date"] + "T10:00:00.000000Z")
    return ",".join('"' + str(base.get(f, "")) + '"' for f in FIELDS)


ROWS = [
    tr(date="2026-05-02", category="CASH", type="TRANSFER_INSTANT_INBOUND", amount="1000.000000", transaction_id="a",
       counterparty_name="Anna", counterparty_iban="DE02120300000000202051"),
    tr(date="2026-05-03", category="TRADING", type="BUY", asset_class="FUND", name="MSCI World", symbol=WORLD,
       shares="4.0000000000", price="100.0000000000", amount="-400.00", fee="-1.00", transaction_id="b"),
    tr(date="2026-06-03", category="TRADING", type="BUY", asset_class="FUND", name="MSCI World", symbol=WORLD,
       shares="1.0000000000", price="110.0000000000", amount="-110.00", transaction_id="c"),
    tr(date="2026-06-10", category="TRADING", type="SELL", asset_class="FUND", name="MSCI World", symbol=WORLD,
       shares="-2.5000000000", price="120.0000000000", amount="300.00", fee="-1.00", tax="-5.00", transaction_id="d"),
    tr(date="2026-06-20", category="CASH", type="DIVIDEND", asset_class="STOCK", name="MSCI World", symbol=WORLD,
       shares="2.5", amount="10.000000", tax="-2.500000", transaction_id="e"),
]  # fmt: skip


def tr_file(*rows):
    return "\n".join([TR_HEAD, *(rows or ROWS)]).encode()


def test_trade_republic():
    [s] = files.read(tr_file())
    assert (s.source, s.kind, len(s.bookings), len(s.trades)) == ("csv-traderepublic", "depot", 2, 3)
    assert [b.amount for b in s.bookings] == [100000, 750]
    assert s.bookings[0].counter_iban == "DE02120300000000202051"
    assert [(t.shares, t.amount) for t in s.trades] == [
        (Decimal(4), -40100), (Decimal(1), -11000), (Decimal("-2.5"), 29400),
    ]  # fmt: skip


def test_trade_republic_with_an_impossible_day():
    with pytest.raises(files.FileError, match="1 Zeilen"):
        files.read(tr_file(ROWS[1].replace("2026-05-03", "2026-02-31")))


def test_trade_republic_sign_of_a_purchase_does_not_matter():
    [s] = files.read(tr_file(ROWS[1].replace('"4.0000000000"', '"-4.0000000000"')))
    assert s.trades[0].shares == 4


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (
            [
                "Datum;Zeit;Typ;Name;ISIN;Anzahl;Kurs;Betrag;Status",
                f"03.05.2026;10:01;Kauf;MSCI World;{WORLD};4;100,50;-402,00;ausgeführt",
                f"04.05.2026;10:01;Kauf;MSCI World;{WORLD};9;100,50;904,50;storniert",
                f"05.05.2026;10:01;Verkauf;MSCI World;{WORLD};1,5;1.101,25;1.651,88;ausgeführt",
            ],
            [("4", "100.50", -40200), ("-1.5", "1101.25", 165188)],
        ),
        # "Typ" is the kind of order here, the direction has its own column.
        (
            ["Typ,Richtung,Datum,ISIN,Stück,Preis", f"Limit,Buy,2026-05-03,{WORLD},4,1100.5"],
            [("4", "1100.5", -440200)],
        ),
        (
            ["Datum;ISIN;Stück;Betrag", f"03.05.2026;{WORLD};4;-400,00", f"04.05.2026;{WORLD};1;110,00"],
            [("4", "100", -40000), ("-1", "110", 11000)],
        ),
    ],
)
def test_other_brokers(data, expected):
    [s] = files.read("\n".join(data).encode())
    assert [(t.shares, t.price, t.amount) for t in s.trades] == [
        (Decimal(a), Decimal(b), c) for a, b, c in expected
    ]


@pytest.mark.parametrize(
    ("data", "text"),
    [
        (f"Datum;ISIN;Wert\n03.05.2026;{WORLD};4\n", "Gefundene Spalten: Datum, ISIN, Wert"),
        (f"Datum;ISIN;Anzahl;Richtung\nmorgen;{WORLD};4;Kauf\n", "1 Zeilen"),
        (f"Datum;ISIN;Anzahl;Richtung;Währung\n03.05.2026;{WORLD};4;Kauf;USD\n", "nur Euro"),
    ],
)
def test_unreadable_depots_say_why(data, text):
    with pytest.raises(files.FileError, match=text):
        files.read(data.encode())


def trade(day, shares, amount=0, price=None, isin=WORLD):
    return {"date": day, "isin": isin, "name": "X", "shares": shares, "price": price, "amount": amount}


def test_average_cost_and_split():
    rows = [trade("2026-01-01", "10", -100000, "100"), trade("2026-02-01", "-5", 60000, "120")]
    p = depots.positions(rows)[WORLD]
    assert (p.shares, p.cost) == (5, 50000)
    rows += [trade("2026-03-01", "-5"), trade("2026-03-01", "50")]
    p = depots.positions(rows)[WORLD]
    assert (p.shares, p.cost) == (50, 50000)
    rows += [trade("2026-04-01", "-50", 70000, "14")]
    p = depots.positions(rows)[WORLD]
    assert (p.shares, p.cost) == (0, 0)


def commit(c, data, **target):
    p = upload(c, "/import/file", data, "tr.csv")
    s = p["statements"][0]
    target = {"index": 0, "action": "create", "space_id": space(c), "name": "TR", "kind": "giro"} | target
    return s, c.ok("POST", "/import/file/commit", json={"token": p["token"], "targets": [target]})


def depot(c, name="TR"):
    return next(a for a in c.ok("GET", "/accounts") if a["name"] == name)


def test_import_price_and_undo(anna, ben):  # noqa: F811
    s, done = commit(anna, tr_file())
    assert (s["count"], s["trades"], s["from"], s["to"]) == (2, 3, "2026-05-02", "2026-06-20")
    assert (done["new"], done["trades"], done["incomplete"]) == (2, 3, False)
    d = depot(anna)
    assert (d["kind"], d["in_stats"], d["from_file"]) == ("depot", False, True)
    [h] = d["holdings"]
    # 2.5 shares at 120; cash 1000 - 401 - 110 + 294 + 7.50
    assert (h["quantity"], h["value"], h["cost"], d["balance"]) == ("2.5000000000", 30000, 25550, 30000 + 79050)
    # Nothing of it has to be sorted, and nothing counts as income.
    o = anna.ok("GET", "/overview?month=2026-05")
    assert (o["earned"], o["review_count"]) == (0, 0)

    anna.ok("PUT", f"/accounts/{d['id']}/holdings/{WORLD}", json={"price": "140"})
    assert depot(anna)["balance"] == 35000 + 79050
    ben.fails("PUT", f"/accounts/{d['id']}/holdings/{WORLD}", 404, json={"price": "1"})
    anna.fails("PUT", f"/accounts/{d['id']}/value", json={"value": 1})

    # The same file again brings nothing new, a longer one only the rest.
    more = tr(date="2026-07-03", category="TRADING", type="BUY", name="SAP", symbol=SAP, shares="1", price="200",
              amount="-200.00", transaction_id="f")  # fmt: skip
    _, again = commit(anna, tr_file(*ROWS, more), action="link", account_id=d["id"])
    assert (again["new"], again["known"], again["trades"]) == (0, 2, 1)
    assert depot(anna)["balance"] == 35000 + 79050
    anna.ok("DELETE", f"/imports/{again['import_id']}")
    assert len(depot(anna)["holdings"]) == 1
    anna.ok("DELETE", f"/imports/{done['import_id']}")
    assert anna.ok("GET", "/accounts") == []


def test_incomplete_file_and_wrong_target(anna):  # noqa: F811
    giro = anna.ok("POST", "/accounts", json={"name": "Giro", "kind": "giro", "space_id": space(anna)})["id"]
    p = upload(anna, "/import/file", tr_file(), "tr.csv")
    link = {"index": 0, "action": "link", "account_id": giro}
    anna.fails("POST", "/import/file/commit", json={"token": p["token"], "targets": [link]})
    _, done = commit(anna, tr_file(ROWS[3]))
    assert done["incomplete"] and depot(anna)["holdings"] == []


def test_savings_plan_becomes_a_transfer(world):
    """Money sent to Trade Republic is recognised by the IBAN in the broker's file."""
    from moneander.ingest import Booking, ingest

    giro = world.account(world.anna_space, iban="DE02120300000000202051")
    ingest(
        world.conn,
        giro,
        [Booking("2026-05-01", -100000, "Trade Republic", "Einzahlung", "DE12500105170648489890")],
        "x",
    )
    tr_account = world.account(world.anna_space, "TR", "depot", in_stats=0)
    ingest(world.conn, tr_account, files.read(tr_file())[0].bookings, "csv-traderepublic")
    [t] = world.txs(giro)
    assert (t["flow"], t["transfer_account_id"]) == ("transfer", tr_account)


def test_wealth_over_time(world):
    c = world.conn
    giro = world.account(world.anna_space)
    for day, amount, flow in (
        ("2026-03-10", 50000, "opening"),
        ("2026-04-15", 10000, "normal"),
        ("2026-06-02", -3000, "normal"),
    ):
        c.execute(
            "INSERT INTO transactions (account_id, date, amount, source, flow) VALUES (?, ?, ?, 'x', ?)",
            (giro, day, amount, flow),
        )
    [s] = files.read(tr_file())
    d = world.account(world.anna_space, "TR", "depot")
    depots.store(c, d, s.trades, None)
    manual = world.account(world.anna_space, "Hand", "depot")
    set_balance(c, manual, 7000, "2026-05-20")
    set_balance(c, manual, 9000, "2026-06-25")
    world.account(world.ben_space)
    points = depots.wealth(c, [world.anna_space], today=date(2026, 7, 5))["points"]
    assert [(p["date"], p["accounts"], p["depots"]) for p in points] == [
        ("2026-03-31", 50000, 7000),
        ("2026-04-30", 60000, 7000),
        ("2026-05-31", 60000, 7000 + 40000),
        ("2026-06-30", 57000, 9000 + 30000),
        ("2026-07-05", 57000, 9000 + 30000),
    ]
    # A balance told by the bank is the anchor, the bookings lead back from it.
    set_balance(c, giro, 100000, "2026-06-30")
    points = depots.wealth(c, [world.anna_space], today=date(2026, 7, 5))["points"]
    assert [p["accounts"] for p in points] == [93000, 103000, 103000, 100000, 100000]
    assert len(depots.wealth(c, [world.anna_space], 2, date(2026, 7, 5))["points"]) == 3


def test_manual_depot(anna, ben):  # noqa: F811
    new = {"name": "Hand", "kind": "depot", "space_id": space(anna), "balance": 5000, "in_stats": False}
    d = anna.ok("POST", "/accounts", json=new)["id"]
    assert depot(anna, "Hand")["balance"] == 5000
    anna.ok("PUT", f"/accounts/{d}/value", json={"value": 6000})
    ben.fails("PUT", f"/accounts/{d}/value", 404, json={"value": 1})
    assert depot(anna, "Hand")["balance"] == 6000
    assert anna.ok("GET", "/wealth")["points"][-1]["depots"] == 6000
    assert ben.ok("GET", "/wealth")["points"][-1]["total"] == 0
