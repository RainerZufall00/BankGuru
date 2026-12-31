"""Export, and taking files of other apps."""

import csv
import io
import json

from test_api import anna, ben, client, space  # noqa: F401
from test_files import DKB

from moneander import security
from moneander.importers import files

YNAB = (
    '"Account","Flag","Date","Payee","Category Group/Category","Category Group","Category","Memo","Outflow","Inflow","Cleared"\n'
    '"Checking","","12/28/2026","Whole Foods","Needs: Groceries","Needs","Groceries","weekly","€54.20","€0.00","Cleared"\n'
    '"Checking","","12/05/2026","Employer","Inflow: Income","Inflow","Income","","€0.00","€3,500.00","Cleared"\n'
    '"Checking","","12/06/2026","Pottery class","Fun: Pottery","Fun","Pottery","","€30.00","€0.00","Cleared"\n'
    '"Visa","","12/07/2026","Bistro","Fun: Dining","Fun","Dining","","€22.10","€0.00","Cleared"\n'
)


def upload(c, text, name="x.csv"):
    data = text if isinstance(text, bytes) else text.encode()
    return c.ok("POST", "/import/file", files={"file": (name, data)})


def bring(c, text, home, **more):
    found = upload(c, text)
    targets = [
        {"index": s["index"], "action": "create", "name": s["label"].removesuffix(" (CSV)"), "space_id": home, "kind": s["kind"]}
        for s in found["statements"]
    ]
    return c.ok("POST", "/import/file/commit", json={"token": found["token"], "targets": targets} | more)


def rows(c, query=""):
    answer = c.get(f"/api/export/transactions.csv{query}")
    assert answer.status_code == 200 and answer.content.startswith(b"\xef\xbb\xbf")
    text = answer.content.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text), delimiter=";" if "excel" in query else ","))


def test_from_another_app(anna):  # noqa: F811
    home = space(anna)
    found = upload(anna, YNAB)["statements"]
    assert [(s["label"], s["count"], s["categories"]) for s in found] == [("Checking (CSV)", 3, 3), ("Visa (CSV)", 1, 1)]
    assert all(s["own_categories"] for s in found)
    summary = bring(anna, YNAB, home, categories=True)
    assert summary["new"] == 4
    items = {t["payee"]: t for t in anna.ok("GET", "/transactions")["items"]}
    # Month first, as 28 shows; also where the day would fit
    assert items["Employer"]["date"] == "2026-12-05"
    assert {p: t["category"] for p, t in items.items()} == {
        "Whole Foods": "Lebensmittel", "Employer": "Gehalt", "Pottery class": "Pottery",
        "Bistro": "Restaurant & Lieferdienst",
    }  # fmt: skip
    assert items["Whole Foods"]["notes"] == "weekly" and items["Whole Foods"]["amount"] == -5420
    assert items["Pottery class"]["cat_source"] == "import"
    # The same file again brings nothing new, and undoing removes also the new category.
    accounts = {a["name"]: a["id"] for a in anna.ok("GET", "/accounts")}
    again = upload(anna, YNAB)
    targets = [{"index": 0, "action": "link", "account_id": accounts["Checking"]}]
    body = {"token": again["token"], "targets": targets, "categories": True}
    assert anna.ok("POST", "/import/file/commit", json=body)["known"] == 3
    for i in anna.ok("GET", "/imports"):
        anna.ok("DELETE", f"/imports/{i['id']}")
    assert "Pottery" not in [c["name"] for c in anna.ok("GET", "/categories")]
    assert anna.ok("GET", "/accounts") == []


def test_categories_are_a_choice(anna):  # noqa: F811
    bring(anna, YNAB, space(anna))
    assert "Pottery" not in [c["name"] for c in anna.ok("GET", "/categories")]
    assert "statements" in upload(anna, DKB) and not upload(anna, DKB)["statements"][0]["own_categories"]


def test_dates():
    day_first = files.read(b"Date,Amount,Payee\n05/12/2026,-1.00,x\n")[0]
    assert day_first.bookings[0].date == "2026-12-05"
    with_time = files.read(b"Date,Amount,Description\n2026-12-05T10:00:00+01:00,-1.00,x\n")[0]
    assert (with_time.bookings[0].date, with_time.bookings[0].payee) == ("2026-12-05", "x")


def fill(c):
    home = space(c)
    giro = c.ok("POST", "/accounts", json={"name": "Giro", "kind": "giro", "space_id": home, "balance": 100000})["id"]
    save = c.ok("POST", "/accounts", json={"name": "Tagesgeld", "kind": "savings", "space_id": home, "balance": 5})["id"]
    cats = {x["name"]: x["id"] for x in c.ok("GET", "/categories")}

    def book(amount, payee, category=None, account=giro):
        body = {"account_id": account, "date": "2026-12-03", "amount": amount, "payee": payee, "category_id": category}
        return c.ok("POST", "/transactions", json=body)["id"]

    shop = book(-10000, "Kaufhaus Ä")
    parts = [{"category_id": cats["Kleidung"], "amount": -4000, "note": "Hose"}, {"category_id": cats["Shopping"], "amount": -6000}]
    c.ok("PATCH", f"/transactions/{shop}", json={"splits": parts, "notes": "Stadt"})
    evil = book(-1050, '=HYPERLINK("http://x")', cats["Shopping"])
    moved = book(-20000, "Rücklage")
    c.ok("PATCH", f"/transactions/{moved}", json={"transfer": True, "transfer_account_id": save})
    tag = c.ok("POST", "/tags", json={"name": "Italien", "space_id": home, "separate": True})["id"]
    c.ok("POST", f"/tags/{tag}/bookings", json={"add": [evil]})
    return home


