"""When each user was last seen, from the exporters this package already scrapes.

What the exporters give, and no more:
  * AmneziaWG: the latest handshake of each peer, as a time. Exact.
  * sing-box and Xray: whether a user was active in the last five minutes, and a
    count of connections since the exporter started. Not a time.
  * telemt: nothing per user (its exporter reports totals).

For sing-box and Xray a time is made here by looking at the exporters every half
minute: a user whose count has gone up since the last look was seen then, to the
half minute; a user who is flagged active was seen in the five minutes before the
flag was last up, so that is where the time is put. Those times survive a restart
of moav-admin in `state/admin/lastseen.json`: user names and times, and the names
of users who connected before this record began ("earlier"), and nothing else. No
address, destination or credential is read or kept. A revoked or regenerated user
is dropped from it.
"""

import json
import logging
import os
import threading
import time

import metrics
from settings import ADMIN_DIR
from users import list_users

log = logging.getLogger("moav.lastseen")

SOURCES = {
    "sing-box": ("moav-singbox", 9102, "singbox"),
    "Xray": ("moav-exporters", 9103, "xray"),
}
AWG = ("moav-exporters", 9587)
INTERVAL = 30.0
FRESH_SECONDS = 10.0
RECORD = ADMIN_DIR / "lastseen.json"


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
        self._saved: str | None = None
        self._load()

    def _load(self) -> None:
        """The record of the last run. Anything that is not a name and a time is ignored."""
        try:
            data = json.loads(RECORD.read_text())
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
        for key, target in (("seen", self._seen), ("flag", self._flag)):
            entries = data.get(key)
            if isinstance(entries, dict):
                target.update({k: float(v) for k, v in entries.items() if isinstance(k, str) and number(v)})
        earlier = data.get("earlier")
        if isinstance(earlier, list):
            self._earlier |= {k for k in earlier if isinstance(k, str)}
        self._saved = self._dump()

    def _dump(self) -> str:
        return json.dumps({"seen": self._seen, "flag": self._flag, "earlier": sorted(self._earlier)},
                          sort_keys=True)

    def _save(self, known: set[str] | None = None) -> None:
        """Called with the lock held. Written only when it changed, by temp file and rename, mode 600.
        `known`, when given, is the users that exist: the others are dropped."""
        if known is not None:
            for table in (self._seen, self._flag):
                for user in [u for u in table if u not in known]:
                    del table[user]
            self._earlier &= known
        text = self._dump()
        if text == self._saved:
            return
        try:
            ADMIN_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
            tmp = RECORD.with_suffix(".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(text)
            os.replace(tmp, RECORD)
            self._saved = text
        except OSError:
            log.warning("could not write the last-seen record")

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
            self._save()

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
            rows = metrics.fetch(service, port)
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
        rows = metrics.fetch(*AWG)
        if rows is not None:
            for metric, labels, value in rows:
                if metric == "amneziawg_peer_latest_handshake_seconds" and labels.get("name") and value > 0:
                    awg[labels["name"]] = value
        known = {u.id for u in list_users()}  # after the scrape: a user made meanwhile is not dropped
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
            self._save(known)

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
