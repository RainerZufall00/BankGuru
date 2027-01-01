import json
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
from fakefints import GIRO, FakeBank
from fastapi.testclient import TestClient
from test_banks import APP, FakeEnable
from test_files import CAMT, DKB

from moneander import db, stats
from moneander.app import app
from moneander.banking import enablebanking
from moneander.config import settings
from moneander.routes import people

HEADERS = {"X-Requested-With": "moneander"}
PASSWORD = "sehr geheim 123"
EXPORT = Path(__file__).parent / "fixtures/actual-export.zip"


class Client(TestClient):
    def ok(self, method, path, **kwargs):
        answer = self.request(method, "/api" + path, **kwargs)
        assert answer.status_code == 200, (path, answer.status_code, answer.text)
        return answer.json()

    def fails(self, method, path, status=400, **kwargs):
        answer = self.request(method, "/api" + path, **kwargs)
        assert answer.status_code == status, (path, answer.status_code, answer.text)
        return answer.json()["detail"]


def client():
    return Client(app, headers=HEADERS)


@pytest.fixture
def anna():
    people._failures.clear()
    with client() as c:
        c.ok("POST", "/setup", json={"username": "Anna", "password": PASSWORD})
        yield c


@pytest.fixture
def ben(anna):
    anna.ok("POST", "/users", json={"username": "Ben", "password": PASSWORD})
    with client() as c:
        c.ok("POST", "/login", json={"username": "ben", "password": PASSWORD})
        yield c


def space(c):
    return c.ok("GET", "/me")["spaces"][0]["id"]


def account(c, **more):
    return c.ok("POST", "/accounts", json={"name": "Giro", "kind": "giro", "space_id": space(c)} | more)["id"]


def book(c, account_id, day, euros, payee, **more):
    body = {"account_id": account_id, "date": str(day), "amount": round(euros * 100), "payee": payee} | more
    return c.ok("POST", "/transactions", json=body)


def category(c, name, space_id=None):
    return next(
        x["id"]
        for x in c.ok("GET", "/categories")
        if x["name"] == name and space_id in (None, x["space_id"])
    )


# --- people --------------------------------------------------------------------------------


def test_setup_login_logout(anna):
    assert anna.ok("GET", "/status")["ready"]
    assert anna.fails("POST", "/setup", json={"username": "Eve", "password": PASSWORD}) == "Moneander ist schon eingerichtet."
    me = anna.ok("GET", "/me")
    assert me["is_admin"] and [s["name"] for s in me["spaces"]] == ["Privat"]
    assert "10 Zeichen" in anna.fails("POST", "/password", 422, json={"old": PASSWORD, "new": "kurz"})
    anna.ok("POST", "/password", json={"old": PASSWORD, "new": PASSWORD + "!"})
    anna.ok("GET", "/me")  # still logged in here
    anna.ok("POST", "/logout")
    anna.fails("GET", "/me", 401)
    anna.fails("POST", "/login", json={"username": "Anna", "password": PASSWORD})
    anna.ok("POST", "/login", json={"username": "anna", "password": PASSWORD + "!"})


def test_login_is_throttled(anna):
    for _ in range(5):
        anna.fails("POST", "/login", json={"username": "Anna", "password": "falsch"})
    assert "warte" in anna.fails("POST", "/login", 429, json={"username": "Anna", "password": PASSWORD})


def test_foreign_sites_and_strangers_are_refused(anna):
    bare = TestClient(app, cookies=dict(anna.cookies))
    assert bare.post("/api/logout").status_code == 403
    stranger = client()
    for path in ("/me", "/overview", "/transactions", "/accounts", "/rules", "/categories", "/connections", "/imports",
                 "/users", "/bank-options", "/jobs/x", "/enablebanking/banks"):  # fmt: skip
        stranger.fails("GET", path, 401)
    answer = anna.get("/api/me")
    assert "frame-ancestors 'none'" in answer.headers["content-security-policy"]
    cookie = anna.post("/api/login", json={"username": "Anna", "password": PASSWORD}).headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_only_the_built_interface_is_served(tmp_path, monkeypatch):
    page, script = tmp_path / "index.html", tmp_path / "a.js"
    page.write_text("page")
    script.write_text("script")
    monkeypatch.setattr("moneander.app.FILES", {"index.html": page, "assets/a.js": script})
    c = client()
    assert c.get("/assets/a.js").text == "script" and "immutable" in c.get("/assets/a.js").headers["cache-control"]
    for path in ("/", "/umsaetze", "/assets", "/../../etc/passwd", "/%2e%2e/%2e%2e/etc/passwd", "/%2fetc/passwd",
                 "/assets/..%2f..%2fapp.py", "/a%00b", "/" + "x" * 5000):  # fmt: skip
        assert (c.get(path).status_code, c.get(path).text) == (200, "page"), path[:40]
    monkeypatch.setattr("moneander.app.FILES", {})
    assert c.get("/").status_code == 404


