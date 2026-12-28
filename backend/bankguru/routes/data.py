"""Backup, restore and export."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, Request, Response, UploadFile
from pydantic import BaseModel, StringConstraints

from .. import backup, export, oidc
from ..banking import service
from ..categorize import engine
from . import banks, imports, people
from .deps import COOKIE, Admin, Conn, User, chosen_spaces, get_admin, get_user
from .people import Password

router = APIRouter(prefix="/api")


def _file(data: bytes, kind: str, ending: str) -> Response:
    name = f"bankguru-{date.today()}.{ending}"
    return Response(data, media_type=kind, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/export/transactions.csv")
def export_csv(conn: Conn, user: User, space: str = "all", style: Literal["plain", "excel"] = "plain"):
    data = export.as_csv(conn, chosen_spaces(conn, user, space), style == "excel")
    return _file(data, "text/csv; charset=utf-8", "csv")


@router.get("/export/all.json")
def export_json(conn: Conn, user: User, space: str = "all"):
    return _file(export.as_json(conn, chosen_spaces(conn, user, space)), "application/json", "json")


class NewBackup(BaseModel):
    password: Password


@router.post("/backup")
def create(body: NewBackup, admin: Admin):
    return _file(backup.create(body.password), "application/octet-stream", "backup")


def _may_restore(request: Request, conn: Conn) -> None:
    """Whoever runs BankGuru, and on a new server whoever sets it up."""
    if conn.execute("SELECT 1 FROM users").fetchone():
        get_admin(get_user(request, conn))


@router.post("/backup/restore", dependencies=[Depends(_may_restore)])
def restore(
    file: UploadFile, password: Annotated[str, Form(), StringConstraints(max_length=200)], response: Response
):
    data = imports.read_upload(file)
    with service.paused():
        backup.restore(data, password)
        _forget_everything()
    response.delete_cookie(COOKIE)
    return {"ok": True}


def _forget_everything() -> None:
    """Numbers of people, spaces and accounts mean something else now."""
    engine.forget_models()
    imports.forget_all()
    banks.forget_logins()
    oidc.forget_logins()
    people.forget_failures()
