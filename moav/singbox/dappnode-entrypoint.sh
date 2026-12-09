#!/bin/sh
# DappNode layer over MoaV's sing-box entrypoint.
#
# MoaV renders the sing-box config on the host and bind-mounts it. DappNode has
# no bind mounts, so the config arrives on the shared `configs` volume, written
# by the package-side control plane. That control plane does not exist yet (see
# ../CONTROL_PLANE.md). This script does the two things that do not depend on
# it, then hands over to MoaV's unmodified entrypoint:
#
#   1. idles until a config exists, instead of exiting and restart-looping
#   2. pins egress isolation on
#   3. empties /tmp, so that a restarted container scrubs its log again
set -eu

CONFIG_FILE="${CONFIG_FILE:?set in the image}"
POLL_SECONDS=10

log() { echo "[moav-singbox] $*"; }

# Egress isolation is not a setting on DappNode (docs/DECISIONS.md, section 4).
# MoaV's library turns it off only on an explicit EGRESS_ISOLATION=off, so the
# value is fixed here, after any environment the owner may have added.
export EGRESS_ISOLATION=on

# STUB(control-plane): start-up gate only.
# TODO(control-plane): nothing here reacts to a config that changes after
# start. MoaV's entrypoint copies the config once, so a new config needs a
# container restart until the reload interface in ../CONTROL_PLANE.md is
# decided and built. Protocol toggles are the same gap: with no config this
# container idles; it cannot be told to idle while a config is present.
if [ ! -s "$CONFIG_FILE" ]; then
    log "no config at ${CONFIG_FILE}: the control plane has not rendered one"
    log "idling; nothing listens on 443, 8388 or 8389 until it does"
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

# MoaV runs this container read-only with a tmpfs on /tmp, so /tmp is empty at
# every start. DappNode accepts neither compose key, and a restart keeps the
# container's own filesystem. MoaV's entrypoint makes its log FIFO with `mkfifo`
# and takes a failure to mean "no scrubbing": with the FIFO of the previous run
# still there, sing-box wrote the unscrubbed log, user names next to
# destinations, straight to the `logs` volume. Seen on the test node after
# `docker restart`. /tmp holds nothing but the last run's runtime copies, and
# this user owns all of it; if it cannot be emptied, do not start.
find /tmp -mindepth 1 -delete

exec /entrypoint.sh
