#!/bin/sh
# DappNode layer over MoaV's Xray entrypoint.
#
# MoaV renders the Xray config on the host and bind-mounts it. DappNode has no
# bind mounts, so the config arrives on the shared `configs` volume, written by
# the package's control plane (`moav-admin`, see ../CONTROL_PLANE.md). This
# script gates on that config, watches for a change, and does the rest, then
# hands over to MoaV's unmodified entrypoint:
#
#   1. pins egress isolation on
#   2. idles until a config exists, instead of exiting and restart-looping
#   3. pins the stats API to localhost, read-only, with the counters on
#   4. stops when the control plane changes this service's config, so that
#      Docker starts it again on the new one
set -eu

# What the control plane renders, on the read-only `configs` volume.
SOURCE_CONFIG=/configs/xray/config.json
# The fixed path MoaV's entrypoint reads. /etc/xray is this container's own
# directory, made in the Dockerfile, and holds the copy written below.
PINNED_CONFIG=/etc/xray/config.json
POLL_SECONDS=10

log() { echo "[moav-xray] $*"; }

# Egress isolation is not a setting on DappNode (docs/DECISIONS.md, section 4).
# MoaV's library turns it off only on an explicit EGRESS_ISOLATION=off, so the
# value is fixed here, after any environment the owner may have added.
export EGRESS_ISOLATION=on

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
STATUS_FILE=/var/lib/moav-status/moav-xray.restart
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
    log "idling; nothing listens on 2096 until it does"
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
# What it is read in, taken before it is read: a change after this point is seen
# by the watcher, and a change before it is in what is read.
START_GENERATION="$(generation_now)"
START_SUM="$(config_sum "$SOURCE_CONFIG")"

# Xray's API is a control API (docs/DECISIONS.md, section 12): with
# HandlerService it adds and removes users and inbounds. The metrics need its
# StatsService only, and MoaV's entrypoint reads that on loopback, inside this
# container, and publishes snapshots to the `metrics` volume for the exporter.
# So MoaV's entrypoint is given a copy with the API set as below, whatever the
# rendered config says about it:
#
#   - StatsService alone, and the per-user and per-inbound counters on
#   - one way in: the `api-in` inbound on 127.0.0.1:10085, the address MoaV's
#     entrypoint queries (the Dockerfile fails the build if that moves)
#   - no other routing rule reaches the API
#
# Nothing is listening for it on DappNode's network, there is no secret to keep,
# and the egress rules refuse a tunnelled client that dials loopback. `configs`
# is read-only here and is left alone. The copy holds the Reality key, hence
# the umask; a copy left by the previous run is replaced or removed.
API_LISTEN=127.0.0.1
API_PORT=10085
if ! (
    umask 077
    API_LISTEN="$API_LISTEN" API_PORT="$API_PORT" jq '
        (.api.tag // "api") as $was
        | .stats = (.stats // {})
        | .api = {tag: "api", services: ["StatsService"]}
        | .policy.levels["0"].statsUserUplink = true
        | .policy.levels["0"].statsUserDownlink = true
        | .policy.system.statsInboundUplink = true
        | .policy.system.statsInboundDownlink = true
        | .inbounds = [{tag: "api-in", listen: env.API_LISTEN, port: (env.API_PORT | tonumber),
                        protocol: "dokodemo-door", settings: {address: env.API_LISTEN}}]
            + [.inbounds[]? | select(.tag != "api-in")]
        | .routing.rules = [{type: "field", inboundTag: ["api-in"], outboundTag: "api"}]
            + [.routing.rules[]? | select(.outboundTag != "api" and .outboundTag != $was)]
    ' "$SOURCE_CONFIG" > "$PINNED_CONFIG"
); then
    rm -f "$PINNED_CONFIG"
    log "could not read ${SOURCE_CONFIG} as JSON; not starting"
    exit 1
fi

# From here this is xray, PID 1; the watcher is its child.
watch_generation &

exec /entrypoint.sh
