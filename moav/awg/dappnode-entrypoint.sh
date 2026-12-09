#!/bin/sh
# DappNode layer over MoaV's AmneziaWG entrypoint.
#
# MoaV renders the AmneziaWG config on the host and bind-mounts it. DappNode
# has no bind mounts, so the config arrives on the shared `configs` volume,
# written by the package's control plane (`moav-admin`, see
# ../CONTROL_PLANE.md). This script gates on that config, applies a change to it
# with `awg syncconf`, and does the rest, then runs MoaV's unmodified entrypoint:
#
#   1. pins egress isolation on
#   2. publishes the interface state for the exporter, without the keys, the
#      obfuscation parameters or the client addresses
#   3. idles until a config exists, instead of exiting and restart-looping
#   4. empties /tmp, where the previous run left a copy of the private key
#   5. pins the listen port to the one the package publishes
#   6. stops MoaV's entrypoint at once on `docker stop`
#   7. applies a changed peer list to the running interface with `awg syncconf`,
#      without dropping a tunnel (docs/DESIGN-control-plane.md, 3.3), and
#      applies it again if the interface was recreated under MoaV's monitor
#   8. publishes, for the admin status page, whether ip_forward is 1 and why
#      this service last stopped itself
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
# For the status page. `ip-forward` is this container's net.ipv4.ip_forward (it
# is per network namespace, so the admin service cannot read it for us), and
# `restart-reason` is "<epoch> <reason>" of the last time this service stopped
# itself. Fixed text: no key, no name. The exporter reads neither.
IP_FORWARD_FILE="$PUBLISH_DIR/ip-forward"
RESTART_FILE="$PUBLISH_DIR/restart-reason"
POLL_SECONDS=10
PUBLISH_SECONDS=5
# The control plane writes this last, after every config it installs, and it
# changes only when a config does.
GENERATION_FILE=/configs/.generation
WATCH_SECONDS=5

log() { echo "[moav-awg] $*"; }

# A failed write is ignored; it must not stop the stop.
note_restart() {
    { printf '%s %s\n' "$(date +%s)" "$1" > "$RESTART_FILE.tmp" && mv -f "$RESTART_FILE.tmp" "$RESTART_FILE"; } 2>/dev/null || true
}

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
    if cat /proc/sys/net/ipv4/ip_forward > "$IP_FORWARD_FILE.tmp" 2>/dev/null; then
        mv -f "$IP_FORWARD_FILE.tmp" "$IP_FORWARD_FILE"
    fi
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
rm -f "$STATE_FILE.tmp" "$NAMES_FILE.tmp" "$IP_FORWARD_FILE.tmp" "$RESTART_FILE.tmp"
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

# The gate: nothing starts until the control plane has rendered the config and
# the generation file that says the set is whole. With AmneziaWG switched off
# the config is removed, and the service idles; it does not exit.
ready() { [ -s "$SOURCE_CONFIG" ] && [ -s "$GENERATION_FILE" ]; }
if ! ready; then
    log "no config at ${SOURCE_CONFIG}, or no generation file: the control plane has not rendered them, or this protocol is off"
    log "idling; nothing listens on ${LISTEN_PORT}/udp until it does"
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
START_GENERATION="$(cat "$GENERATION_FILE" 2>/dev/null || true)"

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
# `pin_config <destination>` is also what the watcher below runs on a change.
pin_config() (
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
    ' "$SOURCE_CONFIG" > "$1"
)
if ! pin_config "$PINNED_CONFIG" || ! publish_names "$SOURCE_CONFIG"; then
    rm -f "$PINNED_CONFIG"
    log "could not read ${SOURCE_CONFIG}; not starting"
    exit 1
fi

# The same strip MoaV's entrypoint applies before `awg setconf`: the lines that
# only `ip` and the shell script act on (Address, DNS, MTU, PostUp, PostDown)
# are not for `awg`. `awg-quick strip` is not in this image.
strip_config() {
    awk '
        /^[[:space:]]*\[Interface\]/ {section="i"; print; next}
        /^[[:space:]]*\[Peer\]/      {section="p"; print; next}
        /^[[:space:]]*$/             {print; next}
        /^[[:space:]]*#/             {print; next}
        section=="i" && /^[[:space:]]*(Address|DNS|MTU|PostUp|PostDown|SaveConfig)[[:space:]]*=/ {next}
        {print}
    ' "$1"
}

