#!/bin/sh
# DappNode layer over MoaV's telemt (Telegram MTProxy) entrypoint.
#
# MoaV renders the telemt config on the host and bind-mounts it. DappNode has no
# bind mounts, so the config arrives on the shared `configs` volume, written by
# the package's control plane (`moav-admin`, see ../CONTROL_PLANE.md). This
# script gates on that config, watches for a change, and does the rest, then
# hands over to MoaV's unmodified entrypoint:
#
#   1. starts MoaV's telemt exporter beside telemt, on :9104
#   2. idles until a config exists, instead of exiting and restart-looping
#   3. pins the ports, the two control endpoints and the link logging in a
#      private copy of the config, which holds every user's secret
#
# Egress isolation is not pinned here, unlike in the other protocol containers:
# MoaV's telemt entrypoint has no EGRESS_ISOLATION switch, and a telemt client
# cannot name a destination. See ../README.md, "Capabilities".
set -eu

# What the control plane renders, on the read-only `configs` volume.
SOURCE_CONFIG=/configs/telemt/config.toml
# The fixed path MoaV's entrypoint reads (the Dockerfile fails the build if it
# moves). /etc/telemt is this container's own directory and holds the copy.
PINNED_CONFIG=/etc/telemt/config.toml
# The port in docker-compose.yml. A package cannot learn a remapped host port,
# and the proxy links carry this one.
LISTEN_PORT=993
# telemt's API and its raw metrics are control endpoints: they list users, with
# their secrets' owners and addresses, and the API can change the config unless
# it is read-only. They listen on localhost of this container only
# (docs/DECISIONS.md, section 12), and the exporter that polls the API runs here
# for that reason. Both ends are fixed here, after any environment the owner may
# have added, so the address is not a setting.
API_LISTEN=127.0.0.1:9091
METRICS_LISTEN=127.0.0.1:9090
export TELEMT_API_URL="http://${API_LISTEN}"
POLL_SECONDS=10

log() { echo "[moav-telemt] $*"; }

# The exporter, as this container's own user (uid 2000). It starts before the
# gate so that the scrape target is up whenever the container is: with telemt
# idle it reports telemt_api_up 0. It is restarted here if it exits: a metrics
# failure must not take the proxy down with it. After the `exec` below this loop
# is a child of telemt, and ends with the container.
(
    while true; do
        python3 -u /app/exporter/main.py || true
        log "the telemt exporter exited; starting it again in 5 seconds"
        sleep 5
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
STATUS_FILE=/var/lib/moav-status/moav-telemt.restart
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
    log "idling; nothing listens on 993 until it does"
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

# The copy holds the users' secrets: nobody else reads it, not even by accident.
umask 077

# The rendered config is MoaV's: one `key = value` per line, in tables. Whatever
# it says about the keys below is dropped, and the pinned lines go in right
# under the table's header (a table that is missing is added at the end):
#   [server]      port, metrics_port, metrics_listen, metrics_whitelist
#   [server.api]  enabled, listen, whitelist, read_only, auth_header
#   [general.links]  show (and a legacy show_link, wherever it is)
#   [general]     beobachten
# telemt prints every user's tg://proxy link, secret included, to its log at
# start; `show = []` is "show none", so no secret reaches the container log.
# "beobachten" keeps per-client-address buckets with TLS fingerprints for ten
# minutes and writes a snapshot file; it is switched off, so no client address
# is kept beyond the connection itself.
# A value that spans lines would leave its tail behind, which telemt rejects, so
# the container stops instead of starting on a config it was not meant to run.
awk -v port="$LISTEN_PORT" -v api="$API_LISTEN" -v metrics="$METRICS_LISTEN" '
function pins(table) {
    if (table == "[server]") {
        print "port = " port
        print "metrics_listen = \"" metrics "\""
        print "metrics_whitelist = [\"127.0.0.1/32\"]"
        seen_server = 1
    } else if (table == "[general]") {
        print "beobachten = false"
        seen_general = 1
    } else if (table == "[general.links]") {
        print "show = []"
        seen_links = 1
    } else if (table == "[server.api]") {
        print "enabled = true"
        print "listen = \"" api "\""
        print "whitelist = [\"127.0.0.1/32\"]"
        print "read_only = true"
        seen_api = 1
    }
}
/^[[:space:]]*\[/ {
    table = $0
    sub(/[[:space:]]*(#.*)?$/, "", table)
    sub(/^[[:space:]]+/, "", table)
    print
    pins(table)
    next
}
table == "[server]" && /^[[:space:]]*(port|metrics_port|metrics_listen|metrics_whitelist)[[:space:]]*=/ { next }
table == "[server.api]" && /^[[:space:]]*(enabled|listen|whitelist|read_only|auth_header)[[:space:]]*=/ { next }
table == "[general]" && /^[[:space:]]*beobachten[[:space:]]*=/ { next }
table == "[general.links]" && /^[[:space:]]*show[[:space:]]*=/ { next }
/^[[:space:]]*show_link[[:space:]]*=/ { next }
{ print }
END {
    if (!seen_server) { print ""; print "[server]"; pins("[server]") }
    if (!seen_api) { print ""; print "[server.api]"; pins("[server.api]") }
    if (!seen_general) { print ""; print "[general]"; pins("[general]") }
    if (!seen_links) { print ""; print "[general.links]"; pins("[general.links]") }
}
' "$SOURCE_CONFIG" > "$PINNED_CONFIG"

# From here this is telemt, PID 1; the watcher is its child, like the exporter loop.
watch_generation &

exec /entrypoint.sh
