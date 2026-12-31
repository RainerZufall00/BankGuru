"""Whole fetches, from the job down to the wire, against simulated banks."""

import base64
import json
import sqlite3
import time
from datetime import date, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fakefints import GIRO, SAVE, FakeBank

from moneander import security
from moneander.banking import comdirect, enablebanking, service
from moneander.ingest import Booking, ingest

D1, D2 = (date.today() - timedelta(days=n) for n in (5, 3))


@pytest.fixture
def bank():
    b = FakeBank()
    b.book(GIRO, (f"{D1:%y%m%d}", "D54,23", "REWE Markt GmbH", "Einkauf"), (f"{D2:%y%m%d}", "D7,00", "Kiosk", "Eis"))
    b.book(GIRO, (f"{D2:%y%m%d}", "C3506,00", "Muster GmbH", "Gehalt 12/2026"))
    yield b
    b.close()


def connection(conn, user, provider, config=None, secrets=None, **columns):
    columns = {"user_id": user, "provider": provider, "name": "Testbank", "config": json.dumps(config or {}),
               "secrets": security.encrypt(secrets or {})} | columns  # fmt: skip
    marks = ",".join("?" * len(columns))
    return conn.execute(
        f"INSERT INTO connections ({','.join(columns)}) VALUES ({marks})", tuple(columns.values())
    ).lastrowid


def fints(conn, world, bank, pin="1234", **more):
    secrets = {"login": "test1"} | ({"pin": pin} if pin else {})
    return connection(conn, world.anna, "fints", {"blz": "12030000", "url": bank.url}, secrets, **more)


def drive(job, answers=(), limit=20):
    """Plays the user: answers = functions or values by prompt kind, in order."""
    answers, seen = list(answers), []
    end = time.monotonic() + limit
    while time.monotonic() < end:
        view = job.view()
        prompt = view["prompt"]
        if view["state"] in ("done", "error") and job.finished_at:
            return seen
        if prompt and prompt["id"] not in [s["id"] for s in seen]:
            seen.append(prompt)
            if prompt["kind"] != "approve":
                kind, value = answers.pop(0)
                assert kind == prompt["kind"], prompt
                assert job.answer(prompt["id"], value(prompt) if callable(value) else value)
        time.sleep(0.01)
    raise AssertionError(f"job hangs: {job.view()}")


def create_all(space):
    return lambda p: {a["external_id"]: {"action": "create", "space_id": space, "name": a["name"]} for a in p["accounts"]}


def row(conn, cid):
    return conn.execute("SELECT * FROM connections WHERE id = ?", (cid,)).fetchone()


# --- FinTS --------------------------------------------------------------------------------


def test_fints_without_approval(conn, world, bank):
    cid = fints(conn, world, bank)
    job = service.start(cid, world.anna)
    seen = drive(job, [("choose", "900"), ("accounts", create_all(world.anna_space))])
    assert job.state == "done", job.message
    assert [o["label"] for o in seen[0]["options"]] == ["Freigabe per App", "photoTAN"]
    assert [(a["name"], a["kind"], a["iban"]) for a in seen[1]["accounts"]] == [
        ("Girokonto", "giro", GIRO), ("Tagesgeld", "savings", SAVE), ("Depot", "depot", None),
    ]  # fmt: skip
    assert job.result["new"] == 3
    got = [(t["date"], t["amount"], t["payee"], t["category"]) for t in world.txs()]
    assert got == [
        (str(D1), -5423, "REWE Markt GmbH", "Lebensmittel"),
        (str(D2), -700, "Kiosk", None),
        (str(D2), 350600, "Muster GmbH", "Gehalt"),
    ]
    accounts = {a["name"]: a for a in conn.execute("SELECT * FROM accounts")}
    assert accounts["Girokonto"]["balance"] == 123456 and accounts["Girokonto"]["balance_at"] == "2026-12-20"
    assert accounts["Depot"]["balance"] == 105525 and not accounts["Depot"]["in_stats"]
    (h,) = conn.execute("SELECT * FROM holdings").fetchall()
    assert (h["isin"], h["name"], h["quantity"], h["value"]) == ("IE00B4L5Y983", "ISHSIII-CORE MSCI WLD", "10.5", 105525)
    # First fetch reaches back as far as is possible without an extra approval.
    assert bank.ranges[0][1] == f"{date.today() - timedelta(days=89):%Y%m%d}"
    assert row(conn, cid)["needs_approval"] == 0

    # Second time: no questions, nothing doubled, short period, one login.
    logins = bank.logins
    bank.book(GIRO, (f"{D2:%y%m%d}", "D7,00", "Kiosk", "Eis"))  # a second, identical booking
    job = service.start(cid, world.anna)
    assert drive(job) == [] and job.result["new"] == 1 and job.result["known"] == 3
    assert bank.logins == logins + 1
    assert bank.ranges[-2] == (GIRO, f"{D2 - timedelta(days=10):%Y%m%d}")
    # Now it may run alone.
    conn.execute("UPDATE connections SET auto = 1, last_try = NULL WHERE id = ?", (cid,))
    (job,) = service.run_due()
    drive(job)
    assert job.state == "done" and service.run_due() == []