def test_private_stays_private(anna, ben):
    ben.fails("POST", "/users", 403, json={"username": "Eve", "password": PASSWORD})
    a = account(anna, name="Annas Konto")
    t = book(anna, a, "2026-12-01", -10, "Geheim")["id"]
    c = category(anna, "Lebensmittel")
    r = anna.ok("POST", "/rules", json={"space_id": space(anna), "conditions": [{"field": "payee", "op": "is", "value": "x"}],
                                        "actions": [{"op": "set", "field": "category", "value": c}]})["id"]  # fmt: skip
    s = space(anna)
    ben.fails("GET", f"/transactions?space={s}", 404)
    ben.fails("GET", f"/overview?space={s}", 404)
    assert ben.ok("GET", "/transactions")["items"] == [] and ben.ok("GET", "/accounts") == []
    account_body = {"name": "x", "kind": "giro", "space_id": space(ben)}
    for method, path, body in (
        ("GET", f"/transactions/{t}", None),
        ("PATCH", f"/transactions/{t}", {"payee": "x"}),
        ("DELETE", f"/transactions/{t}", None),
        ("POST", f"/transactions/{t}/always", None),
        ("PUT", f"/categories/{c}", {"name": "x", "kind": "expense"}),
        ("DELETE", f"/categories/{c}", None),
        ("PATCH", f"/rules/{r}", {"enabled": False}),
        ("DELETE", f"/rules/{r}", None),
        ("PUT", f"/accounts/{a}", account_body),
        ("DELETE", f"/accounts/{a}", None),
        ("PUT", f"/spaces/{s}", {"name": "x"}),
        ("DELETE", f"/spaces/{s}", None),
        ("POST", "/transactions", {"account_id": a, "date": "2026-12-01", "amount": 1, "payee": "x"}),
        ("POST", "/accounts", account_body | {"space_id": s}),
    ):
        ben.fails(method, path, 404, **({"json": body} if body else {}))
    # Neither may Ben's own booking use Anna's category or account.
    b = account(ben)
    mine = book(ben, b, "2026-12-01", -10, "Ben")["id"]
    ben.fails("PATCH", f"/transactions/{mine}", 404, json={"category_id": c})
    ben.fails("PATCH", f"/transactions/{mine}", 404, json={"transfer": True, "transfer_account_id": a})
    ben.fails("PUT", f"/accounts/{b}", 404, json=account_body | {"space_id": s})


def test_family_space_and_moving_an_account(anna, ben):
    users = {u["username"]: u["id"] for u in anna.ok("GET", "/users")}
    fam = anna.ok("POST", "/spaces", json={"name": "Family", "members": [users["Ben"]]})["id"]
    assert [s["name"] for s in ben.ok("GET", "/me")["spaces"]] == ["Privat", "Family"]
    a = account(anna)
    own = anna.ok("POST", "/categories", json={"name": "Hund", "kind": "expense", "space_id": space(anna)})["id"]
    t = book(anna, a, "2026-12-01", -10, "Tierarzt", category_id=own)["id"]
    anna.ok("PUT", f"/accounts/{a}", json={"name": "Haushalt", "kind": "giro", "space_id": fam})
    seen = ben.ok("GET", f"/transactions?space={fam}")["items"]
    assert [(x["id"], x["category"]) for x in seen] == [(t, "Hund")] and seen[0]["category_id"] != own
    ben.ok("PATCH", f"/transactions/{t}", json={"category_id": category(ben, "Haustiere", fam)})
    assert "liegen noch Konten" in anna.fails("DELETE", f"/spaces/{fam}")
    # Ben leaves; from then on he sees nothing.
    anna.ok("PUT", f"/spaces/{fam}", json={"name": "Family", "members": []})
    ben.fails("GET", f"/transactions/{t}", 404)
    anna.ok("DELETE", f"/users/{users['Ben']}")
    ben.fails("GET", "/me", 401)


