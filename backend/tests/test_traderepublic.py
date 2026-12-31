"""Trade Republic against a simulated server: login, a login that holds, prices, refusals."""

import asyncio
import json
import time

import pytest
import requests
from test_banks import connection, drive, row

from moneander import depots, security
from moneander.banking import service

HOST = "https://api.traderepublic.com"
ETF, STOCK, BOND, ODD = "IE00B4L5Y983", "DE0007164600", "XS2010029663", "LU0000000001"


class FakeTrade:
    def __init__(self):
        self.pin, self.polls, self.logins, self.calls = "1234", 0, 0, []
        self.refuse, self.alive, self.account_status, self.action = None, True, 200, None
        self.status, self.headers, self.silent = "CONFIRMED", {}, ()

    def request(self, session, method, url, json=None, data=None, headers=None, timeout=None, **more):
        assert timeout and url.startswith(HOST)
        path = url.removeprefix(HOST)
        self.calls.append(f"{method} {path}")
        if path == "/api/v2/auth/web/login":
            self.headers = headers
            assert json["phoneNumber"] == "+491701234567"
            if self.refuse:
                return reply({"errors": [{"errorCode": self.refuse[1]}]}, self.refuse[0])
            if json["pin"] != self.pin:
                return reply({"errors": [{"errorCode": "AUTHENTICATION_ERROR"}]}, 401)
            self.logins += 1
            return reply({"processId": "p1"})
        if path == "/api/v2/auth/web/login/processes/p1/authenticator-verification":
            assert json == {"code": "123456"}
            session.cookies.set("tr_session", "sitzung-eins", domain=".traderepublic.com")
            return reply({})
        if path == "/api/v2/auth/web/login/processes/p1":
            self.polls += 1
            if self.polls < 3:
                return reply({"status": "PENDING", "requiredAction": self.action})
            session.cookies.set("tr_session", "sitzung-eins", domain=".traderepublic.com")
            return reply({"status": self.status})
        assert session.cookies.get("tr_session") == "sitzung-eins"
        if path == "/api/v1/auth/web/session":
            return reply({}, 200 if self.alive else 401)
        if path == "/api/v2/auth/account":
            return reply({"securitiesAccountNumber": "0123456701"}, self.account_status)
        raise AssertionError(path)

    async def connect(self, url, ssl, additional_headers):
        assert url == "wss://api.traderepublic.com" and additional_headers["Cookie"] == "tr_session=sitzung-eins"
        return Socket(self)

    def answer(self, question):
        kind, isin = question["type"], str(question.get("id", "")).split(".")[0]
        if kind == "compactPortfolioByType":
            assert question["secAccNo"] == "0123456701"
            return {"categories": [
                {"positions": [{"isin": ETF, "netSize": "2.5", "averageBuyIn": "90"},
                               {"isin": STOCK, "netSize": "3", "averageBuyIn": "200"}]},
                {"positions": [{"isin": BOND, "netSize": "1000", "averageBuyIn": "0.95"},
                               {"isin": ODD, "netSize": "4", "averageBuyIn": "10"}]},
            ]}  # fmt: skip
        if kind == "cash":
            return [{"accountNumber": "1", "currencyId": "EUR", "amount": 12.34}]
        if kind == "instrument":
            names = {ETF: "MSCI World", STOCK: "SAP", BOND: "Mai 2030", ODD: "Fonds"}
            return {"shortName": names[isin], "exchangeIds": [] if isin == ODD else ["LSX", "TDG"]}
        if kind == "ticker":
            assert question["id"].endswith(".LSX")
            return {"last": {"price": {ETF: "100.5", STOCK: "150.255", BOND: "97"}[isin]}}
        raise AssertionError(kind)  # above all: no orders


class Socket:
    def __init__(self, bank):
        self.bank, self.close_code, self.queue = bank, None, asyncio.Queue()

    async def send(self, text):
        word, number, *rest = text.split(" ", 2)
        if word == "connect":
            return await self.queue.put("connected")
        if word == "sub":
            question = json.loads(rest[0])
            if question["type"] in self.bank.silent:
                return None
            await self.queue.put(f"{number} A {json.dumps(self.bank.answer(question))}")

    async def recv(self):
        return await self.queue.get()

    async def close(self):
        self.close_code = 1000


def reply(body, status=200):
    r = requests.Response()
    r.status_code, r._content = status, json.dumps(body).encode()
    return r


@pytest.fixture
def trade(monkeypatch):
    fake = FakeTrade()
    monkeypatch.setattr(requests.Session, "request", lambda session, *a, **k: fake.request(session, *a, **k))
    monkeypatch.setattr("pytr.api.websockets.connect", fake.connect)
    monkeypatch.setattr(service.Job.approval, "__defaults__", (0.01, 0.01))
    return fake


def connect_trade(conn, world, pin="1234", **more):
    secrets = {"login": "+491701234567"} | ({"pin": pin} if pin else {})
    return connection(conn, world.anna, "traderepublic", secrets=secrets, **more)


def into(space):
    return "accounts", lambda p: {a["external_id"]: {"action": "create", "space_id": space} for a in p["accounts"]}


