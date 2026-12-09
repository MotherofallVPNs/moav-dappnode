#!/bin/sh
# DappNode layer over MoaV's sing-box entrypoint.
#
# MoaV renders the sing-box config on the host and bind-mounts it. DappNode has
# no bind mounts, so the config arrives on the shared `configs` volume, written
# by the package's control plane (`moav-admin`, see ../CONTROL_PLANE.md). This
# script gates on that config, watches for a change, and does the rest, then
# hands over to MoaV's unmodified entrypoint:
#
#   1. pins egress isolation on
#   2. starts MoaV's sing-box exporter beside sing-box, on :9102
#   3. idles until a config exists, instead of exiting and restart-looping
#   4. empties /tmp, so that a restarted container scrubs its log again
#   5. pins the Clash API to localhost, behind a secret made for this run
#   6. pins the Reality inbound to the published port, 4443
#   7. stops when the control plane changes this service's config, so that
#      Docker starts it again on the new one
set -eu

CONFIG_FILE="${CONFIG_FILE:?set in the image}"
# CONFIG_FILE is pointed at the pinned copy below; this is the one the control plane renders.
SOURCE_CONFIG="$CONFIG_FILE"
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

# Reload without Docker (docs/DESIGN-control-plane.md, 3.3). The control plane
# writes /configs/.generation last, after every config it installs, and it
# changes only when a config does. A change that touches this service's own
# config ends it, cleanly: Docker's `restart: unless-stopped` starts it again,
# and the code below pins the new config. A change to another service's config
# is none of its business. The daemon is PID 1 here, and it stops on SIGTERM as
# it does on `docker stop`.
GENERATION_FILE=/configs/.generation
WATCH_SECONDS=5
# Why this service last stopped itself, for the status page: `moav-admin` reads
# the `status` volume, read-only. One line, "<epoch> <reason>", fixed text with
# no key and no name in it. A failed write is ignored; it must not stop the stop.
STATUS_FILE=/var/lib/moav-status/moav-singbox.restart
note_restart() {
    { printf '%s %s\n' "$(date +%s)" "$1" > "$STATUS_FILE.tmp" && mv -f "$STATUS_FILE.tmp" "$STATUS_FILE"; } 2>/dev/null || true
}
generation_now() { cat "$GENERATION_FILE" 2>/dev/null || true; }
config_sum() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1 || true; }
watch_generation() {
    while true; do
        sleep "$WATCH_SECONDS"
        now="$(generation_now)"
        [ -n "$now" ] && [ "$now" != "$START_GENERATION" ] || continue
        if [ "$(config_sum "$SOURCE_CONFIG")" != "$START_SUM" ]; then
            log "the config changed; stopping so that Docker starts this service again on the new one"
            note_restart "the config changed"
            kill -TERM 1
            return 0
        fi
        START_GENERATION="$now"
    done
}

# The gate: nothing starts until the control plane has rendered this service's
# config and the generation file that says the set is whole. A protocol that is
# switched off has its config removed, and the service idles; it does not exit.
ready() { [ -s "$SOURCE_CONFIG" ] && [ -s "$GENERATION_FILE" ]; }
if ! ready; then
    log "no config at ${SOURCE_CONFIG}, or no generation file: the control plane has not rendered them, or this protocol is off"
    log "idling; nothing listens on 4443, 8388 or 8389 until it does"
    # PID 1 ignores SIGTERM without a handler, and `docker stop` would wait out
    # its timeout. Sleep in the background so the trap runs at once.
    trap 'exit 0' TERM INT
    while ! ready; do
        sleep "$POLL_SECONDS" &
        wait "$!" || true
    done
    trap - TERM INT
    log "config found"
fi
# What the config is read in, taken before it is read: a change after this point
# is seen by the watcher, and a change before it is in what is read.
START_GENERATION="$(generation_now)"
START_SUM="$(config_sum "$SOURCE_CONFIG")"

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
    "$SOURCE_CONFIG" > "$PINNED_CONFIG"; then
    log "could not read ${SOURCE_CONFIG} as JSON; not starting"
    exit 1
fi
export CONFIG_FILE="$PINNED_CONFIG"

# From here this is a child of sing-box, like the exporter loop above.
watch_generation &

exec /entrypoint.sh
