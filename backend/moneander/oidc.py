"""Login through an identity provider (Authentik, Keycloak, Pocket ID, ...) with OpenID Connect.

Authorization code flow with PKCE. The provider only says who someone is; what they may see is
decided here alone. An existing Moneander user is never taken over because of an equal name or
e-mail address: they connect the two themselves while logged in.
"""

import base64
import hashlib
import secrets
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import jwt
import requests

from .config import settings

TIMEOUT = 15
LOGIN_SECONDS = 600
ALGORITHMS = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA")


class OidcError(Exception):
    """The message is shown to the user."""


@dataclass
class Login:
    browser: str  # the cookie of the browser that started
    nonce: str
    verifier: str
    link_user: int | None
    until: float
    app: str = ""  # challenge of the phone app that wants the result


@dataclass
class Person:
    issuer: str
    subject: str
    name: str


_logins: dict[str, Login] = {}
_lock = threading.Lock()
_app_codes: dict[str, tuple[int, str, float]] = {}  # code -> user, challenge, until
_metadata: tuple[float, dict] | None = None


def forget_logins() -> None:
    with _lock:
        _logins.clear()
        _app_codes.clear()


def enabled() -> bool:
    return bool(settings.oidc_issuer and settings.oidc_client_id and settings.public_url)


def redirect_url() -> str:
    return f"{settings.public_url}/api/oidc/callback"


def _fetch(method: str, url: str, **more) -> dict:
    if not url.startswith("https://") and not settings.allow_insecure_oidc:
        raise OidcError("Der Anmeldedienst muss über https erreichbar sein.")
    try:
        answer = requests.request(method, url, timeout=TIMEOUT, allow_redirects=False, **more)
        data = answer.json()
    except (requests.RequestException, ValueError):
        raise OidcError("Der Anmeldedienst antwortet nicht.") from None
    if answer.status_code != 200 or not isinstance(data, dict):
        raise OidcError("Der Anmeldedienst hat die Anfrage abgelehnt. Prüfe die OIDC-Einstellungen von Moneander.")
    return data


def metadata() -> dict:
    global _metadata
    if _metadata and _metadata[0] > time.monotonic():
        return _metadata[1]
    found = _fetch("GET", settings.oidc_issuer.rstrip("/") + "/.well-known/openid-configuration")
    if str(found.get("issuer", "")).rstrip("/") != settings.oidc_issuer.rstrip("/"):
        raise OidcError("Der Anmeldedienst nennt eine andere Adresse, als in MONEANDER_OIDC_ISSUER steht.")
    if not all(found.get(k) for k in ("authorization_endpoint", "token_endpoint", "jwks_uri")):
        raise OidcError("Der Anmeldedienst liefert unvollständige Angaben.")
    _metadata = (time.monotonic() + 3600, found)
    return found


def start(link_user: int | None, app: str = "") -> tuple[str, str]:
    """(address of the provider, cookie value for this browser)"""
    about = metadata()
    state, browser = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    login = Login(browser, secrets.token_urlsafe(24), secrets.token_urlsafe(48), link_user, time.monotonic(), app)
    login.until += LOGIN_SECONDS
    with _lock:
        for old in [k for k, v in _logins.items() if v.until < time.monotonic()]:
            del _logins[old]
        while len(_logins) >= 1000:  # nobody has to be logged in to start one
            del _logins[next(iter(_logins))]
        _logins[state] = login
    query = {
        "response_type": "code",
        "client_id": settings.oidc_client_id,
        "redirect_uri": redirect_url(),
        "scope": "openid profile",
        "state": state,
        "nonce": login.nonce,
        "code_challenge": _challenge(login.verifier),
        "code_challenge_method": "S256",
    }
    address = about["authorization_endpoint"]
    return f"{address}{'&' if '?' in address else '?'}{urlencode(query)}", browser


def _challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def app_code(user_id: int, challenge: str) -> str:
    """The browser hands this to the phone app. Another app that catches it lacks the verifier."""
    code = secrets.token_urlsafe(32)
    with _lock:
        for old in [k for k, v in _app_codes.items() if v[2] < time.monotonic()]:
            del _app_codes[old]
        _app_codes[code] = (user_id, challenge, time.monotonic() + 120)
    return code


def app_user(code: str, verifier: str) -> int:
    with _lock:
        user_id, challenge, until = _app_codes.pop(code, (0, "", 0.0))
    if until < time.monotonic() or not _same(challenge, _challenge(verifier)):
        raise OidcError("Die Anmeldung ist abgelaufen. Bitte versuche es noch einmal.")
    return user_id


def for_app(state: str) -> bool:
    login = _logins.get(state)
    return bool(login and login.app)


def finish(state: str, browser: str | None, code: str) -> tuple[Person, Login]:
    """Who has logged in, and what the login was started for."""
    with _lock:
        login = _logins.get(state)
        # Only the browser that started may finish, and only once.
        if not login or login.until < time.monotonic() or not browser or not _same(login.browser, browser):
            raise OidcError("Die Anmeldung ist abgelaufen. Bitte versuche es noch einmal.")
        del _logins[state]
    if not code:
        raise OidcError("Der Anmeldedienst hat die Anmeldung abgebrochen.")
    about = metadata()
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_url(),
        "code_verifier": login.verifier,
    }
    auth = None
    methods = about.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
    if not settings.oidc_client_secret:
        form["client_id"] = settings.oidc_client_id
    elif "client_secret_basic" in methods:
        auth = (settings.oidc_client_id, settings.oidc_client_secret)
    else:
        form |= {"client_id": settings.oidc_client_id, "client_secret": settings.oidc_client_secret}
    tokens = _fetch("POST", about["token_endpoint"], data=form, auth=auth)
    claims = _claims(about, str(tokens.get("id_token") or ""), login.nonce)
    name = next((str(claims[k]) for k in ("preferred_username", "name", "nickname") if claims.get(k)), "")
    return Person(about["issuer"], str(claims["sub"]), name.strip()[:60]), login


def _same(a: str, b: str) -> bool:
    return secrets.compare_digest(a.encode(), b.encode())


def _claims(about: dict, token: str, nonce: str) -> dict:
    wrong = OidcError("Die Antwort des Anmeldedienstes ist ungültig.")
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") not in ALGORITHMS:  # never "none", never one that uses the client secret
            raise wrong
        keys = jwt.PyJWKSet.from_dict(_fetch("GET", about["jwks_uri"])).keys
        usable = [k for k in keys if header.get("kid") in (None, k.key_id) and k.public_key_use in (None, "sig")]
        if len(usable) != 1:
            raise wrong
        claims = jwt.decode(
            token,
            usable[0].key,
            algorithms=[header["alg"]],
            audience=settings.oidc_client_id,
            issuer=about["issuer"],
            leeway=60,
            options={"require": ["exp", "iat", "sub", "aud", "iss"]},
        )
    except jwt.PyJWTError:
        raise wrong from None
    if not _same(str(claims.get("nonce", "")), nonce):
        raise wrong
    if claims.get("azp", settings.oidc_client_id) != settings.oidc_client_id:
        raise wrong
    return claims
