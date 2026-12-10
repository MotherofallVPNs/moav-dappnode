"""A small client for MahsaNet's config donation API, with MoaV's contract.

MahsaServer.com runs a pool of donated VPN config links for the Mahsa VPN app.
The operator registers there and gets an API key; MoaV (admin/main.py, lib/donate.sh)
and this package post a share link per config, and the Mahsa app's users then
connect straight to the server. The contract, as MoaV keeps it:

    base   https://www.mahsaserver.com/backend/api/v1/config/
    auth   Authorization: Token <key>
    check  GET ?limit=1                 200 = key good, 401/403 = key refused
    donate POST {"url": <share link>, "ads_url": <bare host/path>, "pool": "mahsa",
                 "use_mux": false, "use_fragment": false}   201 + the config's JSON
    list   GET ?limit=100   (and ?limit=1&is_active=true for the count of active ones)
    delete DELETE <id>/     200 or 204
    pace   one call a second; on 429 wait and retry (twice), and slow down after it

Nothing here logs, prints or returns a key or a share link: errors carry a status
and a short fixed text, and a server's own words only after any "scheme://" in
them is cut out (a rejected link can be echoed back).

`MAHSANET_API_URL` in the environment replaces the base. It is a test knob, so that
the package can be tried against a stand-in; the Donate page says so while it is set.
"""

import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

DEFAULT_API_URL = "https://www.mahsaserver.com/backend/api/v1/config/"
DEFAULT_ADS_URL = "t.me/motherofallvpns"
POOL = "mahsa"
TIMEOUT = 15
MAX_RETRIES = 2
MAX_BODY = 1 << 16

_KEY_OK = re.compile(r"^[A-Za-z0-9._~+/=-]{8,256}$")
_ID_OK = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_ADS_OK = re.compile(r"^[^\s\x00-\x1f\x7f]{1,200}$")
_QUOTA = re.compile(r"submit up to|good-quality submission|can submit more", re.I)


class ApiError(Exception):
    """`status` is the HTTP status, or 0 when MahsaNet could not be reached at all."""

    def __init__(self, status: int, message: str, quota: bool = False):
        super().__init__(message)
        self.status = status
        self.message = message
        self.quota = quota

    @property
    def refused(self) -> bool:
        return self.status in (401, 403)

    @property
    def unreachable(self) -> bool:
        return self.status == 0


def api_url() -> tuple[str, bool]:
    """The base URL, and whether it is the test override. An override that is not a
    plain http(s) URL with a host is ignored."""
    raw = os.environ.get("MAHSANET_API_URL", "").strip()
    if raw:
        parts = urlsplit(raw)
        if parts.scheme in ("http", "https") and parts.hostname and not parts.username:
            return (raw if raw.endswith("/") else raw + "/"), True
    return DEFAULT_API_URL, False


# --- what MoaV checks before it sends anything -------------------------------

def validate_link(link: str, protocol: str) -> bool:
    """MoaV's mahsanet_validate_link for Reality and XHTTP: not empty, at least 50
    characters, has an `@` and a `#`, and is a vless:// link."""
    if not isinstance(link, str) or not link or len(link) < 50:
        return False
    if "@" not in link or "#" not in link:
        return False
    if protocol in ("reality", "xhttp"):
        return link.startswith("vless://")
    return False


def clean_ads_url(raw: str | None) -> str:
    """MoaV's mahsanet_ads_url: empty means the default, a leading http:// or https:// is
    stripped, and an `@` (a share link is user@host) or any other `://` is refused.
    Raises ValueError with the reason for the owner."""
    url = (raw or "").strip() or DEFAULT_ADS_URL
    for scheme in ("http://", "https://"):
        if url.lower().startswith(scheme):
            url = url[len(scheme):]
            break
    if "@" in url:
        raise ValueError("the link must not contain @: a share link would be published as the ad")
    if "://" in url:
        raise ValueError("write the link without a scheme, like t.me/motherofallvpns")
    if not url or not _ADS_OK.match(url):
        raise ValueError("the link is 1 to 200 characters with no spaces")
    return url


def valid_key_format(key: object) -> bool:
    """A token is plain characters: it goes into a header."""
    return isinstance(key, str) and bool(_KEY_OK.match(key))


def mask(key: str) -> str:
    return "…" + key[-4:] if len(key) >= 8 else "…"


# --- pacing ------------------------------------------------------------------

class Pacer:
    """One call a second, for the whole process: a status request that comes while a
    donation is running waits its turn. After a 429 the pace drops to 3 seconds."""

    def __init__(self) -> None:
        self.base = 1.0
        self.interval = 1.0
        self.sleep = time.sleep
        self.clock = time.monotonic
        self._last = None
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            if self._last is not None:
                pause = self._last + self.interval - self.clock()
                if pause > 0:
                    self.sleep(pause)
            self._last = self.clock()

    def slow_down(self) -> None:
        if self.base > 0:  # a base of 0 is the tests', which never wait
            self.interval = max(self.interval, 3.0)

    def reset(self) -> None:
        self.interval = self.base


