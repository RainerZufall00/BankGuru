"""Trade Republic through its web login, with the community library pytr.

There is no official interface. pytr could also trade; Moneander only calls what reads. Every login is approved
in the app and ends after 24 hours at the latest. Until then further fetches need no approval.
"""

import asyncio
import hashlib
import logging
import re
import secrets
import time
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import partial

import pytr.api
import requests
from pytr.api import TradeRepublicApi, TradeRepublicError
from pytr.tickers import bond_pattern

from ..config import settings
from ..ingest import cents
from .base import BankAccount, BankError, Fetched, Holding, NeedsUser, Provider

LOGIN_SECONDS = 23.5 * 3600
ANSWER_SECONDS = 40

UNREACHABLE = "Trade Republic ist gerade nicht erreichbar. Bitte versuche es später noch einmal."
PROBLEMS = {
    "MOBILE_APP_VERSION_NOT_SUPPORTED": "Trade Republic nimmt den inoffiziellen Zugang in dieser Version nicht mehr an. "
    "Abhilfe bringt meist ein Update von Moneander. Bis dahin hilft der Import einer CSV-Datei.",
    "PROCESS_GONE": "Die Freigabe kam nicht rechtzeitig. Bitte starte den Abruf noch einmal.",
    "ALREADY_PROCESSED": "Die Anmeldung wurde in der App abgelehnt.",
    "NOT_FOUND": "Trade Republic kennt diese Anmeldung nicht mehr. Bitte starte den Abruf noch einmal.",
    "TOO_MANY_REQUESTS": "Zu viele Versuche. Warte eine Weile, bevor du es noch einmal probierst.",
    "VALIDATION_CODE_INVALID": "Der Code stimmt nicht.",
    "VALIDATION_CODE_ALREADY_USED": "Der Code wurde schon benutzt. Warte auf den nächsten.",
}

_silent = logging.getLogger("moneander.pytr")
_silent.disabled = True  # pytr logs whole answers, which contain account data


