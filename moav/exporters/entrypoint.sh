#!/bin/sh
# Runs MoaV's Xray and AmneziaWG exporters, as `nobody`, and keeps the GeoIP
# database they read up to date.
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
# The `geoip` volume: this container writes it, `moav-singbox` reads it. The path is
# the one MoaV's geoip.py reads by default.
GEOIP_DB=/geoip/dbip-country-lite.mmdb
# How soon the updater runs again: after a failure, and after anything else
# (it ends at once when this month's database is already there).
GEOIP_RETRY_SECONDS=900
GEOIP_RECHECK_SECONDS=3600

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

start_exporters() {
    python -u /app/xray/main.py &
    XRAY_PID=$!
    start_awg
}

stop_exporters() {
    kill "$XRAY_PID" "$AWG_PID" 2>/dev/null || true
    wait "$XRAY_PID" "$AWG_PID" 2>/dev/null || true
}

GEOIP_PID=""
stop() {
    if [ -n "$GEOIP_PID" ]; then
        kill "$GEOIP_PID" 2>/dev/null || true
        wait "$GEOIP_PID" 2>/dev/null || true
    fi
    if [ -n "${XRAY_PID:-}" ]; then
        stop_exporters
    fi
}

trap 'stop; exit 0' TERM INT

# MoaV's exporters open the database once, when they start. So with no database
# at all (the first start after an install) it is fetched before they start,
# for at most 45 seconds; anything slower, or any failure, and they start
# without it and report every country as XX until the next check finds one.
# Fail soft: nothing about the download can stop this container.
GEOIP_NEXT=0
if [ ! -s "$GEOIP_DB" ]; then
    log "no GeoIP database yet; fetching it before the exporters start"
    rc=0
    python -u /app/geoip-update.py 45 &
    GEOIP_PID=$!
    wait "$GEOIP_PID" || rc=$?
    GEOIP_PID=""
    if [ "$rc" = 1 ]; then GEOIP_NEXT=$(( $(date +%s) + GEOIP_RETRY_SECONDS )); else GEOIP_NEXT=$(( $(date +%s) + GEOIP_RECHECK_SECONDS )); fi
fi

start_exporters

log "Xray exporter on :9103 (pid ${XRAY_PID}), AmneziaWG exporter on :9587 (pid ${AWG_PID})"

# The updater runs in the background so that the loop keeps watching the
# exporters and `docker stop` is not held up by a slow download.
geoip_step() {
    if [ -n "$GEOIP_PID" ]; then
        kill -0 "$GEOIP_PID" 2>/dev/null && return 0
        rc=0
        wait "$GEOIP_PID" || rc=$?
        GEOIP_PID=""
        case "$rc" in
            10)
                # They open the database once, so they start again to use the
                # new one. Their counters come from the volumes and the access
                # log, not from these processes, apart from the country totals.
                log "a new GeoIP database is in place; starting the exporters again to load it"
                stop_exporters
                start_exporters
                ;;
            1) GEOIP_NEXT=$(( $(date +%s) + GEOIP_RETRY_SECONDS )) ;;
        esac
        return 0
    fi
    if [ "$(date +%s)" -ge "$GEOIP_NEXT" ]; then
        GEOIP_NEXT=$(( $(date +%s) + GEOIP_RECHECK_SECONDS ))
        python -u /app/geoip-update.py &
        GEOIP_PID=$!
    fi
}

while kill -0 "$XRAY_PID" 2>/dev/null && kill -0 "$AWG_PID" 2>/dev/null; do
    sleep 5 &
    wait "$!" || true
    geoip_step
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
