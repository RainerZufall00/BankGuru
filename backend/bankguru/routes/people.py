"""Setup, login, users and spaces."""

import secrets
import sqlite3
import threading
import time
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, StringConstraints

from .. import __version__, autobackup, oidc, security
from ..categorize import defaults
from ..config import settings
from ..db import tx
from ..texts import tr
from .deps import COOKIE, Admin, Conn, User, get_user, own_space

router = APIRouter(prefix="/api")

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Password = Annotated[str, StringConstraints(min_length=10, max_length=200)]


class Credentials(BaseModel):
    username: Name
    password: Annotated[str, StringConstraints(max_length=200)]


class NewUser(BaseModel):
    username: Name
    password: Password


# --- login throttle -----------------------------------------------------------------------

_failures: dict[tuple[str, str], tuple[int, float]] = {}
_failures_lock = threading.Lock()
FREE_ATTEMPTS = 5


def _wait_seconds(key) -> int:
    count, last = _failures.get(key, (0, 0.0))
    if count < FREE_ATTEMPTS:
        return 0
    pause = min(30 * 2 ** (count - FREE_ATTEMPTS), 900)
    return max(0, round(last + pause - time.monotonic()))


def _count_failure(key) -> None:
    with _failures_lock:
        now = time.monotonic()
        for old in [k for k, (_, last) in _failures.items() if now - last > 3600]:
            del _failures[old]
        _failures[key] = (_failures.get(key, (0, 0.0))[0] + 1, now)


def forget_failures() -> None:
    with _failures_lock:
        _failures.clear()


def _log_in(conn, request: Request, response: Response, user_id: int) -> None:
    response.set_cookie(
        COOKIE,
        security.create_session(conn, user_id),
        max_age=security.SESSION_SECONDS,
        httponly=True,
        samesite="lax",
        secure=_is_https(request),
    )


def _is_https(request: Request) -> bool:
    # Behind a proxy the browser's own scheme arrives as a header.
    return "https" in (request.url.scheme, request.headers.get("x-forwarded-proto"))


def _create_user(conn, name: str, password: str | None, admin: bool) -> int:
    """Without a password the person can only log in through the identity provider."""
    try:
        user_id = conn.execute(
            "INSERT INTO users (username, display_name, pw_hash, is_admin, has_password) VALUES (?, ?, ?, ?, ?)",
            (
                name, name, security.hash_password(password or secrets.token_hex(32)), int(admin),
                int(password is not None),
            ),
        ).lastrowid  # fmt: skip
    except sqlite3.IntegrityError:
        raise HTTPException(400, "Diesen Namen gibt es schon.") from None
    _create_space(conn, tr("Privat"), [user_id], shared=False)
    return user_id


def _create_space(conn, name: str, users: list[int], shared: bool) -> int:
    space_id = conn.execute("INSERT INTO spaces (name, shared) VALUES (?, ?)", (name, int(shared))).lastrowid
    conn.executemany("INSERT INTO members VALUES (?, ?)", [(space_id, u) for u in users])
    defaults.create_for(conn, space_id)
    return space_id


# --- login --------------------------------------------------------------------------------


@router.get("/status")
def status(conn: Conn):
    has_users = conn.execute("SELECT 1 FROM users").fetchone() is not None
    return {
        "ready": has_users,
        "version": __version__,
        "oidc": settings.oidc_name if oidc.enabled() else None,
        "oidc_create": settings.oidc_auto_create,
        "password_login": _password_login(),
    }


def _password_login() -> bool:
    return settings.password_login or not oidc.enabled()


@router.post("/setup")
def setup(body: NewUser, request: Request, response: Response, conn: Conn):
    with tx(conn):
        if conn.execute("SELECT 1 FROM users").fetchone():
            raise HTTPException(400, "BankGuru ist schon eingerichtet.")
        user_id = _create_user(conn, body.username, body.password, admin=True)
        _log_in(conn, request, response, user_id)
    return {"ok": True}


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, conn: Conn):
    _needs_password_login()
    key = (body.username.lower(), request.client.host if request.client else "")
    if wait := _wait_seconds(key):
        raise HTTPException(429, f"Zu viele Versuche. Bitte warte {wait} Sekunden.")
    user = conn.execute("SELECT * FROM users WHERE username = ? AND has_password", (body.username,)).fetchone()
    right = security.check_password(body.password, user["pw_hash"] if user else security.dummy_hash())
    if not user or not right:
        _count_failure(key)
        raise HTTPException(400, "Name oder Passwort stimmt nicht.")
    _failures.pop(key, None)
    _log_in(conn, request, response, user["id"])
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response, conn: Conn):
    security.end_session(conn, request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE)
    return {"ok": True}