pacer = Pacer()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an error: urllib would send the Authorization header on to wherever it points."""

    def redirect_request(self, *args, **kwargs):  # noqa: D102
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _safe_detail(body) -> str:
    """What the server said, cut down: a string, no link in it, short."""
    text = ""
    if isinstance(body, dict):
        for field in ("detail", "non_field_errors", "url", "error"):
            value = body.get(field)
            if isinstance(value, list) and value:
                value = value[0]
            if isinstance(value, str) and value.strip():
                text = value.strip()
                break
    text = re.sub(r"\S*://\S*", "…", text)
    return text[:120]


def _retry_wait(body, headers, attempt: int) -> float:
    """How long to wait after a 429: what the server asks for (its words, or Retry-After)
    and two seconds more, else 30, longer on each retry, never more than two minutes."""
    wait = 30.0
    detail = body.get("detail", "") if isinstance(body, dict) else ""
    match = re.search(r"(\d+)\s*second", detail) if isinstance(detail, str) else None
    if match:
        wait = int(match.group(1)) + 2
    elif headers and str(headers.get("Retry-After", "")).isdigit():
        wait = int(headers["Retry-After"]) + 2
    return min(wait * (attempt + 1), 120.0)


class Client:
    def __init__(self, key: str, base: str | None = None):
        if not valid_key_format(key):
            raise ValueError("not an API key")
        self._key = key
        self._base = base or api_url()[0]

    def _request(self, method: str, endpoint: str, data: dict | None = None):
        body = json.dumps(data).encode() if data is not None else None
        request = urllib.request.Request(
            self._base + endpoint, data=body, method=method,
            headers={"Authorization": f"Token {self._key}", "Content-Type": "application/json",
                     "Accept": "application/json", "User-Agent": "moav-dappnode"})
        try:
            with _opener.open(request, timeout=TIMEOUT) as response:
                status, raw, headers = response.status, response.read(MAX_BODY), response.headers
        except urllib.error.HTTPError as error:
            status, raw, headers = error.code, error.read(MAX_BODY), error.headers
            error.close()
        except (urllib.error.URLError, OSError, socket.timeout, ValueError):
            # The error's text can hold the address and, for a bad URL, more: say only that.
            raise ApiError(0, "MahsaNet could not be reached") from None
        try:
            parsed = json.loads(raw) if raw else None
        except ValueError:
            parsed = None
        return status, parsed, headers

    def _call(self, method: str, endpoint: str, data: dict | None = None):
        for attempt in range(MAX_RETRIES + 1):
            pacer.wait()
            status, body, headers = self._request(method, endpoint, data)
            if status == 429 and attempt < MAX_RETRIES:
                pacer.slow_down()
                pacer.sleep(_retry_wait(body, headers, attempt))
                continue
            return status, body
        raise AssertionError("unreachable")  # pragma: no cover

    @staticmethod
    def _fail(status: int, body) -> ApiError:
        if status in (401, 403):
            return ApiError(status, "MahsaNet refused the key")
        if status == 429:
            return ApiError(status, "MahsaNet is rate limiting this key; try again in a few minutes")
        detail = _safe_detail(body)
        return ApiError(status, f"MahsaNet answered HTTP {status}" + (f": {detail}" if detail else ""),
                        quota=status == 400 and bool(_QUOTA.search(detail)))

    def check_key(self) -> None:
        """Returns if the key is good. ApiError: `refused` for 401/403, `unreachable` for no answer."""
        status, body = self._call("GET", "?limit=1")
        if status != 200:
            raise self._fail(status, body)

    def list_configs(self, limit: int = 100) -> dict:
        """{"count": the account's total, "results": [{"id", "hash", "active"}...]}. Only
        those three fields are kept: the links MahsaNet sends back are not."""
        status, body = self._call("GET", f"?limit={int(limit)}")
        if status != 200 or not isinstance(body, dict):
            raise self._fail(status, body)
        results = []
        for item in body.get("results") or []:
            if isinstance(item, dict):
                results.append({"id": _text_id(item.get("id")), "hash": _text_id(item.get("hash")),
                                "active": bool(item.get("is_active"))})
        count = body.get("count")
        return {"count": count if isinstance(count, int) else len(results), "results": results}

    def active_count(self) -> int:
        status, body = self._call("GET", "?limit=1&is_active=true")
        if status != 200 or not isinstance(body, dict) or not isinstance(body.get("count"), int):
            raise self._fail(status, body)
        return body["count"]

    def donate(self, link: str, ads_url: str) -> dict:
        """Post one share link. Returns {"id": ..., "hash": ...} as MahsaNet gave them
        (either may be None). ApiError for anything but 201; `quota` if the account has
        hit its submission limit, after which every further post would be refused."""
        status, body = self._call("POST", "", {
            "url": link, "ads_url": ads_url, "pool": POOL, "use_mux": False, "use_fragment": False})
        if status != 201:
            raise self._fail(status, body)
        body = body if isinstance(body, dict) else {}
        return {"id": _text_id(body.get("id")), "hash": _text_id(body.get("hash"))}

    def delete(self, *ids: str | None) -> None:
        """Delete a config by the first id MahsaNet accepts (its `id`, else its `hash`).
        200 or 204 is done. 404 on every one means it is already gone, which is what was
        wanted. ApiError for anything else."""
        tried = [i for i in dict.fromkeys(ids) if i and _ID_OK.match(i)]
        if not tried:
            raise ApiError(422, "MahsaNet gave no id for this config: remove it on mahsaserver.com")
        status, body = 0, None
        for config_id in tried:
            status, body = self._call("DELETE", f"{config_id}/")
            if status in (200, 204):
                return
            if status != 404:
                break
        if status != 404:
            raise self._fail(status, body)


def _text_id(value) -> str | None:
    if isinstance(value, bool) or value is None:
        return None
    text = str(value)
    return text if _ID_OK.match(text) else None
