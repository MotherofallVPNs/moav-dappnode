"""Donating configs to MahsaNet: the API key, the ledger, and the three jobs.

The owner pastes a MahsaNet API key on the Donate page. For a donation the package
makes dedicated users (`mahsa-01`...) that the render gives Reality and XHTTP and
nothing else (bin/reconcile.sh, `create-donated`), takes each one's `vless://` link
from the bundle as the user page makes it (in memory), and posts it to MahsaNet
(mahsanet.py). Mahsa users then connect to this server and leave through its IP.

Two files on `state/admin/`, both 0600, written by this module only:

    mahsanet.key    the API key. A secret: not in env, not in the wizard, not in a
                    log, a metric or a page (the page shows its last four characters).
    mahsanet.json   the ledger: {"ads_url": ..., "name_prefix": ..., "configs": [{"user", "protocol",
                    "config_id", "donated_at", "host", and where MahsaNet did not
                    give both: "config_hash"; "to_delete": true}]}. User names,
                    MahsaNet's ids and times; no link, no credential.

The rule that matters: a config that MahsaNet has accepted is written to the ledger
before anything else is done, one at a time, so a user is never donated at MahsaNet
and unknown here. A failure keeps what succeeded and reports the rest.

Every job runs through `start_job`, one at a time, in a thread: a donation is one call
a second to MahsaNet and can take minutes after a 429, longer than a request should
wait. The page polls the job's progress. The `run_*` functions do the work and are
what the tests call.
"""

import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from urllib.parse import quote

import mahsanet
import users
from mahsanet import ApiError, Client
from settings import ADMIN_DIR, enabled, public_host

log = logging.getLogger("moav.donate")

KEY_FILE = ADMIN_DIR / "mahsanet.key"
LEDGER_FILE = ADMIN_DIR / "mahsanet.json"
MAX_COUNT = 5
PROTOCOL_NAMES = {"reality": "Reality", "xhttp": "XHTTP"}
_LINK_FILES = {"reality": "reality.txt", "xhttp": "xhttp-vless.txt"}
_ENV = {"reality": "ENABLE_REALITY", "xhttp": "ENABLE_XHTTP"}
# The name prefix goes in front of the link's `#` label, which is the name MahsaNet and the
# apps show for the config. Letters, digits, `.`, `_` and `-`, so the label stays readable.
NAME_PREFIX_RE = re.compile(r"^[A-Za-z0-9._-]{0,40}$")

_files = threading.Lock()  # the key file and the ledger: every change is a read and a write


class DonateError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# --- private files -----------------------------------------------------------

def _write_private(path, text: str) -> None:
    """Through a temporary name and a rename, mode 0600 from the first byte."""
    ADMIN_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


# --- the API key -------------------------------------------------------------

def read_key() -> str | None:
    try:
        key = KEY_FILE.read_text().strip()
    except OSError:
        return None
    return key if mahsanet.valid_key_format(key) else None


def key_view() -> dict:
    key = read_key()
    return {"configured": key is not None, "tail": mahsanet.mask(key) if key else ""}


def set_key(raw: object) -> dict:
    """Check the key against MahsaNet and keep it. Nothing is kept for a key that was refused
    or that could not be checked."""
    key = raw.strip() if isinstance(raw, str) else ""
    if not mahsanet.valid_key_format(key):
        raise DonateError(400, "that does not look like an API key: it is letters and digits, "
                               "8 to 256 characters, with no spaces")
    try:
        Client(key).check_key()
    except ApiError as error:
        if error.refused:
            raise DonateError(403, "MahsaNet refused that key") from None
        if error.unreachable:
            raise DonateError(502, "MahsaNet could not be reached, so the key was not checked and not saved") from None
        raise DonateError(502, error.message) from None
    with _files:
        _write_private(KEY_FILE, key + "\n")
    return key_view()


def remove_key() -> None:
    with _files:
        KEY_FILE.unlink(missing_ok=True)


