"""Every route, also one that somebody adds later: nothing without a login, nothing of other people."""

import re

import pytest
from test_api import HEADERS, PASSWORD, anna, ben, client  # noqa: F401

from moneander import security
from moneander.routes import banks, contracts, data, depots, imports, money, people, tags

ROUTES = [
    (method, route.path.removeprefix("/api"))
    for module in (banks, contracts, data, depots, imports, money, people, tags)
    for route in module.router.routes
    for method in route.methods
]
# Needed to log in, or harmless without.
OPEN = {
    ("GET", "/status"), ("POST", "/setup"), ("POST", "/login"), ("POST", "/logout"), ("POST", "/oidc/start"),
    ("GET", "/oidc/app"), ("POST", "/oidc/app"), ("GET", "/oidc/callback"),
}  # fmt: skip


@pytest.mark.parametrize("method, path", ROUTES)
def test_needs_a_login(anna, method, path):  # noqa: F811
    if (method, path) in OPEN:
        return
    with client() as stranger:
        assert stranger.request(method, "/api" + re.sub(r"\{.*?\}", "1", path)).status_code == 401


def test_nothing_of_other_people(anna, ben, conn):  # noqa: F811
    """Ben tries every route with Anna's ids. Nothing works, nothing changes."""
    space = anna.ok("GET", "/me")["spaces"][0]["id"]
    bens = ben.ok("GET", "/me")["spaces"][0]["id"]
    account = anna.ok("POST", "/accounts", json={"name": "Giro", "kind": "giro", "space_id": space})["id"]
    category = anna.ok("POST", "/categories", json={"name": "Geheim", "kind": "expense", "space_id": space})["id"]
    new = {"account_id": account, "date": "2026-12-01", "amount": -500, "payee": "Arzt", "category_id": category}
    tx = anna.ok("POST", "/transactions", json=new)["id"]
    rule = {
        "conditions": [{"field": "payee", "op": "is", "value": "Arzt"}],
        "actions": [{"op": "set", "field": "category", "value": category}],
    }
    rule_id = anna.ok("POST", "/rules", json=rule | {"space_id": space})["id"]
    tag = anna.ok("POST", "/tags", json={"name": "Kur", "space_id": space})["id"]
    connection = conn.execute(
        "INSERT INTO connections (user_id, provider, name, config, secrets) VALUES (1, 'comdirect', 'c', '{}', ?)",
        (security.encrypt({"login": "1"}),),
    ).lastrowid
    imported = conn.execute("INSERT INTO imports (user_id, source, filename) VALUES (1, 'file', 'x')").lastrowid
    own = ben.ok("POST", "/accounts", json={"name": "Giro", "kind": "giro", "space_id": bens})["id"]
    bens_tx = ben.ok("POST", "/transactions", json=new | {"account_id": own, "category_id": None})["id"]
    bens_tag = ben.ok("POST", "/tags", json={"name": "Kur", "space_id": bens})["id"]
    acc = {"name": "Meins", "kind": "giro", "space_id": bens}
    cat = {"name": "Meins", "kind": "expense"}

    tries = [
        ("PATCH", "/connections/{connection_id}", connection, {"name": "x"}),
        ("DELETE", "/connections/{connection_id}", connection, None),
        ("DELETE", "/connections/{connection_id}/accounts/{external_id:path}", connection, None),
        ("POST", "/connections/{connection_id}/sync", connection, None),
        ("GET", "/jobs/{job_id}", "x", None),
        ("POST", "/jobs/{job_id}/answer", "x", {"prompt_id": "x", "value": "x"}),
        ("POST", "/jobs/{job_id}/cancel", "x", None),
        ("PUT", "/contracts/{tx_id}", tx, {"hidden": True}),
        ("POST", "/contracts/{tx_id}/decision", tx, {"cancelled": True}),
        ("PUT", "/accounts/{account_id}/holdings/{isin}", account, {"price": 1}),
        ("PUT", "/accounts/{account_id}/value", account, {"value": 1}),
        ("DELETE", "/imports/{import_id}", imported, None),
        ("GET", "/transactions/{tx_id}", tx, None),
        ("PATCH", "/transactions/{tx_id}", tx, {"notes": "x"}),
        ("DELETE", "/transactions/{tx_id}", tx, None),
        ("PUT", "/transactions/{tx_id}/share", tx, {"space_id": bens, "category_id": category}),
        ("DELETE", "/transactions/{tx_id}/share", tx, None),
        ("POST", "/transactions/{tx_id}/always", tx, None),
        ("PATCH", "/shares/{tx_id}", tx, {"category_id": category}),
        ("PUT", "/categories/{category_id}", category, cat),
        ("DELETE", "/categories/{category_id}", category, None),
        ("PUT", "/rules/{rule_id}", rule_id, rule),
        ("PATCH", "/rules/{rule_id}", rule_id, {"enabled": False}),
        ("DELETE", "/rules/{rule_id}", rule_id, None),
        ("PUT", "/accounts/{account_id}", account, acc),
        ("DELETE", "/accounts/{account_id}", account, None),
        ("POST", "/users/{user_id}/password", 1, {"password": PASSWORD}),
        ("DELETE", "/users/{user_id}", 1, None),
        ("PUT", "/spaces/{space_id}", space, {"name": "x", "members": [1, 2]}),
        ("DELETE", "/spaces/{space_id}", space, None),
        ("GET", "/tags/{tag_id}", tag, None),
        ("PUT", "/tags/{tag_id}", tag, {"name": "x"}),
        ("DELETE", "/tags/{tag_id}", tag, None),
        ("POST", "/tags/{tag_id}/bookings", tag, {"add": [bens_tx]}),
        # his own things, with something of hers inside
        ("PATCH", "/transactions/{tx_id}", bens_tx, {"category_id": category}),
        ("PUT", "/transactions/{tx_id}/share", bens_tx, {"space_id": space, "category_id": category}),
        ("PUT", "/accounts/{account_id}", own, acc | {"space_id": space}),
        ("POST", "/tags/{tag_id}/bookings", bens_tag, {"add": [tx]}),
        ("POST", "/tags/{tag_id}/bookings", bens_tag, {"skip": [tx]}),
        ("POST", "/accounts", None, acc | {"space_id": space}),
        ("POST", "/categories", None, cat | {"space_id": space}),
        ("POST", "/transactions", None, new),
        ("POST", "/transactions", None, new | {"account_id": own}),
        ("POST", "/rules", None, rule | {"space_id": space}),
        ("POST", "/rules", None, rule | {"space_id": bens}),
        ("POST", "/tags", None, {"name": "x", "space_id": space}),
        ("PUT", "/limits", None, {"space_id": space, "amount": 1}),
        ("PUT", "/limits", None, {"space_id": bens, "category_id": category, "amount": 1}),
        ("PUT", "/settings/fints-product-id", None, {"value": "x"}),
        ("POST", "/backup", None, {"password": PASSWORD}),
        ("GET", "/backup/auto", None, None),
        ("PUT", "/backup/auto", None, {"every": 1, "keep": 1, "password": PASSWORD}),
        ("DELETE", "/backup/auto", None, None),
        ("GET", "/backup/files/{name}", "moneander-2026-01-01-000000.backup", None),
        ("POST", "/users", None, {"username": "x", "password": PASSWORD}),
        *[
            ("GET", f"{path}{'&' if '?' in path else '?'}space={space}", None, None)
            for path in (
                "/overview?month=2026-12", "/overview/group?month=2026-12&side=expense&name=Geheim",
                "/transactions", "/contracts", "/wealth", "/tags", "/export/transactions.csv", "/export/all.json",
            )
        ],
    ]  # fmt: skip
    missing = {r for r in ROUTES if "{" in r[1]} - {(m, p) for m, p, *_ in tries}
    assert not missing, "new routes belong into this list"

    before = list(conn.iterdump())
    for method, path, item, body in tries:
        answer = ben.request(method, "/api" + re.sub(r"\{.*?\}", str(item), path), json=body)
        assert answer.status_code in (400, 403, 404), (method, path, answer.status_code, answer.text)
        assert "Arzt" not in answer.text and "Geheim" not in answer.text
    assert list(conn.iterdump()) == before
    for path in ("/transactions", "/accounts", "/categories", "/rules", "/tags", "/imports", "/connections"):
        assert not re.search("Arzt.*Geheim|Geheim|comdirect", ben.request("GET", "/api" + path).text), path
