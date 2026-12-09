"""The admin password: made once, kept as a hash, checked on every request.

HTTP Basic over one password. The user name is ignored. The password is never
logged and never leaves this module except to the one caller that hands it to the
owner (dappnode.py). A "first visitor sets the password" flow was rejected in the
design: every other package on the network could reach it first.
"""

import base64
import hashlib
import hmac
import os
import secrets
import threading
import time

from settings import STATE

ADMIN_DIR = STATE / "admin"
HASH_FILE = ADMIN_DIR / "password.hash"
DELIVERED_FILE = ADMIN_DIR / "password.delivered"

_N, _R, _P = 2**14, 8, 1
# 24 characters from 62: about 143 bits.
_ALPHABET = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def new_password() -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(24))


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=32, maxmem=64 * 1024 * 1024)


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = _derive(password, salt, _N, _R, _P)
    b64 = lambda b: base64.b64encode(b).decode()  # noqa: E731
    return f"scrypt${_N}${_R}${_P}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.strip().split("$")
        if scheme != "scrypt":
            return False
        want = base64.b64decode(digest)
        got = _derive(password, base64.b64decode(salt), int(n), int(r), int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, want)


def write_password_hash(password: str) -> None:
    ADMIN_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = HASH_FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(hash_password(password) + "\n")
    os.replace(tmp, HASH_FILE)


def mark_delivered() -> None:
    fd = os.open(DELIVERED_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.close(fd)


def needs_new_password() -> bool:
    """True when there is no hash, or when there is one that the owner never received.

    A hash without the delivered marker means the password was made and the
    hand-off to DAPPMANAGER did not succeed: nobody knows it. Making a new one is
    the only way to get it to the owner. A restored backup has both files and
    keeps its password.
    """
    return not HASH_FILE.exists() or not DELIVERED_FILE.exists()


class Checker:
    """Checks a presented password against the stored hash, with a rate limit.

    The hash is read again when the file changes, so deleting it locks the
    service until the next start makes and sends a new password (the recovery in
    getting-started.md). The limit is per client address and in memory only: an
    address is held for a minute after five wrong passwords in a minute. Nothing
    about a client is written down.
    """

    WINDOW = 60.0
    MAX_FAILURES = 5

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}
        self._cache: tuple[tuple[int, int], str] | None = None

    def _stored(self) -> str | None:
        try:
            stamp = HASH_FILE.stat()
        except FileNotFoundError:
            self._cache = None
            return None
        # A rotation replaces the file: a new inode, and a new time.
        key = (stamp.st_mtime_ns, stamp.st_ino)
        if self._cache is None or self._cache[0] != key:
            self._cache = (key, HASH_FILE.read_text())
        return self._cache[1]

    def blocked(self, client: str) -> bool:
        now = time.monotonic()
        with self._lock:
            recent = [t for t in self._failures.get(client, []) if now - t < self.WINDOW]
            if recent:
                self._failures[client] = recent
            else:
                self._failures.pop(client, None)
            return len(recent) >= self.MAX_FAILURES

    def locked_out(self) -> bool:
        """No hash on disk: nobody can log in until the package is restarted."""
        return self._stored() is None

    def check(self, client: str, password: str) -> bool:
        stored = self._stored()
        if stored is None or not verify_password(password, stored):
            with self._lock:
                self._failures.setdefault(client, []).append(time.monotonic())
                if len(self._failures) > 4096:  # a flood of addresses must not grow this without end
                    self._failures.clear()
            return False
        with self._lock:
            self._failures.pop(client, None)
        return True
