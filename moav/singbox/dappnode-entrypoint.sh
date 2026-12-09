#!/bin/sh
# DappNode layer over MoaV's sing-box entrypoint.
#
# MoaV renders the sing-box config on the host and bind-mounts it. DappNode has
# no bind mounts, so the config arrives on the shared `configs` volume, written
# by the package-side control plane. That control plane does not exist yet (see
# ../CONTROL_PLANE.md). This script does the things that do not depend on it,
# then hands over to MoaV's unmodified entrypoint:
#
#   1. pins egress isolation on
#   2. starts MoaV's sing-box exporter beside sing-box, on :9102
#   3. idles until a config exists, instead of exiting and restart-looping
#   4. empties /tmp, so that a restarted container scrubs its log again
#   5. pins the Clash API to localhost, behind a secret made for this run
#   6. pins the Reality inbound to the published port, 4443
set -eu

CONFIG_FILE="${CONFIG_FILE:?set in the image}"
POLL_SECONDS=10

log() { echo "[moav-singbox] $*"; }

# Egress isolation is not a setting on DappNode (docs/DECISIONS.md, section 4).
# MoaV's library turns it off only on an explicit EGRESS_ISOLATION=off, so the
# value is fixed here, after any environment the owner may have added.
export EGRESS_ISOLATION=on

# The Clash API is a control API, so it listens on localhost only
# (docs/DECISIONS.md, section 12), and the exporter that polls it runs in this
# container for that reason. Both ends are fixed here, after any environment
# the owner may have added, so the address is not a setting either.
CLASH_LISTEN=127.0.0.1:9090
export CLASH_API="http://${CLASH_LISTEN}"

# /connections lists every client address next to what it is connected to: the
# pairing the log scrubber exists to keep off the disk. The egress rules already
# stop a tunnelled client from dialling loopback; the secret means that rule is
# not the only thing in the way. It is made here at every start and handed to
# the exporter in that process's environment alone. It is never stored, never
# leaves this container, and is not in the container's environment, which
# DAPPMANAGER shows to every package.
CLASH_SECRET="$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')"
if [ "${#CLASH_SECRET}" != 48 ]; then
    log "could not make a Clash API secret; not starting"
    exit 1
fi

# The exporter, as this container's own user (uid 2000, no capabilities). It
# starts before the gate so that the scrape target is up whenever the container
# is. It is restarted here if it exits: a metrics failure must not take the
# proxy down with it, and Prometheus shows the target as down meanwhile. After
# the `exec` below this loop is a child of sing-box, like the helpers MoaV's
# entrypoint leaves behind, and ends with the container.
#
# The exporter opens the GeoIP database once, when it starts. The `moav-exporters`
# container writes that file (on the first start after an install, and once a
# month) and replaces it by rename, so a new file is a new inode: the exporter
# is started again when it changes, to load it. It is the one thing in this
# container that needs the database, and a restart only resets its in-memory
# totals, which Prometheus reads as a counter reset.
(
    GEOIP_DB=/geoip/dbip-country-lite.mmdb
    geoip_id() { stat -c '%i %Y %s' "$GEOIP_DB" 2>/dev/null || echo none; }
    while true; do
        GEOIP_SEEN="$(geoip_id)"
        CLASH_TOKEN="$CLASH_SECRET" python3 -u /app/singbox/main.py &
        EXPORTER_PID=$!
        NEW_DB=""
        while kill -0 "$EXPORTER_PID" 2>/dev/null; do
            sleep 10
            if [ "$(geoip_id)" != "$GEOIP_SEEN" ]; then
                NEW_DB=1
                kill "$EXPORTER_PID" 2>/dev/null || true
                break
            fi
        done
        wait "$EXPORTER_PID" || true
        if [ -n "$NEW_DB" ]; then
            log "the GeoIP database changed; started the sing-box exporter again to load it"
        else
            log "the sing-box exporter exited; starting it again in 5 seconds"
            sleep 5
        fi
    done
) &

# STUB(control-plane): start-up gate only.
# TODO(control-plane): nothing here reacts to a config that changes after
# start. MoaV's entrypoint copies the config once, so a new config needs a
# container restart until the reload interface in ../CONTROL_PLANE.md is
# decided and built. Protocol toggles are the same gap: with no config this
# container idles; it cannot be told to idle while a config is present.
if [ ! -s "$CONFIG_FILE" ]; then
    log "no config at ${CONFIG_FILE}: the control plane has not rendered one"
    log "idling; nothing listens on 4443, 8388 or 8389 until it does"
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

# MoaV's entrypoint reads CONFIG_FILE once, so it is given a copy with the Clash
# API set as above, whatever the rendered config says about it. `configs` is
# read-only here and is left alone.
#
# The Reality inbound listens on the port the package publishes, whatever the
# rendered config says: host port == container port, and a package cannot learn
# a remapped one. It is 4443 and not 443 because DappNode's HTTPS package holds
# 443 (docs/DECISIONS.md, section 13). A Reality inbound is a VLESS inbound with
# tls.reality.enabled.
REALITY_PORT=4443
PINNED_CONFIG=/tmp/sing-box-config.pinned.json
if ! CLASH_LISTEN="$CLASH_LISTEN" CLASH_SECRET="$CLASH_SECRET" REALITY_PORT="$REALITY_PORT" jq \
    '.experimental.clash_api = {external_controller: env.CLASH_LISTEN, secret: env.CLASH_SECRET}
     | (.inbounds[]? | select(.type == "vless" and .tls.reality.enabled == true) | .listen_port) = (env.REALITY_PORT | tonumber)' \
    "$CONFIG_FILE" > "$PINNED_CONFIG"; then
    log "could not read ${CONFIG_FILE} as JSON; not starting"
    exit 1
fi
export CONFIG_FILE="$PINNED_CONFIG"

exec /entrypoint.sh