def test_fints_approval_at_every_login(conn, world, bank):
    bank.approval = "login"
    cid = fints(conn, world, bank, pin=None, auto=1)
    job = service.start(cid, world.anna)
    seen = drive(job, [("pin", "1234"), ("choose", "900"), ("accounts", create_all(world.anna_space))])
    assert job.state == "done", job.message
    assert [s["kind"] for s in seen] == ["pin", "choose", "approve", "accounts"]
    assert "Login" in seen[2]["text"]
    assert len(world.txs()) == 3
    after = row(conn, cid)
    # Learned: only on demand. And the PIN was not kept.
    assert (after["needs_approval"], after["auto"]) == (1, 0)
    assert "pin" not in security.decrypt(after["secrets"])
    conn.execute("UPDATE connections SET auto = 1, last_try = NULL WHERE id = ?", (cid,))
    assert service.run_due() == []


def test_pauses_between_questions_to_the_bank_after_an_answer(conn, world):
    job = service.Job(1, world.anna, True)
    job._event.set()  # as after an answered PIN prompt
    asked = []

    def approved():
        asked.append(time.monotonic())
        return len(asked) == 3

    start = time.monotonic()
    job.approval("Bitte bestätigen", approved, 0.1, 0.05)
    assert asked[0] - start >= 0.1 and asked[2] - asked[0] >= 0.1


def test_fints_tan(conn, world, bank):
    bank.approval = "tan"
    cid = fints(conn, world, bank)
    job = service.start(cid, world.anna)
    drive(job, [("choose", "901"), ("accounts", create_all(world.anna_space)), ("tan", "123456"), ("tan", " 123456 ")])
    assert job.state == "done", job.message
    assert len(world.txs()) == 3 and row(conn, cid)["needs_approval"] == 1


def test_fints_bank_starts_asking_during_automatic_fetch(conn, world, bank):
    cid = fints(conn, world, bank)
    drive(service.start(cid, world.anna), [("choose", "900"), ("accounts", create_all(world.anna_space))])
    bank.approval = "login"
    conn.execute("UPDATE connections SET auto = 1, last_try = NULL WHERE id = ?", (cid,))
    (job,) = service.run_due()
    drive(job)
    after = row(conn, cid)
    assert job.state == "error" and "Freigabe" in after["last_error"]
    assert (after["auto"], after["needs_approval"]) == (0, 1)


def test_fints_takes_only_five_characters_as_version(conn, world, bank, monkeypatch):
    monkeypatch.setattr("moneander.banking.fints.__version__", "0.10.0")
    job = service.start(fints(conn, world, bank), world.anna)
    drive(job, [("choose", "900"), ("accounts", create_all(world.anna_space))])
    assert job.state == "done", job.message


