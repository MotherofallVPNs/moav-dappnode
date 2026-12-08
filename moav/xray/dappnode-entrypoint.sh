#!/bin/sh
# DappNode layer over MoaV's Xray entrypoint.
#
# MoaV renders the Xray config on the host and bind-mounts it. DappNode has no
# bind mounts, so the config arrives on the shared `configs` volume, written by
# the package-side control plane. That control plane does not exist yet (see
# ../CONTROL_PLANE.md). This script does the two things that do not depend on
# it, then hands over to MoaV's unmodified entrypoint:
#
#   1. idles until a config exists, instead of exiting and restart-looping
#   2. pins egress isolation on
set -eu

# The path MoaV's entrypoint reads. /etc/xray is a link into the `configs`
# volume, made in the Dockerfile.
CONFIG_FILE=/etc/xray/config.json
POLL_SECONDS=10

log() { echo "[moav-xray] $*"; }

# Egress isolation is not a setting on DappNode (docs/DECISIONS.md, section 4).
# MoaV's library turns it off only on an explicit EGRESS_ISOLATION=off, so the
# value is fixed here, after any environment the owner may have added.
export EGRESS_ISOLATION=on

# STUB(control-plane): start-up gate only.
# TODO(control-plane): nothing here reacts to a config that changes after
# start. MoaV's entrypoint writes its runtime copy once, so a new config needs
# a container restart until the reload interface in ../CONTROL_PLANE.md is
# decided and built. Protocol toggles are the same gap: with no config this
# container idles; it cannot be told to idle while a config is present.
if [ ! -s "$CONFIG_FILE" ]; then
    log "no config at /configs/xray/config.json: the control plane has not rendered one"
    log "idling; nothing listens on 2096 until it does"
    # PID 1 ignores SIGTERM without a handler, and `docker stop` would wait out
    # its timeout. Sleep in the background so the trap runs at once.
    trap 'exit 0' TERM INT
    while [ ! -s "$CONFIG_FILE" ]; do
        sleep "$POLL_SECONDS" &
        wait "$!" || true
    done
    trap - TERM INT
    log "config found"
fi

exec /entrypoint.sh
