"""Bundled list of German merchants. Works without any training and without a network."""

import re
from functools import cache
from pathlib import Path

from .text import normalize


@cache
def _index() -> tuple[dict[str, str], dict[str, str], int]:
    out: dict[str, str] = {}
    incoming: dict[str, str] = {}
    for line in (Path(__file__).parent / "merchants.txt").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        key, names = line.split(":", 1)
        target = incoming if key.startswith("+") else out
        for name in names.split(","):
            target[name.strip()] = key.lstrip("+")
    longest = max(len(n.split()) for n in out | incoming)
    return out, incoming, longest


def _find(names: dict[str, str], text: str, longest: int) -> tuple[str, str] | None:
    """The longest known phrase in text; the first one if several are equally long."""
    tokens = text.split()
    for size in range(min(longest, len(tokens)), 0, -1):
        for i in range(len(tokens) - size + 1):
            if key := names.get(phrase := " ".join(tokens[i : i + size])):
                return key, phrase
    return None


def lookup(payee: str, purpose: str, amount: int) -> tuple[str, str] | None:
    """(category key, matched name) or None. The payee counts more than the purpose."""
    out, incoming, longest = _index()
    payee, purpose = normalize(payee), normalize(purpose)
    if amount > 0:
        # Money from a shop is a refund and belongs to the shop's category; "Gehalt" beats both.
        return (
            _find(incoming, purpose, longest) or _find(incoming, payee, longest) or _find(out, payee, longest)
        )
    if hit := _find(out, payee, longest):
        return hit
    # In a purpose, short words are mostly coincidence ("Strom" is fine, "tk" or "eni" are not).
    hit = _find(out, purpose, longest)
    return hit if hit and len(re.sub(r"\s", "", hit[1])) >= 5 else None
