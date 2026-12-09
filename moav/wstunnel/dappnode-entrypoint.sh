#!/bin/sh
# DappNode layer over MoaV's wstunnel entrypoint.
#
# MoaV runs wstunnel next to its WireGuard and keeps the HTTP-upgrade path
# secret in its `state` volume. DappNode has no bind mounts, and `state` belongs
# to the admin service, so the secret arrives on the shared `configs` volume,
# written by the package's control plane (`moav-admin`, see
# ../CONTROL_PLANE.md). This script gates on it, watches for a change, and does
# the rest, then hands over to MoaV's unmodified entrypoint:
#
#   1. idles until the path secret exists, instead of exiting and restart-looping
#   2. pins what wstunnel may reach: AmneziaWG's port, and nothing else
#   3. pins plain ws://, listening on the published port, and the log to WARN
#   4. puts the secret where MoaV's entrypoint reads it
set -eu

# What the control plane renders, on the read-only `configs` volume: the secret
# MoaV's bootstrap makes with `openssl rand -hex 16`.
SOURCE_SECRET=/configs/wstunnel/path.secret
# The fixed path MoaV's entrypoint reads (the Dockerfile fails the build if it
# moves). /state is this container's own directory.
PINNED_SECRET=/state/keys/wstunnel-path.secret
POLL_SECONDS=10

log() { echo "[moav-wstunnel] $*"; }

# wstunnel is a generic forwarder unless it is told where it may forward to.
# --restrict-to is that: the one destination a client can ask for is the
# AmneziaWG listener, and AmneziaWG's own forwarding rules then filter what the
# tunnelled client reaches (docs/DECISIONS.md, section 4). Fixed here, after any
# environment the owner may have added, so it is not a setting. The name is
# `moav-awg`'s alias on DappNode's network (docs/DECISIONS.md, section 12).
export WSTUNNEL_RESTRICT=moav-awg.moav.public.dappnode:51821
# The port in docker-compose.yml, on plain ws://. The package has no domain and
# no certificate; an empty DOMAIN keeps MoaV's entrypoint from looking for one.
export WSTUNNEL_LISTEN=0.0.0.0:8080
export DOMAIN=
# wstunnel logs every accepted tunnel at INFO, with the client's address and
# port. At WARN it logs rejections only (a wrong path secret, a destination
# other than the one above), so the address of a person who connects is not
# written down. Fixed here, like the rest.
export RUST_LOG=warn

# Reload without Docker (docs/DESIGN-control-plane.md, 3.3). The control plane
# writes /configs/.generation last, after every config it installs, and it
# changes only when a config does. A change to the path secret ends this service,
# cleanly: Docker's `restart: unless-stopped` starts it again, and the code below
# pins the new one. A change to another service's config is none of its business.
# wstunnel is PID 1 here, and it stops on SIGTERM as it does on `docker stop`.
GENERATION_FILE=/configs/.generation
WATCH_SECONDS=5
# Why this service last stopped itself, for the status page: `moav-admin` reads
# the `status` volume, read-only. One line, "<epoch> <reason>", fixed text with
# no key and no name in it. A failed write is ignored; it must not stop the stop.
STATUS_FILE=/var/lib/moav-status/moav-wstunnel.restart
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
        if [ "$(config_sum "$SOURCE_SECRET")" != "$START_SUM" ]; then
            log "the path secret changed; stopping so that Docker starts this service again on the new one"
            note_restart "the path secret changed"
            kill -TERM 1
            return 0
        fi
        START_GENERATION="$now"
    done
}

# The gate: nothing starts until the control plane has rendered the path secret
# and the generation file that says the set is whole. With AmneziaWG or wstunnel
# switched off the secret is removed, and the service idles; it does not exit.
ready() { [ -s "$SOURCE_SECRET" ] && [ -s "$GENERATION_FILE" ]; }
if ! ready; then
    log "no path secret at ${SOURCE_SECRET}, or no generation file: the control plane has not rendered them, or this protocol is off"
    log "idling; nothing listens on 8080 until it does"
    # PID 1 ignores SIGTERM without a handler, and `docker stop` would wait out
    # its timeout. Sleep in the background so the trap runs at once.
    trap 'exit 0' TERM INT
    while ! ready; do
        sleep "$POLL_SECONDS" &
        wait "$!" || true
    done
    trap - TERM INT
    log "path secret found"
fi
# What it is read in, taken before it is read: a change after this point is seen
# by the watcher, and a change before it is in what is read.
START_GENERATION="$(generation_now)"
START_SUM="$(config_sum "$SOURCE_SECRET")"

# Without a secret MoaV's entrypoint runs with an open upgrade path, so a secret
# that is not what MoaV makes (hex or similar, 16 characters or more) is a
# mistake to stop on, not to start with. It goes into a command line and a URL.
if ! head -n 1 "$SOURCE_SECRET" | grep -Eq '^[A-Za-z0-9_-]{16,128}$'; then
    log "the path secret at ${SOURCE_SECRET} is not 16 to 128 characters of A-Z a-z 0-9 _ -; not starting"
    exit 1
fi

umask 077
head -n 1 "$SOURCE_SECRET" > "$PINNED_SECRET"

# From here this is wstunnel, PID 1; the watcher is its child.
watch_generation &

exec /entrypoint.sh
