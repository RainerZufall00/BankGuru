"""comdirect: the bank's own REST API for customers.

The session TAN is approved in the photoTAN app; the API tells when that has happened.
Every request for a TAN that stays unanswered counts, five of them lock the online banking.
"""

import base64
import json
import re
import uuid
from datetime import UTC, date, datetime

import requests

from ..ingest import Booking, cents
from .base import BankAccount, BankError, Fetched, Holding, Provider, guess_kind

BASE = "https://api.comdirect.de"
SESSIONS = "/api/session/clients/user/v1/sessions"
MAX_OPEN_CHALLENGES = 3


class Comdirect(Provider):
    def __init__(self, *args):
        super().__init__(*args)
        self.http = requests.Session()
        self.token = ""
        self.session_id = str(uuid.uuid4())

    # --- login -----------------------------------------------------------------------------

    def __enter__(self):
        self.job.status("Melde mich bei comdirect an")
        if self.state.get("open_challenges", 0) >= MAX_OPEN_CHALLENGES:
            answer = self.job.ask(
                {
                    "kind": "choose",
                    "text": "Die letzten Freigaben blieben offen. Nach fünf offenen Freigaben sperrt comdirect "
                    "den Zugang. Melde dich zuerst auf comdirect.de an und gib dort eine TAN ein.",
                    "options": [
                        {"value": "done", "label": "Erledigt, weiter"},
                        {"value": "", "label": "Abbrechen"},
                    ],
                }
            )
            if answer != "done":
                raise BankError("Der Abruf wurde abgebrochen.")
            self.state["open_challenges"] = 0
        self.token = self._oauth(
            grant_type="password", username=self.secrets["login"], password=self.secrets["pin"]
        )
        sessions = self._call("GET", SESSIONS).json()
        self.session_id = sessions[0]["identifier"]
        self._activate()
        self.token = self._oauth(grant_type="cd_secondary", token=self.token)
        return self

    def __exit__(self, *exc):
        try:
            self.http.delete(f"{BASE}/oauth/revoke", headers=self._headers(), timeout=15)
        except requests.RequestException:
            pass  # the token runs out after ten minutes anyway

    def _oauth(self, **form) -> str:
        form |= {"client_id": self.secrets["client_id"], "client_secret": self.secrets["client_secret"]}
        try:
            answer = self.http.post(
                f"{BASE}/oauth/token", data=form, headers={"Accept": "application/json"}, timeout=30
            )
        except requests.RequestException:
            raise BankError("comdirect ist gerade nicht erreichbar.") from None
        if answer.status_code in (400, 401):
            raise BankError(
                "comdirect hat die Anmeldung abgelehnt. Bitte prüfe Zugangsnummer, PIN, Client-ID und "
                "Client-Secret, bevor du es noch einmal versuchst.",
                forget_pin=True,
            )
        if answer.status_code != 200:
            raise BankError(f"comdirect antwortet mit einem Fehler ({answer.status_code}).")
        return answer.json()["access_token"]

    def _headers(self) -> dict:
        now = datetime.now(UTC).strftime("%H%M%S%f")[:9]
        info = {"clientRequestId": {"sessionId": self.session_id, "requestId": now}}
        return {
            "Accept": "application/json",
            "Authorization": f"Bearer {self.token}",
            "x-http-request-info": json.dumps(info),
        }

    def _call(self, method: str, path: str, body=None, params=None, **headers) -> requests.Response:
        try:
            answer = self.http.request(
                method, BASE + path, json=body, params=params, headers=self._headers() | headers, timeout=30
            )
        except requests.RequestException:
            raise BankError("comdirect ist gerade nicht erreichbar.") from None
        if answer.status_code not in (200, 201):
            raise BankError(f"comdirect antwortet mit einem Fehler ({answer.status_code}).")
        return answer

    def _activate(self):
        body = {"identifier": self.session_id, "sessionTanActive": True, "activated2FA": True}
        path = f"{SESSIONS}/{self.session_id}"
        # Ask for the approval in the app; without this the customer's preferred method would come.
        answer = self._call(
            "POST", path + "/validate", body, **{"x-once-authentication-info": '{"typ":"P_TAN_PUSH"}'}
        )
        self.state["open_challenges"] = self.state.get("open_challenges", 0) + 1
        self.job.save_state()
        info = json.loads(answer.headers["x-once-authentication-info"])
        confirm = {"x-once-authentication-info": json.dumps({"id": info["id"]})}
        if info.get("typ") == "P_TAN_PUSH":
            link = (info.get("link") or {}).get("href", "")
            if not re.match(r"/api/[\w/.-]+$", link):
                raise BankError("comdirect hat eine unerwartete Antwort geschickt.")

            def approved():
                return self._call("GET", link).json().get("status") == "AUTHENTICATED"

            self.job.approval("Bitte bestätige die Anmeldung in der photoTAN-App von comdirect.", approved)
        else:
            image = None
            if info.get("typ") == "P_TAN" and info.get("challenge"):
                image = "data:image/png;base64," + base64.b64encode(base64.b64decode(info["challenge"])).decode()
            text = (
                "Bitte scanne die Grafik und gib die TAN ein." if image else "Bitte gib die TAN aus der SMS ein."
            )
            confirm["x-once-authentication"] = str(
                self.job.ask({"kind": "tan", "text": text, "image": image})
            ).strip()
        self._call("PATCH", path, body, **confirm)
        self.state["open_challenges"] = 0

    # --- data ------------------------------------------------------------------------------

    def accounts(self) -> list[BankAccount]:
        result = []
        for item in self._call("GET", "/api/banking/clients/user/v2/accounts/balances").json()["values"]:
            account = item.get("account") or {}
            name = (account.get("accountType") or {}).get("text") or "Konto"
            result.append(BankAccount(item["accountId"], name, guess_kind(name), account.get("iban")))
        for depot in self._call("GET", "/api/brokerage/clients/user/v3/depots").json()["values"]:
            result.append(
                BankAccount(depot["depotId"], f"Depot {depot.get('depotDisplayId') or ''}".strip(), "depot")
            )
        return result

    def fetch(self, account: BankAccount, since: str) -> Fetched:
        if account.kind == "depot":
            return self._depot(account)
        balance = self._call("GET", f"/api/banking/v2/accounts/{account.external_id}/balances").json()["balance"]
        bookings, first = [], 0
        while True:
            page = self._call(
                "GET",
                f"/api/banking/v1/accounts/{account.external_id}/transactions",
                params={
                    "transactionState": "BOOKED",
                    "min-bookingDate": since,
                    "paging-first": first,
                    "paging-count": 500,
                },
            ).json()
            values = page.get("values") or []
            bookings += [self._booking(v) for v in values if v.get("bookingStatus") != "NOTBOOKED"]
            first += len(values)
            if not values or first >= page.get("paging", {}).get("matches", 0):
                break
        return Fetched("comdirect", bookings, cents(balance["value"]), str(date.today()))

    @staticmethod
    def _booking(v: dict) -> Booking:
        amount = cents(v["amount"]["value"])
        lines, labels = read_remittance(v.get("remittanceInfo") or "")
        # The API spells the debtor "deptor".
        sides = ("creditor", "remitter", "deptor") if amount < 0 else ("remitter", "deptor", "creditor")
        other = next((v[s] for s in sides if v.get(s) and v[s].get("holderName")), {})
        purpose = " ".join(lines)
        # Card payments name the shop only in the first line of the text.
        return Booking(
            v["bookingDate"],
            amount,
            other.get("holderName") or (lines[0] if lines else ""),
            purpose,
            other.get("iban"),
            v.get("directDebitCreditorId") or labels.get("creditor"),
            (v.get("transactionType") or {}).get("text"),
        )

    def _depot(self, account: BankAccount) -> Fetched:
        page = self._call(
            "GET", f"/api/brokerage/v3/depots/{account.external_id}/positions", params={"with-attr": "instrument"}
        ).json()
        holdings = []
        for p in page.get("values") or []:
            instrument = p.get("instrument") or {}
            code = instrument.get("isin") or p.get("wkn") or p["positionId"]
            holdings.append(
                Holding(
                    code,
                    instrument.get("name") or code,
                    p["quantity"]["value"],
                    cents(p["currentValue"]["value"]),
                    str(date.today()),
                )
            )
        return Fetched(
            "comdirect", balance=sum(h.value for h in holdings), balance_at=str(date.today()), holdings=holdings
        )


_LABELS = {"End-to-End-Ref.:": "e2e", "Gläubiger-ID:": "creditor"}


def read_remittance(text: str) -> tuple[list[str], dict[str, str]]:
    """The purpose comes in windows of 37 characters: two digits line number, 35 characters text."""
    windows = [text[i : i + 37] for i in range(0, len(text), 37)]
    lines = [" ".join((w[2:] if w[:2].isdigit() else w).split()) for w in windows]
    kept, labels = [], {}
    position = 0
    while position < len(lines):
        line = lines[position]
        if (line in _LABELS or line.endswith("Mandatsref.:")) and position + 1 < len(lines):
            labels[_LABELS.get(line, "mandate")] = lines[position + 1]
            position += 1
        elif line:
            kept.append(line)
        position += 1
    return kept, labels