# Everything outside the [Peer] sections: the interface's own settings, which
# `awg syncconf` does not carry into the running interface (the address and the
# MTU are set by `ip`, once, at start).
interface_part() {
    awk '
        /^[[:space:]]*\[/ { peer = (tolower($0) ~ /^[[:space:]]*\[peer\]/) }
        !peer { print }
    ' "$1"
}

# MoaV's monitor recreates the interface if amneziawg-go dies, and loads the
# peer list it read at its own start: peers added since are missing until this
# puts them back. The check is the public keys on the interface against those in
# the pinned config, which this loop keeps current, so it never undoes a change
# of its own. An interface that is not there, or does not answer, is left to
# MoaV's monitor and looked at again.
peers_in_config() {
    awk 'tolower($0) ~ /^[[:space:]]*publickey[[:space:]]*=/ { sub(/^[^=]*=[[:space:]]*/, ""); sub(/[[:space:]]+$/, ""); print }' "$1" | sort
}
REPIN_FAILED=""
repin_peers() {
    [ -s "$PINNED_CONFIG" ] || return 0
    # Only once MoaV's entrypoint (or its monitor) has brought the interface up.
    ip link show "$INTERFACE" 2>/dev/null | grep -Eq '[<,]UP[,>]' || return 0
    have="$(awg show "$INTERFACE" peers 2>/dev/null)" || return 0
    have="$(printf '%s\n' "$have" | sed '/^$/d' | sort)"
    want="$(peers_in_config "$PINNED_CONFIG")"
    [ "$have" != "$want" ] || { REPIN_FAILED=""; return 0; }
    stripped="$PINNED_CONFIG.stripped"
    if (umask 077; strip_config "$PINNED_CONFIG" > "$stripped") && awg syncconf "$INTERFACE" "$stripped"; then
        log "the peers on the running interface were not the config's (the interface was recreated); applied the config"
        REPIN_FAILED=""
    elif [ -z "$REPIN_FAILED" ]; then
        REPIN_FAILED=1
        log "the peers on the running interface are not the config's, and applying it failed; trying again"
    fi
    rm -f "$stripped"
}

# A peer added or removed in the config reaches the running interface here,
# and no tunnel drops: `awg syncconf` makes the interface's peers match the
# file's and leaves the rest alone. A change to anything else in the interface
# (it is made once and kept, so it should not happen) or no config at all (the
# protocol was switched off) ends the container, which Docker starts again.
watch_generation() {
    while true; do
        sleep "$WATCH_SECONDS"
        repin_peers
        now="$(cat "$GENERATION_FILE" 2>/dev/null || true)"
        [ -n "$now" ] && [ "$now" != "$START_GENERATION" ] || continue
        START_GENERATION="$now"
        if [ ! -s "$SOURCE_CONFIG" ]; then
            log "the config was removed; stopping so that Docker starts this service again, idle"
            note_restart "the config was removed (the protocol was switched off)"
            kill -TERM 1
            return 0
        fi
        candidate="$PINNED_CONFIG.new"
        if ! pin_config "$candidate"; then
            rm -f "$candidate"
            log "could not read ${SOURCE_CONFIG}; stopping so that Docker starts this service again"
            note_restart "the config could not be read"
            kill -TERM 1
            return 0
        fi
        if [ "$(interface_part "$candidate")" != "$(interface_part "$PINNED_CONFIG")" ]; then
            rm -f "$candidate"
            log "the interface section changed, which a running interface cannot take; stopping so that Docker starts this service again"
            note_restart "the interface section of the config changed"
            kill -TERM 1
            return 0
        fi
        stripped="$PINNED_CONFIG.stripped"
        if (umask 077; strip_config "$candidate" > "$stripped") && awg syncconf "$INTERFACE" "$stripped"; then
            mv -f "$candidate" "$PINNED_CONFIG"
            publish_names "$SOURCE_CONFIG" || true
            log "the peers were updated on the running interface"
        else
            rm -f "$candidate"
            log "awg syncconf failed; stopping so that Docker starts this service again"
            note_restart "awg syncconf failed"
            rm -f "$stripped"
            kill -TERM 1
            return 0
        fi
        rm -f "$stripped"
    done
}

# MoaV's entrypoint ends in a loop that sleeps in the foreground. A shell
# handles a signal only once the command it waits for has returned, so as
# PID 1 it would sit out `docker stop` until it was killed. It runs as a child
# here: on a stop it is told to shut down, its sleep is ended so that it does,
# and the exporter is told the interface is gone.
/entrypoint.sh &
MOAV_PID=$!
watch_generation &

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
note_restart "MoaV's entrypoint exited with status ${STATUS}"
exit "$STATUS"