def _client() -> Client:
    key = read_key()
    if key is None:
        raise DonateError(400, "there is no MahsaNet API key yet: paste yours above")
    return Client(key)


def _api_problem(error: ApiError) -> DonateError:
    return DonateError(403 if error.refused else 502, error.message)


# --- the ledger --------------------------------------------------------------

def _load() -> dict:
    try:
        data = json.loads(LEDGER_FILE.read_text())
    except FileNotFoundError:
        return {"configs": []}
    except (OSError, ValueError):
        # Writing over a ledger that cannot be read would lose what it knew.
        raise DonateError(500, "the donation ledger (state/admin/mahsanet.json) cannot be read; "
                               "it is left as it is") from None
    if not isinstance(data, dict) or not isinstance(data.get("configs"), list):
        raise DonateError(500, "the donation ledger (state/admin/mahsanet.json) is not in the expected form")
    return data


def rows() -> list[dict]:
    with _files:
        return [dict(r) for r in _load()["configs"]]


def ads_url_used() -> str:
    with _files:
        value = _load().get("ads_url")
    return value if isinstance(value, str) and value else mahsanet.DEFAULT_ADS_URL


def name_prefix_used() -> str:
    with _files:
        value = _load().get("name_prefix")
    return value if isinstance(value, str) and NAME_PREFIX_RE.match(value) else ""


def _same(row: dict, other: dict) -> bool:
    return all(row.get(k) == other.get(k) for k in ("user", "protocol", "config_id"))


def _update(change) -> None:
    with _files:
        data = _load()
        change(data)
        _write_private(LEDGER_FILE, json.dumps(data, indent=1) + "\n")
    _remote_cache["value"] = None  # what MahsaNet says is out of date once the ledger changes


def record(row: dict, ads_url: str | None = None, name_prefix: str | None = None) -> None:
    """Add a donated config. Raises if it could not be written."""
    def add(data):
        data["configs"].append(row)
        if ads_url:
            data["ads_url"] = ads_url
        if name_prefix is not None:
            data["name_prefix"] = name_prefix
    _update(add)


def drop(row: dict) -> None:
    _update(lambda data: data.__setitem__("configs", [r for r in data["configs"] if not _same(r, row)]))


def mark_to_delete(row: dict) -> None:
    def mark(data):
        for r in data["configs"]:
            if _same(r, row):
                r["to_delete"] = True
    _update(mark)


def rows_for(user_id: str) -> list[dict]:
    return [r for r in rows() if r.get("user") == user_id]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- jobs --------------------------------------------------------------------

class Job:
    def __init__(self, kind: str):
        self.kind = kind
        self.state = "running"
        self.started = _now()
        self.finished = None
        self.lines: list[str] = []
        self.ok = None

    def say(self, text: str) -> None:
        self.lines.append(text)
        del self.lines[:-200]

    def view(self) -> dict:
        return {"kind": self.kind, "state": self.state, "started": self.started, "finished": self.finished,
                "ok": self.ok, "lines": list(self.lines)}


_job_lock = threading.Lock()
_job: Job | None = None


def current_job() -> dict | None:
    return _job.view() if _job else None


def job_running() -> bool:
    return _job is not None and _job.state == "running"


def start_job(kind: str, work) -> bool:
    """Run work(say) in a thread. False if a job is already running. An error ends the job
    with its message on the page; a failure of this program's own is logged by its type only."""
    global _job
    with _job_lock:
        if job_running():
            return False
        job = _job = Job(kind)

    def run():
        try:
            work(job.say)
            job.ok = not any(line.startswith("! ") for line in job.lines)
        except (DonateError, users.UserError) as error:
            job.say("! " + error.message)
            job.ok = False
        except Exception as error:  # noqa: BLE001 - the job must always end
            log.error("a %s job failed: %s", kind, type(error).__name__)
            job.say("! it failed unexpectedly; see this service's log")
            job.ok = False
        job.finished = _now()
        job.state = "done"

    threading.Thread(target=run, daemon=True, name=f"mahsanet-{kind}").start()
    return True


