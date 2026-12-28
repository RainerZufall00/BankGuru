"""Reads what brokers export as CSV.

Trade Republic: the official export of all transactions. Its columns are known from descriptions of
others (github.com/aritzmmartinez/libtraderepublic), not from a document of Trade Republic.
finanzen.net zero and others: no description of the format was found, so any table with a day, an
ISIN and a number of shares is read by the usual German and English column names.
"""

import hashlib
import re
from collections import Counter
from decimal import Decimal, InvalidOperation

from ..depots import Trade
from ..ingest import Booking, cents

TRADE_REPUBLIC = {"datetime", "category", "type", "symbol", "shares", "amount", "fee", "tax", "transaction_id"}
_CASH = {
    "INTEREST_PAYMENT": "Zinsen",
    "DIVIDEND": "Dividende",
    "BENEFITS_SAVEBACK": "Saveback",
    "CARD_TRANSACTION": "Kartenzahlung",
    "CARD_TRANSACTION_INTERNATIONAL": "Kartenzahlung",
    "CUSTOMER_INPAYMENT": "Einzahlung",
    "FINAL_MATURITY": "Rückzahlung Anleihe",
    "PRIVATE_MARKET_BUY": "Private Markets",
}

_COLUMNS = {
    "date": ("ausführungsdatum", "datum ausführung", "ausführung datum", "handelsdatum", "handelstag", "schlusstag",
             "datum", "date", "buchungsdatum", "buchungstag", "zeitpunkt", "ausgeführt am", "valuta"),
    "isin": ("isin",),
    "name": ("name", "wertpapier", "wertpapiername", "bezeichnung", "titel", "instrument", "produkt", "wertpapierbezeichnung"),
    "shares": ("anzahl ausgeführt", "ausgeführte anzahl", "ausgeführte stücke", "stück", "stücke", "anzahl", "menge",
               "stück/nominale", "nominale", "stückzahl", "shares", "quantity"),
    "price": ("ausführung kurs", "ausführungskurs", "ausführungspreis", "kurs", "preis", "price", "kurs (eur)", "kurs in eur"),
    "amount": ("gesamtbetrag", "betrag", "kurswert", "endbetrag", "gegenwert", "wert", "ausmachender betrag",
               "amount", "betrag (eur)", "betrag in eur", "volumen"),
    "side": ("richtung", "typ", "transaktionstyp", "transaktionsart", "auftragsart", "geschäftsart", "umsatzart", "order",
             "art", "type", "side", "kauf/verkauf", "transaktion", "aktion", "vorgang"),
    "status": ("status", "orderstatus"),
    "id": ("ordernummer", "order-id", "order id", "orderid", "transaktionsnummer", "transaktions-id", "referenz", "id"),
    "time": ("ausführungszeit", "zeit ausführung", "ausführung zeit", "uhrzeit", "zeit", "time"),
    "currency": ("währung", "currency"),
}  # fmt: skip
_OUT = re.compile(r"verkauf|sell|ausbuchung|auslieferung|fällig|tilgung|ausgang", re.IGNORECASE)
_IN = re.compile(r"\bkauf|buy|sparplan|einbuchung|einlieferung|eingang", re.IGNORECASE)
_NOT_DONE = re.compile(
    r"offen|storn|gestrichen|gelöscht|abgelehnt|abgelaufen|verfallen|cancel|reject|expired|pending", re.IGNORECASE
)


def _number(text: str, comma: bool) -> Decimal | None:
    text = re.sub(r"[^\d,.+-]", "", text or "")
    if not re.search(r"\d", text):
        return None
    if text.endswith("-"):
        text = "-" + text[:-1]
    text = text.replace(".", "").replace(",", ".") if comma else text.replace(",", "")
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _uses_comma(cells: list[str], delimiter: str) -> bool:
    """1.234,56 or 1,234.56? One clear number decides for the whole file."""
    votes = Counter()
    for c in cells:
        c = re.sub(r"[^\d,.]", "", c)
        found = re.findall(r"[.,]", c)
        if not found:
            continue
        digits = len(c) - max(c.rfind(","), c.rfind(".")) - 1
        if len(set(found)) == 2 or (len(found) == 1 and (digits != 3 or c.startswith("0"))):
            votes[found[-1]] += 1
    return votes[","] > votes["."] if votes else delimiter == ";"


def _key(*parts) -> str:
    return hashlib.sha256("\x1f".join(map(str, parts)).encode()).hexdigest()