class TradeRepublic(Provider):
    def __enter__(self):
        if settings.tr_app_version:
            pytr.api.APP_VERSION = settings.tr_app_version
        self.state.setdefault("device", hashlib.sha512(secrets.token_bytes(32)).hexdigest())
        self.tr = self._client()
        if self._resume():
            return self
        self.state.pop("cookies", None)
        self.state["until"] = 0
        if not self.job.interactive:
            raise NeedsUser
        self._login()
        return self

    def _client(self) -> TradeRepublicApi:
        # The PIN is only needed for a new login; pytr insists on getting one.
        tr = TradeRepublicApi(
            self.secrets["login"], self.secrets.get("pin") or "-", use_v2_login=True, waf_token=None
        )
        tr.log = _silent
        # pytr shares these between all clients and never sets a timeout.
        tr.subscriptions, tr._previous_responses, tr._lock = {}, {}, asyncio.Lock()
        tr._stable_device_id = lambda: self.state["device"]
        tr._websession.request = partial(tr._websession.request, timeout=30)
        return tr

    # --- login ------------------------------------------------------------------------------

    def _resume(self) -> bool:
        if not self.state.get("cookies") or self.state.get("until", 0) < time.time():
            return False
        jar = self.tr._websession.cookies
        for c in self.state["cookies"]:
            jar.set(c["name"], c["value"], domain=c["domain"], path=c["path"])
        try:
            answer = self.tr._websession.get(f"{self.tr._host}/api/v1/auth/web/session")
        except requests.RequestException:
            raise BankError(UNREACHABLE) from None
        if answer.status_code in (401, 403):
            jar.clear()
            return False
        if not answer.ok:
            raise BankError(UNREACHABLE)
        self._remember()
        return True

    def _remember(self) -> None:
        self.state["cookies"] = [
            {"name": c.name, "value": c.value, "domain": c.domain, "path": c.path}
            for c in self.tr._websession.cookies
        ]
        self.job.save_state()

    def _login(self) -> None:
        if not self.secrets.get("pin"):
            self.tr.pin = self.job.ask({"kind": "pin", "text": "Bitte gib deine PIN für Trade Republic ein."})
        self.job.status("Melde dich bei Trade Republic an")
        try:
            self.tr.initiate_weblogin()
            if self.tr.weblogin_needs_authenticator:
                code = self.job.ask(
                    {"kind": "tan", "text": "Bitte gib den Code aus deiner Authenticator-App ein."}
                )
                self.tr.complete_weblogin(re.sub(r"\D", "", str(code)))
            else:
                self.job.approval("Bestätige die Anmeldung in der Trade-Republic-App.", self._confirmed)
        except requests.HTTPError as e:
            raise _problem(e.response) from None
        except requests.RequestException:
            raise BankError(UNREACHABLE) from None
        except ValueError as e:  # pytr's own words, in English
            raise BankError(_translate(str(e))) from None
        self.state["until"] = time.time() + LOGIN_SECONDS
        self._remember()

    def _confirmed(self) -> bool:
        status = self.tr._get_weblogin_process().get("status")
        if status in ("CONFIRMED", "COMPLETED"):
            return True
        if status != "PENDING":
            raise BankError(PROBLEMS["ALREADY_PROCESSED"])
        return False

    # --- reading ----------------------------------------------------------------------------

    def accounts(self) -> list[BankAccount]:
        return [BankAccount("depot", "Trade Republic", "depot")]

    def fetch(self, account: BankAccount, since: str) -> Fetched:
        self.tr._sec_acc_no = self._depot_number()
        try:
            positions, cash = asyncio.run(self._read())
        except (TimeoutError, OSError, pytr.api.websockets.WebSocketException):
            raise BankError(UNREACHABLE) from None
        except TradeRepublicError:
            raise BankError("Trade Republic hat das Depot nicht herausgegeben.") from None
        today, holdings, without = str(date.today()), [], 0
        for p in positions:
            shares, cost = Decimal(p["netSize"]), Decimal(p.get("averageBuyIn") or 0)
            if shares <= 0:
                continue
            price = p.get("price")
            without += price is None
            holdings.append(
                Holding(
                    isin=p["isin"],
                    name=p.get("name") or p["isin"],
                    quantity=str(shares),
                    value=cents(shares * (cost if price is None else price)),
                    as_of=None if price is None else today,
                    cost=cents(shares * cost),
                )
            )
        if without:
            self.job.note("Nicht für jede Position gab es einen Kurs. Dort zählt dein Kaufpreis.")
        euros = sum((Decimal(str(c["amount"])) for c in cash if c.get("currencyId") == "EUR"), Decimal(0))
        return Fetched(
            "traderepublic", [], sum(h.value for h in holdings) + cents(euros), today, holdings=holdings
        )

    def _depot_number(self) -> str:
        if not self.state.get("depot"):
            try:
                number = self.tr.settings().get("securitiesAccountNumber")
            except (requests.RequestException, ValueError):
                number = None
            # Some logins are refused here, although reading the depot works.
            number = number or self.job.ask(
                {"kind": "text", "text": "Bitte gib deine Depotnummer ein. Sie steht auf jeder Abrechnung."}
            )
            self.state["depot"] = re.sub(r"\D", "", str(number))
            self._remember()
        return self.state["depot"]

    async def _read(self) -> tuple[list[dict], list[dict]]:
        async with asyncio.timeout(ANSWER_SECONDS):
            try:
                portfolio, cash = await self._ask([await self.tr.compact_portfolio(), await self.tr.cash()])
                if portfolio is None or cash is None:
                    raise TradeRepublicError(None, None, None)
                positions = [p for group in portfolio.get("categories", []) for p in group.get("positions", [])]
                for p in positions:
                    p["isin"] = p.get("isin") or p["instrumentId"]
                details = await self._ask([await self.tr.instrument_details(p["isin"]) for p in positions])
                asked = []
                for p, about in zip(positions, details):
                    p["name"] = (about or {}).get("shortName")
                    if exchanges := (about or {}).get("exchangeIds"):
                        asked.append((p, await self.tr.ticker(p["isin"], exchange=exchanges[0])))
                for (p, _), ticker in zip(asked, await self._ask([number for _, number in asked], patience=8)):
                    try:
                        price = Decimal(str(ticker["last"]["price"]))
                    except (TypeError, KeyError, InvalidOperation):
                        continue
                    p["price"] = price / 100 if bond_pattern.search(p["name"] or "") else price  # bonds: percent
                return positions, cash
            finally:
                await self.tr.close()

    async def _ask(self, numbers: list[str], patience: float | None = None) -> list:
        """The answers in the order of the questions; None for one that failed or, with patience, did not come."""
        answers, open_ = {}, set(numbers)
        try:
            async with asyncio.timeout(patience):
                while open_:
                    try:
                        number, _, answer = await self.tr.recv()
                    except TradeRepublicError as e:
                        open_.discard(e.subscription_id)
                        continue
                    if number in open_:
                        answers[number] = answer
                        open_.discard(number)
                        await self.tr.unsubscribe(number)
        except TimeoutError:
            if patience is None:
                raise
        return [answers.get(n) for n in numbers]


def _translate(text: str) -> str:
    code = next((code for code, english in pytr.api.LOGIN_ERRORS.items() if english == text), None)
    if "AWS" in text:
        return (
            "Trade Republic blockiert den inoffiziellen Zugang gerade. Bis dahin hilft der Import einer CSV-Datei."
        )
    return PROBLEMS.get(code, "Trade Republic hat die Anmeldung nicht angenommen.")


def _problem(answer: requests.Response) -> BankError:
    try:
        code = answer.json()["errors"][0]["errorCode"]
    except (ValueError, KeyError, IndexError, TypeError):
        code = ""
    if code in PROBLEMS:
        return BankError(PROBLEMS[code])
    if answer.status_code == 401:
        return BankError("Handynummer oder PIN wurde abgelehnt.", forget_pin=True)
    if answer.status_code == 429:
        return BankError(PROBLEMS["TOO_MANY_REQUESTS"])
    if answer.status_code >= 500:
        return BankError(UNREACHABLE)
    return BankError(f"Trade Republic hat die Anmeldung abgelehnt ({code[:60] or answer.status_code}).")
