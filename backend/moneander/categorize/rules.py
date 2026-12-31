"""Rules, compatible with those of Actual Budget (same fields, operators and order).

A rule is a dict: stage ('pre' | None | 'post'), conditions_op ('and' | 'or'),
conditions [{field, op, value, options}], actions [{op, field, value, options}].
Transactions are dicts with the keys in FIELDS; account and category hold ids.
"""

import re
from datetime import date, datetime, timedelta

import regex

from ..texts import pick

FIELDS = {
    "payee": "text",
    "imported_payee": "text",
    "notes": "text",
    "amount": "number",
    "date": "date",
    "account": "id",
    "category": "id",
}
_ID_OPS = {"is", "isNot", "oneOf", "notOneOf"}
_RANGE_OPS = {"is", "isapprox", "isbetween", "gt", "gte", "lt", "lte"}
OPS = {
    "text": _ID_OPS | {"contains", "doesNotContain", "matches", "hasTags", "hasAnyTag"},
    "number": _RANGE_OPS,
    "date": _RANGE_OPS,
    "id": _ID_OPS,
}
_SCORES = {"is": 10, "isNot": 10, "oneOf": 9, "notOneOf": 9, "isapprox": 5, "isbetween": 5}
_SCORES |= {"gt": 1, "gte": 1, "lt": 1, "lte": 1}
_EXACT = {"is", "isNot", "isapprox", "oneOf", "notOneOf"}


class RuleError(ValueError):
    pass


def _day(value) -> date:
    try:
        if len(value) == 10:  # "2026-W01-1" and "20260101" would be dates, too
            return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        pass
    raise RuleError("Das Datum in der Bedingung ist ungültig.")


