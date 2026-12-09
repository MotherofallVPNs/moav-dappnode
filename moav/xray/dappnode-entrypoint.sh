#!/bin/sh
# DappNode layer over MoaV's Xray entrypoint.
#
# MoaV renders the Xray config on the host and bind-mounts it. DappNode has no
# bind mounts, so the config arrives on the shared `configs` volume, written by
# the package-side control plane. That control plane does not exist yet (see
# ../CONTROL_PLANE.md). This script does the things that do not depend on it,
# then hands over to MoaV's unmodified entrypoint:
#
#   1. pins egress isolation on
#   2. idles until a config exists, instead of exiting and restart-looping
#   3. pins the stats API to localhost, read-only, with the counters on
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

# STUB(control-plane): start-up gate only.
# TODO(control-plane): nothing here reacts to a config that changes after
# start. MoaV's entrypoint writes its runtime copy once, so a new config needs
# a container restart until the reload interface in ../CONTROL_PLANE.md is
# decided and built. Protocol toggles are the same gap: with no config this
# container idles; it cannot be told to idle while a config is present.
if [ ! -s "$SOURCE_CONFIG" ]; then
    log "no config at ${SOURCE_CONFIG}: the control plane has not rendered one"
    log "idling; nothing listens on 2096 until it does"
    # PID 1 ignores SIGTERM without a handler, and `docker stop` would wait out
    # its timeout. Sleep in the background so the trap runs at once.
    trap 'exit 0' TERM INT
    while [ ! -s "$SOURCE_CONFIG" ]; do
        sleep "$POLL_SECONDS" &
        wait "$!" || true
    done
    trap - TERM INT
    log "config found"
fi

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

exec /entrypoint.sh