def test_fints_wrong_pin_is_forgotten(conn, world, bank):
    cid = fints(conn, world, bank, pin="9999", auto=1)
    job = service.start(cid, world.anna)
    drive(job)
    after = row(conn, cid)
    assert job.state == "error" and "PIN" in job.message and after["auto"] == 0
    assert security.decrypt(after["secrets"]) == {"login": "test1"}


def test_fints_cancel_and_unreachable(conn, world, bank):
    bank.approval, bank.approve_after = "login", 10**6
    cid = fints(conn, world, bank)
    job = service.start(cid, world.anna)
    assert service.start(cid, world.anna) is job  # never two at once
    while not (job.prompt and job.prompt["kind"] == "approve"):
        if job.prompt:
            job.answer(job.prompt["id"], "900")
        time.sleep(0.01)
    assert not job.answer(job.prompt["id"], "x")
    job.cancel()
    drive(job)
    assert job.state == "error" and "abgebrochen" in job.message
    bank.close()
    job = service.start(cid, world.anna)
    drive(job)
    assert "nicht erreichbar" in job.message


def test_a_fetch_always_ends(conn, world, bank, monkeypatch):
    """Even when the database cannot be reached; else no other fetch would ever start."""
    cid = fints(conn, world, bank)

    def broken():
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(service, "connect", broken)
    job = service.start(cid, world.anna, pin="9876")
    drive(job)
    assert job.state == "error" and "Unerwarteter" in job.message
    assert job.finished_at and job.pin is None and service.running_job(cid) is None


def test_fints_links_existing_account_and_ignores_others(conn, world, bank):
    mine = world.account(world.family, "Haushalt", iban=GIRO)
    foreign = world.account(world.ben_space, "Bens Konto")
    cid = fints(conn, world, bank)

    def answer(prompt):
        assert (prompt["accounts"][0]["suggestion"], prompt["accounts"][0]["match"]) == ("link", mine)
        assert foreign not in [e["id"] for e in prompt["existing"]]
        ids = [a["external_id"] for a in prompt["accounts"]]
        return {ids[0]: {"action": "link", "account_id": mine}, ids[1]: {"action": "link", "account_id": foreign}}

    job = service.start(cid, world.anna)
    drive(job, [("choose", "900"), ("accounts", answer)])
    assert job.state == "done" and len(world.txs(mine)) == 3 and world.txs(foreign) == []
    assert drive(service.start(cid, world.anna)) == []  # the ignored ones are not asked again


def test_fints_continues_an_account_from_actual(conn, world, bank):
    """What Actual brought stays as it is, and only what is missing comes from the bank."""
    mine = world.account(world.anna_space, "DKB Giro")
    fun = world.category(world.anna_space, "Freizeit & Sport")
    old = [
        Booking(str(D1 - timedelta(days=40)), -4000, "Tankstelle", ""),
        Booking(str(D1 - timedelta(days=1)), -5423, "Rewe", ""),  # typed in by hand, a day earlier
        Booking(str(D2), -700, "Kiosk", "Eis"),
    ]
    ingest(conn, mine, old, "actual")
    conn.execute("UPDATE transactions SET category_id = ?, cat_source = 'import'", (fun,))
    conn.execute("UPDATE accounts SET sync_from = ? WHERE id = ?", (str(D2 - timedelta(days=7)), mine))
    cid = fints(conn, world, bank)

    def answer(prompt):
        assert [a["suggestion"] for a in prompt["accounts"]] == ["ask", "ask", "create"]  # the last is the depot
        return {prompt["accounts"][0]["external_id"]: {"action": "link", "account_id": mine}}

    job = service.start(cid, world.anna)
    drive(job, [("choose", "900"), ("accounts", answer)])
    assert (job.result["new"], job.result["known"], job.result["unsure"]) == (1, 2, 0)
    assert bank.ranges[0][1] == f"{D2 - timedelta(days=7):%Y%m%d}"  # not the whole three months
    assert [(t["amount"], t["category"]) for t in world.txs(mine)] == [
        (-4000, "Freizeit & Sport"), (-5423, "Freizeit & Sport"), (-700, "Freizeit & Sport"), (350600, "Gehalt"),
    ]  # fmt: skip
    assert conn.execute("SELECT iban, balance FROM accounts WHERE id = ?", (mine,)).fetchone()[:] == (GIRO, 123456)
    assert drive(service.start(cid, world.anna)) == [] and len(world.txs(mine)) == 4


