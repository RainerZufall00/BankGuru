"""Turns the many spellings of banks into comparable text."""

import re

_UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss", "é": "e", "è": "e", "á": "a", "ó": "o"})
_NOISE = {
    "eref", "mref", "cred", "kref", "svwz", "abwa", "iban", "bic", "end", "ref", "mandatsref", "glaeubiger",
    "sepa", "der", "die", "das", "und", "fuer", "von", "vom", "mit", "ihr", "ihre", "sagt", "danke", "gmbh",
    "kg", "ag", "co", "mbh", "ohg", "se", "eu", "de", "deutschland", "germany", "visa", "debitkartenumsatz",
    "kartenzahlung", "lastschrift", "folgelastschrift", "ueberweisung", "card", "karte",
}  # fmt: skip


def normalize(text: str) -> str:
    """'REWE.Markt GmbH-Zw/Köln' -> 'rewe markt gmbh zw koeln'"""
    return re.sub(r"[^a-z0-9]+", " ", text.lower().translate(_UMLAUTS)).strip()


def words(text: str) -> list[str]:
    """Meaningful words only: no numbers, references or legal forms."""
    return [w for w in normalize(text).split() if len(w) > 1 and w not in _NOISE and not re.search(r"\d", w)]


_PAYPAL_SHOP = re.compile(r"(?:Ihr\s*Einkauf\s*bei|PP\.\d+\.PP\s*\.)\s*([^,/]+)", re.IGNORECASE)
_MASKED_IBAN = re.compile(r"\s*\([A-Z]{2}\d{2} XXX \w{4}\)\s*$", re.IGNORECASE)
_TERMINAL = re.compile(r"^(?:SumUp|Zettle|PAYPAL|SQ|LS|NYA)\s*[*_]\s*", re.IGNORECASE)


def strip_masked_iban(name: str) -> str:
    """Actual adds the account to names from bank sync: 'Rewe (DE12 XXX 3456)'."""
    return _MASKED_IBAN.sub("", name).strip()


def clean_payee(raw: str, purpose: str = "") -> str:
    """The name to show. The original stays in raw_payee."""
    name = strip_masked_iban(re.sub(r"\s+", " ", raw).strip())
    if normalize(name).startswith("paypal"):
        shop = _PAYPAL_SHOP.search(purpose)
        if shop and shop[1].strip(" ."):
            name = shop[1].strip(" .")
    name = _TERMINAL.sub("", name)
    # Card terminals: "REWE Markt//KOELN/DE", "EDEKA.NORD/Hamburg/DE"
    name = re.sub(r"(?://?[^/]*)?/[A-Z]{2}$", "", name).strip(" /")
    if " " not in name and name.count(".") > 1:
        name = name.replace(".", " ").strip()
    if len(name) > 4 and name.isupper():
        name = " ".join(w if len(w) < 4 else w.capitalize() for w in name.split())
    return name or raw.strip()
