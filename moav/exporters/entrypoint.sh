#!/bin/sh
# Runs MoaV's Xray and AmneziaWG exporters, as `nobody`.
#
# The exporters are children and not PID 1: PID 1 ignores SIGTERM without a
# handler, Python installs none, and `docker stop` would wait out its timeout.
# When an exporter exits, the container exits, so Docker restarts it and the
# failure shows in the package's state instead of as a silent empty target.
set -eu

# The `awgmetrics` volume, read-only, on the directory where MoaV's AmneziaWG
# exporter looks for the peer names. The `moav-awg` container writes two files to
# it: the interface state, and the names and public keys of the peers.
AWG_DIR=/etc/amneziawg
AWG_STATE="$AWG_DIR/awg-show.txt"
AWG_NAMES="$AWG_DIR/awg0.conf"

log() { echo "[moav-exporters] $*"; }

names_sum() { cksum "$AWG_NAMES" 2>/dev/null || echo none; }

# MoaV's AmneziaWG exporter reads the peer names once, when it starts. The sum
# is taken first: a change that lands while the exporter starts is then seen by
# the loop below, and costs one more restart.
start_awg() {
    NAMES_SUM="$(names_sum)"
    AWG_STATE_FILE="$AWG_STATE" python -u /app/amneziawg/main.py &
    AWG_PID=$!
}

python -u /app/xray/main.py &
XRAY_PID=$!
start_awg

stop() {
    kill "$XRAY_PID" "$AWG_PID" 2>/dev/null || true
    wait "$XRAY_PID" "$AWG_PID" 2>/dev/null || true
}

trap 'stop; exit 0' TERM INT

log "Xray exporter on :9103 (pid ${XRAY_PID}), AmneziaWG exporter on :9587 (pid ${AWG_PID})"

while kill -0 "$XRAY_PID" 2>/dev/null && kill -0 "$AWG_PID" 2>/dev/null; do
    sleep 5 &
    wait "$!" || true
    # The peer list changes when `moav-awg` starts with a new config, and this is
    # how the names follow it without Docker access. The counters come from
    # the interface, not from this process, so a restart loses nothing.
    if [ "$(names_sum)" != "$NAMES_SUM" ]; then
        log "the AmneziaWG peer names changed; starting that exporter again to read them"
        kill "$AWG_PID" 2>/dev/null || true
        wait "$AWG_PID" 2>/dev/null || true
        start_awg
    fi
done

log "an exporter exited; stopping so that both are restarted"
stop
exit 1