# --- the work ----------------------------------------------------------------

def protocol_choices() -> list[dict]:
    return [{"key": k, "name": n, "available": enabled(_ENV[k])} for k, n in PROTOCOL_NAMES.items()]


def check_request(protocols, count, ads_url, name_prefix="") -> tuple[list[str], int, str, str]:
    if not isinstance(protocols, list) or not all(isinstance(p, str) for p in protocols):
        raise DonateError(400, "choose Reality, XHTTP or both")
    chosen = [p for p in PROTOCOL_NAMES if p in protocols]
    if not chosen or len(chosen) != len(protocols):
        raise DonateError(400, "choose Reality, XHTTP or both")
    for p in chosen:
        if not enabled(_ENV[p]):
            raise DonateError(409, f"{PROTOCOL_NAMES[p]} is switched off in this package's settings")
    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_COUNT:
        raise DonateError(400, f"the number of users is 1 to {MAX_COUNT}")
    try:
        ads = mahsanet.clean_ads_url(ads_url)
    except ValueError as error:
        raise DonateError(400, str(error)) from None
    prefix = name_prefix.strip() if isinstance(name_prefix, str) else None
    if prefix is None or not NAME_PREFIX_RE.match(prefix):
        raise DonateError(400, "the name prefix is up to 40 letters, digits, dots, dashes or underscores")
    return chosen, count, ads, prefix


def with_prefix(link: str, prefix: str) -> str:
    """The link with `prefix` in front of its `#` label (the config's name in the apps)."""
    if not prefix:
        return link
    base, sep, label = link.partition("#")
    return base + "#" + quote(prefix, safe="._-") + label if sep else link


def _links_for(user_id: str, protocols: list[str]) -> dict[str, str]:
    """The user's `vless://` links, from the bundle as the user page renders it: in memory."""
    import bundles  # not at import: it needs the QR library, and the tests do not
    files = bundles.render(user_id)
    links = {}
    for protocol in protocols:
        lines = files.get(_LINK_FILES[protocol], b"").decode(errors="replace").strip().splitlines()
        links[protocol] = lines[0].strip() if lines else ""
    return links


def _post_links(say, client: Client, user_id: str, protocols: list[str], ads: str, host: str,
                errors: list[str], prefix: str = "") -> tuple[int, bool]:
    """Post one user's links, writing the ledger after each. Returns (donated, stop): stop is
    set when MahsaNet cannot be asked again (down, key refused, rate limit, quota)."""
    try:
        links = _links_for(user_id, protocols)
    except Exception:  # noqa: BLE001 - what the generator says names the user
        errors.append(f"{user_id}: the bundle could not be made")
        say(f"! {user_id}: the bundle could not be made")
        return 0, False
    done = 0
    for protocol in protocols:
        name = PROTOCOL_NAMES[protocol]
        links[protocol] = with_prefix(links.get(protocol, ""), prefix)
        if not mahsanet.validate_link(links[protocol], protocol):
            errors.append(f"{user_id}/{name}: the link did not pass MoaV's checks")
            say(f"! {user_id}/{name}: the link did not pass MoaV's checks, so it was not sent")
            continue
        try:
            created = client.donate(links[protocol], ads)
        except ApiError as error:
            errors.append(f"{user_id}/{name}: {error.message}")
            say(f"! {user_id}/{name}: {error.message}")
            if error.quota or error.unreachable or error.refused or error.status == 429:
                return done, True
            continue
        row = {"user": user_id, "protocol": protocol, "config_id": created["id"] or created["hash"] or "unknown",
               "donated_at": _now(), "host": host}
        if created["id"] and created["hash"] and created["hash"] != created["id"]:
            row["config_hash"] = created["hash"]
        try:
            record(row, ads, prefix)
        except (OSError, DonateError):
            # MahsaNet has it and the ledger does not: take it back rather than lose track of it.
            try:
                client.delete(created["id"], created["hash"])
                taken_back = True
            except ApiError:
                taken_back = False
            text = f"{user_id}/{name}: could not be written to the ledger" + (
                ", so it was taken back from MahsaNet" if taken_back else
                "; it is at MahsaNet and must be removed on mahsaserver.com")
            errors.append(text)
            say("! " + text)
            return done, True
        done += 1
        say(f"{user_id}/{name}: donated")
    return done, False


