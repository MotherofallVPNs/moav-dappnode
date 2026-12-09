"""Changing the admin password from the page (docs/DESIGN-control-plane.md, 3.5).

The server makes the new password; the owner does not type one. It is shown once,
in the response to the request that asked for it, and sent to the package's page
in the DappNode admin UI as `admin-password`, replacing the old one, so that page
stays true. It is stored only as a scrypt hash. It is not logged and not kept in
this process beyond the retry thread below.

The recovery in getting-started.md (delete `state/admin/password.hash`) is
untouched: it needs no password, and the next start makes and sends a new one.
"""

import logging
import threading
import time

import auth
import dappnode

log = logging.getLogger("moav.rotate")

_lock = threading.Lock()
_serial = 0


def _deliver(serial: int, password: str, attempts: int, pause: float) -> bool:
    """Send to DAPPMANAGER, unless a later rotation has replaced this password."""
    for attempt in range(attempts):
        if serial != _serial:
            return True  # superseded: the page has, or will get, the newer one
        if dappnode.data_send("admin-password", password):
            return True
        if attempt + 1 < attempts:
            time.sleep(pause)
    return False


def _retry(serial: int, password: str) -> None:
    if _deliver(serial, password, attempts=24, pause=5.0):
        log.info("the new admin password reached DAPPMANAGER")
    else:
        log.error("could not send the new admin password to DAPPMANAGER; "
                  "the package page still shows the old one")


def rotate() -> tuple[str, bool]:
    """Make a new password, store its hash and send it. Returns the password, once,
    and whether the package page was updated (if not, a retry runs in the background)."""
    global _serial
    with _lock:
        _serial += 1
        mine = _serial
        password = auth.new_password()
        auth.write_password_hash(password)
        # The owner gets the password in the reply, so it is delivered; a start
        # must not mint another because the page was slow.
        auth.mark_delivered()
    log.info("the admin password was changed")
    if _deliver(mine, password, attempts=3, pause=2.0):
        return password, True
    threading.Thread(target=_retry, args=(mine, password), daemon=True, name="rotate-retry").start()
    return password, False