class PasswordChange(BaseModel):
    old: Annotated[str, StringConstraints(max_length=200)]
    new: Password


@router.post("/password")
def change_password(body: PasswordChange, request: Request, response: Response, conn: Conn, user: User):
    if not user["has_password"]:
        raise HTTPException(400, "Du hast kein Passwort. Wer BankGuru verwaltet, kann dir eines geben.")
    if not security.check_password(body.old, user["pw_hash"]):
        raise HTTPException(400, "Das alte Passwort stimmt nicht.")
    with tx(conn):
        _set_password(conn, user["id"], body.new)
        _log_in(conn, request, response, user["id"])
    return {"ok": True}


def _set_password(conn, user_id: int, password: str) -> None:
    conn.execute(
        "UPDATE users SET pw_hash = ?, has_password = 1 WHERE id = ?", (security.hash_password(password), user_id)
    )
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


@router.get("/me")
def me(conn: Conn, user: User):
    spaces = conn.execute(
        """SELECT s.id, s.name, s.shared, s.month_limit FROM spaces s JOIN members m ON m.space_id = s.id
           WHERE m.user_id = ? ORDER BY s.shared, s.id""",
        (user["id"],),
    ).fetchall()
    members = conn.execute(
        """SELECT m.space_id, u.id, u.username FROM members m JOIN users u ON u.id = m.user_id
           WHERE m.space_id IN (SELECT space_id FROM members WHERE user_id = ?) ORDER BY u.username""",
        (user["id"],),
    ).fetchall()
    return {
        "id": user["id"],
        "username": user["username"],
        "is_admin": bool(user["is_admin"]),
        "backup_failed": bool(user["is_admin"] and (autobackup.load(conn) or {}).get("failed")),
        "has_password": bool(user["has_password"]),
        "oidc_linked": conn.execute("SELECT 1 FROM oidc_links WHERE user_id = ?", (user["id"],)).fetchone()
        is not None,
        "spaces": [
            dict(s)
            | {
                "members": [
                    {"id": m["id"], "username": m["username"]} for m in members if m["space_id"] == s["id"]
                ]
            }
            for s in spaces
        ],
    }


# --- login through an identity provider ------------------------------------------------------

LOGIN_COOKIE = "bankguru-oidc"


def _needs_password_login() -> None:
    if not _password_login():
        raise HTTPException(400, f"Bitte melde dich über {settings.oidc_name} an.")


class OidcStart(BaseModel):
    link: bool = False  # connect with the account that is logged in right now


@router.post("/oidc/start")
def oidc_start(body: OidcStart, request: Request, response: Response, conn: Conn):
    if not oidc.enabled():
        raise HTTPException(400, "Die Anmeldung über einen Anmeldedienst ist nicht eingerichtet.")
    link_user = get_user(request, conn)["id"] if body.link else None
    url, browser = oidc.start(link_user)
    _remember_browser(request, response, browser)
    return {"url": url}


def _remember_browser(request: Request, response: Response, browser: str) -> None:
    response.set_cookie(
        LOGIN_COOKIE, browser, max_age=oidc.LOGIN_SECONDS, httponly=True, samesite="lax", secure=_is_https(request)
    )


APP_ADDRESS = "bankguru://anmeldung"  # only the phone app opens this
Challenge = Annotated[str, Query(pattern=r"^[A-Za-z0-9_-]{43}$")]


@router.get("/oidc/app")
def oidc_app(challenge: Challenge, request: Request):
    """The phone app opens this in a browser and gets a code back, which it trades for a session."""
    try:
        if not oidc.enabled():
            raise oidc.OidcError("Die Anmeldung über einen Anmeldedienst ist nicht eingerichtet.")
        url, browser = oidc.start(None, challenge)
    except oidc.OidcError as e:
        return RedirectResponse(f"{APP_ADDRESS}?fehler={quote(tr(str(e)))}", 303)
    response = RedirectResponse(url, 303)
    _remember_browser(request, response, browser)
    return response


