"""Login through a simulated identity provider."""

import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, unquote, urlsplit

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from test_api import anna, ben, client  # noqa: F401

from moneander import oidc
from moneander.config import settings

ISSUER = "https://sso.example/app/"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class Provider:
    def __init__(self, home="https://guru.example"):
        self.home = home
        self.person = {"sub": "s-anna", "preferred_username": "anna.sso"}
        self.changes, self.key, self.alg, self.methods = {}, KEY, "RS256", ["client_secret_basic"]
        self.codes = {}

    def approve(self, url: str) -> str:
        """What the browser does at the provider: the address it is sent back to."""
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert url.startswith(ISSUER + "authorize?") and q["response_type"] == "code"
        assert q["redirect_uri"] == f"{self.home}/api/oidc/callback" and "openid" in q["scope"]
        assert q["code_challenge_method"] == "S256"
        self.codes["c1"] = q
        return f"/api/oidc/callback?state={q['state']}&code=c1"

    def __call__(self, method, url, data=None, auth=None, **_):
        path = url.removeprefix(ISSUER)
        if path == ".well-known/openid-configuration":
            return self.reply(
                issuer=ISSUER, authorization_endpoint=ISSUER + "authorize", token_endpoint=ISSUER + "token",
                jwks_uri=ISSUER + "keys", token_endpoint_auth_methods_supported=self.methods,
            )  # fmt: skip
        if path == "keys":
            key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
            return self.reply(keys=[key | {"kid": "k1", "use": "sig", "alg": "RS256"}])
        assert (method, path) == ("POST", "token")
        if "client_secret_basic" in self.methods:
            assert auth == ("moneander", "geheim") and "client_secret" not in data
        else:
            assert auth is None and data["client_secret"] == "geheim"
        q = self.codes.pop(data["code"])
        digest = hashlib.sha256(data["code_verifier"].encode()).digest()
        assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == q["code_challenge"]
        now = int(time.time())
        claims = {"iss": ISSUER, "aud": "moneander", "iat": now, "exp": now + 300, "nonce": q["nonce"]}
        key = "geheim" * 8 if self.alg == "HS256" else self.key
        return self.reply(
            id_token=jwt.encode(claims | self.person | self.changes, key, self.alg, headers={"kid": "k1"})
        )

    @staticmethod
    def reply(**data):
        class Answer:
            status_code = 200

            def json(self):
                return data

        return Answer()


@pytest.fixture
def nobody():
    return client()


@pytest.fixture
def sso(monkeypatch):
    values = {
        "oidc_issuer": ISSUER, "oidc_client_id": "moneander", "oidc_client_secret": "geheim",
        "oidc_name": "Heim-Login", "public_url": "https://guru.example",
    }  # fmt: skip
    for key, value in values.items():
        monkeypatch.setattr(settings, key, value)
    monkeypatch.setattr(oidc, "_metadata", None)
    provider = Provider()
    monkeypatch.setattr(oidc.requests, "request", provider)
    return provider


def back(c, provider, link=False) -> str:
    """Goes through the whole login; returns where the browser ends up."""
    url = c.ok("POST", "/oidc/start", json={"link": link})["url"]
    answer = c.get(provider.approve(url), follow_redirects=False)
    assert answer.status_code == 303
    return unquote(answer.headers["location"])


def test_off_by_default(nobody):
    status = nobody.ok("GET", "/status")
    assert (status["oidc"], status["password_login"]) == (None, True)
    nobody.fails("POST", "/oidc/start", json={})


def test_link_then_log_in(anna, sso):  # noqa: F811
    assert back(anna, sso, link=True) == "/mehr/zugang"
    assert anna.ok("GET", "/me")["oidc_linked"]
    stranger = client()
    assert back(stranger, sso) == "/"
    assert stranger.ok("GET", "/me")["username"] == "Anna"
    # The same login cannot be connected to a second person.
    anna.ok("DELETE", "/oidc/link")
    assert not anna.ok("GET", "/me")["oidc_linked"]
    assert "noch kein Konto" in back(client(), sso)


def test_unknown_people_stay_out(anna, sso, monkeypatch):  # noqa: F811
    c = client()
    assert "noch kein Konto" in back(c, sso)
    c.fails("GET", "/me", 401)
    # Even with automatic accounts, an equal name does not open the existing account.
    monkeypatch.setattr(settings, "oidc_auto_create", True)
    sso.person["preferred_username"] = "Anna"
    assert "gibt es in Moneander schon" in back(c, sso)
    c.fails("GET", "/me", 401)


def test_a_login_belongs_to_one_person(anna, ben, sso):  # noqa: F811
    back(anna, sso, link=True)
    assert "anderen Konto" in back(ben, sso, link=True)
    assert not ben.ok("GET", "/me")["oidc_linked"]