# --- comdirect ----------------------------------------------------------------------------


class Reply:
    def __init__(self, body=None, status=200, headers=None):
        self.body, self.status_code, self.headers, self.ok = body, status, headers or {}, status < 400

    def json(self):
        if self.body is None:
            raise ValueError
        return self.body


def remittance(*lines):
    return "".join(f"{i:02}{line:<35}" for i, line in enumerate(lines, 1))


class FakeComdirect:
    def __init__(self, typ="P_TAN_PUSH"):
        self.typ, self.polls, self.calls, self.token = typ, 0, [], None
        self.approves = True

    def post(self, url, data, headers, timeout):
        assert url == "https://api.comdirect.de/oauth/token"
        assert (data["client_id"], data["client_secret"]) == ("id", "geheim")
        if data["grant_type"] == "password":
            if data["password"] != "123456":
                return Reply({"error": "invalid_grant"}, 400)
            self.token = "first"
        else:
            assert data == {"grant_type": "cd_secondary", "token": "first", "client_id": "id", "client_secret": "geheim"}
            assert self.active
            self.token = "second"
        return Reply({"access_token": self.token})

    def delete(self, url, headers, timeout):
        self.calls.append("logout")
        return Reply(status=204)

    active = False

    def request(self, method, url, json=None, params=None, headers=None, timeout=None):
        import json as j

        path = url.removeprefix("https://api.comdirect.de")
        self.calls.append(f"{method} {path}")
        assert headers["Authorization"] == f"Bearer {self.token}"
        assert j.loads(headers["x-http-request-info"])["clientRequestId"]["sessionId"]
        session = "/api/session/clients/user/v1/sessions"
        if path == session:
            return Reply([{"identifier": "S1", "sessionTanActive": False, "activated2FA": False}])
        if path == f"{session}/S1/validate":
            assert json == {"identifier": "S1", "sessionTanActive": True, "activated2FA": True}
            info = {"id": "77", "typ": self.typ, "availableTypes": ["P_TAN", "P_TAN_PUSH"]}
            if self.typ == "P_TAN_PUSH":
                info["link"] = {"href": "/api/session/v1/challenges/77/status", "rel": "related", "method": "GET"}
            else:
                info["challenge"] = base64.b64encode(b"PNG").decode()
            return Reply({}, 201, {"x-once-authentication-info": j.dumps(info)})
        if path == "/api/session/v1/challenges/77/status":
            self.polls += 1
            return Reply({"status": "AUTHENTICATED" if self.approves and self.polls > 1 else "PENDING"})
        if (method, path) == ("PATCH", f"{session}/S1"):
            assert j.loads(headers["x-once-authentication-info"]) == {"id": "77"}
            if self.typ == "P_TAN" and headers["x-once-authentication"] != "654321":
                return Reply({}, 422)
            self.active = True
            return Reply({})
        assert self.token == "second"
        if path == "/api/banking/clients/user/v2/accounts/balances":
            return Reply({"values": [{"accountId": "A1", "balance": {"value": "1", "unit": "EUR"}, "account": {
                "iban": GIRO, "accountType": {"key": "CA", "text": "Girokonto"}}}]})  # fmt: skip
        if path == "/api/banking/v2/accounts/A1/balances":
            return Reply({"balance": {"value": "2000.05", "unit": "EUR"}})
        if path == "/api/brokerage/clients/user/v3/depots":
            return Reply({"values": [{"depotId": "D1", "depotDisplayId": "9988"}]})
        if path == "/api/brokerage/v3/depots/D1/positions":
            return Reply({"values": [{"positionId": "p", "wkn": "A0RPWH", "quantity": {"value": "2.5"},
                "currentValue": {"value": "251.255"}, "instrument": {"name": "MSCI World", "isin": "IE00B4L5Y983"}}]})  # fmt: skip
        if path == "/api/banking/v1/accounts/A1/transactions":
            assert params["transactionState"] == "BOOKED" and params["min-bookingDate"] <= str(D1)
            values = [
                self.tx(-85, creditor={"holderName": "Stadtwerke", "iban": SAVE}, text=remittance(
                    "Abschlag Dezember", "End-to-End-Ref.:", "nicht angegeben", "CORE / Mandatsref.:", "M1",
                    "Gläubiger-ID:", "DE93ZZZ00000078611")),
                self.tx(-23.45, text=remittance("EDEKA Schmidt//HAMBURG/DE", "2026-12-01T18:01:02 KFN 1")),
                self.tx(50, deptor={"holderName": "Oma"}, text=remittance("Geschenk")),
            ]  # fmt: skip
            first = params["paging-first"]
            return Reply({"paging": {"index": first, "matches": 3}, "values": values[first : first + 2]})
        raise AssertionError(path)

    @staticmethod
    def tx(amount, text, **sides):
        return {"reference": "r", "bookingStatus": "BOOKED", "bookingDate": str(D1), "remittanceInfo": text,
                "amount": {"value": str(amount), "unit": "EUR"}, "transactionType": {"key": "X", "text": "Umsatz"},
                "remitter": None, "deptor": None, "creditor": None} | sides  # fmt: skip


