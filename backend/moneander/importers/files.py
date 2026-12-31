"""Reads account statements: CSV of German banks, CAMT (XML, also zipped) and MT940."""

import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

from ..depots import Trade
from ..ingest import Booking, cents, is_day, tidy_iban
from . import BAD_ZIP, broken_files_as, broker

MAX_XML_BYTES = 50 * 1024 * 1024


class FileError(ValueError):
    pass


@dataclass
class Extra:
    """What other apps know about a booking and banks do not."""

    category: str = ""
    notes: str = ""
    flow: str = ""  # normal | transfer | opening, only in our own export
    transfer: str = ""  # name of the other account


@dataclass
class Statement:
    source: str  # part of the fingerprint: the same format again finds its own bookings
    label: str
    bookings: list[Booking] = field(default_factory=list)
    iban: str | None = None
    kind: str = "giro"
    balance: int | None = None
    balance_at: str | None = None
    trades: list[Trade] = field(default_factory=list)
    extras: dict[int, Extra] = field(default_factory=dict)  # by position in bookings


@broken_files_as(FileError)
def read(data: bytes, packed: bool = False) -> list[Statement]:
    """One statement per account in the file."""
    if data[:2] == b"PK":
        if packed:  # sizes are only checked for the outer file
            raise FileError("In der ZIP-Datei steckt noch eine ZIP-Datei. Bitte entpacke sie zuerst.")
        return _read_zip(data)
    head = data[:4000].lstrip(b"\xef\xbb\xbf \r\n\t")
    if head.startswith(b"<"):
        return _read_camt(data)
    if re.search(rb"^:20:", data[:2000], re.MULTILINE) and b":60F:" in data[:4000]:
        return _read_mt940(data)
    return _read_csv(data)


def _read_zip(data: bytes) -> list[Statement]:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            entries = [i for i in z.infolist() if i.filename.lower().endswith((".xml", ".csv", ".sta", ".mta"))]
            if sum(i.file_size for i in entries) > MAX_XML_BYTES:
                raise FileError("Die ZIP-Datei ist zu groß.")
            parts = [s for i in entries for s in read(z.read(i), packed=True)]
    except BAD_ZIP:
        raise FileError("Das ist keine lesbare ZIP-Datei.") from None
    merged: dict[tuple, Statement] = {}
    for s in parts:
        if (known := merged.get((s.iban, s.source, s.label))) is None:
            merged[s.iban, s.source, s.label] = s
            continue
        known.extras |= {len(known.bookings) + i: e for i, e in s.extras.items()}
        known.bookings += s.bookings
        known.trades += s.trades
        if s.balance_at and (not known.balance_at or s.balance_at > known.balance_at):
            known.balance, known.balance_at = s.balance, s.balance_at
    if not merged:
        raise FileError("In der ZIP-Datei ist kein Kontoauszug (XML, CSV oder MT940).")
    return list(merged.values())


# --- CSV -----------------------------------------------------------------------------------