def test_automatic_accounts(nobody, sso, monkeypatch):
    monkeypatch.setattr(settings, "oidc_auto_create", True)
    monkeypatch.setattr(settings, "password_login", False)
    assert back(nobody, sso) == "/"
    me = nobody.ok("GET", "/me")
    assert (me["username"], me["is_admin"], me["has_password"]) == ("anna.sso", True, False)
    assert [s["name"] for s in me["spaces"]] == ["Privat"]
    nobody.fails("DELETE", "/oidc/link")
    nobody.fails("POST", "/login", json={"username": "anna.sso", "password": "x"})
    second = client()
    sso.person = {"sub": "s-ben", "preferred_username": "ben"}
    assert back(second, sso) == "/"
    assert not second.ok("GET", "/me")["is_admin"]


def test_someone_without_password_cannot_use_the_password_login(nobody, sso, monkeypatch):
    monkeypatch.setattr(settings, "oidc_auto_create", True)
    back(nobody, sso)
    nobody.fails("POST", "/password", json={"old": "", "new": "ganz neues Passwort"})
    uid = nobody.ok("GET", "/me")["id"]
    nobody.ok("POST", f"/users/{uid}/password", json={"password": "ganz neues Passwort"})
    client().ok("POST", "/login", json={"username": "anna.sso", "password": "ganz neues Passwort"})


@pytest.mark.parametrize(
    "changes",
    [
        {"nonce": "x"},
        {"aud": "andere"},
        {"iss": "https://boese.example"},
        {"exp": 1},
        {"azp": "andere"},
        {"sub": None},
    ],
)
def test_wrong_answers_are_refused(anna, sso, changes):  # noqa: F811
    back(anna, sso, link=True)
    sso.changes = changes
    c = client()
    assert "ungültig" in back(c, sso)
    c.fails("GET", "/me", 401)


@pytest.mark.parametrize(("key", "alg"), [(OTHER_KEY, "RS256"), (KEY, "HS256")])
def test_wrong_signatures_are_refused(anna, sso, key, alg):  # noqa: F811
    back(anna, sso, link=True)
    sso.key, sso.alg = key, alg
    assert "ungültig" in back(client(), sso)


def test_only_the_browser_that_started_can_finish_and_only_once(anna, sso):  # noqa: F811
    back(anna, sso, link=True)
    c = client()
    target = sso.approve(c.ok("POST", "/oidc/start", json={})["url"])
    other = client()
    assert "abgelaufen" in unquote(other.get(target, follow_redirects=False).headers["location"])
    other.fails("GET", "/me", 401)
    c.get(target, follow_redirects=False)
    c.ok("GET", "/me")
    assert "abgelaufen" in unquote(c.get(target, follow_redirects=False).headers["location"])


def test_linking_needs_the_same_session(anna, sso):  # noqa: F811
    client().fails("POST", "/oidc/start", 401, json={"link": True})
    target = sso.approve(anna.ok("POST", "/oidc/start", json={"link": True})["url"])
    anna.ok("POST", "/logout")
    assert "nicht mehr angemeldet" in unquote(anna.get(target, follow_redirects=False).headers["location"])


def test_secret_in_the_form_when_the_provider_wants_it(anna, sso):  # noqa: F811
    sso.methods = ["client_secret_post"]
    assert back(anna, sso, link=True) == "/mehr/zugang"


# --- the phone app ---------------------------------------------------------------------------

VERIFIER = "v" * 50


def app_login(provider, browser=None):
    """Up to the moment the browser hands over to the app; returns the address it opens."""
    browser = browser or client()
    first = browser.get("/api/oidc/app", params={"challenge": oidc._challenge(VERIFIER)}, follow_redirects=False)
    assert first.status_code == 303
    if first.headers["location"].startswith("moneander://"):
        return first.headers["location"]
    last = browser.get(provider.approve(first.headers["location"]), follow_redirects=False)
    assert last.status_code == 303 and "moneander=" not in last.headers.get("set-cookie", "")
    return last.headers["location"]


def test_login_in_the_app(anna, sso):  # noqa: F811
    back(anna, sso, link=True)
    code = app_login(sso).removeprefix("moneander://anmeldung?code=")
    phone = client()
    phone.ok("POST", "/oidc/app", json={"code": code, "verifier": VERIFIER})
    assert phone.ok("GET", "/me")["username"] == "Anna"
    client().fails("POST", "/oidc/app", json={"code": code, "verifier": VERIFIER})  # once only
    # Another app that catches the address does not know the verifier, and the code is gone after that.
    code = app_login(sso).removeprefix("moneander://anmeldung?code=")
    client().fails("POST", "/oidc/app", json={"code": code, "verifier": "x" * 50})
    client().fails("POST", "/oidc/app", json={"code": code, "verifier": VERIFIER})


def test_app_login_tells_what_went_wrong(anna, sso, monkeypatch):  # noqa: F811
    address = unquote(app_login(sso))
    assert address.startswith("moneander://anmeldung?fehler=") and "noch kein Konto" in address
    client().fails("GET", "/oidc/app?challenge=short", 422)
    monkeypatch.setattr(settings, "oidc_issuer", "")
    assert "nicht eingerichtet" in unquote(app_login(sso))
