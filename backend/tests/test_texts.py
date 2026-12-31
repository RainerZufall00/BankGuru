"""German and English: nothing may be missing, and nothing may be translated by accident."""

import ast
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from moneander import texts
from moneander.app import app
from moneander.categorize import defaults, rules

CODE = Path(texts.__file__).parent
EN = {"Accept-Language": "en-GB,en;q=0.9,de;q=0.8"}


def _literals():
    """All texts in the code, f-strings with {} for what they contain, without docstrings."""
    for path in CODE.rglob("*.py"):
        if path.name in ("texts.py", "demo.py", "defaults.py", "export.py", "db.py"):
            continue
        tree = ast.parse(path.read_text())
        inner = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in ast.walk(n) if v is not n}
        docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
        for n in ast.walk(tree):
            if id(n) in inner | docs:
                continue
            if isinstance(n, ast.JoinedStr):
                yield path, "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in n.values)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                yield path, n.value


def test_every_sentence_has_an_english_version():
    found = list(_literals())
    sentence = re.compile(r"[A-ZÄÖÜa-z„{][^\n]* [^\n]*[.?]")
    sql = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE|WHERE|CASE)\b")
    missing = {
        f"{path.name}: {text}"
        for path, text in found
        if sentence.fullmatch(text) and not sql.search(text) and not re.search(r"\\| = ", text) and text not in texts.ENGLISH
    }
    assert not missing
    code = "\n".join(text for _, text in found)
    assert not [text for text in texts.ENGLISH if text not in code]


@pytest.mark.parametrize("german", texts.ENGLISH)
def test_translations_keep_their_gaps(german):
    english = texts.ENGLISH[german]
    assert german.count("{}") == english.count("{}")
    assert not re.search(r"[äöüß„]", english)


def test_words_of_others_stay_as_they_are():
    with texts.speaking("en"):
        assert texts.tr("Diesen Umsatz gibt es nicht.") == "This transaction does not exist."
        assert texts.tr("Bitte gib die PIN für „Datum {0} {}“ ein.") == "Please enter the PIN for “Datum {0} {}”."
        assert texts.tr(
            "Das sieht nach einem Depot aus, aber mir fehlt: Datum, Stückzahl. Gefundene Spalten: Datum, ISIN"
        ).endswith("missing: Date, Number of shares. Columns found: Datum, ISIN")
        assert texts.tr("Lidl sagt danke") == "Lidl sagt danke"
        assert texts.tr("x" * 100_000 + "{") == "x" * 100_000 + "{"
    assert texts.tr("Fertig") == "Fertig"


@pytest.mark.parametrize(
    ("query", "header", "lang"),
    [
        (None, None, "de"), (None, "*", "de"), (None, "de-AT,en;q=0.5", "de"), (None, "en-US,de;q=0.9", "en"),
        (None, "fr", "en"), ("en", "de", "en"), ("de", "en", "de"), ("xx", "de", "de"),
    ],
)  # fmt: skip
def test_language_of_a_request(query, header, lang):
    assert texts.wanted(query, header) == lang


@pytest.fixture
def client():
    with TestClient(app, headers={"X-Requested-With": "moneander"}) as c:
        yield c


def test_errors_follow_the_browser(client):
    assert client.get("/api/me").json()["detail"] == "Bitte melde dich an."
    assert client.get("/api/me", headers=EN).json()["detail"] == "Please sign in."
    assert client.get("/api/me?lang=en").json()["detail"] == "Please sign in."
    assert client.post("/api/setup", json={"username": "anna", "password": "short"}, headers=EN).json()["detail"].startswith("The password needs")
    assert client.get("/api/nothing", headers=EN).json()["detail"] == "This does not exist."


def test_default_categories_follow_the_language(client):
    client.post("/api/setup", json={"username": "anna", "password": "long enough pw"}, headers=EN)
    space = client.get("/api/me").json()["spaces"][0]
    assert space["name"] == "Private"
    named = {c["name"]: c for c in client.get("/api/categories", headers=EN).json()}
    assert {"Groceries", "Rent & housing"} <= set(named)
    food = named["Groceries"]

    # Saving without a new name keeps it a default one, a name of one's own stays in both languages.
    path = f"/api/categories/{food['id']}"
    client.put(path, json={"name": "Groceries", "kind": "expense", "hidden": True}, headers=EN)
    assert "Lebensmittel" in {c["name"] for c in client.get("/api/categories").json()}
    client.put(path, json={"name": "Food", "kind": "expense"}, headers=EN)
    for headers in ({}, EN):
        assert "Food" in {c["name"] for c in client.get("/api/categories", headers=headers).json()}


def test_transactions_search_and_overview(client):
    client.post("/api/setup", json={"username": "anna", "password": "long enough pw"})
    space = client.get("/api/me").json()["spaces"][0]["id"]
    ids = {c["name"]: c["id"] for c in client.get("/api/categories").json()}
    giro = client.post("/api/accounts", json={"space_id": space, "name": "Giro", "kind": "giro"}).json()["id"]
    for amount, category in ((-5423, ids["Lebensmittel"]), (-1000, None)):
        body = {"account_id": giro, "date": "2026-12-03", "amount": amount, "payee": "Qwertz", "category_id": category}
        assert client.post("/api/transactions", json=body).status_code == 200
    rule = {
        "space_id": space,
        "conditions": [
            {"field": "payee", "op": "contains", "value": "qwertz"},
            {"field": "amount", "op": "gte", "value": -123456},
        ],
        "actions": [{"op": "set", "field": "category", "value": ids["Shopping"]}],
    }
    assert client.post("/api/rules", json=rule).status_code == 200

    def names(headers):
        month = client.get(f"/api/overview?space={space}&month=2026-12", headers=headers).json()
        return {g["name"] for g in month["expense"]}

    assert names({}) == {"Lebensmittel", "Shopping"}
    assert names(EN) == {"Groceries", "Shopping"}
    group = f"/api/overview/group?space={space}&month=2026-12&side=expense&name=Groceries"
    assert len(client.get(group, headers=EN).json()) == 1

    def search(q, headers):
        return client.get("/api/transactions", params={"q": q}, headers=headers).json()["items"]

    assert len(search("54,23", {})) == len(search("54.23", {})) == 1
    assert len(search("54.23", EN)) == len(search("groceries", EN)) == 1
    by_rule = next(t for t in search("Qwertz", EN) if t["cat_source"] == "rule")
    assert by_rule["cat_reason"] == "Rule: Payee contains “qwertz” and Amount from -€1,234.56"
    by_rule = next(t for t in search("Qwertz", {}) if t["cat_source"] == "rule")
    assert by_rule["cat_reason"] == "Regel: Empfänger enthält „qwertz“ und Betrag ab -1.234,56 €"
    assert client.get("/api/rules", headers=EN).json()[0]["result"] == "Shopping"


def test_export_in_english(client):
    client.post("/api/setup", json={"username": "anna", "password": "long enough pw"})
    names = {c["name"] for c in client.get("/api/export/all.json?lang=en").json()["categories"]}
    assert "Groceries" in names
    assert defaults.guess_key("Groceries", "expense") == "groceries"


def test_every_comparison_has_a_text():
    for op in rules._OP_TEXT.values():
        assert len(op) == 2