# Column names of DKB (old and new), comdirect, Volksbank/Raiffeisenbank, Sparkasse and others.
_COLUMNS = {
    "date": ("buchungsdatum", "buchungstag", "datum", "buchung", "belegdatum", "date", "booking date",
             "transaction date", "posting date", "posted date", "started date"),
    "amount": ("betrag (€)", "betrag", "betrag (eur)", "umsatz in eur", "umsatz", "amount", "betrag in eur",
               "amount (eur)", "transaction amount"),
    "debit": ("soll", "ausgang", "belastung", "outflow", "debit", "withdrawal", "money out", "paid out"),
    "credit": ("haben", "eingang", "gutschrift", "inflow", "credit", "deposit", "money in", "paid in"),
    "payee": (
        "name zahlungsbeteiligter", "auftraggeber / begünstigter", "auftraggeber/empfänger", "empfänger",
        "beguenstigter/zahlungspflichtiger", "begünstigter/zahlungspflichtiger", "auftraggeber/begünstigter",
        "name", "payee", "zahlungsempfänger", "beschreibung", "umsatz/verwendungszweck",
        "partner name", "counterparty", "counterparty name", "merchant", "description",
    ),
    "payer": ("zahlungspflichtige*r",),
    "receiver": ("zahlungsempfänger*in",),
    "purpose": ("verwendungszweck", "buchungstext", "purpose", "vermerk", "payment reference", "reference",
                "description"),
    "iban": ("iban zahlungsbeteiligter", "iban", "kontonummer/iban", "kontonummer", "iban/kontonummer",
             "counter_iban", "iban gegenkonto", "partner iban", "counterparty iban"),
    "creditor": ("glaeubiger id", "gläubiger-id", "glaeubiger-id", "gläubiger id"),
    "booking_text": ("vorgang", "umsatztyp", "buchungstext", "umsatzart", "booking_text"),
    "own_iban": ("iban auftragskonto", "auftragskonto", "account_iban", "iban des kontos"),
    "status": ("status",),
    "balance": ("saldo nach buchung",),
    # What only other apps know
    "category": ("category", "kategorie"),
    "notes": ("notes", "note", "memo", "notiz", "notizen"),
    "account": ("account", "account name", "kontoname"),
}  # fmt: skip
# Our own export; "konto" and "type" mean other things in the files of banks.
_OWN_ID = ("moneander_id", "moneander-id", "bankguru_id", "bankguru-id")  # the last two up to version 0.4
_OWN = {
    "account": ("account", "konto"),
    "flow": ("type", "art"),
    "transfer": ("transfer_account", "umbuchung mit"),
}
MAX_ACCOUNTS = 100
_LABELS = {
    "name zahlungsbeteiligter": ("csv-vr", "Volksbank/Raiffeisenbank (CSV)"),
    "zahlungsempfänger*in": ("csv-dkb", "DKB Konto (CSV)"),
    "fremdwährungsbetrag": ("csv-dkb-card", "DKB Kreditkarte (CSV)"),
    "auftraggeber / begünstigter": ("csv-dkb-old", "DKB, altes Format (CSV)"),
    "umsatz in eur": ("csv-comdirect", "comdirect (CSV)"),
}


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _parse_date(text: str, american: bool = False) -> str | None:
    text = text.strip()
    if re.match(r"\d{4}-\d{2}-\d{2}[T ]\d", text):
        text = text[:10]  # with a time of day
    slashes = "%m/%d/%Y" if american else "%d/%m/%Y"
    for form in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d", slashes, "%Y/%m/%d"):
        try:
            day = datetime.strptime(text, form).date().isoformat()
        except ValueError:
            continue
        return day if is_day(day) else None
    return None


def parse_amount(text: str) -> int | None:
    """'-1.234,56 €', '1234.56', '12,5-' -> cents"""
    text = re.sub(r"[^\d,.+-]", "", text)
    if not re.search(r"\d", text):
        return None
    negative = "-" in text
    text = text.strip("+-")
    decimal = max(text.rfind(","), text.rfind("."))
    # A single separator followed by exactly three digits groups thousands: 1.234
    if decimal >= 0 and len(text) - decimal - 1 == 3 and len(re.findall(r"[.,]", text)) == 1 and "." in text:
        decimal = -1
    whole = re.sub(r"[.,]", "", text if decimal < 0 else text[:decimal])
    fraction = "" if decimal < 0 else text[decimal + 1 :]
    try:
        value = cents(Decimal(f"{whole or 0}.{fraction or 0}"))
    except InvalidOperation:
        return None
    return -value if negative else value


def _is_american(texts: list[str]) -> bool:
    """12/28/2026: in such a file the month comes first, also where the day would fit."""
    parts = [m for t in texts if (m := re.match(r"\s*(\d{1,2})/(\d{1,2})/\d{4}", t))]
    return any(int(m[2]) > 12 for m in parts) and all(int(m[1]) <= 12 for m in parts)


def _find_header(rows: list[list[str]]) -> tuple[int, dict[str, int]] | None:
    for number, row in enumerate(rows[:40]):
        cells = [c.strip().lower() for c in row]
        columns = {}
        own = any(name in cells for name in _OWN_ID)
        for role, options in (_COLUMNS | _OWN if own else _COLUMNS).items():
            for name in options:
                if name in cells and cells.index(name) not in columns.values():
                    columns[role] = cells.index(name)
                    break
        if "date" in columns and ("amount" in columns or {"debit", "credit"} <= columns.keys()):
            return number, columns
    return None


