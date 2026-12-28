"""The web server: API under /api, everything else is the built interface.

Must run as a single process, because running bank fetches live in memory.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse

from . import __version__, db
from .banking.base import BankError
from .banking.service import Scheduler
from .categorize.rules import RuleError
from .config import settings
from .importers.actual import ActualError
from .importers.files import FileError
from .oidc import OidcError
from .routes import banks, contracts, depots, imports, money, people, tags

STATIC = Path(__file__).parent / "static"
CSRF_HEADER = "x-requested-with"
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'; object-src 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


@asynccontextmanager
async def lifespan(_app):
    db.init()
    scheduler = Scheduler()
    if settings.scheduler:
        scheduler.start()
    yield
    scheduler.stop()


app = FastAPI(title="BankGuru", version=__version__, lifespan=lifespan, openapi_url=None)


@app.middleware("http")
async def guard(request: Request, call_next):
    api = request.url.path.startswith("/api/")
    # Browsers only send this header from our own pages, never from a form on another site.
    if api and request.method not in ("GET", "HEAD") and request.headers.get(CSRF_HEADER) != "bankguru":
        return JSONResponse({"detail": "Anfrage abgelehnt."}, 403)
    response = await call_next(request)
    for name, value in HEADERS.items():
        response.headers.setdefault(name, value)
    if api:
        response.headers["Cache-Control"] = "no-store"
    return response


async def _told(_request, error):
    return JSONResponse({"detail": str(error)}, 400)


for kind in (RuleError, FileError, ActualError, BankError, OidcError):
    app.add_exception_handler(kind, _told)


@app.exception_handler(RequestValidationError)
async def _invalid(_request, error: RequestValidationError):
    first = error.errors()[0] if error.errors() else {}
    if "password" in first.get("loc", ()) or "new" in first.get("loc", ()):
        return JSONResponse({"detail": "Das Passwort braucht mindestens 10 Zeichen."}, 422)
    return JSONResponse({"detail": "Eine Angabe fehlt oder ist ungültig."}, 422)


for module in (people, money, imports, banks, contracts, depots, tags):
    app.include_router(module.router)


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
def unknown(path: str):
    return JSONResponse({"detail": "Das gibt es nicht."}, 404)


@app.get("/{path:path}")
def interface(path: str):
    target = (STATIC / path).resolve()
    if path and target.is_relative_to(STATIC) and target.is_file():
        # Built files carry a hash in their name and never change.
        cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        return FileResponse(target, headers={"Cache-Control": cache})
    if not (STATIC / "index.html").exists():
        return JSONResponse({"detail": "Die Oberfläche ist nicht gebaut (npm run build in frontend/)."}, 404)
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})