COMDIRECT_LOGIN = {"login": "4711", "pin": "123456", "client_id": "id", "client_secret": "geheim"}


@pytest.fixture
def api(monkeypatch):
    fake = FakeComdirect()
    monkeypatch.setattr(comdirect.requests, "Session", lambda: fake)
    monkeypatch.setattr(service.Job.approval, "__defaults__", (0.01, 0.01))
    return fake


def test_comdirect(conn, world, api):
    cid = connection(conn, world.anna, "comdirect", secrets=COMDIRECT_LOGIN, auto=1)
    job = service.start(cid, world.anna)
    seen = drive(job, [("accounts", create_all(world.anna_space))])
    assert job.state == "done", job.message
    assert [s["kind"] for s in seen] == ["approve", "accounts"] and api.polls == 2
    got = {t["amount"]: t for t in world.txs()}
    power, food, gran = got[-8500], got[-2345], got[5000]
    assert (power["payee"], power["purpose"], power["creditor_id"]) == ("Stadtwerke", "Abschlag Dezember", "DE93ZZZ00000078611")
    assert power["category"] == "Strom, Gas & Wasser" and food["category"] == "Lebensmittel"
    assert gran["payee"] == "Oma"
    values = {a["name"]: a["balance"] for a in conn.execute("SELECT * FROM accounts")}
    assert values == {"Girokonto": 200005, "Depot 9988": 25126}
    assert api.calls[-1] == "logout"
    assert (row(conn, cid)["auto"], row(conn, cid)["needs_approval"]) == (0, 1)


def test_comdirect_photo_tan(conn, world, api):
    api.typ = "P_TAN"
    job = service.start(connection(conn, world.anna, "comdirect", secrets=COMDIRECT_LOGIN), world.anna)
    seen = drive(job, [("tan", "654321"), ("accounts", create_all(world.anna_space))])
    assert job.state == "done" and seen[0]["image"] == "data:image/png;base64," + base64.b64encode(b"PNG").decode()