def _read_csv(data: bytes) -> list[Statement]:
    text = _decode(data)
    best = None
    for delimiter in ";,\t":
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
        if depot := broker.read(rows, delimiter, _parse_date):
            source, label, bookings, trades, problem = depot
            if problem:
                raise FileError(problem)
            return [Statement(source, label, bookings, kind="depot", trades=trades)]
        if (found := _find_header(rows)) and (best is None or len(found[1]) > len(best[2])):
            best = (rows, *found)
    if best is None:
        raise FileError(
            "Das Format kenne ich nicht. In der Datei fehlt eine Kopfzeile mit Datum und Betrag, "
            "zum Beispiel „Buchungstag“ und „Betrag“."
        )
    rows, header, columns = best
    names = [c.strip().lower() for c in rows[header]]
    source, label = next((v for k, v in _LABELS.items() if k in names), ("csv", "CSV-Datei"))
    own = any(n in names for n in _OWN_ID)
    if own:
        source, label = "csv-bankguru", "Moneander (CSV)"
    first = Statement(source, label, kind="card" if source == "csv-dkb-card" else "giro")
    _read_preamble(first, rows[:header])
    # Other apps put all accounts into one file.
    by_account: dict[str, Statement] = {}
    american = _is_american([r[columns["date"]] for r in rows[header + 1 :] if len(r) > columns["date"]])

    unreadable = 0
    rising: set[int] = set()  # statements with the oldest booking on top: there the last balance of a day counts
    for row in rows[header + 1 :]:
        if not any(c.strip() for c in row):
            if source == "csv-comdirect":
                break  # another account may follow, with its own header
            continue

        def cell(role, row=row):
            text = row[columns[role]].strip() if role in columns and columns[role] < len(row) else ""
            # Our export puts a quote before what a spreadsheet would take for a formula.
            return text[1:] if own and re.match(r"'[=+\-@]", text) else text

        if cell("status").lower().startswith(("vorgemerkt", "offen")) or cell("date").lower() == "offen":
            continue  # not booked yet, comes again
        day = _parse_date(cell("date"), american)
        amount = parse_amount(cell("amount"))
        if amount is None and (cell("debit") or cell("credit")):
            amount = abs(parse_amount(cell("credit")) or 0) - abs(parse_amount(cell("debit")) or 0)
        if day is None or amount is None:
            unreadable += len([c for c in row if c.strip()]) > 3
            continue
        payee = cell("payee") or cell("receiver" if amount < 0 else "payer")
        purpose = cell("purpose")
        if source == "csv-comdirect":
            payee, purpose, iban = _comdirect_text(purpose or cell("booking_text"))
        else:
            iban = cell("iban")
        result = first
        if name := cell("account"):
            if name not in by_account:
                if len(by_account) == MAX_ACCOUNTS:
                    raise FileError("In der Datei stehen mehr als 100 verschiedene Konten.")
                by_account[name] = Statement(source, name) if by_account else first
                by_account[name].label = f"{name} (CSV)"
                by_account[name].kind = _kind(name) or by_account[name].kind
            result = by_account[name]
        booking = Booking(day, amount, payee, purpose, iban, cell("creditor"), cell("booking_text") or None)
        result.bookings.append(booking)
        more = Extra(cell("category"), cell("notes"), cell("flow"), cell("transfer"))
        if any((more.category, more.notes, more.transfer, more.flow in ("transfer", "opening"))):
            result.extras[len(result.bookings) - 1] = more
        result.iban = result.iban or tidy_iban(cell("own_iban"))
        at = result.balance_at
        if cell("balance") and (at is None or day > at or (day == at and id(result) in rising)):
            if at and day > at:
                rising.add(id(result))
            result.balance, result.balance_at = parse_amount(cell("balance")), day
    if unreadable:
        raise FileError(f"{unreadable} Zeilen haben kein lesbares Datum oder keinen lesbaren Betrag.")
    if not first.bookings:
        raise FileError("Die Datei enthält keine gebuchten Umsätze.")
    return list(by_account.values()) or [first]