# --- money ---------------------------------------------------------------------------------


def test_overview(anna):
    giro = account(anna, balance=100000)
    save = account(anna, name="Tagesgeld", kind="savings")
    s = space(anna)
    for month in ("2026-08", "2026-09", "2026-10", "2026-11"):
        book(anna, giro, f"{month}-02", 3000, "Muster GmbH", notes="Gehalt", category_id=category(anna, "Gehalt"))
        book(anna, giro, f"{month}-03", -100, "Rewe")
    book(anna, giro, "2026-12-01", 3506, "Muster GmbH", category_id=category(anna, "Gehalt"))
    book(anna, giro, "2026-12-05", -150, "Rewe")
    book(anna, giro, "2026-12-06", 20, "Rewe")  # refund lowers the category
    book(anna, giro, "2026-12-07", -34.90, "Unbekannter Laden")
    book(anna, giro, "2026-12-08", 5, "Wer auch immer")
    part = book(anna, giro, "2026-12-09", -60, "Kaufhaus")["id"]
    anna.fails("PATCH", f"/transactions/{part}", json={"splits": [{"category_id": category(anna, "Kleidung"), "amount": -5000}]})
    anna.ok("PATCH", f"/transactions/{part}", json={"splits": [
        {"category_id": category(anna, "Kleidung"), "amount": -5000}, {"category_id": category(anna, "Lebensmittel"), "amount": -1000}]})  # fmt: skip
    move = book(anna, giro, "2026-12-10", -400, "Anna")["id"]
    anna.ok("PATCH", f"/transactions/{move}", json={"transfer": True, "transfer_account_id": save})
    back = book(anna, save, "2026-12-10", 400, "Anna")["id"]
    anna.ok("PATCH", f"/transactions/{back}", json={"transfer": True, "transfer_account_id": giro})

    o = anna.ok("GET", f"/overview?space={s}&month=2026-12")
    assert {g["name"]: g["amount"] for g in o["income"]} == {"Gehalt": 350600, stats.OPEN_INCOME: 500}
    expense = {g["name"]: g for g in o["expense"]}
    assert {k: g["amount"] for k, g in expense.items()} == {"Lebensmittel": 14000, "Kleidung": 5000, stats.OPEN: 3490}
    assert expense["Lebensmittel"]["normal"] == 10000 and expense["Lebensmittel"]["above"]
    assert o["compared_months"] == 4 and o["normal_spent"] == 10000
    assert [(g["name"], g["amount"]) for g in o["saving"]] == [(stats.SAVING, 40000)]
    assert o["left"] == o["earned"] - o["spent"] - o["saved"] == 351100 - 22490 - 40000
    assert o["first_month"] == "2026-08" and o["review_count"] == 2
    # What is behind an entry adds up to it.
    for side in ("income", "expense", "saving"):
        for g in o[side]:
            found = anna.ok("GET", "/overview/group", params={"space": s, "month": "2026-12", "side": side, "name": g["name"]})
            assert abs(sum(x["shown_amount"] for x in found)) == g["amount"], g
    balances = {a["name"]: a["balance"] for a in anna.ok("GET", "/accounts")}
    assert balances["Tagesgeld"] == 40000
    # A month without anything is empty, not broken.
    assert anna.ok("GET", "/overview?month=2020-01")["left"] == 0
    anna.fails("GET", "/overview?month=2026-13", 422)


