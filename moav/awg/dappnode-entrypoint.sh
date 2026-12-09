#!/bin/sh
# DappNode layer over MoaV's AmneziaWG entrypoint.
#
# MoaV renders the AmneziaWG config on the host and bind-mounts it. DappNode
# has no bind mounts, so the config arrives on the shared `configs` volume,
# written by the package-side control plane. That control plane does not exist
# yet (see ../CONTROL_PLANE.md). This script does the things that do not depend
# on it, then runs MoaV's unmodified entrypoint:
#
#   1. pins egress isolation on
#   2. publishes the interface state for the exporter, without the keys, the
#      obfuscation parameters or the client addresses
#   3. idles until a config exists, instead of exiting and restart-looping
#   4. empties /tmp, where the previous run left a copy of the private key
#   5. pins the listen port to the one the package publishes
#   6. stops MoaV's entrypoint at once on `docker stop`
set -eu

# What the control plane renders, on the read-only `configs` volume.
SOURCE_CONFIG=/configs/amneziawg/awg0.conf
# The fixed path MoaV's entrypoint reads, and the interface it creates (the
# Dockerfile fails the build if either moves). /etc/amneziawg is this
# container's own directory and holds the copy written below.
PINNED_CONFIG=/etc/amneziawg/awg0.conf
INTERFACE=awg0
# The port in docker-compose.yml. A package cannot learn a remapped host port,
# and the client configs carry this one.
LISTEN_PORT=51821
# The `awgmetrics` volume. The exporter, in the `moav-exporters` container, reads it.
PUBLISH_DIR=/var/lib/moav-awg
STATE_FILE="$PUBLISH_DIR/awg-show.txt"
NAMES_FILE="$PUBLISH_DIR/awg0.conf"
POLL_SECONDS=10
PUBLISH_SECONDS=5

log() { echo "[moav-awg] $*"; }

# Egress isolation is not a setting on DappNode (docs/DECISIONS.md, section 4).
# MoaV's library turns it off only on an explicit EGRESS_ISOLATION=off, so the
# value is fixed here, after any environment the owner may have added.
export EGRESS_ISOLATION=on

# MoaV's entrypoint writes the whole of `awg show` to METRICS_STATE_DIR, when
# that directory exists, for its exporter. That output carries the obfuscation
# parameters, every client's address and, when header protection is on, the
# header protection key in clear. So MoaV's own publishing is pointed at
# nothing, and publish_state below writes what the exporter uses and no more.
export METRICS_STATE_DIR=/nonexistent

# `awg show` needs this container's network namespace, so it is read here and
# handed over as a file, as MoaV does. Kept: the interface name and public key,
# the listen port, and per peer the public key, the allowed addresses, the last
# handshake and the transfer counters. Dropped: everything else. With the
# endpoint gone the exporter reports every peer's country as "XX", which it
# does anyway while the package ships no GeoIP database.
#
# MoaV's exporter keeps its last reading when the file is missing or empty. So
# when the interface is down the file says so in a line the exporter's parser
# skips, and the peer series end instead of going stale.
#
# Written to a temporary name and renamed, so a read never sees half a file.
publish_state() {
    if awg show "$INTERFACE" 2>/dev/null | awk '
            /^interface: / || /^peer: / || /^$/ ||
            /^  (public key|listening port|allowed ips|latest handshake|transfer): /
        ' > "$STATE_FILE.tmp" && [ -s "$STATE_FILE.tmp" ]; then
        :
    else
        echo "# ${INTERFACE} is not up" > "$STATE_FILE.tmp"
    fi
    mv -f "$STATE_FILE.tmp" "$STATE_FILE"
}

