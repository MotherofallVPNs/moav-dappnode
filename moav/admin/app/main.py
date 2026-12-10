"""The moav control plane's web UI and API (docs/DESIGN-control-plane.md).

Login, the overview, the users and each user's bundle (phase 1), creating,
revoking and regenerating users (phase 2), and the status page, the password
change, the choice of address for bundles and the reachability check (phase 3),
and the Donate page, which gives configs to MahsaNet (0.6.0, donate.py).

Every route needs the admin password (HTTP Basic). Other packages on the
DappNode network can reach this port, so there is no route without it. A browser
that has the password sends it on every request to this address, including a
request a page on another site makes; so a change (anything but GET) must carry
the header `X-Moav-Admin: 1`, which another site cannot add without a CORS
preflight this service never answers, and is refused if the browser says it came
from another site.
"""

import base64
import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.concurrency import run_in_threadpool

import auth
import boot
import bundles
import donate
import lastseen
import reach
import rotate
import settings
import status
import users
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
    lastseen.start()
    reach.start()
    donate.forget_user = lastseen.tracker.forget
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
templates = Jinja2Templates(directory=str(BASE / "templates"))
templates.env.filters["timeago"] = status.ago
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
    if request.method not in ("GET", "HEAD"):
        if request.headers.get("x-moav-admin") != "1" or request.headers.get("sec-fetch-site", "same-origin") == "cross-site":
            return _challenge(403, "A change needs the header X-Moav-Admin: 1 and must come from this page.")
    response = await call_next(request)
    for name, value in _HEADERS.items():
        response.headers.setdefault(name, value)
    return response


def _page(request: Request, name: str, **context) -> HTMLResponse:
    return templates.TemplateResponse(request, name, {"host": public_host(), **context})


def _host_view() -> dict:
    options = settings.host_options()
    return {"choice": settings.bundle_host_choice(), "options": options, "host": public_host()}


def _rows() -> list[dict]:
    """The users list: name, created, last seen, protocols. Never a credential."""
    lastseen.tracker.refresh()
    rows = []
    for u in list_users():
        view = lastseen.tracker.view(u.id)
        rows.append({"id": u.id, "created_at": u.created_at, "protocols": users.protocols_for_users(u),
                     "donated": u.is_donated,
                     "last_seen": lastseen.ago(view["at"], view["earlier"], view["vague"]),
                     "last_seen_at": view["at"], "active": view["active"]})
    return rows


@app.get("/", response_class=HTMLResponse)
def overview(request: Request):
    rows = _rows()
    own = [r for r in rows if not r["donated"]]
    return _page(request, "overview.html", snap=status.snapshot(), users=own,
                 donated_users=[r for r in rows if r["donated"]],
                 active_users=sum(1 for r in own if r["active"]),
                 reach=reach.watcher.peek(), error=state["reconcile_error"], active="overview")


@app.get("/status", response_class=HTMLResponse)
def status_page(request: Request):
    return _page(request, "status.html", snap=status.snapshot(), reach=reach.watcher.get(),
                 error=state["reconcile_error"], active="status")


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    return _page(request, "settings.html", active="settings")


@app.get("/users", response_class=HTMLResponse)
def users_page(request: Request):
    return _page(request, "users.html", users=_rows(), max_batch=users.MAX_BATCH, hostview=_host_view(),
                 error=state["reconcile_error"], active="users")


@app.get("/donate", response_class=HTMLResponse)
def donate_page(request: Request):
    donate.maybe_retry_pending()  # configs marked to delete are tried again whenever the page is opened
    try:
        view, ledger_error = donate.view(), None
    except donate.DonateError as error:
        view, ledger_error = None, error.message
    seen = {r["id"]: r for r in _rows()}
    for row in (view or {}).get("table", []):
        row["last_seen"] = seen.get(row["user"], {}).get("last_seen", "-")
    return _page(request, "donate.html", d=view, ledger_error=ledger_error, hostview=_host_view(),
                 error=state["reconcile_error"], active="donate")


