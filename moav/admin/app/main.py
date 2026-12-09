"""The moav control plane's web UI and API (docs/DESIGN-control-plane.md).

Phase 1: login, the overview, the users, and each user's bundle. Creating and
revoking users is phase 2 and is not here.

Every route needs the admin password (HTTP Basic). Other packages on the
DappNode network can reach this port, so there is no route without it.
"""

import base64
import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path

import segno
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import auth
import boot
import bundles
import status
from settings import public_host
from users import get_user, list_users

BASE = Path(__file__).resolve().parent
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("moav.admin")

checker = auth.Checker()
state = {"reconcile_error": None}


@asynccontextmanager
async def lifespan(_: FastAPI):
    state["reconcile_error"] = boot.boot()
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
templates = Jinja2Templates(directory=str(BASE / "templates"))
app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")

# A bundle is a working credential, so nothing here is cached or framed.
_HEADERS = {
    "Cache-Control": "no-store",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; "
                               "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
                               "base-uri 'none'; form-action 'self'",
}


def _challenge(status_code: int = 401, text: str = "Authentication required") -> Response:
    headers = dict(_HEADERS)
    if status_code == 401:
        headers["WWW-Authenticate"] = 'Basic realm="moav", charset="UTF-8"'
    return Response(text, status_code=status_code, headers=headers, media_type="text/plain")


@app.middleware("http")
async def require_password(request: Request, call_next):
    client = request.client.host if request.client else "?"
    if checker.locked_out():
        return _challenge(503, "The admin password was reset. Restart the package to get a new one.")
    if checker.blocked(client):
        return _challenge(429, "Too many wrong passwords. Wait a minute.")
    header = request.headers.get("authorization", "")
    password = None
    if header[:6].lower() == "basic ":
        try:
            password = base64.b64decode(header[6:], validate=True).decode().partition(":")[2]
        except (ValueError, UnicodeDecodeError):
            password = None
    if password is None or not checker.check(client, password):
        return _challenge()
    response = await call_next(request)
    for name, value in _HEADERS.items():
        response.headers.setdefault(name, value)
    return response


def _qr(data: str) -> str:
    """An inline SVG QR code. Made here, so a link never goes to a QR service."""
    return segno.make(data, error="m").svg_inline(scale=4, border=2, dark="#000", light="#fff")


def _page(request: Request, name: str, **context) -> HTMLResponse:
    return templates.TemplateResponse(request, name, {"host": public_host(), **context})


@app.get("/", response_class=HTMLResponse)
def overview(request: Request):
    return _page(request, "overview.html", snap=status.snapshot(), users=list_users(),
                 error=state["reconcile_error"], active="overview")


@app.get("/users", response_class=HTMLResponse)
def users_page(request: Request):
    return _page(request, "users.html", users=list_users(), active="users")


def _bundle_or_404(user_id: str) -> dict[str, bytes]:
    if get_user(user_id) is None:
        raise HTTPException(404, "No such user")
    try:
        return bundles.render(user_id)
    except bundles.BundleError as error:
        raise HTTPException(503, str(error)) from error


@app.get("/users/{user_id}", response_class=HTMLResponse)
def user_page(request: Request, user_id: str):
    files = _bundle_or_404(user_id)
    link = bundles.as_text(files, "moav-bundle.txt")
    tg = bundles.as_text(files, "telegram-proxy-link.txt")
    shown = sorted(n for n in files if n not in ("README.html", "moav-bundle.txt") and not n.endswith(".png"))
    return _page(request, "user.html", user=get_user(user_id), active="users",
                 moav_link=link, moav_qr=_qr(link) if link else "",
                 tg_link=tg, tg_qr=_qr(tg) if tg else "",
                 files=[{"name": n, "text": files[n].decode(errors="replace")} for n in shown],
                 has_readme="README.html" in files,
                 wstunnel=any(n.endswith("-command.txt") for n in files))


@app.get("/users/{user_id}/bundle.zip")
def user_zip(user_id: str):
    files = _bundle_or_404(user_id)
    return Response(bundles.zip_bundle(files), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="moav-{user_id}.zip"'})


@app.get("/users/{user_id}/files/{name}")
def user_file(user_id: str, name: str):
    files = _bundle_or_404(user_id)
    if name not in files:
        raise HTTPException(404, "No such file")
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    if name == "README.html":
        # MoaV's own page, with scripts of its own. Sandboxed to an opaque origin so
        # that it can reach nothing of this one.
        return Response(files[name], media_type="text/html", headers={
            "Content-Security-Policy": "sandbox allow-scripts; default-src 'none'; "
                                       "style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                                       "img-src data:; font-src data:"})
    return Response(files[name], media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{safe}"'})


@app.get("/api/status")
def api_status():
    return JSONResponse(status.snapshot())


@app.get("/api/users")
def api_users():
    return JSONResponse([{"id": u.id, "created_at": u.created_at} for u in list_users()])