def test_comdirect_warns_before_the_lock(conn, world, api, monkeypatch):
    api.approves = False
    monkeypatch.setattr(service, "ANSWER_SECONDS", 0.05)
    cid = connection(conn, world.anna, "comdirect", secrets=COMDIRECT_LOGIN)
    for _ in range(3):
        job = service.start(cid, world.anna)
        drive(job)
        assert "nicht rechtzeitig" in job.message
    count = len([c for c in api.calls if c.endswith("validate")])
    job = service.start(cid, world.anna)
    monkeypatch.setattr(service, "ANSWER_SECONDS", 5)
    seen = drive(job, [("choose", "")])
    assert "sperrt" in seen[0]["text"] and job.state == "error"
    assert len([c for c in api.calls if c.endswith("validate")]) == count == 3


def test_comdirect_wrong_pin(conn, world, api):
    cid = connection(conn, world.anna, "comdirect", secrets=COMDIRECT_LOGIN | {"pin": "000000"})
    job = service.start(cid, world.anna)
    drive(job)
    assert "abgelehnt" in job.message and "pin" not in security.decrypt(row(conn, cid)["secrets"])


# --- Enable Banking -----------------------------------------------------------------------

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
APP = {
    "app_id": "app-1",
    "private_key": KEY.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode(),
}


class FakeEnable:
    def __init__(self):
        self.calls, self.error = [], None

    def __call__(self, method, url, json=None, params=None, headers=None, timeout=None):
        token = headers["Authorization"].removeprefix("Bearer ")
        claims = jwt.decode(token, KEY.public_key(), algorithms=["RS256"], audience="api.enablebanking.com")
        assert claims["iss"] == "enablebanking.com" and jwt.get_unverified_header(token)["kid"] == "app-1"
        path = url.removeprefix("https://api.enablebanking.com")
        self.calls.append((method, path, json or params))
        if self.error:
            return Reply(*self.error)
        if path == "/aspsps":
            return Reply({"aspsps": [{"name": "DKB", "country": "DE", "maximum_consent_validity": 15552000}]})
        if path == "/auth":
            return Reply({"url": "https://bank.example/login", "authorization_id": "x"})
        if path == "/sessions":
            return Reply({"session_id": "s1", "access": {"valid_until": "2099-01-01T00:00:00+00:00"}, "accounts": [
                {"uid": "u1", "identification_hash": "h1", "account_id": {"iban": GIRO}, "name": "Girokonto",
                 "cash_account_type": "CACC", "currency": "EUR"}]})  # fmt: skip
        if path == "/accounts/u1/balances":
            return Reply({"balances": [
                {"balance_type": "ITAV", "balance_amount": {"amount": "9.99", "currency": "EUR"}},
                {"balance_type": "CLBD", "balance_amount": {"amount": "-12.30", "currency": "EUR"}, "reference_date": str(D2)},
            ]})  # fmt: skip
        if path == "/accounts/u1/transactions":
            if "continuation_key" not in params:
                return Reply({"continuation_key": "c2", "transactions": [
                    self.tx("54.23", "DBIT", creditor={"name": "REWE Markt GmbH"}),
                    self.tx("1.00", "DBIT", status="PDNG")]})  # fmt: skip
            return Reply({"transactions": [self.tx("3506.00", "CRDT", debtor={"name": "Muster GmbH"})]})
        raise AssertionError(path)

    @staticmethod
    def tx(amount, sign, status="BOOK", **sides):
        return {"transaction_amount": {"amount": amount, "currency": "EUR"}, "credit_debit_indicator": sign,
                "status": status, "booking_date": str(D1), "remittance_information": ["Zeile 1", "Zeile 2"],
                "creditor": None, "debtor": None, "creditor_account": None, "debtor_account": None} | sides  # fmt: skip


@pytest.fixture
def enable(monkeypatch):
    fake = FakeEnable()
    monkeypatch.setattr(enablebanking.requests, "request", fake)
    return fake


