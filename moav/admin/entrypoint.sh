#!/bin/sh
# STUB(control-plane): placeholder for the package-side control plane.
#
# Serves one static page on port 80 so that the package's main service stays up
# and http://moav.public.dappnode answers. It does nothing else.
#
# TODO(control-plane): replace this with the controller described in
# ../CONTROL_PLANE.md. Until then no config is rendered, so the moav-singbox and
# moav-xray containers idle and the package relays no traffic.
set -eu

log() { echo "[moav-admin] $*"; }

log "STUB: the package-side control plane is not implemented"
log "no keys, users or configs are created; moav-singbox and moav-xray stay idle"
log "the settings from the setup wizard are stored on this service and not read"

# Runs as PID 1. Python installs no SIGTERM handler, and PID 1 ignores a signal
# it does not handle, so stop it from the shell instead.
python -m http.server 80 --bind 0.0.0.0 --directory /app/www &
SERVER_PID=$!
trap 'kill "$SERVER_PID" 2>/dev/null || true; exit 0' TERM INT
wait "$SERVER_PID"