def test_money_between_spaces(anna, ben):
    users = {u["username"]: u["id"] for u in anna.ok("GET", "/users")}
    fam = anna.ok("POST", "/spaces", json={"name": "Family", "members": [users["Ben"]]})["id"]
    a, f = account(anna), account(anna, name="Haushalt", space_id=fam)
    t = book(anna, a, "2026-12-01", -800, "Haushaltsgeld")["id"]
    u = book(anna, f, "2026-12-01", 800, "Haushaltsgeld")["id"]
    anna.ok("PATCH", f"/transactions/{t}", json={"transfer": True, "transfer_account_id": f})
    anna.ok("PATCH", f"/transactions/{u}", json={"transfer": True, "transfer_account_id": a})
    private = anna.ok("GET", f"/overview?space={space(anna)}&month=2026-12")
    assert [(g["name"], g["amount"]) for g in private["expense"]] == [(stats.TO_OTHER, 80000)]
    family = ben.ok("GET", f"/overview?space={fam}&month=2026-12")
    assert [(g["name"], g["amount"]) for g in family["income"]] == [(stats.FROM_OTHER, 80000)]
    both = anna.ok("GET", "/overview?space=all&month=2026-12")
    assert both["expense"] == both["income"] == []


def test_review_always_and_undo(anna):
    a = account(anna)
    ids = [book(anna, a, f"2026-12-0{i}", -5, "Kiosk Yilmaz")["id"] for i in (1, 2, 3)]
    listed = anna.ok("GET", "/transactions?show=open")
    assert listed["total"] == 3 and len(listed["items"][0]["suggestions"]) == 3
    c = category(anna, "Restaurant & Lieferdienst")
    done = anna.ok("PATCH", f"/transactions/{ids[0]}", json={"category_id": c})
    assert not done["open"] and done["cat_reason"] == "Von dir eingeordnet"
    undone = anna.ok("PATCH", f"/transactions/{ids[0]}", json={"category_id": None})
    assert undone["open"]
    anna.ok("PATCH", f"/transactions/{ids[0]}", json={"category_id": c})
    assert anna.ok("POST", f"/transactions/{ids[0]}/always")["changed"] == 2
    assert anna.ok("GET", "/transactions?show=open")["total"] == 0
    # Changing one's mind replaces the rule instead of stacking a second one.
    other = category(anna, "Lebensmittel")
    anna.ok("PATCH", f"/transactions/{ids[0]}", json={"category_id": other})
    anna.ok("POST", f"/transactions/{ids[0]}/always")
    (rule,) = anna.ok("GET", "/rules")
    assert (rule["text"], rule["result"], rule["used"]) == ("Empfänger ist „Kiosk Yilmaz“", "Lebensmittel", 2)
    assert anna.ok("DELETE", f"/rules/{rule['id']}")["changed"] == 2
    assert anna.ok("GET", "/transactions?show=open")["total"] == 2


def test_search(anna):
    a = account(anna)
    book(anna, a, "2026-12-01", -54.23, "Rewe", notes="100% Bio")
    book(anna, a, "2026-12-02", -7, "Kiosk")
    names = lambda q: [t["payee"] for t in anna.ok("GET", "/transactions", params={"q": q})["items"]]
    assert names("rewe") == names("54,23") == names("54") == names("100%") == names("bio lebensm") == ["Rewe"]
    assert names("%") == ["Rewe"] and names("_") == [] and names("gibtsnicht") == []
    assert len(names("")) == 2


def test_deleting_a_category_keeps_everything_consistent(anna):
    a = account(anna)
    old, new = category(anna, "Kleidung"), category(anna, "Shopping")
    t = book(anna, a, "2026-12-01", -10, "Laden", category_id=old)["id"]
    anna.ok("POST", f"/transactions/{t}/always")
    anna.ok("DELETE", f"/categories/{old}?move_to={new}")
    assert anna.ok("GET", f"/transactions/{t}")["category"] == "Shopping"
    assert anna.ok("GET", "/rules")[0]["result"] == "Shopping"
    anna.ok("DELETE", f"/categories/{new}")
    assert anna.ok("GET", f"/transactions/{t}")["open"] and anna.ok("GET", "/rules") == []