def test_enable_banking(conn, world, enable):
    enablebanking.check_key(APP["app_id"], APP["private_key"])
    assert enablebanking.banks(APP) == [{"name": "DKB", "max_seconds": 15552000}]
    url, until = enablebanking.start(APP, "DKB", 15552000, "state1", "https://guru.example/api/eb/callback")
    assert url.startswith("https://bank") and until[:10] == str(date.today() + timedelta(days=180))
    state = enablebanking.finish(APP, "code1")
    conn.execute("INSERT INTO user_secrets VALUES (?, 'enablebanking', ?)", (world.anna, security.encrypt(APP)))
    cid = connection(conn, world.anna, "enablebanking", state=security.encrypt(state), valid_until=state["valid_until"])
    job = service.start(cid, world.anna)
    drive(job, [("accounts", create_all(world.anna_space))])
    assert job.state == "done", job.message
    assert [(t["amount"], t["payee"], t["purpose"]) for t in world.txs()] == [
        (-5423, "REWE Markt GmbH", "Zeile 1 Zeile 2"), (350600, "Muster GmbH", "Zeile 1 Zeile 2"),
    ]  # fmt: skip
    assert conn.execute("SELECT balance, balance_at FROM accounts").fetchone()[:] == (-1230, str(D2))
    # No approval was needed, so it can run in the background.
    conn.execute("UPDATE connections SET auto = 1, last_try = NULL")
    (job,) = service.run_due()
    drive(job)
    assert job.result["new"] == 0 and job.result["known"] == 2
    enable.error = ({"error": "EXPIRED_SESSION"}, 401)
    job = service.start(cid, world.anna)
    drive(job)
    assert "abgelaufen" in job.message


def test_enable_banking_bad_key_and_expired(conn, world, enable):
    with pytest.raises(enablebanking.BankError, match="Schlüssel"):
        enablebanking.check_key("app-1", "kein Schlüssel")
    conn.execute("INSERT INTO user_secrets VALUES (?, 'enablebanking', ?)", (world.anna, security.encrypt(APP)))
    cid = connection(conn, world.anna, "enablebanking", valid_until="2026-01-01T00:00:00")
    job = service.start(cid, world.anna)
    drive(job)
    assert "abgelaufen" in job.message and enable.calls == []


def test_same_account_from_two_sources_is_not_doubled(conn, world, bank, enable):
    """Moving a Giro account from FinTS to Enable Banking keeps its history clean."""
    cid = fints(conn, world, bank)
    drive(service.start(cid, world.anna), [("choose", "900"), ("accounts", create_all(world.anna_space))])
    giro = conn.execute("SELECT id FROM accounts WHERE iban = ?", (GIRO,)).fetchone()[0]
    conn.execute("INSERT INTO user_secrets VALUES (?, 'enablebanking', ?)", (world.anna, security.encrypt(APP)))
    state = enablebanking.finish(APP, "c")
    eb = connection(conn, world.anna, "enablebanking", state=security.encrypt(state), valid_until=state["valid_until"])
    job = service.start(eb, world.anna)

    def take_over(prompt):
        (account,) = prompt["accounts"]
        assert (account["suggestion"], account["match"]) == ("link", giro)
        assert {e["id"]: e["source"] for e in prompt["existing"]}[giro] == "Testbank"
        return {"h1": {"action": "link", "account_id": giro}}

    drive(job, [("accounts", take_over)])
    assert job.result["new"] == 0 and job.result["known"] == 2 and len(world.txs(giro)) == 3
    # From now on only one connection feeds it; the depot stays with FinTS.
    feeds = conn.execute("SELECT connection_id FROM bank_accounts WHERE account_id = ?", (giro,)).fetchall()
    assert [f[0] for f in feeds] == [eb]


def test_stored_logins_are_unreadable(conn, world, bank, tmp_path):
    fints(conn, world, bank, pin="geheime-pin")
    raw = b"".join(p.read_bytes() for p in (tmp_path / "data").glob("moneander.sqlite*"))
    assert b"geheime-pin" not in raw and b"test1" not in raw
    assert (tmp_path / "config/moneander.key").stat().st_mode & 0o077 == 0
