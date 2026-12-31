"""FinTS: the app talks directly to the bank. Used for DKB, Volksbanken and many others."""

import base64
import logging
import warnings
from datetime import date

import requests
from fints.client import FinTS3PinTanClient, FinTSOperations, NeedTANResponse
from fints.exceptions import (
    FinTSClientPINError,
    FinTSClientTemporaryAuthError,
    FinTSConnectionError,
    FinTSError,
    FinTSUnsupportedOperation,
)
from fints.models import SEPAAccount

from .. import __version__
from ..config import settings
from ..importers.files import FileError, camt_bookings, mt940_booking
from ..ingest import cents
from .base import BankAccount, BankError, Fetched, Holding, Provider, guess_kind

# The library logs whole messages, which contain account data.
logging.getLogger("fints").setLevel(logging.CRITICAL)
warnings.filterwarnings("ignore", module=r"fints\.")  # these quote what the bank sent, too

BANKS = [
    {"name": "DKB", "blz": "12030000", "url": "https://fints.dkb.de/fints"},
    {"name": "Volksbank / Raiffeisenbank", "blz": "", "url": "https://fints1.atruvia.de/cgi-bin/hbciservlet"},
    {"name": "Volksbank / Raiffeisenbank (Variante 2)", "blz": "", "url": "https://fints2.atruvia.de/cgi-bin/hbciservlet"},
    {"name": "Andere Bank", "blz": "", "url": "https://"},
]  # fmt: skip