def test_merging_loses_nothing(anna):
    s, a = space(anna), account(anna)
    food = anna.ok("POST", "/categories", json={"space_id": s, "name": "Einkauf", "kind": "expense"})["id"]
    groceries, drugstore = category(anna, "Lebensmittel"), category(anna, "Drogerie")
    for c, amount in ((food, 5000), (groceries, 30000)):
        anna.ok("PUT", "/limits", json={"space_id": s, "category_id": c, "amount": amount})
    only_if = {"field": "category", "op": "oneOf", "value": [groceries, food]}
    then = {"op": "set", "field": "category", "value": groceries}
    anna.ok("POST", "/rules", json={"space_id": s, "conditions": [only_if], "actions": [then]})
    conn = db.connect()
    waiting = book(anna, a, "2026-12-02", -7, "Kiosk")["id"]
    conn.execute("UPDATE transactions SET suggestions = ? WHERE id = ?", (json.dumps([groceries, food]), waiting))

    anna.ok("DELETE", f"/categories/{groceries}?move_to={food}")
    anna.ok("DELETE", f"/categories/{drugstore}?move_to={food}")
    (now,) = [c for c in anna.ok("GET", "/categories") if c["id"] == food]
    assert (now["name"], now["month_limit"]) == ("Einkauf", 35000)
    rule = conn.execute("SELECT * FROM rules").fetchone()
    assert json.loads(rule["conditions"])[0]["value"] == [food] and json.loads(rule["actions"])[0]["value"] == food
    assert anna.ok("GET", f"/transactions/{waiting}")["suggestions"][0] == {"id": food, "name": "Einkauf"}
    assert json.loads(conn.execute("SELECT suggestions FROM transactions").fetchone()[0]) == [food]
    # The merchant list knew both default categories and finds the one that is left.
    for shop in ("Rewe Markt", "Rossmann"):
        t = book(anna, a, "2026-12-03", -12, shop)
        assert anna.ok("GET", f"/transactions/{t['id']}")["category"] == "Einkauf"
    conn.close()


def test_categories_that_look_alike(anna, ben):
    s, a = space(anna), account(anna)
    look = lambda: anna.ok("GET", f"/categories/tidy?space={s}")
    assert look()["pairs"] == [] and not any(c["own"] for c in look()["categories"])
    for name in ("Supermarkt", "Garten", "Wocheneinkauf"):
        anna.ok("POST", "/categories", json={"space_id": s, "name": name, "kind": "expense"})
    for day, (payee, name) in enumerate(
        [(p, c) for p in ("Rewe", "Lidl", "Rewe") for c in ("Lebensmittel", "Wocheneinkauf")] * 2, 1
    ):
        book(anna, a, f"2026-11-{day:02}", -20, payee, category_id=category(anna, name))
    names = {c["id"]: c["name"] for c in anna.ok("GET", "/categories")}
    found = look()
    with_reason = {(names[p["keep"]], names[p["drop"]]): p["reason"] for p in found["pairs"]}
    assert with_reason == {
        ("Lebensmittel", "Supermarkt"): "Die Namen meinen dasselbe.",
        ("Lebensmittel", "Wocheneinkauf"): "Beide haben Umsätze bei Rewe und Lidl.",
    }
    facts = {names[c["id"]]: c for c in found["categories"]}
    assert facts["Wocheneinkauf"]["own"] and facts["Wocheneinkauf"]["payees"] == ["Rewe", "Lidl"]
    assert anna.ok("GET", f"/categories/tidy?space={s}", headers={"Accept-Language": "en"})["pairs"][0]["reason"]

    # Kept apart once, they do not come up again.
    first, second = found["pairs"]
    anna.ok("POST", "/categories/apart", json={"a": first["drop"], "b": first["keep"]})
    anna.ok("POST", "/categories/apart", json={"a": first["keep"], "b": first["drop"]})
    assert look()["pairs"] == [second] and look()["apart"] == [sorted((first["keep"], first["drop"]))]
    anna.ok("DELETE", f"/categories/{first['drop']}?move_to={first['keep']}")
    assert look()["apart"] == []
    anna.fails("POST", "/categories/apart", json={"a": second["keep"], "b": second["keep"]})
    ben.fails("POST", "/categories/apart", 404, json={"a": second["keep"], "b": second["drop"]})
    ben.fails("GET", f"/categories/tidy?space={s}", 404)


