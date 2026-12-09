"""When each user was last seen, from the exporters this package already scrapes.

What the exporters give, and no more:
  * AmneziaWG: the latest handshake of each peer, as a time. Exact.
  * sing-box and Xray: whether a user was active in the last five minutes, and a
    count of connections since the exporter started. Not a time.
  * telemt: nothing per user (its exporter reports totals).

For sing-box and Xray a time is made here by looking at the exporters every half
minute: a user whose count has gone up since the last look was seen then, to the
half minute; a user who is flagged active was seen in the five minutes before the
flag was last up, so that is where the time is put. That is kept in memory and
nowhere else, so it starts again when moav-admin does; until a user is seen again,
a count above zero says "earlier", which is all the exporter can tell. Nothing is written to a volume, and no
address, destination or credential is read: only the user names.
"""

import logging
import re
import threading
import time
import urllib.request

from settings import service_host

log = logging.getLogger("moav.lastseen")

SOURCES = {
    "sing-box": ("moav-singbox", 9102, "singbox"),
    "Xray": ("moav-exporters", 9103, "xray"),
}
AWG = ("moav-exporters", 9587)
INTERVAL = 30.0
FRESH_SECONDS = 10.0
_LINE = re.compile(r'^(?P<metric>[a-z_]+)\{(?P<labels>[^}]*)\}\s+(?P<value>[-+0-9.eE]+)$')
_LABEL = re.compile(r'(\w+)="([^"]*)"')


def _scrape(service: str, port: int) -> list[tuple[str, dict, float]] | None:
    try:
        with urllib.request.urlopen(f"http://{service_host(service)}:{port}/metrics", timeout=3) as response:
            text = response.read(4_000_000).decode(errors="replace")
    except (OSError, ValueError):
        return None
    rows = []
    for line in text.splitlines():
        match = _LINE.match(line)
        if match:
            try:
                rows.append((match["metric"], dict(_LABEL.findall(match["labels"])), float(match["value"])))
            except ValueError:
                pass
    return rows


class Tracker:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seen: dict[str, float] = {}          # user -> last time a count went up
        self._flag: dict[str, float] = {}          # user -> last time the exporter flagged them active
        self._earlier: set[str] = set()            # users with traffic before this process looked
        self._counts: dict[tuple[str, str], float] = {}
        self._fresh: set[str] = set()              # users made or changed here: their old counts are not theirs
        self._active: set[str] = set()
        self._sampled = 0.0
        self._awg: dict[str, float] = {}

    def forget(self, user: str) -> None:
        """A user was created, revoked or regenerated: what the exporters hold under
        that name is from before, and is not this user's."""
        with self._lock:
            self._seen.pop(user, None)
            self._flag.pop(user, None)
            self._earlier.discard(user)
            self._active.discard(user)
            self._awg.pop(user, None)
            for key in [k for k in self._counts if k[1] == user]:
                del self._counts[key]
            self._fresh.add(user)

    def sample(self) -> None:
        now = time.time()
        seen: dict[str, float] = {}
        flagged: dict[str, float] = {}
        earlier: set[str] = set()
        active: set[str] = set()
        counts: dict[tuple[str, str], float] = {}
        with self._lock:
            previous = dict(self._counts)
            fresh = set(self._fresh)
        for source, (service, port, prefix) in SOURCES.items():
            rows = _scrape(service, port)
            if rows is None:
                continue
            for metric, labels, value in rows:
                user = labels.get("user")
                if not user:
                    continue
                if metric == f"{prefix}_user_active" and value >= 1:
                    flagged[user] = now
                    active.add(user)
                elif metric == f"{prefix}_user_connections":
                    counts[(source, user)] = value
                    before = previous.get((source, user))
                    if before is not None and value > before:
                        seen[user] = now
                    elif before is None and value > 0 and user not in fresh:
                        earlier.add(user)
        awg = {}
        rows = _scrape(*AWG)
        if rows is not None:
            for metric, labels, value in rows:
                if metric == "amneziawg_peer_latest_handshake_seconds" and labels.get("name") and value > 0:
                    awg[labels["name"]] = value
        with self._lock:
            for key, value in counts.items():
                self._counts[key] = value
            self._fresh -= {u for (_, u) in counts}
            for user, when in seen.items():
                self._seen[user] = when
            for user, when in flagged.items():
                self._flag[user] = when
            self._earlier |= earlier
            self._active = active
            self._awg = awg
            self._sampled = now

    def refresh(self) -> None:
        if time.time() - self._sampled > FRESH_SECONDS:
            self.sample()

    def view(self, user: str) -> dict:
        """{"at": epoch or None, "active": bool, "earlier": bool, "vague": bool}.

        `vague` is a user the exporter flags as active and whose time is not
        known better than "in the last five minutes"."""
        now = time.time()
        with self._lock:
            exact = max([t for t in (self._seen.get(user), self._awg.get(user)) if t is not None], default=None)
            flagged = user in self._active
            at = exact
            if user in self._flag:
                at = max(exact or 0.0, self._flag[user] - 300)
            return {"at": at, "active": flagged or (at is not None and now - at < 300),
                    "earlier": at is None and user in self._earlier,
                    "vague": flagged and (exact is None or now - exact > 330)}


tracker = Tracker()


def run_forever() -> None:
    while True:
        try:
            tracker.sample()
        except Exception:  # noqa: BLE001 - a metrics failure must not end the loop
            log.exception("sampling the exporters failed")
        time.sleep(INTERVAL)


def start() -> None:
    threading.Thread(target=run_forever, daemon=True, name="lastseen").start()


def ago(at: float | None, earlier: bool = False, vague: bool = False) -> str:
    if vague:
        return "in the last 5 min"
    if at is None:
        return "earlier" if earlier else "never"
    seconds = max(0, int(time.time() - at))
    if seconds < 90:
        return "just now"
    if seconds < 5400:
        return f"{round(seconds / 60)} min ago"
    if seconds < 172800:
        return f"{round(seconds / 3600)} h ago"
    return f"{seconds // 86400} days ago"
