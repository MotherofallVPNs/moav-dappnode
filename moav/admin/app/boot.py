"""What happens at every start, before the first request (docs/DESIGN-control-plane.md, 3.1).

Reconcile, then make sure the owner has a password, then hand the admin URL (and,
the one time it exists, the password) to DAPPMANAGER.
"""

import logging
import os
import subprocess
import threading

import auth
from dappnode import ADMIN_URL, data_send, data_send_retry

log = logging.getLogger("moav.boot")


def run_reconcile(*action: str) -> str | None:
    """Run the reconcile, with an action (create, revoke, regenerate) or without.

    Returns None on success, else a short reason for the UI. The action's
    arguments are user names that the caller has checked; they are passed as
    arguments and not through a shell.
    """
    try:
        run = subprocess.run(["moav-reconcile", *action], env=os.environ.copy(), capture_output=True,
                             text=True, timeout=300, check=False)
    except subprocess.TimeoutExpired:
        log.error("the reconcile took more than five minutes")
        return "the reconcile timed out"
    # Only the reconcile's own lines are passed on; they carry no key or secret.
    for line in run.stdout.splitlines():
        if line.startswith("[moav-admin]"):
            log.info(line)
    if run.returncode != 0:
        for line in run.stderr.splitlines()[-10:]:
            log.error(line)
        return "the reconcile failed; see this service's log"
    return None


def _hand_over(password: str | None) -> None:
    """Runs in the background, so that a slow DAPPMANAGER does not hold up the UI."""
    if password is not None:
        if data_send_retry("admin-password", password, attempts=24, pause=5.0):
            auth.mark_delivered()
            log.info("the admin password was sent to DAPPMANAGER")
        else:
            # Not marked: the next start makes a new password and tries again.
            log.error("could not send the admin password to DAPPMANAGER; "
                      "restart the package to get a new one")
    if not data_send_retry("admin-url", ADMIN_URL, attempts=24, pause=5.0):
        log.error("could not send the admin URL to DAPPMANAGER")
    else:
        log.info("the admin URL was sent to DAPPMANAGER")


def boot() -> str | None:
    """Returns the reconcile's error, if it had one."""
    error = run_reconcile()
    password = None
    if auth.needs_new_password():
        password = auth.new_password()
        auth.write_password_hash(password)
        auth.DELIVERED_FILE.unlink(missing_ok=True)
        log.info("made a new admin password")
    threading.Thread(target=_hand_over, args=(password,), daemon=True).start()
    del password
    return error