def test_bad_rules_are_refused(anna):
    s, c = space(anna), category(anna, "Kleidung")
    good = [{"op": "set", "field": "category", "value": c}]
    for conditions, actions in (
        ([{"field": "payee", "op": "matches", "value": "("}], good),
        ([{"field": "payee"}], good),
        ([{}], good),
        ([{"field": "payee", "op": "is", "value": "x"}], [{"op": "set", "field": "category", "value": 99999}]),
        ([{"field": "account", "op": "is", "value": 99999}], good),
    ):
        anna.fails("POST", "/rules", json={"space_id": s, "conditions": conditions, "actions": actions})


# --- imports -------------------------------------------------------------------------------


def upload(c, path, data, name="datei"):
    return c.ok("POST", path, files={"file": (name, data)})


def test_statement_import_and_undo(anna):
    p = upload(anna, "/import/file", DKB.encode(), "dkb.csv")
    (s,) = p["statements"]
    assert (s["count"], s["from"], s["to"], s["suggestion"]) == (2, "2026-12-15", "2026-12-18", None)
    target = {"index": 0, "action": "create", "space_id": space(anna), "name": "DKB", "kind": "giro"}
    done = anna.ok("POST", "/import/file/commit", json={"token": p["token"], "targets": [target]})
    assert (done["new"], done["known"]) == (2, 0)
    anna.fails("POST", "/import/file/commit", json={"token": p["token"], "targets": [target]})  # only once
    # The same period in another format goes to the same account and brings only what is new.
    p = upload(anna, "/import/file", DKB.replace("54,23", "54,24").encode())
    linked = {"index": 0, "action": "link", "account_id": p["statements"][0]["suggestion"]}
    second = anna.ok("POST", "/import/file/commit", json={"token": p["token"], "targets": [linked]})
    assert (second["new"], second["known"]) == (1, 1)
    assert anna.ok("GET", "/accounts")[0]["balance"] == 123456
    assert [i["filename"] for i in anna.ok("GET", "/imports")] == ["datei", "dkb.csv"]
    assert anna.ok("DELETE", f"/imports/{second['import_id']}")["removed"] == 1
    assert anna.ok("DELETE", f"/imports/{done['import_id']}")["removed"] == 2
    anna.fails("DELETE", f"/imports/{done['import_id']}", 404)
    assert anna.ok("GET", "/accounts") == [] and not list(settings.upload_dir.iterdir())


def test_upload_belongs_to_one_person(anna, ben):
    p = upload(anna, "/import/file", CAMT.encode())
    target = {"index": 0, "action": "create", "space_id": space(ben), "name": "x"}
    ben.fails("POST", "/import/file/commit", json={"token": p["token"], "targets": [target]})
    assert "Kopfzeile" in anna.fails("POST", "/import/file", files={"file": ("x.csv", b"a;b\n1;2")})


def test_actual_import_and_undo(anna):
    p = upload(anna, "/import/actual", EXPORT.read_bytes(), "export.zip")
    accounts = [
        {"id": a["id"], "action": "create", "space_id": space(anna), "name": a["name"], "kind": a["kind"]}
        for a in p["accounts"]
    ]
    before = {c["name"] for c in anna.ok("GET", "/categories")}
    done = anna.ok("POST", "/import/actual/commit",
                   json={"token": p["token"], "accounts": accounts, "rules": [r["id"] for r in p["rules"]]})  # fmt: skip
    assert {b["name"]: b["moneander"] for b in done["balances"]} == {"DKB Giro": 189269, "Tagesgeld": 520000, "Trade Republic": 265000}
    assert {a["name"]: a["balance"] for a in anna.ok("GET", "/accounts")} == {"DKB Giro": 189269, "Tagesgeld": 520000, "Trade Republic": 265000}
    assert len(anna.ok("GET", "/rules")) == 6
    october = anna.ok("GET", "/overview?month=2026-10")
    assert october["saved"] == 20000  # the transfer to Tagesgeld
    anna.ok("DELETE", f"/imports/{done['import_id']}")
    assert anna.ok("GET", "/accounts") == [] and anna.ok("GET", "/rules") == []
    assert len({c["name"] for c in anna.ok("GET", "/categories")}) == len(before)


