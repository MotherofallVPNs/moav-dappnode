#!/bin/sh
# DappNode layer over MoaV's wstunnel entrypoint.
#
# MoaV runs wstunnel next to its WireGuard and keeps the HTTP-upgrade path
# secret in its `state` volume. DappNode has no bind mounts, and `state` belongs
# to the admin service, so the secret arrives on the shared `configs` volume,
# written by the package-side control plane. That control plane does not exist
# yet (see ../CONTROL_PLANE.md). This script does the things that do not depend
# on it, then hands over to MoaV's unmodified entrypoint:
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

# STUB(control-plane): start-up gate only.
# TODO(control-plane): nothing here reacts to a secret that changes after start.
# MoaV's entrypoint starts wstunnel once, so a new secret needs a container
# restart until the reload interface in ../CONTROL_PLANE.md is decided and
# built. Protocol toggles are the same gap: with no secret this container
# idles; it cannot be told to idle while one is present.
if [ ! -s "$SOURCE_SECRET" ]; then
    log "no path secret at ${SOURCE_SECRET}: the control plane has not rendered one"
    log "idling; nothing listens on 8080 until it does"
    # PID 1 ignores SIGTERM without a handler, and `docker stop` would wait out
    # its timeout. Sleep in the background so the trap runs at once.
    trap 'exit 0' TERM INT
    while [ ! -s "$SOURCE_SECRET" ]; do
        sleep "$POLL_SECONDS" &
        wait "$!" || true
    done
    trap - TERM INT
    log "path secret found"
fi

# Without a secret MoaV's entrypoint runs with an open upgrade path, so a secret
# that is not what MoaV makes (hex or similar, 16 characters or more) is a
# mistake to stop on, not to start with. It goes into a command line and a URL.
if ! head -n 1 "$SOURCE_SECRET" | grep -Eq '^[A-Za-z0-9_-]{16,128}$'; then
    log "the path secret at ${SOURCE_SECRET} is not 16 to 128 characters of A-Z a-z 0-9 _ -; not starting"
    exit 1
fi

umask 077
head -n 1 "$SOURCE_SECRET" > "$PINNED_SECRET"

exec /entrypoint.sh