class AppLogin(BaseModel):
    code: Annotated[str, StringConstraints(max_length=100)]
    verifier: Annotated[str, StringConstraints(min_length=43, max_length=128)]


@router.post("/oidc/app")
def oidc_app_login(body: AppLogin, request: Request, response: Response, conn: Conn):
    user_id = oidc.app_user(body.code, body.verifier)
    if not conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone():
        raise HTTPException(400, "Dieses Konto gibt es nicht mehr.")
    _log_in(conn, request, response, user_id)
    return {"ok": True}


@router.get("/oidc/callback")
def oidc_callback(request: Request, conn: Conn, state: str = "", code: str = ""):
    """The provider sends the browser back here, so problems are shown by the interface, not as JSON."""
    failed = "/?anmeldung="
    try:
        if not oidc.enabled():
            raise oidc.OidcError("Die Anmeldung über einen Anmeldedienst ist nicht eingerichtet.")
        if oidc.for_app(state):
            failed = f"{APP_ADDRESS}?fehler="
        person, login = oidc.finish(state, request.cookies.get(LOGIN_COOKIE), code)
        with tx(conn):
            link_user = login.link_user
            if login.app:
                code = oidc.app_code(_oidc_user(conn, person), login.app)
                user_id, target = None, f"{APP_ADDRESS}?code={code}"
            elif link_user is None:
                user_id, target = _oidc_user(conn, person), "/"
            else:
                current = security.session_user(conn, request.cookies.get(COOKIE))
                if not current or current["id"] != link_user:
                    raise oidc.OidcError(
                        "Du bist inzwischen nicht mehr angemeldet. Bitte versuche es noch einmal."
                    )
                _oidc_link(conn, person, link_user)
                user_id, target = None, "/mehr/zugang"
            response = RedirectResponse(target, 303)
            if user_id:
                _log_in(conn, request, response, user_id)
    except oidc.OidcError as e:
        response = RedirectResponse(failed + quote(tr(str(e))), 303)
    response.delete_cookie(LOGIN_COOKIE)
    return response


def _oidc_user(conn, person: oidc.Person) -> int:
    row = conn.execute(
        "SELECT user_id FROM oidc_links WHERE issuer = ? AND subject = ?", (person.issuer, person.subject)
    ).fetchone()
    if row:
        return row["user_id"]
    first = conn.execute("SELECT 1 FROM users").fetchone() is None
    if not settings.oidc_auto_create:
        raise oidc.OidcError(
            "Lege zuerst ein Konto mit Passwort an und verknüpfe es dann unter „Mehr“, „Mein Zugang“."
            if first
            else "Mit dieser Anmeldung ist noch kein Konto verknüpft. Melde dich mit deinem Passwort an und "
            "verknüpfe es unter „Mehr“, „Mein Zugang“."
        )
    if not person.name:
        raise oidc.OidcError("Der Anmeldedienst nennt keinen Benutzernamen.")
    if conn.execute("SELECT 1 FROM users WHERE username = ?", (person.name,)).fetchone():
        # Equal names prove nothing, so this must not open the existing account.
        raise oidc.OidcError(
            f"Den Namen „{person.name}“ gibt es in BankGuru schon. Ist das dein Konto, melde dich mit deinem "
            "Passwort an und verknüpfe es unter „Mehr“, „Mein Zugang“."
        )
    user_id = _create_user(conn, person.name, None, admin=first)
    _oidc_link(conn, person, user_id)
    return user_id


def _oidc_link(conn, person: oidc.Person, user_id: int) -> None:
    owner = conn.execute(
        "SELECT user_id FROM oidc_links WHERE issuer = ? AND subject = ?", (person.issuer, person.subject)
    ).fetchone()
    if owner and owner["user_id"] != user_id:
        raise oidc.OidcError("Diese Anmeldung gehört schon zu einem anderen Konto.")
    conn.execute("INSERT OR IGNORE INTO oidc_links VALUES (?, ?, ?)", (person.issuer, person.subject, user_id))