def test_undo_keeps_what_the_bank_confirmed(anna, conn):
    from moneander.ingest import Booking, ingest

    p = upload(anna, "/import/file", DKB.encode())
    target = {"index": 0, "action": "create", "space_id": space(anna), "name": "DKB"}
    done = anna.ok("POST", "/import/file/commit", json={"token": p["token"], "targets": [target]})
    ingest(conn, anna.ok("GET", "/accounts")[0]["id"], [Booking("2026-12-18", -5423, "REWE Markt", "x")], "fints")
    assert anna.ok("DELETE", f"/imports/{done['import_id']}")["removed"] == 1
    assert [t["amount"] for t in anna.ok("GET", "/transactions")["items"]] == [-5423]


# --- banks ---------------------------------------------------------------------------------


def play(c, job, answers):
    end = time.monotonic() + 15
    while job["state"] in ("running", "waiting"):
        assert time.monotonic() < end, job
        if job["prompt"] and job["prompt"]["kind"] != "approve":
            value = answers[job["prompt"]["kind"]]
            value = value(job["prompt"]) if callable(value) else value
            c.post(f"/api/jobs/{job['id']}/answer", json={"prompt_id": job["prompt"]["id"], "value": value})
        time.sleep(0.02)
        job = c.ok("GET", f"/jobs/{job['id']}")
    return job


def test_fints_over_the_api(anna, ben):
    bank = FakeBank()
    try:
        bank.book(GIRO, (f"{date.today() - timedelta(days=2):%y%m%d}", "D54,23", "REWE", "Einkauf"))
        body = {"provider": "fints", "name": "DKB", "login": "test1", "pin": "1234", "blz": "12030000", "url": bank.url}
        started = anna.ok("POST", "/connections", json=body)
        make = lambda p: {a["external_id"]: {"action": "create", "space_id": space(anna)} for a in p["accounts"]}
        job = play(anna, started["job"], {"choose": "900", "accounts": make})
        assert job["state"] == "done" and job["result"]["new"] == 1
        ben.fails("GET", f"/jobs/{job['id']}", 404)
        ben.fails("POST", f"/connections/{started['id']}/sync", 404)
        ben.fails("DELETE", f"/connections/{started['id']}", 404)
        (shown,) = anna.ok("GET", "/connections")
        assert not shown["has_pin"] and shown["needs_approval"] is False and "test1" not in json.dumps(shown)
        assert len(anna.ok("GET", "/accounts")) == 3
        # Automatic only with a stored PIN.
        path = f"/connections/{started['id']}"
        assert "PIN" in anna.fails("PATCH", path, json={"auto": True})
        anna.ok("PATCH", path, json={"pin": "1234", "auto": True})
        assert anna.ok("GET", "/connections")[0]["auto"]
        anna.ok("PATCH", path, json={"pin": ""})
        assert not anna.ok("GET", "/connections")[0]["auto"]
        anna.ok("DELETE", path)
        assert len(anna.ok("GET", "/accounts")) == 3 and len(anna.ok("GET", "/transactions")["items"]) == 1
    finally:
        bank.close()


def test_new_bank_account_shared_with_a_person(anna, ben, monkeypatch):
    fake = FakeEnable()
    monkeypatch.setattr(enablebanking.requests, "request", fake)
    anna.ok("PUT", "/enablebanking", json=APP)
    anna.ok(
        "POST", "/enablebanking/start", json={"bank": "DKB", "max_seconds": 15552000, "redirect_url": "https://x/eb"}
    )
    state = next(b for m, p, b in fake.calls if p == "/auth")["state"]
    job = anna.ok("POST", "/enablebanking/finish", json={"code": "c1", "state": state})
    other = next(u["id"] for u in anna.ok("GET", "/users") if u["username"] == "Ben")
    make = lambda p: {
        a["external_id"]: {"action": "create", "people": [other], "space_name": "Wir beide", "name": "Haushalt"}
        for a in p["accounts"]
    }
    result = play(anna, job, {"accounts": make})["result"]
    (seen,) = ben.ok("GET", "/accounts")
    assert (seen["name"], seen["space"], seen["fetched_by"]) == ("Haushalt", "Wir beide", "Anna")
    assert result["spaces"] == [seen["space_id"]] and result["new"] == 2
    assert len(ben.ok("GET", "/transactions")["items"]) == 2
    assert ben.ok("GET", "/me")["start"] == seen["space_id"]  # Ben's own space is empty
    # Ben can work with it, but not take it away from the person who fetches it.
    mine = ben.ok("GET", "/me")["spaces"][0]["id"]
    body = {"name": "Haushalt", "kind": "giro", "space_id": mine}
    assert "Anna" in ben.fails("PUT", f"/accounts/{seen['id']}", json=body)
    # The bank login stays Anna's.
    assert ben.ok("GET", "/connections") == []


