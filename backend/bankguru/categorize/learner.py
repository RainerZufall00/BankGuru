"""A small naive Bayes model, trained only from this space's own transactions.

It runs in plain Python in well under a few seconds and says nothing when unsure: the
confidence needed is chosen by cross-validation, so that about 95 % of its answers were right.
"""

import math
from collections import Counter, defaultdict

from .text import words

MIN_EXAMPLES = 30
MAX_EXAMPLES = 5000
WANTED_PRECISION = 0.95


def features(tx) -> dict[str, float]:
    found = {f"p:{w}": 3.0 for w in words(tx["raw_payee"] or tx["payee"])}
    found |= {f"p:{w}": 3.0 for w in words(tx["payee"])}
    found |= {f"s:{w}": 1.0 for w in words(tx["purpose"])[:20]}
    if tx["counter_iban"]:
        found[f"i:{tx['counter_iban']}"] = 3.0
    if tx["creditor_id"]:
        found[f"c:{tx['creditor_id']}"] = 3.0
    found["in" if tx["amount"] > 0 else "out"] = 2.0
    return found


class Model:
    def __init__(self, examples: list[tuple[dict, int]]):
        self._fit(examples)
        self.threshold = math.inf

    def _fit(self, examples):
        self.classes = Counter(label for _, label in examples)
        self.counts = defaultdict(Counter)
        self.totals = Counter()
        for feats, label in examples:
            for name, weight in feats.items():
                self.counts[name][label] += weight
                self.totals[label] += weight
        self.n = len(examples)

    def scores(self, feats: dict[str, float]) -> list[tuple[float, int]]:
        """(probability, category id), best first. Empty when nothing about tx was seen before."""
        known = [(self.counts[f], w) for f, w in feats.items() if f in self.counts]
        if len(known) < 2:  # only the direction of the money
            return []
        vocabulary = len(self.counts)
        logs = {}
        for label, n in self.classes.items():
            total = self.totals[label] + 0.1 * vocabulary
            logs[label] = math.log(n / self.n) + sum(
                w * math.log((seen[label] + 0.1) / total) for seen, w in known
            )
        top = max(logs.values())
        weights = {label: math.exp(max(v - top, -50)) for label, v in logs.items()}
        whole = sum(weights.values())
        return sorted(((w / whole, label) for label, w in weights.items()), reverse=True)


def train(rows: list) -> Model | None:
    """rows: transactions whose category the user has confirmed, newest first."""
    examples = [(features(r), r["category_id"]) for r in rows[:MAX_EXAMPLES]]
    if len(examples) < MIN_EXAMPLES or len({label for _, label in examples}) < 2:
        return None
    results = []
    for fold in range(5):
        part = Model([e for i, e in enumerate(examples) if i % 5 != fold])
        for feats, label in examples[fold::5]:
            if ranked := part.scores(feats):
                results.append((ranked[0][0], ranked[0][1] == label))
    model = Model(examples)
    # The lowest confidence at which enough answers were right.
    right = 0
    results.sort(reverse=True)
    for i, (confidence, correct) in enumerate(results, 1):
        right += correct
        last_of_equals = i == len(results) or results[i][0] < confidence
        if last_of_equals and i >= 10 and right / i >= WANTED_PRECISION:
            model.threshold = confidence
    return model