def test_login_holds_for_a_day(conn, world, trade):
    cid = connect_trade(conn, world, pin=None)
    job = service.start(cid, world.anna, pin="1234")
    seen = drive(job, [into(world.anna_space)])
    assert job.state == "done", job.message
    assert [s["kind"] for s in seen] == ["approve", "accounts"] and job.result["depots"] == 1
    held = {h["isin"]: h for h in conn.execute("SELECT * FROM holdings")}
    assert {i: h["value"] for i, h in held.items()} == {ETF: 25125, STOCK: 45077, BOND: 97000, ODD: 4000}
    assert held[ETF]["cost"] == 22500 and held[ODD]["as_of"] is None and "Kaufpreis" in job.notes[0]
    assert conn.execute("SELECT balance FROM accounts WHERE kind = 'depot'").fetchone()[0] == 172436
    stored = row(conn, cid)
    assert "sitzung-eins" not in stored["state"] and "pin" not in security.decrypt(stored["secrets"])
    assert set(trade.headers) >= {"X-TR-Device-Info", "X-TR-App-Version"}

    # Now without anybody: the login still holds and no PIN is needed.
    conn.execute("UPDATE connections SET last_try = NULL")
    (job,) = service.run_due()
    drive(job)
    assert job.state == "done" and trade.logins == 1

    # Trade Republic ended the login: nothing reaches the phone, and it is not tried again.
    trade.alive = False
    conn.execute("UPDATE connections SET last_try = NULL")
    (job,) = service.run_due()
    drive(job)
    conn.execute("UPDATE connections SET last_try = NULL")
    assert job.state == "error" and trade.logins == 1 and service.run_due() == []


def test_expired_login_is_left_alone(conn, world, trade):
    cid = connect_trade(conn, world)
    conn.execute("UPDATE connections SET state = ? WHERE id = ?",
                 (security.encrypt({"cookies": [], "until": time.time() - 1}), cid))  # fmt: skip
    assert service.run_due() == [] and trade.calls == []


def test_authenticator_and_depot_number(conn, world, trade):
    trade.action, trade.account_status = "AUTHENTICATOR_VERIFICATION", 403
    job = service.start(connect_trade(conn, world), world.anna)
    drive(job, [("tan", "123 456"), into(world.anna_space), ("text", "0123456701")])
    assert job.state == "done", job.message
    assert conn.execute("SELECT count(*) FROM holdings").fetchone()[0] == 4


@pytest.mark.parametrize("refuse, words", [
    ((422, "MOBILE_APP_VERSION_NOT_SUPPORTED"), "Update von Moneander"),
    ((429, "TOO_MANY_REQUESTS"), "Zu viele Versuche"),
    ((400, "MISSING_REQUIRED_HEADER"), "MISSING_REQUIRED_HEADER"),
    ((503, ""), "nicht erreichbar"),
])  # fmt: skip
def test_refused(conn, world, trade, refuse, words):
    trade.refuse = refuse
    cid = connect_trade(conn, world)
    job = service.start(cid, world.anna)
    drive(job)
    assert job.state == "error" and words in job.message
    assert "pin" in security.decrypt(row(conn, cid)["secrets"])


def test_wrong_pin_and_declined(conn, world, trade):
    cid = connect_trade(conn, world, pin="0000")
    job = service.start(cid, world.anna)
    drive(job)
    assert "abgelehnt" in job.message and "pin" not in security.decrypt(row(conn, cid)["secrets"])
    trade.status = "REJECTED"
    job = service.start(cid, world.anna, pin="1234")
    drive(job)
    assert "in der App abgelehnt" in job.message


def test_silent_prices(conn, world, trade, monkeypatch):
    trade.silent = ("cash",)
    monkeypatch.setattr("moneander.banking.traderepublic.ANSWER_SECONDS", 0.2)
    job = service.start(connect_trade(conn, world), world.anna)
    drive(job, [into(world.anna_space)])
    assert "nicht erreichbar" in job.message and conn.execute("SELECT count(*) FROM holdings").fetchone()[0] == 0


def test_takes_over_a_depot_from_files(conn, world, trade):
    depot = conn.execute(
        "INSERT INTO accounts (space_id, name, kind, in_stats) VALUES (?, 'Trade Republic', 'depot', 0)",
        (world.anna_space,),
    ).lastrowid
    from decimal import Decimal

    depots.store(conn, depot, [depots.Trade("a", "2020-01-02", ETF, "MSCI World", Decimal(2), Decimal(50), -10000)], None)
    depots.rebuild(conn, depot)
    link = lambda p: {a["external_id"]: {"action": a["suggestion"], "account_id": a["match"]} for a in p["accounts"]}
    job = service.start(connect_trade(conn, world), world.anna)
    drive(job, [("accounts", link)])
    assert job.state == "done", job.message
    points = depots.wealth(conn, [world.anna_space], None)["points"]
    assert points[0]["depots"] == 10000 and points[-1]["depots"] == 172436
    depots.rebuild(conn, depot)  # a later file must not replace what the bank says
    assert conn.execute("SELECT balance FROM accounts WHERE id = ?", (depot,)).fetchone()[0] == 172436


def test_old_database(tmp_path, monkeypatch):
    from moneander import db
    from moneander.config import settings

    monkeypatch.setattr(settings, "data_dir", tmp_path)
    everything = db.MIGRATIONS
    monkeypatch.setattr(db, "MIGRATIONS", everything[:2])
    db.init()
    old = db.connect()
    old.execute("INSERT INTO users (id, username, display_name, pw_hash) VALUES (1, 'a', 'A', 'x')")
    old.execute("INSERT INTO connections (id, user_id, provider, name) VALUES (7, 1, 'fints', 'DKB')")
    old.execute("INSERT INTO bank_accounts (connection_id, external_id, name, kind) VALUES (7, 'x', 'Giro', 'giro')")
    old.close()
    monkeypatch.setattr(db, "MIGRATIONS", everything)
    db.init()
    new = db.connect()
    assert new.execute("SELECT connection_id FROM bank_accounts").fetchone()[0] == 7
    assert new.execute("PRAGMA foreign_key_check").fetchall() == []
    new.execute("DELETE FROM connections")  # the reference still works
    assert new.execute("SELECT count(*) FROM bank_accounts").fetchone()[0] == 0
    new.close()