def _kind(text: str) -> str | None:
    """What sort of account this is, going by its name."""
    for kind, pattern in (
        ("savings", r"tagesgeld|festgeld|sparkonto|savings"),
        ("card", r"kreditkarte|visa|mastercard|credit card"),
        ("cash", r"^(bargeld|cash|wallet|geldbeutel)$"),
    ):
        if re.search(pattern, text, re.IGNORECASE):
            return kind
    return None


def _read_preamble(result: Statement, rows: list[list[str]]) -> None:
    """The lines above the table name the account and often its balance."""
    for row in rows:
        cells = [c.strip() for c in row]
        line = " ".join(cells)
        for c in cells:
            result.iban = result.iban or tidy_iban(c.split("/")[0])
        result.kind = _kind(line) or result.kind
        if found := re.search(r"(?:Kontostand|Saldo) vom (\d{2}\.\d{2}\.\d{2,4}):?\s*(.*)", line, re.IGNORECASE):
            result.balance, result.balance_at = parse_amount(found[2]), _parse_date(found[1])


def _comdirect_text(text: str) -> tuple[str, str, str]:
    """comdirect puts everything in one column: 'Auftraggeber: X Buchungstext: Y Ref. Z'"""
    label = r"(?:Auftraggeber|Empfänger|Zahlungspflichtiger|Buchungstext|Kto/IBAN|BLZ/BIC|Ref\.)"
    payee = re.search(rf"(?:Auftraggeber|Empfänger|Zahlungspflichtiger):\s*(.*?)\s*(?={label}|$)", text)
    purpose = re.search(rf"Buchungstext:\s*(.*?)\s*(?=Ref\.|$|{label}:)", text)
    iban = re.search(r"Kto/IBAN:\s*([A-Z]{2}\d{2}[A-Z0-9 ]+?)(?=\s*(?:BLZ|Buchungstext|$))", text)
    clean = purpose[1] if purpose else text
    # Card payments have no name, the shop starts the text: "REWE Markt//KOELN/DE 2026-12-03T18:01"
    name = payee[1] if payee else re.split(r"\s+\d{4}-\d{2}-\d{2}T|\s+Karte Nr|\s{2,}", clean)[0]
    return name, clean, iban[1] if iban else ""


# --- CAMT ----------------------------------------------------------------------------------


