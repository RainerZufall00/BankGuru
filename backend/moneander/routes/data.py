"""Backup, restore and export."""

from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StringConstraints

from .. import autobackup, backup, export, oidc
from ..banking import service
from ..categorize import engine
from ..config import settings
from ..texts import tr
from . import banks, imports, people
from .deps import COOKIE, Admin, Conn, User, chosen_spaces, get_admin, get_user, missing
from .people import Password

router = APIRouter(prefix="/api")


def _file(data: bytes, kind: str, ending: str) -> Response:
    name = f"moneander-{date.today()}.{ending}"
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


@router.get("/backup/auto")
def auto(conn: Conn, admin: Admin):
    config, files = autobackup.load(conn), autobackup.files()
    failed = config and config["failed"]
    return {
        "on": config is not None,
        "every": config["every"] if config else 1,
        "keep": config["keep"] if config else 14,
        "failed": failed and failed | {"text": tr(failed["text"])},
        "next": autobackup.next_run(config, datetime.now()).isoformat(timespec="minutes") if config else None,
        "folder": str(settings.backup_dir),
        "files": [
            {"name": path.name, "at": at.isoformat(timespec="minutes"), "size": size} for at, path, size in files
        ],
    }


class Auto(BaseModel):
    every: Literal[1, 7]
    keep: Annotated[int, Field(ge=1, le=99)]
    password: Password | None = None


@router.put("/backup/auto")
def switch_on(body: Auto, conn: Conn, admin: Admin):
    autobackup.switch_on(conn, body.every, body.keep, body.password)
    return auto(conn, admin)


@router.delete("/backup/auto")
def switch_off(conn: Conn, admin: Admin):
    autobackup.switch_off(conn)
    return {"ok": True}


@router.get("/backup/files/{name}")
def one_file(name: str, admin: Admin):
    for _, path, _ in autobackup.files():  # an address never becomes a path itself
        if path.name == name:
            return FileResponse(path, media_type="application/octet-stream", filename=name)
    raise missing("Diese Sicherung")


def _may_restore(request: Request, conn: Conn) -> None:
    """Whoever runs Moneander, and on a new server whoever sets it up."""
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