class Fints(Provider):
    def __init__(self, *args):
        super().__init__(*args)
        product = settings.fints_product_id or self.config.get("product_id")
        if not product:
            raise BankError(
                "Für FinTS fehlt die Produkt-ID der Deutschen Kreditwirtschaft. "
                "Trage sie ein, wenn du unter „Konten“ eine Bank verbindest."
            )
        if not self.config["url"].startswith("https://") and not settings.allow_insecure_banks:
            raise BankError("Die FinTS-Adresse muss mit https:// beginnen.")
        blob = self.state.get("fints")
        self.client = FinTS3PinTanClient(
            self.config["blz"],
            self.secrets["login"],
            self.secrets["pin"],
            self.config["url"],
            customer_id=self.secrets.get("customer_id") or None,
            from_data=base64.b64decode(blob) if blob else None,
            product_id=product,
            product_version=__version__[:5],  # the standard allows no more
        )
        self.known: dict[str, dict] = {}

    # --- conversation ----------------------------------------------------------------------

    def __enter__(self):
        with _plain_errors():
            if self.client.get_current_tan_mechanism() in (None, "999"):
                self._choose_tan_method()
            self.client.__enter__()
            try:
                if self.client.init_tan_response:
                    self._confirmed(self.client.init_tan_response)
            except BaseException:
                self._leave()
                raise
        return self

    def __exit__(self, *exc):
        self._leave()

    def _leave(self):
        try:
            self.client.__exit__(None, None, None)
        except (FinTSError, requests.RequestException):
            pass  # the bank closes the conversation by itself after a while
        self.state["fints"] = base64.b64encode(self.client.deconstruct(including_private=True)).decode()

    def _choose_tan_method(self):
        self.job.status("Verbinde mit der Bank")
        self.client.fetch_tan_mechanisms()
        methods = {k: m for k, m in self.client.get_tan_mechanisms().items() if k != "999"}
        if not methods:
            raise BankError("Die Bank bietet kein TAN-Verfahren an, das Moneander kennt.")
        choice = next(iter(methods))
        if len(methods) > 1:
            choice = self.job.ask(
                {
                    "kind": "choose",
                    "text": "Womit möchtest du bei der Bank freigeben?",
                    "options": [{"value": k, "label": m.name} for k, m in methods.items()],
                }
            )
            if choice not in methods:
                raise BankError("Dieses TAN-Verfahren gibt es bei der Bank nicht.")
        self.client.set_tan_mechanism(choice)
        if self.client.is_tan_media_required() and not self.client.selected_tan_medium:
            _, media = self.client.get_tan_media()
            names = [m.tan_medium_name for m in media if m.tan_medium_name]
            if names:
                chosen = names[0]
                if len(names) > 1:
                    chosen = self.job.ask(
                        {
                            "kind": "choose",
                            "text": "Auf welchem Gerät möchtest du freigeben?",
                            "options": [{"value": n, "label": n} for n in names],
                        }
                    )
                self.client.selected_tan_medium = chosen if chosen in names else names[0]

    def _confirmed(self, response):
        """Goes through all approvals the bank wants before it answers."""
        while isinstance(response, NeedTANResponse):
            text = response.challenge or ""
            if response.decoupled:
                method = self.client.get_tan_mechanisms().get(self.client.get_current_tan_mechanism())
                pending = response

                def ask_bank():
                    nonlocal pending
                    pending = self.client.send_tan(pending, "")
                    return not (isinstance(pending, NeedTANResponse) and pending.decoupled)

                self.job.approval(
                    text or "Bitte bestätige den Abruf in der App deiner Bank.",
                    ask_bank,
                    first_wait=getattr(method, "wait_before_first_poll", None) or 3,
                    wait=getattr(method, "wait_before_next_poll", None) or 3,
                )
                response = pending
            else:
                image = None
                if response.challenge_matrix:
                    mime, data = response.challenge_matrix
                    if mime in ("image/png", "image/gif", "image/jpeg"):
                        image = f"data:{mime};base64,{base64.b64encode(data).decode()}"
                tan = self.job.ask({"kind": "tan", "text": text or "Bitte gib die TAN ein.", "image": image})
                response = self.client.send_tan(response, str(tan).strip())
        return response

    # --- data ------------------------------------------------------------------------------

    def accounts(self) -> list[BankAccount]:
        with _plain_errors():
            sepa = {a.accountnumber: a for a in self._confirmed(self.client.get_sepa_accounts()) or []}
            info = self.client.get_information()
        # The library reads the country from the BIC, which depots and cards do not have.
        bic = next((a.bic for a in sepa.values() if a.bic), "XXXXDEXX")
        result = []
        for a in info["accounts"]:
            number = a["account_number"]
            if not number:
                continue
            can = a["supported_operations"]
            blz = getattr(a["bank_identifier"], "bank_code", None) or self.config["blz"]
            account = sepa.pop(number, None) or SEPAAccount(a["iban"], bic, number, a["subaccount_number"], blz)
            name = a["product_name"] or "Konto"
            kind = "depot" if can[FinTSOperations.GET_HOLDINGS] else guess_kind(name)
            if not any(
                can[o]
                for o in (
                    FinTSOperations.GET_HOLDINGS,
                    FinTSOperations.GET_TRANSACTIONS,
                    FinTSOperations.GET_TRANSACTIONS_XML,
                )
            ):
                if kind == "card" or can[FinTSOperations.GET_CREDIT_CARD_TRANSACTIONS]:
                    self.job.note(f"„{name}“ gibt die Bank über FinTS nicht im üblichen Format heraus.")
                continue
            result.append(self._remember(account, name, kind, can))
        # Some banks list accounts only in one of the two places.
        result += [self._remember(a, "Konto", "giro", {}) for a in sepa.values()]
        return result

    def _remember(self, account: SEPAAccount, name: str, kind: str, can: dict) -> BankAccount:
        external_id = account.iban or f"{account.accountnumber}/{account.subaccount or ''}"
        self.known[external_id] = {"account": account, "can": can}
        return BankAccount(external_id, name, kind, account.iban)

    def fetch(self, account: BankAccount, since: str) -> Fetched:
        bank = self.known[account.external_id]
        with _plain_errors():
            if account.kind == "depot":
                return self._depot(bank["account"])
            bookings = self._bookings(bank, date.fromisoformat(since))
            balance = balance_at = None
            if bank["can"].get(FinTSOperations.GET_BALANCE, True):
                try:
                    if found := self._confirmed(self.client.get_balance(bank["account"])):
                        balance, balance_at = cents(found.amount.amount), found.date.isoformat()
                except FinTSUnsupportedOperation:
                    pass
        return Fetched("fints", bookings, balance, balance_at)

    def _bookings(self, bank: dict, since: date) -> list:
        account, can = bank["account"], bank["can"]
        if can.get(FinTSOperations.GET_TRANSACTIONS, True) and self.client.bpd.find_segment_first("HIKAZS"):
            found = self._confirmed(self.client.get_transactions(account, since, date.today()))
            return [mt940_booking(t.data) for t in found or [] if t.data.get("amount")]
        # Some Volksbank accounts are only served in the newer XML format.
        booked, _ = self._confirmed(self.client.get_transactions_xml(account, since, date.today()))
        try:
            return [b for xml in booked if xml for b in camt_bookings(bytes(xml))]
        except FileError:
            raise BankError("Die Umsätze der Bank sind nicht lesbar.") from None

    def _depot(self, account: SEPAAccount) -> Fetched:
        try:
            found = self._confirmed(self.client.get_holdings(account)) or []
        except (UnboundLocalError, UnicodeDecodeError):  # the library stumbles over unusual lists
            raise BankError("Die Depotliste der Bank ist nicht lesbar.") from None
        holdings = []
        for h in found:
            total = h.total_value if h.total_value is not None else (h.pieces or 0) * (h.market_value or 0)
            day = h.valuation_date.isoformat()[:10] if h.valuation_date else None
            holdings.append(Holding(h.ISIN or h.name, h.name or h.ISIN, str(h.pieces or 0), cents(total), day))
        return Fetched(
            "fints", balance=sum(h.value for h in holdings), balance_at=str(date.today()), holdings=holdings
        )


class _plain_errors:
    """Translates the library's errors into something a person can act on."""

    def __enter__(self):
        return self

    def __exit__(self, kind, error, _trace):
        if isinstance(error, FinTSClientPINError):
            raise BankError(
                "Die Bank hat Anmeldename oder PIN abgelehnt. Bitte prüfe beides, bevor du es noch einmal "
                "versuchst: Nach mehreren falschen Versuchen sperrt die Bank den Zugang.",
                forget_pin=True,
            ) from None
        if isinstance(error, FinTSClientTemporaryAuthError):
            raise BankError(
                "Die Bank hat den Zugang vorübergehend gesperrt. Entsperre ihn im Onlinebanking.", forget_pin=True
            ) from None
        if isinstance(error, FinTSUnsupportedOperation):
            raise BankError("Diesen Abruf bietet die Bank über FinTS nicht an.") from None
        if isinstance(error, (FinTSConnectionError, requests.RequestException)):
            raise BankError("Die Bank ist gerade nicht erreichbar. Stimmt die FinTS-Adresse?") from None
        if isinstance(error, FinTSError):
            raise BankError("Die Bank hat den Abruf abgebrochen.") from None
        if kind is Exception:  # how the library reports that the bank refuses a request
            raise BankError("Die Bank hat den Abruf abgelehnt.") from None
        return False