def _forget(user_id: str) -> None:
    """Hook for the last-seen record: set by main."""


forget_user = _forget


def run_donate(say, protocols, count, ads_url, name_prefix="") -> dict:
    """Make `count` donated users for `protocols`, post their links, and report. A user none of
    whose links reached MahsaNet is revoked again; one with some keeps what succeeded."""
    chosen, count, ads, prefix = check_request(protocols, count, ads_url, name_prefix)
    host = public_host()
    if not host:
        raise DonateError(409, "DappNode has not told this package its public address, so no link can be made")
    client = _client()
    rows()  # the ledger must be readable before anything is made
    mahsanet.pacer.reset()
    try:
        client.check_key()  # as MoaV does: no user is made for a key that does not work
    except ApiError as error:
        raise _api_problem(error) from None
    names = users.create_donated(chosen, count)
    say(f"made {', '.join(names)}")
    errors: list[str] = []
    donated = 0
    for name in names:
        done, stop = _post_links(say, client, name, chosen, ads, host, errors, prefix)
        donated += done
        if stop:
            break
    orphans = [n for n in names if not rows_for(n)]
    if orphans:
        users.revoke_many(orphans)
        for n in orphans:
            forget_user(n)
        say(f"{', '.join(orphans)}: nothing was donated, so the user was revoked again")
    say(f"{donated} config(s) donated" + (f", {len(errors)} problem(s)" if errors else ""))
    return {"donated": donated, "errors": errors, "users": [n for n in names if n not in orphans]}


def _delete_rows(say, to_remove: list[dict], abort_on_down: bool = False) -> tuple[int, int]:
    """Delete these configs at MahsaNet. A config that is gone leaves the ledger; one that could
    not be deleted stays, marked to delete, to be tried again. Returns (deleted, left).

    With `abort_on_down`, a MahsaNet that cannot be reached or that refuses the key raises
    DonateError at the first call, before anything else is touched."""
    try:
        client = _client()
    except DonateError:
        if abort_on_down:
            raise
        client = None
    deleted = left = 0
    reason = "there is no API key" if client is None else ""
    for row in to_remove:
        label = f"{row.get('user')}/{PROTOCOL_NAMES.get(row.get('protocol'), row.get('protocol'))}"
        if not reason:
            try:
                client.delete(row.get("config_id"), row.get("config_hash"))
            except ApiError as error:
                if abort_on_down and (error.unreachable or error.refused):
                    raise _api_problem(error) from None
                if error.unreachable or error.refused:
                    reason = error.message
                else:
                    say(f"! {label}: {error.message}")
                    mark_to_delete(row)
                    left += 1
                    continue
            else:
                drop(row)
                deleted += 1
                say(f"{label}: removed from MahsaNet")
                continue
        mark_to_delete(row)
        left += 1
        say(f"! {label}: not removed from MahsaNet ({reason}); it is marked to delete and will be tried again")
    return deleted, left


def run_withdraw(say, user_id: str) -> dict:
    """Delete the user's configs at MahsaNet, then revoke the user. If MahsaNet cannot be
    reached the user is revoked all the same and the configs are marked to delete."""
    user = users.get_user(user_id)
    if user is None or not user.is_donated:
        raise DonateError(404, "no such donated user")
    mahsanet.pacer.reset()
    deleted, left = _delete_rows(say, rows_for(user_id))
    users.revoke_many([user_id])
    forget_user(user_id)
    say(f"{user_id}: revoked" + (f"; {left} config(s) still to delete at MahsaNet" if left else ""))
    return {"deleted": deleted, "left": left}


