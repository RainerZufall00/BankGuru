"""The web server: API under /api, everything else is the built interface.

Must run as a single process, because running bank fetches live in memory.
"""

from contextlib import asynccontextmanager, closing
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as AnyHTTPException

from . import __version__, db, security
from .backup import BackupError
from .banking.base import BankError
from .banking.service import Scheduler
from .categorize.rules import RuleError
from .config import settings
from .importers.actual import ActualError
from .importers.files import FileError
from .oidc import OidcError
from .routes import banks, contracts, data, depots, imports, money, people, tags
from .routes.deps import COOKIE
from .texts import LanguageMiddleware, tr

STATIC = Path(__file__).parent / "static"
# Only these can be fetched. An address is looked up here and never becomes a path itself.
FILES = {file.relative_to(STATIC).as_posix(): file for file in STATIC.rglob("*") if file.is_file()}
CSRF_HEADER = "x-requested-with"
OWN_PAGES = "moneander", "bankguru"  # the second one: still open since version 0.4
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'; object-src 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


@asynccontextmanager
async def lifespan(_app):
    db.init()
    with closing(db.connect()) as conn:
        security.renew(conn)
    scheduler = Scheduler()
    if settings.scheduler:
        scheduler.start()
    yield
    scheduler.stop()


app = FastAPI(title="Moneander", version=__version__, lifespan=lifespan, openapi_url=None)


MAX_BODY = 2 * 1024 * 1024
MAX_UPLOAD = imports.MAX_BYTES + 1024 * 1024  # the file and what the form adds around it


def _refusal(text: str, status: int) -> JSONResponse:
    return JSONResponse({"detail": tr(text)}, status)


class BodyLimit:
    """Refuses large requests while they arrive. FastAPI reads a body before it asks who sent it."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD"):
            return await self.inner(scope, receive, send)
        request, received = Request(scope), 0
        limit = MAX_UPLOAD if scope["path"].startswith(UPLOADS) and _may_upload(request) else MAX_BODY
        if int(request.headers.get("content-length", 0)) > limit:
            return await _refusal(TOO_LARGE, 413)(scope, receive, send)

        async def counted():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:  # sent in pieces, without saying how much
                raise HTTPException(413, TOO_LARGE)
            return message

        await self.inner(scope, counted, send)


TOO_LARGE = "Die Anfrage ist zu groß."
UPLOADS = ("/api/import/", "/api/backup/restore")


def _may_upload(request: Request) -> bool:
    """Whoever is logged in, and on an empty server whoever sets it up from a backup."""
    conn = db.connect()
    try:
        if security.session_user(conn, request.cookies.get(COOKIE)):
            return True
        return not conn.execute("SELECT 1 FROM users").fetchone() and "restore" in request.url.path
    finally:
        conn.close()


app.add_middleware(BodyLimit)


@app.middleware("http")
async def guard(request: Request, call_next):
    api = request.url.path.startswith("/api/")
    # Browsers only send this header from our own pages, never from a form on another site.
    if api and request.method not in ("GET", "HEAD") and request.headers.get(CSRF_HEADER) not in OWN_PAGES:
        return _refusal("Anfrage abgelehnt.", 403)
    response = await call_next(request)
    for name, value in HEADERS.items():
        response.headers.setdefault(name, value)
    if api:
        response.headers["Cache-Control"] = "no-store"
    return response


app.add_middleware(LanguageMiddleware)  # added last, so it comes before the others


@app.exception_handler(AnyHTTPException)
async def _refused(request, error):
    return await http_exception_handler(
        request, AnyHTTPException(error.status_code, tr(error.detail), error.headers)
    )


async def _told(_request, error):
    return _refusal(str(error), 400)


for kind in (RuleError, FileError, ActualError, BankError, OidcError, BackupError):
    app.add_exception_handler(kind, _told)


@app.exception_handler(OverflowError)
async def _huge(_request, _error):
    """Numbers beyond 64 bits do not fit into the database."""
    return _refusal("Eine Zahl ist zu groß.", 422)


@app.exception_handler(RequestValidationError)
async def _invalid(_request, error: RequestValidationError):
    first = error.errors()[0] if error.errors() else {}
    if "password" in first.get("loc", ()) or "new" in first.get("loc", ()):
        return _refusal("Das Passwort braucht mindestens 10 Zeichen.", 422)
    return _refusal("Eine Angabe fehlt oder ist ungültig.", 422)


for module in (people, money, imports, banks, contracts, depots, tags, data):
    app.include_router(module.router)


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def unknown(path: str):
    return _refusal("Das gibt es nicht.", 404)


@app.get("/{path:path}")
def interface(path: str):
    if file := FILES.get(path):
        # Built files carry a hash in their name and never change.
        cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        return FileResponse(file, headers={"Cache-Control": cache})
    if "index.html" not in FILES:
        return _refusal("Die Oberfläche ist nicht gebaut (npm run build in frontend/).", 404)
    return FileResponse(FILES["index.html"], headers={"Cache-Control": "no-cache"})