def test_csv(anna):  # noqa: F811
    fill(anna)
    found = rows(anna)
    assert list(found[0]) == [
        "date", "account", "payee", "purpose", "notes", "category", "type", "amount", "currency", "tags", "space",
        "account_iban", "counter_iban", "transfer_account", "booking_text", "moneander_id",
    ]  # fmt: skip
    shop = [r for r in found if r["payee"] == "Kaufhaus Ä"]
    assert [(r["category"], r["amount"], r["notes"]) for r in shop] == [
        ("Kleidung", "-40.00", "Stadt · Hose"), ("Shopping", "-60.00", "Stadt"),
    ]  # fmt: skip
    evil = next(r for r in found if "HYPERLINK" in r["payee"])
    assert evil["payee"].startswith("'=") and evil["tags"] == "Italien"
    assert next(r for r in found if r["type"] == "transfer")["transfer_account"] == "Tagesgeld"
    excel = rows(anna, "?style=excel")
    assert next(r for r in excel if r["Empfänger"] == "Rücklage")["Betrag"] == "-200,00"


def test_own_csv_comes_back(anna, ben):  # noqa: F811
    """What Anna takes along, Ben can bring to his own space: same sums, same categories."""
    home = fill(anna)
    for style in ("plain", "excel"):
        text = anna.get(f"/api/export/transactions.csv?style={style}").content
        summary = bring(ben, text, space(ben), categories=True)
        both = [c.ok("GET", f"/overview?month=2026-12&space={s}") for c, s in ((anna, home), (ben, space(ben)))]
        sums = [
            ({g["name"]: g["amount"] for g in o["expense"] if not g["tag"]}, {g["name"]: g["amount"] for g in o["saving"]})
            for o in both
        ]
        assert sums[1][1] == sums[0][1] == {"Sparen & Anlegen": 20000}, style
        assert sums[1][0] == {"Kleidung": 4000, "Shopping": 7050}, style
        balances = {a["name"]: a["balance"] for a in ben.ok("GET", "/accounts")}
        assert balances["Giro"] == next(a["balance"] for a in anna.ok("GET", "/accounts") if a["name"] == "Giro")
        assert any(t["payee"].startswith("=HYPER") for t in ben.ok("GET", "/transactions")["items"])
        ben.ok("DELETE", f"/imports/{summary['import_id']}")


def test_json(anna):  # noqa: F811
    fill(anna)
    data = json.loads(anna.get("/api/export/all.json").content)
    assert data["format"] == "moneander-export" and data["version"] == 1
    assert [a["name"] for a in data["accounts"]] == ["Giro", "Tagesgeld"]
    names = {c["id"]: c["name"] for c in data["categories"]}
    shop = next(t for t in data["transactions"] if t["payee"] == "Kaufhaus Ä")
    assert shop["amount"] == -100.0 and [names[s["category_id"]] for s in shop["splits"]] == ["Kleidung", "Shopping"]
    assert data["tags"][0]["name"] == "Italien"
    assert any(t["tag_ids"] for t in data["transactions"])


def test_only_what_one_may_see(anna, ben, conn):  # noqa: F811
    home = fill(anna)
    conn.execute(
        "INSERT INTO connections (user_id, provider, name, secrets) VALUES (1, 'comdirect', 'c', ?)",
        (security.encrypt({"pin": "4711"}),),
    )
    for path in ("transactions.csv", "all.json"):
        assert "Kaufhaus" not in ben.get(f"/api/export/{path}").text
        ben.fails("GET", f"/export/{path}?space={home}", 404)
        assert "secrets" not in anna.get(f"/api/export/{path}").text
    # A transfer into a space that Ben does not see gives nothing away.
    family = anna.ok("POST", "/spaces", json={"name": "Family", "members": [1, 2]})["id"]
    ours = anna.ok("POST", "/accounts", json={"name": "Haushalt", "kind": "giro", "space_id": family})["id"]
    save = next(a["id"] for a in anna.ok("GET", "/accounts") if a["name"] == "Tagesgeld")
    tx = anna.ok("POST", "/transactions", json={"account_id": ours, "date": "2026-12-03", "amount": -1, "payee": "z"})["id"]
    anna.ok("PATCH", f"/transactions/{tx}", json={"transfer": True, "transfer_account_id": save})
    for path in ("transactions.csv", "all.json"):
        text = ben.get(f"/api/export/{path}").text
        assert "Haushalt" in text and "Tagesgeld" not in text
    data = json.loads(ben.get("/api/export/all.json").content)
    assert data["transactions"][0]["transfer_account_id"] is None