# MoaV's exporter takes the peer names from the config: the `# <name>` line
# above each peer's PublicKey. The config holds the server's private key and
# stays in this container, so the exporter gets a copy with those two lines per
# peer and nothing else. A name is passed on only if it is safe as a Prometheus
# label value; the exporter does not escape it.
publish_names() {
    awk '
        /^[[:space:]]*\[/ {
            peer = (tolower($0) ~ /^[[:space:]]*\[peer\]/)
            if (peer) print "[Peer]"
            next
        }
        !peer { next }
        { sub(/^[[:space:]]+/, ""); sub(/[[:space:]]+$/, "") }
        /^# [A-Za-z0-9._@-]+$/ { print; next }
        tolower($0) ~ /^publickey[[:space:]]*=/ { print }
    ' "$1" > "$NAMES_FILE.tmp" && mv -f "$NAMES_FILE.tmp" "$NAMES_FILE"
}

# The exporter must not read the previous run's numbers. If the volume cannot
# be written it would report those, or nothing, for good: do not start. The
# names are left as they are until the config has been read again.
rm -f "$STATE_FILE.tmp" "$NAMES_FILE.tmp"
publish_state

# Runs for as long as the container does, idle or not, so that the exporter
# sees the interface come up and go away. A failed write is retried on the next
# round; it must not take the tunnel down with it.
(
    while true; do
        sleep "$PUBLISH_SECONDS"
        publish_state || true
    done
) &

# STUB(control-plane): start-up gate only.
# TODO(control-plane): nothing here reacts to a config that changes after
# start. MoaV's entrypoint loads the config once, so a new peer needs a
# container restart until the reload interface in ../CONTROL_PLANE.md is
# decided and built (`awg syncconf` would do it without dropping tunnels).
# Protocol toggles are the same gap: with no config this container idles; it
# cannot be told to idle while a config is present.
if [ ! -s "$SOURCE_CONFIG" ]; then
    log "no config at ${SOURCE_CONFIG}: the control plane has not rendered one"
    log "idling; nothing listens on ${LISTEN_PORT}/udp until it does"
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

# DappNode rejects the `sysctls` compose key, and /proc/sys is read-only in a
# container even with NET_ADMIN. A new network namespace takes ip_forward from
# the host, and a Docker host has it at 1 (docs/RESEARCH-ANSWERS.md, Q10). If
# it is not, clients connect and nothing is relayed, so say so.
if [ "$(cat /proc/sys/net/ipv4/ip_forward 2>/dev/null || echo 0)" != 1 ]; then
    log "WARNING: net.ipv4.ip_forward is not 1 in this container, and it cannot be set from here"
    log "WARNING: clients will connect, and none of their traffic will be forwarded"
fi

# MoaV runs this container read-only with a tmpfs on /tmp, so /tmp is empty at
# every start. DappNode accepts neither compose key, and a restart keeps the
# container's own filesystem. MoaV's entrypoint writes a copy of the config,
# private key included, to a new temporary file at every start, and removes it
# only when it is stopped cleanly. /tmp holds nothing else; if it cannot be
# emptied, do not start.
find /tmp -mindepth 1 -delete

# MoaV's entrypoint is given a copy with the listen port set as above, whatever
# the rendered config says about it: without a ListenPort the daemon picks a
# port at random, and with another one nothing is published where it listens.
# `configs` is read-only here and is left alone. The copy holds the private
# key, hence the umask; a copy left by the previous run is replaced or removed.
if ! (
    umask 077
    awk -v port="$LISTEN_PORT" '
        /^[[:space:]]*\[/ {
            interface = (tolower($0) ~ /^[[:space:]]*\[interface\]/)
            print
            if (interface) print "ListenPort = " port
            next
        }
        interface && tolower($0) ~ /^[[:space:]]*listenport[[:space:]]*=/ { next }
        { print }
    ' "$SOURCE_CONFIG" > "$PINNED_CONFIG"
) || ! publish_names "$SOURCE_CONFIG"; then
    rm -f "$PINNED_CONFIG"
    log "could not read ${SOURCE_CONFIG}; not starting"
    exit 1
fi

# MoaV's entrypoint ends in a loop that sleeps in the foreground. A shell
# handles a signal only once the command it waits for has returned, so as
# PID 1 it would sit out `docker stop` until it was killed. It runs as a child
# here: on a stop it is told to shut down, its sleep is ended so that it does,
# and the exporter is told the interface is gone.
/entrypoint.sh &
MOAV_PID=$!

stop() {
    trap - TERM INT
    kill -TERM "$MOAV_PID" 2>/dev/null || true
    pkill -TERM -P "$MOAV_PID" sleep 2>/dev/null || true
    wait "$MOAV_PID" 2>/dev/null || true
    publish_state || true
    exit 0
}
trap stop TERM INT

# Returns when MoaV's entrypoint exits, or, with a status above 128, when a
# signal arrives; the trap then runs and does not return.
STATUS=0
wait "$MOAV_PID" || STATUS=$?
if kill -0 "$MOAV_PID" 2>/dev/null; then
    stop
fi
trap - TERM INT

# MoaV's entrypoint gave up by itself. Leave with its status, so that Docker
# starts the container again and the failure shows in the package's state.
publish_state || true
log "MoaV's entrypoint exited with status ${STATUS}; stopping so that it is restarted"
[ "$STATUS" != 0 ] || STATUS=1
exit "$STATUS"