def parse_xml(data: bytes) -> ET.Element:
    if b"<!DOCTYPE" in data[:2000] or b"<!ENTITY" in data:
        raise FileError("Die XML-Datei enthält unerlaubte Angaben.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise FileError("Die XML-Datei ist beschädigt.") from None
    for e in root.iter():
        e.tag = e.tag.rsplit("}", 1)[-1]
    return root


def _first(node, *paths) -> str:
    for path in paths:
        if (found := node.find(path)) is not None and found.text and found.text.strip():
            return found.text.strip()
    return ""


def _read_camt(data: bytes) -> list[Statement]:
    root = parse_xml(data)
    result = []
    for report in [e for tag in ("Rpt", "Stmt", "Ntfctn") for e in root.iter(tag)]:
        s = Statement("camt", "CAMT-Datei", iban=tidy_iban(_first(report, "Acct/Id/IBAN")))
        for bal in report.findall("Bal"):
            code = _first(bal, "Tp/CdOrPrtry/Cd")
            day = _first(bal, "Dt/Dt", "Dt/DtTm")[:10]
            if code in ("CLBD", "ITBD") and day and (s.balance_at is None or day >= s.balance_at):
                sign = -1 if _first(bal, "CdtDbtInd") == "DBIT" else 1
                s.balance, s.balance_at = sign * cents(_first(bal, "Amt")), day
        for entry in report.findall("Ntry"):
            s.bookings += _camt_entry(entry)
        if s.bookings or s.balance is not None:
            result.append(s)
    if not result:
        raise FileError("Die XML-Datei ist kein Kontoauszug im CAMT-Format oder enthält keine Umsätze.")
    return result


def _camt_entry(entry) -> list[Booking]:
    if _first(entry, "Sts/Cd", "Sts") == "PDNG":
        return []
    sign = -1 if _first(entry, "CdtDbtInd") == "DBIT" else 1
    total = sign * cents(_first(entry, "Amt"))
    day = _first(entry, "BookgDt/Dt", "BookgDt/DtTm", "ValDt/Dt")[:10]
    text = _first(entry, "AddtlNtryInf")
    details = entry.findall("NtryDtls/TxDtls")
    amounts = [_first(d, "Amt", "AmtDtls/TxAmt/Amt") for d in details]
    # Collective bookings are split up only when the parts add up.
    single = len(details) < 2 or not all(amounts) or sum(cents(a) for a in amounts) != abs(total)
    if single:
        details, amounts = (details or [entry])[:1], [None]
    result = []
    for d, amount in zip(details, amounts):
        value = total if amount is None else sign * cents(amount)
        # Money out: the other side is the creditor; money in: the debtor. Returns turn that around.
        side = "Cdtr" if value < 0 else "Dbtr"
        purpose = " ".join(e.text or "" for e in d.findall("RmtInf/Ustrd")) or _first(d, "AddtlTxInf")
        result.append(
            Booking(
                day,
                value,
                _first(d, f"RltdPties/Ultmt{side}/Pty/Nm", f"RltdPties/Ultmt{side}/Nm")
                or _first(d, f"RltdPties/{side}/Pty/Nm", f"RltdPties/{side}/Nm"),
                purpose or text,
                _first(d, f"RltdPties/{side}Acct/Id/IBAN"),
                _first(d, "RltdPties/Cdtr/Pty/Id/PrvtId/Othr/Id", "RltdPties/Cdtr/Id/PrvtId/Othr/Id"),
                text or None,
            )
        )
    return result


def camt_bookings(data: bytes) -> list[Booking]:
    """For bank fetches, where an empty answer is fine."""
    return [b for entry in parse_xml(data).iter("Ntry") for b in _camt_entry(entry)]


# --- MT940 ---------------------------------------------------------------------------------


def mt940_booking(data: dict) -> Booking:
    """From the dict of the mt-940 library, also used for FinTS."""
    day = data.get("entry_date") or data["date"]
    # The entry date has no year; the library borrows it from the value date, wrong around New Year.
    if abs((day - data["date"]).days) > 180:
        day = day.replace(year=day.year + (1 if day < data["date"] else -1))
    payee = data.get("applicant_name") or ""
    purpose = (data.get("purpose") or data.get("additional_purpose") or "").replace("\n", " ")
    if not payee and not purpose:
        purpose = (data.get("transaction_details") or "").replace("\n", " ")
    return Booking(
        f"{day:%Y-%m-%d}",
        cents(data["amount"].amount),
        (data.get("deviate_applicant") or payee).replace("\n", " "),
        purpose,
        data.get("applicant_iban"),
        data.get("applicant_creditor_id"),
        data.get("posting_text"),
    )


def _read_mt940(data: bytes) -> list[Statement]:
    import mt940

    text = _decode(data)
    result: dict[str, Statement] = {}
    # One file may hold several statements, also of several accounts.
    for part in re.split(r"(?m)^(?=:20:)", text):
        account = re.search(r"(?m)^:25:(.+)$", part)
        if not account:
            continue
        name = account[1].strip()
        s = result.setdefault(name, Statement("mt940", "MT940-Datei", iban=tidy_iban(name)))
        try:
            parsed = mt940.models.Transactions()
            parsed.parse(part)
        except Exception:  # noqa: BLE001 - the library raises whatever the broken line leads to
            raise FileError("Die MT940-Datei ist beschädigt.") from None
        s.bookings += [mt940_booking(t.data) for t in parsed if t.data.get("amount")]
        if closing := parsed.data.get("final_closing_balance"):
            day = f"{closing.date:%Y-%m-%d}"
            if s.balance_at is None or day >= s.balance_at:
                s.balance, s.balance_at = cents(closing.amount.amount), day
    result = {k: s for k, s in result.items() if s.bookings or s.balance is not None}
    if not result:
        raise FileError("Die MT940-Datei enthält keine Umsätze.")
    return list(result.values())
