"""Enable Banking: a licensed provider between app and bank (PSD2). Read-only, no depots.

Each user registers an application there and keeps its private key in this installation.
"""

import time
from datetime import UTC, date, datetime, timedelta

import jwt
import requests

from ..ingest import Booking, cents
from .base import BankAccount, BankError, Fetched, Provider, guess_kind

BASE = "https://api.enablebanking.com"
# Booked balances first, then the others.
_BALANCES = ("CLBD", "ITBD", "XPCD", "CLAV", "ITAV", "OTHR")


def check_key(app_id: str, private_key: str) -> None:
    try:
        _token(app_id, private_key)
    except (ValueError, TypeError, jwt.PyJWTError):
        raise BankError(
            "Der private Schlüssel ist nicht lesbar. Erwartet wird der Inhalt der .pem-Datei."
        ) from None


def _token(app_id: str, private_key: str) -> str:
    now = int(time.time())
    claims = {"iss": "enablebanking.com", "aud": "api.enablebanking.com", "iat": now, "exp": now + 3600}
    return jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": app_id})


def call(app: dict, method: str, path: str, body=None, params=None):
    try:
        answer = requests.request(
            method,
            BASE + path,
            json=body,
            params=params,
            headers={"Authorization": f"Bearer {_token(app['app_id'], app['private_key'])}"},
            timeout=60,
        )
    except requests.RequestException:
        raise BankError("Enable Banking ist gerade nicht erreichbar.") from None
    if answer.ok:
        return answer.json()
    try:
        detail = answer.json()
    except ValueError:
        detail = {}
    code, text = detail.get("error") or "", detail.get("message") or detail.get("detail") or ""
    if code in ("EXPIRED_SESSION", "CLOSED_SESSION", "REVOKED_SESSION", "SESSION_DOES_NOT_EXIST"):
        raise BankError("Die Erlaubnis bei der Bank ist abgelaufen. Bitte verbinde das Konto neu.")
    if code == "ASPSP_RATE_LIMIT_EXCEEDED" or answer.status_code == 429:
        raise BankError("Für heute sind bei der Bank keine weiteren Abrufe erlaubt. Morgen geht es weiter.")
    if answer.status_code in (401, 403):
        raise BankError(f"Enable Banking lehnt die Anfrage ab. Stimmen App-ID und Schlüssel? {text}".strip())
    raise BankError(f"Enable Banking meldet einen Fehler ({answer.status_code}). {text}".strip())


def banks(app: dict, country: str = "DE") -> list[dict]:
    found = call(app, "GET", "/aspsps", params={"country": country, "psu_type": "personal"})["aspsps"]
    return [{"name": b["name"], "max_seconds": b.get("maximum_consent_validity")} for b in found]


def start(app: dict, bank: str, max_seconds: int | None, state: str, redirect_url: str) -> tuple[str, str]:
    """(address where the user logs in at the bank, end of the permission)"""
    until = datetime.now(UTC) + timedelta(seconds=min(max_seconds or 90 * 86400, 180 * 86400))
    answer = call(
        app,
        "POST",
        "/auth",
        {
            "access": {"valid_until": until.isoformat()},
            "aspsp": {"name": bank, "country": "DE"},
            "state": state,
            "redirect_url": redirect_url,
            "psu_type": "personal",
            "language": "de",
        },
    )
    return answer["url"], until.isoformat()


def finish(app: dict, code: str) -> dict:
    """Exchanges the code from the redirect for a session; the result is the connection's state."""
    answer = call(app, "POST", "/sessions", {"code": code})
    return {
        "session_id": answer["session_id"],
        "valid_until": answer["access"]["valid_until"],
        "accounts": [
            {
                "uid": a["uid"],
                "id": a.get("identification_hash") or a["uid"],  # the uid changes with every permission
                "iban": (a.get("account_id") or {}).get("iban"),
                "name": a.get("name") or a.get("details") or a.get("product") or "Konto",
                "type": a.get("cash_account_type") or "",
            }
            for a in answer["accounts"]
        ],
    }


class EnableBanking(Provider):
    """secrets: the user's application (app_id, private_key); state: from finish()."""

    def accounts(self) -> list[BankAccount]:
        result = []
        for a in self.state.get("accounts", []):
            kind = {"SVGS": "savings", "CARD": "card"}.get(a["type"]) or guess_kind(a["name"])
            result.append(BankAccount(a["id"], a["name"], kind, a["iban"]))
        return result

    def fetch(self, account: BankAccount, since: str) -> Fetched:
        uid = next(a["uid"] for a in self.state["accounts"] if a["id"] == account.external_id)
        params = {"date_from": since, "date_to": str(date.today())}
        bookings = []
        while True:
            page = call(self.secrets, "GET", f"/accounts/{uid}/transactions", params=params)
            bookings += [self._booking(t) for t in page["transactions"] if t.get("status") in (None, "BOOK")]
            if not page.get("continuation_key"):
                break
            params["continuation_key"] = page["continuation_key"]
        found = {
            b.get("balance_type"): b for b in call(self.secrets, "GET", f"/accounts/{uid}/balances")["balances"]
        }
        best = next((found[k] for k in _BALANCES if k in found), None)
        if best is None:
            return Fetched("enablebanking", bookings)
        return Fetched(
            "enablebanking",
            bookings,
            cents(best["balance_amount"]["amount"]),
            (best.get("reference_date") or str(date.today()))[:10],
        )

    @staticmethod
    def _booking(t: dict) -> Booking:
        incoming = t["credit_debit_indicator"] == "CRDT"
        amount = abs(cents(t["transaction_amount"]["amount"]))
        side = "debtor" if incoming else "creditor"
        other, other_account = t.get(side) or {}, t.get(f"{side}_account") or {}
        purpose = " ".join(t.get("remittance_information") or [])
        creditor = ((t.get("creditor") or {}).get("private_id") or {}).get("identification")
        day = t.get("booking_date") or t.get("value_date") or t.get("transaction_date")
        return Booking(
            day[:10],
            amount if incoming else -amount,
            other.get("name") or purpose[:60],
            purpose,
            other_account.get("iban"),
            creditor,
            (t.get("bank_transaction_code") or {}).get("description"),
        )