@app.get("/users/{user_id}/revoke", response_class=HTMLResponse)
def revoke_page(request: Request, user_id: str):
    if get_user(user_id) is None:
        raise HTTPException(404, "No such user")
    return _page(request, "revoke.html", user=get_user(user_id), active="users")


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
    sub = bundles.as_text(files, "subscription.txt")
    shown = sorted(n for n in files if n not in ("README.html", "moav-bundle.txt") and not n.endswith(".png"))
    return _page(request, "user.html", user=get_user(user_id), active="users",
                 moav_link=link, moav_qr=bundles.qr_svg(link) if link else "", subscription=sub,
                 sections=bundles.qr_sections(files),
                 files=[{"name": n, "text": files[n].decode(errors="replace")} for n in shown],
                 has_readme="README.html" in files, protocols=users.protocols_for_users(get_user(user_id)),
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


@app.get("/api/reachability")
def api_reachability():
    return JSONResponse(reach.watcher.get())


@app.post("/api/reachability/check")
async def api_reachability_check():
    """Look again now, and send the summary to the package page if it changed."""
    return JSONResponse(await run_in_threadpool(reach.watcher.check))


@app.get("/api/settings")
def api_settings():
    view = _host_view()
    return JSONResponse({"bundle_host": view["choice"], "options": view["options"], "host": view["host"]})


@app.post("/api/settings")
async def api_set_settings(request: Request):
    """{"bundle_host": "ip"} or {"bundle_host": "hostname"}. Bundles are made when they are
    opened, so the next one carries the new address; bundles already handed out do not change."""
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body is JSON"}, status_code=400)
    if not isinstance(body, dict) or not isinstance(body.get("bundle_host"), str):
        return JSONResponse({"error": 'the body is {"bundle_host": "ip" or "hostname"}'}, status_code=400)
    if body["bundle_host"] not in settings.BUNDLE_HOSTS:
        return JSONResponse({"error": "the choice is ip or hostname"}, status_code=400)
    try:
        settings.set_bundle_host(body["bundle_host"])
    except ValueError as error:  # DappNode gave no value for the choice
        return JSONResponse({"error": str(error)}, status_code=409)
    view = _host_view()
    return JSONResponse({"bundle_host": view["choice"], "host": view["host"]})


@app.post("/api/admin/password")
async def api_password(request: Request):
    """{"current": "<the password in use>"}. The server makes the new one and returns it, once."""
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body is JSON"}, status_code=400)
    current = body.get("current") if isinstance(body, dict) else None
    if not isinstance(current, str) or not current:
        return JSONResponse({"error": "the current password is needed"}, status_code=400)
    client = request.client.host if request.client else "?"
    if not await run_in_threadpool(checker.check, client, current):
        return JSONResponse({"error": "that is not the current password"}, status_code=403)
    password, sent = await run_in_threadpool(rotate.rotate)
    return JSONResponse({"password": password, "package_page_updated": sent})


@app.get("/api/users")
def api_users():
    return JSONResponse([{"id": r["id"], "created_at": r["created_at"], "last_seen": r["last_seen"],
                          "last_seen_at": r["last_seen_at"], "active": r["active"],
                          "donated": r["donated"],
                          "protocols": [p["key"] for p in r["protocols"]]} for r in _rows()])


def _changed() -> None:
    state["reconcile_error"] = None


def _user_error(error: users.UserError) -> JSONResponse:
    if error.status == 500:
        state["reconcile_error"] = error.message
    return JSONResponse({"error": error.message}, status_code=error.status)


@app.post("/api/users")
async def api_create(request: Request):
    """{"name": "alice"}, or {"name": "team", "count": 5} for team-1 to team-5."""
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body is JSON"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "the body is a JSON object"}, status_code=400)
    try:
        names = await run_in_threadpool(users.create, body.get("name"), body.get("count", 1))
    except users.UserError as error:
        return _user_error(error)
    _changed()
    for name in names:
        lastseen.tracker.forget(name)
    return JSONResponse({"created": names}, status_code=201)


@app.delete("/api/users/{user_id}")
async def api_revoke(user_id: str):
    user = get_user(user_id)
    if user is not None and user.is_donated:  # a donated user is withdrawn: MahsaNet first, then revoked
        return _start("withdraw", lambda say: donate.run_withdraw(say, user_id))
    try:
        await run_in_threadpool(users.revoke, user_id)
    except users.UserError as error:
        return _user_error(error)
    _changed()
    lastseen.tracker.forget(user_id)
    return JSONResponse({"revoked": user_id})


@app.post("/api/users/{user_id}/regenerate")
async def api_regenerate(user_id: str):
    user = get_user(user_id)
    if user is not None and user.is_donated:  # a donated user is re-donated with the new credentials
        return _start("regenerate", lambda say: donate.run_regenerate(say, user_id))
    try:
        await run_in_threadpool(users.regenerate, user_id)
    except users.UserError as error:
        return _user_error(error)
    _changed()
    lastseen.tracker.forget(user_id)
    return JSONResponse({"regenerated": user_id})


# --- MahsaNet donation (donate.py) -------------------------------------------

def _donate_error(error: donate.DonateError) -> JSONResponse:
    return JSONResponse({"error": error.message}, status_code=error.status)


def _start(kind: str, work) -> JSONResponse:
    """Run a donation job in the background, one at a time. The page polls /api/mahsanet/job."""
    if not donate.start_job(kind, work):
        return JSONResponse({"error": "another donation job is still running; wait for it to finish"},
                            status_code=409)
    return JSONResponse({"job": kind}, status_code=202)


@app.get("/api/mahsanet")
def api_mahsanet():
    try:
        return JSONResponse(donate.view())
    except donate.DonateError as error:
        return _donate_error(error)


@app.get("/api/mahsanet/status")
async def api_mahsanet_status():
    """MahsaNet's view of the donated configs; "unknown" for every one if it cannot be reached."""
    return JSONResponse(await run_in_threadpool(donate.remote_status))


@app.get("/api/mahsanet/job")
def api_mahsanet_job():
    return JSONResponse({"job": donate.current_job()})


@app.post("/api/mahsanet/key")
async def api_mahsanet_key(request: Request):
    """{"key": "..."}: checked against MahsaNet, then kept in state/admin/mahsanet.key."""
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body is JSON"}, status_code=400)
    try:
        view = await run_in_threadpool(donate.set_key, body.get("key") if isinstance(body, dict) else None)
    except donate.DonateError as error:
        return _donate_error(error)
    return JSONResponse(view)


@app.delete("/api/mahsanet/key")
async def api_mahsanet_key_remove():
    await run_in_threadpool(donate.remove_key)
    return JSONResponse(donate.key_view())


@app.post("/api/mahsanet/donate")
async def api_mahsanet_donate(request: Request):
    """{"protocols": ["reality", "xhttp"], "count": 1, "ads_url": "t.me/motherofallvpns"}."""
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "the body is JSON"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "the body is a JSON object"}, status_code=400)
    protocols, count, ads_url = body.get("protocols"), body.get("count", 1), body.get("ads_url", "")
    try:
        donate.check_request(protocols, count, ads_url)  # an error in the request is answered now
        if not donate.key_view()["configured"]:
            raise donate.DonateError(400, "there is no MahsaNet API key yet: paste yours above")
    except donate.DonateError as error:
        return _donate_error(error)
    return _start("donate", lambda say: donate.run_donate(say, protocols, count, ads_url))


def _donated_or_404(user_id: str) -> users.User:
    user = get_user(user_id)
    if user is None or not user.is_donated:
        raise HTTPException(404, "No such donated user")
    return user


@app.post("/api/mahsanet/users/{user_id}/withdraw")
async def api_mahsanet_withdraw(user_id: str):
    _donated_or_404(user_id)
    return _start("withdraw", lambda say: donate.run_withdraw(say, user_id))


@app.post("/api/mahsanet/users/{user_id}/regenerate")
async def api_mahsanet_regenerate(user_id: str):
    _donated_or_404(user_id)
    return _start("regenerate", lambda say: donate.run_regenerate(say, user_id))


@app.post("/api/mahsanet/retry")
async def api_mahsanet_retry():
    """Try again to delete, at MahsaNet, the configs marked to delete."""
    return _start("retry", lambda say: donate.run_retry(say))