def _is_amount(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and abs(value) <= 10**12


def _is_id(value) -> bool:
    # Rules from Actual still carry its own ids, which are texts.
    return value is None or isinstance(value, str) or _is_amount(value)


def _check_condition(cond: dict) -> None:
    field, op, value = cond.get("field"), cond.get("op"), cond.get("value")
    kind = FIELDS.get(field) if isinstance(field, str) else None
    if kind is None:
        raise RuleError(f"Das Feld „{field}“ gibt es in Moneander nicht.")
    if not isinstance(op, str) or op not in OPS[kind]:
        raise RuleError(f"Der Vergleich „{op}“ geht bei „{field}“ nicht.")
    if not isinstance(cond.get("options") or {}, dict):
        raise RuleError("Die Regel ist unvollständig.")
    if op in ("oneOf", "notOneOf"):
        fits = _is_id if kind == "id" else lambda v: isinstance(v, str)
        if not isinstance(value, list) or not value or not all(map(fits, value)):
            raise RuleError("Diese Bedingung braucht mindestens einen Wert.")
    elif op == "isbetween":
        if not isinstance(value, dict) or value.get("num1") is None or value.get("num2") is None:
            raise RuleError("Diese Bedingung braucht zwei Werte.")
        for bound in (value["num1"], value["num2"]):
            if kind == "date":
                _day(bound)
            elif not _is_amount(bound):
                raise RuleError("Diese Bedingung braucht zwei Beträge.")
    elif kind == "number" and not _is_amount(value):
        raise RuleError("Der Betrag in der Bedingung fehlt.")
    elif kind == "date":
        if not isinstance(value, str):
            raise RuleError("Wiederkehrende Termine kennt Moneander in Regeln nicht.")
        if op != "is" or len(value) == 10:
            _day(value)
        elif not re.fullmatch(r"\d{4}(-\d{2})?", value):
            raise RuleError("Das Datum in der Bedingung ist ungültig.")
    elif kind == "text" and (not isinstance(value, str) or (not value and op not in ("is", "isNot"))):
        raise RuleError("Der Text in der Bedingung fehlt.")
    elif kind == "id" and not _is_id(value):
        raise RuleError("Diese Bedingung braucht mindestens einen Wert.")
    if op == "matches":
        try:
            regex.compile(value)
        except regex.error:
            raise RuleError(f"Das Suchmuster „{value}“ ist ungültig.") from None
    elif op in ("hasTags", "hasAnyTag") and not _tags(value):
        raise RuleError("Der Text in der Bedingung fehlt.")


def _check_action(action: dict) -> None:
    op, value, options = action.get("op"), action.get("value"), action.get("options") or {}
    if not isinstance(options, dict):
        raise RuleError("Die Regel ist unvollständig.")
    if options.get("template") or options.get("formula") or options.get("method") == "formula":
        raise RuleError("Formeln und Vorlagen unterstützt Moneander nicht.")
    part = options.get("splitIndex") or 0
    if not _is_amount(part) or part < 0:
        raise RuleError("Diese Aufteilung kennt Moneander nicht.")
    if op == "set":
        if action.get("field") not in ("category", "payee", "notes"):
            raise RuleError(f"Eine Regel kann „{action.get('field')}“ nicht setzen.")
        if value is None or not (_is_id if action["field"] == "category" else lambda v: isinstance(v, str))(value):
            raise RuleError("Bei einer Aktion fehlt der Wert.")
    elif op in ("append-notes", "prepend-notes"):
        if not isinstance(value, str):
            raise RuleError("Bei einer Aktion fehlt der Text.")
    elif op == "set-split-amount":
        method = options.get("method")
        if method not in ("fixed-amount", "fixed-percent", "remainder") or not part:
            raise RuleError("Diese Aufteilung kennt Moneander nicht.")
        limit = 100 if method == "fixed-percent" else 10**12
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if method != "remainder" and not (number and abs(value) <= limit):  # also refuses infinity and NaN
            raise RuleError("Bei der Aufteilung fehlt der Betrag.")
    else:
        raise RuleError(f"Die Aktion „{op}“ gibt es in Moneander nicht.")


def check(rule: dict) -> None:
    """Raises RuleError with a readable reason when the rule cannot be used."""
    if rule.get("stage") not in (None, "pre", "post") or rule.get("conditions_op") not in ("and", "or"):
        raise RuleError("Die Regel ist unvollständig.")
    if not rule["conditions"]:
        raise RuleError("Die Regel hat keine Bedingung.")
    if not rule["actions"]:
        raise RuleError("Die Regel hat keine Aktion.")
    for cond in rule["conditions"]:
        _check_condition(cond)
    for action in rule["actions"]:
        _check_action(action)


def _tags(text: str) -> list[str]:
    return re.findall(r"#[^\s#]+", text)


def _has_tag(text: str, tag: str) -> bool:
    return re.search(rf"(?<!#){re.escape(tag)}([\s#]|$)", text) is not None


_too_slow: set[str] = set()


def _matches(pattern: str, text: str) -> bool:
    """Some patterns, like (a+)+$, would take years on the wrong text and stop the whole server."""
    if pattern in _too_slow:
        return False
    try:
        # Actual lowercases the pattern too.
        return regex.search(pattern, text[:500], regex.IGNORECASE, timeout=0.2) is not None
    except TimeoutError:
        _too_slow.add(pattern)
        return False


def _match(cond: dict, tx: dict) -> bool:
    kind, op, want = FIELDS[cond["field"]], cond["op"], cond["value"]
    have = tx.get(cond["field"])
    if kind == "text":
        have = (have or "").lower()
        if isinstance(want, list):
            want = [w.lower() for w in want]
        elif op == "matches":
            return _matches(want, have)
        else:
            want = want.lower()
    if kind == "number":
        options = cond.get("options") or {}
        if options.get("outflow"):
            if have > 0:
                return False
            have = -have
        elif options.get("inflow") and have < 0:
            return False
        if op == "isapprox":
            return abs(have - want) <= int(abs(want) * 0.075 + 0.5)
    if kind == "date":
        if op == "is":
            return have.startswith(want)  # a day, a month (2026-12) or a year (2026)
        if op == "isapprox":
            return abs(_day(have) - _day(want)) <= timedelta(days=2)
    match op:
        case "is":
            return have == want
        case "isNot":
            return have != want
        case "oneOf":
            return have in want
        case "notOneOf":
            # As in Actual: an empty category or account matches neither oneOf nor notOneOf.
            return have is not None and have not in want
        case "contains":
            return want in have
        case "doesNotContain":
            return want not in have
        case "hasTags":
            return all(_has_tag(have, t) for t in _tags(want))
        case "hasAnyTag":
            return any(_has_tag(have, t) for t in _tags(want))
        case "gt":
            return have > want
        case "gte":
            return have >= want
        case "lt":
            return have < want
        case "lte":
            return have <= want
        case "isbetween":
            low, high = sorted((want["num1"], want["num2"]))
            return low <= have <= high
    return False


def matches(rule: dict, tx: dict) -> bool:
    test = any if rule["conditions_op"] == "or" else all
    return bool(rule["conditions"]) and test(_match(c, tx) for c in rule["conditions"])


def _score(rule: dict) -> int:
    score = sum(_SCORES.get(c["op"], 0) for c in rule["conditions"])
    return score * 2 if all(c["op"] in _EXACT for c in rule["conditions"]) else score


def rank(rules: list[dict]) -> list[dict]:
    """Later rules win, so the most specific one comes last. Among equals the newer one wins."""
    stage = {"pre": 0, None: 1, "post": 2}
    return sorted(rules, key=lambda r: (stage[r["stage"]], _score(r), r.get("id") or 0))


def _split(actions: list[dict], total: int) -> list[dict]:
    parts: dict[int, dict] = {}
    for a in actions:
        parts.setdefault(a["options"]["splitIndex"], {"category": None, "amount": 0, "note": ""})
    ordered = {i: parts[i] for i in sorted(parts)}
    amounts = [a for a in actions if a["op"] == "set-split-amount"]
    for a in amounts:
        if a["options"]["method"] == "fixed-amount":
            ordered[a["options"]["splitIndex"]]["amount"] = int(a["value"])
    rest = total - sum(p["amount"] for p in ordered.values())
    for a in amounts:
        if a["options"]["method"] == "fixed-percent":
            ordered[a["options"]["splitIndex"]]["amount"] = round(rest * a["value"] / 100)
    remainder = [a["options"]["splitIndex"] for a in amounts if a["options"]["method"] == "remainder"]
    rest = total - sum(p["amount"] for p in ordered.values())
    for i in remainder:
        ordered[i]["amount"] = round(rest / len(remainder))
    if remainder:
        ordered[max(remainder)]["amount"] += total - sum(p["amount"] for p in ordered.values())
    for a in actions:
        if a["op"] == "set":
            field = "note" if a["field"] == "notes" else a["field"]
            ordered[a["options"]["splitIndex"]][field] = a["value"]
    if sum(p["amount"] for p in ordered.values()) != total:
        return []  # Amounts do not add up: leave the transaction whole and let the user look at it.
    return list(ordered.values())


def apply(ranked: list[dict], tx: dict) -> dict:
    """Runs all rules in order on a copy of tx.

    Adds 'rule' (the one that decided the category, if any) and 'splits' to the result.
    """
    tx = dict(tx, rule=None, splits=[])
    for rule in ranked:
        if not matches(rule, tx):
            continue
        parts = [a for a in rule["actions"] if (a.get("options") or {}).get("splitIndex")]
        for a in rule["actions"]:
            if a in parts:
                continue
            if a["op"] == "set":
                tx[a["field"]] = a["value"]
                if a["field"] == "category":
                    tx["rule"], tx["splits"] = rule, []
            elif a["op"] == "append-notes":
                tx["notes"] = tx["notes"] + a["value"]
            elif a["op"] == "prepend-notes":
                tx["notes"] = a["value"] + tx["notes"]
        if parts and (splits := _split(parts, tx["amount"])):
            tx["rule"], tx["splits"], tx["category"] = rule, splits, None
    return tx


_FIELD_TEXT = {
    "payee": ("Empfänger", "Payee"), "imported_payee": ("Empfänger laut Bank", "Payee according to the bank"),
    "notes": ("Verwendungszweck", "Purpose"), "amount": ("Betrag", "Amount"), "date": ("Datum", "Date"),
    "account": ("Konto", "Account"), "category": ("Kategorie", "Category"),
}  # fmt: skip
_OP_TEXT = {
    "is": ("ist", "is"), "isNot": ("ist nicht", "is not"), "oneOf": ("ist", "is"), "notOneOf": ("ist nicht", "is not"),
    "contains": ("enthält", "contains"), "doesNotContain": ("enthält nicht", "does not contain"),
    "matches": ("passt auf", "matches"), "hasTags": ("hat", "has"), "hasAnyTag": ("hat", "has"),
    "isapprox": ("ist etwa", "is about"), "gt": ("über", "over"), "gte": ("ab", "from"),
    "lt": ("unter", "under"), "lte": ("bis", "up to"),
}  # fmt: skip


def _quote(text) -> str:
    return pick(f"„{text}“", f"“{text}”")


def _show(field: str, value, names: dict) -> str:
    if field == "amount":
        number = f"{abs(value) / 100:,.2f}"
        german = number.translate(str.maketrans(",.", ".,"))
        return ("-" if value < 0 else "") + pick(f"{german} €", f"€{number}")
    if FIELDS[field] == "id":
        return _quote(names.get((field, value), "?"))
    return _quote(value)


def describe(rule: dict, names: dict) -> str:
    """'Empfänger enthält „rewe“ und Betrag unter -10,00 €'. names maps (field, id) to a name."""
    either, both = pick(" oder ", " or "), pick(" und ", " and ")
    parts = []
    for c in rule["conditions"]:
        field, value = c["field"], c["value"]
        if c["op"] == "isbetween":
            low, high = sorted((value["num1"], value["num2"]))
            text = pick("zwischen ", "between ") + _show(field, low, names) + both + _show(field, high, names)
        else:
            shown = value if isinstance(value, list) else [value]
            text = f"{pick(*_OP_TEXT[c['op']])} {either.join(_show(field, v, names) for v in shown)}"
        parts.append(f"{pick(*_FIELD_TEXT[field])} {text}")
    return (either if rule["conditions_op"] == "or" else both).join(parts)


def effect(rule: dict, names: dict) -> str:
    parts = []
    for a in rule["actions"]:
        if a["op"] == "set" and a["field"] == "category":
            parts.append(names.get(("category", a["value"]), pick("gelöschte Kategorie", "deleted category")))
        elif a["op"] == "set" and a["field"] == "payee":
            parts.append(f"{pick('Empfänger', 'payee')} {_quote(a['value'])}")
        elif a["op"] == "set" and a["field"] == "notes":
            parts.append(f"{pick('Notiz', 'note')} {_quote(a['value'])}")
        elif a["op"] in ("append-notes", "prepend-notes"):
            parts.append(f"{pick('Notiz ergänzen:', 'add to the note:')} {_quote(a['value'])}")
    if any(a["op"] == "set-split-amount" for a in rule["actions"]):
        return pick("Aufteilen: ", "Split: ") + ", ".join(dict.fromkeys(parts))
    return ", ".join(parts)