def test_product_id(anna, ben):
    settings.fints_product_id = ""
    body = {"provider": "fints", "name": "DKB", "login": "x", "pin": "x", "blz": "12030000", "url": "https://x"}
    assert "Produkt-ID" in anna.fails("POST", "/connections", json=body)
    ben.fails("PUT", "/settings/fints-product-id", 403, json={"value": "ABC"})
    anna.ok("PUT", "/settings/fints-product-id", json={"value": "ABC123"})
    assert ben.ok("GET", "/bank-options")["fints_product_id"]


def test_enable_banking_over_the_api(anna, ben, monkeypatch):
    fake = FakeEnable()
    monkeypatch.setattr(enablebanking.requests, "request", fake)
    anna.fails("GET", "/enablebanking/banks")
    anna.ok("PUT", "/enablebanking", json=APP)
    assert anna.ok("GET", "/bank-options")["enablebanking"] == "app-1"
    ben.fails("GET", "/enablebanking/banks")  # everyone has their own access
    start = {"bank": "DKB", "max_seconds": 15552000, "redirect_url": "https://guru.home/eb"}
    assert anna.ok("POST", "/enablebanking/start", json=start)["url"].startswith("https://bank")
    sent = next(b for m, p, b in fake.calls if p == "/auth")
    assert sent["redirect_url"] == "https://guru.home/eb" and sent["access"]["valid_until"]
    finish = {"code": "c1", "state": sent["state"]}
    ben.fails("POST", "/enablebanking/finish", json=finish)
    job = anna.ok("POST", "/enablebanking/finish", json=finish)
    make = lambda p: {a["external_id"]: {"action": "create", "space_id": space(anna)} for a in p["accounts"]}
    assert play(anna, job, {"accounts": make})["result"]["new"] == 2
    anna.fails("POST", "/enablebanking/finish", json=finish)  # used up
    (c,) = anna.ok("GET", "/connections")
    assert c["auto"] and c["days_left"] > 1000
    # Renewing keeps the connection and its accounts.
    anna.ok("POST", "/enablebanking/start", json=start | {"connection_id": c["id"]})
    sent = [b for m, p, b in fake.calls if p == "/auth"][-1]
    job = anna.ok("POST", "/enablebanking/finish", json={"code": "c2", "state": sent["state"]})
    assert play(anna, job, {})["result"] == {"new": 0, "known": 2, "unsure": 0, "depots": 0, "accounts": ["Girokonto"], "spaces": [1]}
    assert len(anna.ok("GET", "/connections")) == 1


def test_strangers_cannot_send_large_requests(anna):
    piece = b"a" * 2**20
    with client() as stranger:
        for path, kind in (("/login", "application/json"), ("/import/file", "multipart/form-data; boundary=b")):
            assert "zu groß" in stranger.fails("POST", path, 413, content=piece * 3)
            # Without a length it only shows on the way.
            assert "zu groß" in stranger.fails(
                "POST", path, 413, content=(piece for _ in range(3)), headers={"Content-Type": kind}
            )
        stranger.fails("POST", "/import/file", 401, files={"file": b"x"})
    # Three of them are fine for someone who is logged in; the file itself is nonsense.
    assert "zu groß" not in anna.fails("POST", "/import/file", files={"file": piece * 3})


def test_odd_numbers(anna):
    new = {"account_id": account(anna), "date": "2026-12-01", "amount": 1, "payee": "x", "category_id": 0}
    anna.fails("POST", "/transactions", 404, json=new)
    assert "zu groß" in anna.fails("GET", f"/transactions/{10**30}", 422)
