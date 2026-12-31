from dataclasses import dataclass, field

from ..ingest import Booking


class BankError(Exception):
    """Something the user has to know, in plain words."""

    def __init__(self, message: str, forget_pin: bool = False):
        super().__init__(message)
        self.forget_pin = forget_pin  # a rejected PIN must not be tried again and lock the account


class NeedsUser(Exception):
    """An automatic fetch met a question that only the user can answer."""


class Cancelled(Exception):
    pass


@dataclass
class BankAccount:
    external_id: str  # stable name at the bank
    name: str
    kind: str = "giro"
    iban: str | None = None


@dataclass
class Holding:
    isin: str
    name: str
    quantity: str
    value: int
    as_of: str | None = None
    cost: int | None = None  # what was paid for it, if the bank says so


@dataclass
class Fetched:
    source: str
    bookings: list[Booking] = field(default_factory=list)
    balance: int | None = None
    balance_at: str | None = None
    holdings: list[Holding] | None = None  # None = not a depot


class Provider:
    """One conversation with a bank.

    config: not secret; secrets: login data; state: whatever the provider wrote there last time.
    The job is asked whenever the user has to do something.
    """

    def __init__(self, config: dict, secrets: dict, state: dict, job):
        self.config, self.secrets, self.state, self.job = config, secrets, state, job

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return None

    def accounts(self) -> list[BankAccount]:
        raise NotImplementedError

    def fetch(self, account: BankAccount, since: str) -> Fetched:
        raise NotImplementedError


def guess_kind(name: str) -> str:
    name = name.lower()
    if "depot" in name or "wertpapier" in name:
        return "depot"
    if any(w in name for w in ("tagesgeld", "festgeld", "spar", "savings")):
        return "savings"
    if any(w in name for w in ("visa", "kreditkarte", "mastercard", "card")):
        return "card"
    return "giro"