@router.delete("/oidc/link")
def oidc_unlink(conn: Conn, user: User):
    if not user["has_password"] or not _password_login():
        raise HTTPException(400, "Ohne diese Verknüpfung könntest du dich nicht mehr anmelden.")
    conn.execute("DELETE FROM oidc_links WHERE user_id = ?", (user["id"],))
    return {"ok": True}


# --- users ---------------------------------------------------------------------------------


@router.get("/users")
def users(conn: Conn, user: User):
    """Everyone in the household may see the names, to invite each other into spaces."""
    return [
        dict(r) for r in conn.execute("SELECT id, username, is_admin FROM users ORDER BY username COLLATE NOCASE")
    ]


@router.post("/users")
def add_user(body: NewUser, conn: Conn, admin: Admin):
    with tx(conn):
        return {"id": _create_user(conn, body.username, body.password, admin=False)}


class PasswordReset(BaseModel):
    password: Password


@router.post("/users/{user_id}/password")
def reset_password(user_id: int, body: PasswordReset, conn: Conn, admin: Admin):
    with tx(conn):
        if not conn.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone():
            raise HTTPException(404, "Diese Person gibt es nicht.")
        _set_password(conn, user_id, body.password)
    return {"ok": True}


@router.delete("/users/{user_id}")
def delete_user(user_id: int, conn: Conn, admin: Admin):
    if user_id == admin["id"]:
        raise HTTPException(400, "Du kannst dich nicht selbst löschen.")
    with tx(conn):
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.execute("DELETE FROM spaces WHERE id NOT IN (SELECT space_id FROM members)")
    return {"ok": True}


# --- spaces --------------------------------------------------------------------------------


class SpaceBody(BaseModel):
    name: Name
    members: list[int] = Field(default_factory=list, max_length=50)


@router.post("/spaces")
def add_space(body: SpaceBody, conn: Conn, user: User):
    with tx(conn):
        users = _known_users(conn, {*body.members, user["id"]})
        return {"id": _create_space(conn, body.name, users, shared=len(users) > 1)}


@router.put("/spaces/{space_id}")
def change_space(space_id: int, body: SpaceBody, conn: Conn, user: User):
    own_space(conn, user, space_id)
    with tx(conn):
        # You stay a member yourself, otherwise a space could be left without anyone.
        users = _known_users(conn, {*body.members, user["id"]})
        conn.execute(
            "UPDATE spaces SET name = ?, shared = ? WHERE id = ?", (body.name, int(len(users) > 1), space_id)
        )
        conn.execute("DELETE FROM members WHERE space_id = ?", (space_id,))
        conn.executemany("INSERT INTO members VALUES (?, ?)", [(space_id, u) for u in users])
        _give_everyone_a_space(conn)
    return {"ok": True}


@router.delete("/spaces/{space_id}")
def delete_space(space_id: int, conn: Conn, user: User):
    own_space(conn, user, space_id)
    with tx(conn):
        if conn.execute("SELECT 1 FROM accounts WHERE space_id = ?", (space_id,)).fetchone():
            raise HTTPException(400, "In diesem Bereich liegen noch Konten. Verschiebe oder lösche sie zuerst.")
        if conn.execute("SELECT count(*) FROM members WHERE user_id = ?", (user["id"],)).fetchone()[0] < 2:
            raise HTTPException(400, "Das ist dein einziger Bereich.")
        conn.execute("DELETE FROM spaces WHERE id = ?", (space_id,))
        _give_everyone_a_space(conn)
    return {"ok": True}


def _give_everyone_a_space(conn) -> None:
    """Whoever was taken out of their last space starts again with an empty one of their own."""
    for r in conn.execute("SELECT id FROM users WHERE id NOT IN (SELECT user_id FROM members)").fetchall():
        _create_space(conn, tr("Privat"), [r["id"]], shared=False)


def _known_users(conn, wanted: set[int]) -> list[int]:
    known = {r[0] for r in conn.execute("SELECT id FROM users")}
    if not wanted <= known:
        raise HTTPException(400, "Diese Person gibt es nicht.")
    return sorted(wanted)