def run_retry(say) -> dict:
    """Try again the configs marked to delete."""
    pending = [r for r in rows() if r.get("to_delete")]
    if not pending:
        return {"deleted": 0, "left": 0}
    mahsanet.pacer.reset()
    deleted, left = _delete_rows(say, pending)
    say(f"{deleted} config(s) removed from MahsaNet" + (f", {left} still to delete" if left else ""))
    return {"deleted": deleted, "left": left}


def maybe_retry_pending() -> None:
    """On a page load: if some configs are marked to delete and a key is there, try again."""
    try:
        if read_key() and any(r.get("to_delete") for r in rows()) and not job_running():
            start_job("retry", lambda say: run_retry(say))
    except DonateError:
        pass


# --- what the page shows -----------------------------------------------------

_remote_cache: dict = {"at": 0.0, "value": None}
_remote_lock = threading.Lock()
REMOTE_FRESH = 15.0


def remote_status() -> dict:
    """MahsaNet's view of the configs on the ledger, for the page: for each config id "active",
    "inactive", "not listed" or "unknown". MahsaNet's list is the first 100 of the account's
    configs: one that is not on it is "not listed" only if the list was the whole of it."""
    key = read_key()
    if key is None:
        return {"configured": False}
    with _remote_lock:
        if _remote_cache["value"] is not None and time.monotonic() - _remote_cache["at"] < REMOTE_FRESH:
            return _remote_cache["value"]
        client = Client(key)
        try:
            listing = client.list_configs(100)
            active_total = client.active_count()
        except ApiError as error:
            result = {"configured": True, "reachable": False, "error": error.message, "statuses": {}}
            return _annotate(result, None)
        result = {"configured": True, "reachable": True, "total": listing["count"], "active": active_total,
                  "statuses": {}}
        result = _annotate(result, listing)
        _remote_cache.update(at=time.monotonic(), value=result)
        return result


def _annotate(result: dict, listing: dict | None) -> dict:
    complete = listing is not None and listing["count"] <= len(listing["results"])
    by_id = {}
    for item in (listing or {}).get("results", []):
        for ident in (item["id"], item["hash"]):
            if ident:
                by_id[ident] = "active" if item["active"] else "inactive"
    for row in rows():
        ids = [i for i in (row.get("config_id"), row.get("config_hash")) if i]
        found = next((by_id[i] for i in ids if i in by_id), None)
        result["statuses"][row.get("config_id", "")] = found or ("not listed" if complete else "unknown")
    return result


def view() -> dict:
    """Everything the Donate page needs that is local: the key, the donated users and the
    config each protocol has, the configs marked to delete, the form's defaults."""
    ledger = rows()
    table = []
    for user in users.list_users():
        if not user.is_donated:
            continue
        for protocol in user.donated:
            row = next((r for r in ledger if r.get("user") == user.id and r.get("protocol") == protocol
                        and not r.get("to_delete")), None)
            table.append({"user": user.id, "protocol": protocol, "protocol_name": PROTOCOL_NAMES[protocol],
                          "config_id": row.get("config_id") if row else None,
                          "donated_at": row.get("donated_at") if row else None,
                          "host": row.get("host") if row else None})
    base, overridden = mahsanet.api_url()
    return {"key": key_view(), "protocols": protocol_choices(), "max_count": MAX_COUNT,
            "ads_url": ads_url_used(), "ads_default": mahsanet.DEFAULT_ADS_URL,
            "name_prefix": name_prefix_used(),
            "table": table, "pending": [r for r in ledger if r.get("to_delete")],
            "test_endpoint": re.sub(r"^https?://", "", base).rstrip("/") if overridden else "",
            "job": current_job()}