def read(
    rows: list[list[str]], delimiter: str, parse_date
) -> tuple[str, str, list[Booking], list[Trade], str | None] | None:
    """(source, label, bookings, trades, problem) or None when this is not from a broker."""
    for number, row in enumerate(rows[:40]):
        names = [c.strip().lower() for c in row]
        if TRADE_REPUBLIC <= set(names):
            return (
                "csv-traderepublic",
                "Trade Republic (CSV)",
                *_trade_republic(names, rows[number + 1 :], delimiter),
            )
        columns = {}
        for role, options in _COLUMNS.items():
            found = [names.index(o) for o in options if o in names]
            if role == "side":  # "Typ" may also say "Limit" or "Market"
                found = [i for i in found if any(i < len(r) and _IN.search(r[i]) for r in rows[number + 1 :])]
            if found:
                columns[role] = found[0]
        if "isin" not in columns:
            continue
        lacking = [w for r, w in (("date", "Datum"), ("shares", "Stückzahl")) if r not in columns]
        if "side" not in columns and "amount" not in columns:
            lacking.append("Kauf oder Verkauf")
        if lacking:
            shown = ", ".join(c.strip() for c in row if c.strip())[:400]
            return (
                "",
                "",
                [],
                [],
                f"Das sieht nach einem Depot aus, aber mir fehlt: {', '.join(lacking)}. Gefundene Spalten: {shown}",
            )
        return ("csv-depot", "Depot (CSV)", [], *_generic(columns, rows[number + 1 :], delimiter, parse_date))
    return None


def _trade_republic(names: list[str], rows: list[list[str]], delimiter: str):
    bookings, trades, broken = [], [], 0
    for row in rows:
        if not any(c.strip() for c in row):
            continue
        r = dict(zip(names, (c.strip() for c in row)))
        day = (r.get("date") or r["datetime"])[:10]
        shares, price = _number(r["shares"], False), _number(r.get("price", ""), False)
        parts = [_number(r.get(k, ""), False) for k in ("amount", "fee", "tax")]
        total = cents(sum(p or 0 for p in parts))
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            broken += 1
        elif r.get("currency", "EUR") not in ("EUR", ""):
            return [], [], f"Die Datei enthält Beträge in {r['currency'][:10]}. Bisher kann ich nur Euro."
        elif r["category"].upper() == "CASH":
            if total == 0:
                continue
            kind = _CASH.get(r["type"].upper(), "")
            payee = r.get("counterparty_name") or r.get("name") or kind or "Trade Republic"
            text = " ".join(dict.fromkeys(filter(None, (kind, r.get("payment_reference"), r.get("description")))))
            bookings.append(Booking(day, total, payee, text, r.get("counterparty_iban"), None, kind or None))
        elif shares is None or not r["symbol"]:
            broken += 1
        else:
            if r["type"].upper() in ("BUY", "SELL"):
                shares = abs(shares) * (1 if r["type"].upper() == "BUY" else -1)
            key = r["transaction_id"] or _key(r["datetime"], r["symbol"], shares, total)
            # One event may move two securities or book out and in under the same number.
            trades.append(
                Trade(f"{key}|{r['symbol']}|{shares}", day, r["symbol"], r.get("name", ""), shares, price, total)
            )
    problem = f"{broken} Zeilen kann ich nicht lesen." if broken else None
    return bookings, trades, problem


def _generic(columns: dict[str, int], rows: list[list[str]], delimiter: str, parse_date):
    trades, broken, seen = [], 0, Counter()
    numeric = [columns[c] for c in ("shares", "price", "amount") if c in columns]
    comma = _uses_comma([row[i] for row in rows for i in numeric if i < len(row)], delimiter)

    for row in rows:

        def cell(role, row=row):
            return row[columns[role]].strip() if role in columns and columns[role] < len(row) else ""

        isin = cell("isin").upper()
        if not isin or _NOT_DONE.search(cell("status")):
            continue
        if cell("currency") not in ("", "EUR", "€"):
            return [], f"Die Datei enthält Beträge in {cell('currency')[:10]}. Bisher kann ich nur Euro."
        day = parse_date(re.split(r"[ T]", cell("date"))[0])
        shares, price, amount = (_number(cell(c), comma) for c in ("shares", "price", "amount"))
        side = cell("side")
        if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", isin) or day is None or shares is None:
            broken += 1
            continue
        if _OUT.search(side):
            shares = -abs(shares)
        elif _IN.search(side):
            shares = abs(shares)
        elif side:
            continue  # dividends and the like do not change the number of shares
        elif shares > 0 and amount is not None and "side" not in columns:
            shares = shares if amount < 0 else -shares
        if shares == 0:
            continue
        if amount is None and price is not None:
            amount = price * abs(shares)
        if price is None and amount:
            price = abs(amount) / abs(shares)
        total = cents(abs(amount or 0)) * (1 if shares < 0 else -1)
        key = _key(cell("id"), day, cell("time"), isin, shares.normalize(), total)
        seen[key] += 1
        trades.append(Trade(f"{key}|{seen[key]}", day, isin, cell("name"), shares, price, total))
    problem = f"{broken} Zeilen haben kein lesbares Datum, keine ISIN oder keine Stückzahl." if broken else None
    if not trades and not problem:
        problem = "Die Datei enthält keine ausgeführten Käufe oder Verkäufe."
    return trades, problem
