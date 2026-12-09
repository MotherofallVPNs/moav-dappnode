#!/bin/sh
# moav-admin: the control plane. The reconcile, the password and the hand-off
# to DAPPMANAGER run inside the app before its first request (app/boot.py).
set -eu

# A volume is mounted over these, and the image makes them 700 and 755. A
# restored or older volume might not carry that.
chmod 700 /state 2>/dev/null || true

# No access log: it would hold every client address next to every URL, and a user
# name is in the URL of a bundle. Warnings and errors only.
exec python3 -m uvicorn main:app --app-dir /srv/control --host 0.0.0.0 --port 8443 \
    --no-access-log --log-level warning --no-server-header
