"""Setup, login, users and spaces."""

import sqlite3
import threading
import time
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from .. import __version__, security
from ..categorize import defaults
from ..db import tx
from .deps import COOKIE, Admin, Conn, User, own_space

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


def _log_in(conn, request: Request, response: Response, user_id: int) -> None:
    response.set_cookie(
        COOKIE,
        security.create_session(conn, user_id),
        max_age=security.SESSION_SECONDS,
        httponly=True,
        samesite="lax",
        # Behind a proxy the browser's own scheme arrives as a header.
        secure="https" in (request.url.scheme, request.headers.get("x-forwarded-proto")),
    )


def _create_user(conn, body: NewUser, admin: bool) -> int:
    try:
        user_id = conn.execute(
            "INSERT INTO users (username, display_name, pw_hash, is_admin) VALUES (?, ?, ?, ?)",
            (body.username, body.username, security.hash_password(body.password), int(admin)),
        ).lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(400, "Diesen Namen gibt es schon.") from None
    _create_space(conn, "Privat", [user_id], shared=False)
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
    return {"ready": has_users, "version": __version__}


@router.post("/setup")
def setup(body: NewUser, request: Request, response: Response, conn: Conn):
    with tx(conn):
        if conn.execute("SELECT 1 FROM users").fetchone():
            raise HTTPException(400, "BankGuru ist schon eingerichtet.")
        user_id = _create_user(conn, body, admin=True)
        _log_in(conn, request, response, user_id)
    return {"ok": True}


@router.post("/login")
def login(body: Credentials, request: Request, response: Response, conn: Conn):
    key = (body.username.lower(), request.client.host if request.client else "")
    if wait := _wait_seconds(key):
        raise HTTPException(429, f"Zu viele Versuche. Bitte warte {wait} Sekunden.")
    user = conn.execute("SELECT * FROM users WHERE username = ?", (body.username,)).fetchone()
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
    if not security.check_password(body.old, user["pw_hash"]):
        raise HTTPException(400, "Das alte Passwort stimmt nicht.")
    with tx(conn):
        _set_password(conn, user["id"], body.new)
        _log_in(conn, request, response, user["id"])
    return {"ok": True}


def _set_password(conn, user_id: int, password: str) -> None:
    conn.execute("UPDATE users SET pw_hash = ? WHERE id = ?", (security.hash_password(password), user_id))
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


@router.get("/me")
def me(conn: Conn, user: User):
    spaces = conn.execute(
        """SELECT s.id, s.name, s.shared FROM spaces s JOIN members m ON m.space_id = s.id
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
        return {"id": _create_user(conn, body, admin=False)}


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
    return {"ok": True}


def _known_users(conn, wanted: set[int]) -> list[int]:
    known = {r[0] for r in conn.execute("SELECT id FROM users")}
    if not wanted <= known:
        raise HTTPException(400, "Diese Person gibt es nicht.")
    return sorted(wanted)
