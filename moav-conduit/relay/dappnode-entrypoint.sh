#!/bin/sh
# DappNode layer over the Conduit CLI: validate the two operator settings, then
# start the relay in the foreground (exec, so signals reach it).
set -eu

DEFAULT_BANDWIDTH=40
DEFAULT_CLIENTS=50
MAX_CLIENTS=1000

log() { echo "[moav-conduit] $*"; }

BANDWIDTH="${CONDUIT_BANDWIDTH:-$DEFAULT_BANDWIDTH}"
# A whole number of Mbit/s, or one decimal; -1 means unlimited upstream, which
# this package does not offer.
case "$BANDWIDTH" in
    ''|*[!0-9.]*|.*|*.|*.*.*|0|0.0|0.00)
        log "WARNING: CONDUIT_BANDWIDTH='${BANDWIDTH}' is not a positive number of Mbit/s; using ${DEFAULT_BANDWIDTH}"
        BANDWIDTH=$DEFAULT_BANDWIDTH ;;
esac

CLIENTS="${CONDUIT_MAX_COMMON_CLIENTS:-$DEFAULT_CLIENTS}"
case "$CLIENTS" in
    ''|*[!0-9]*|0*)
        log "WARNING: CONDUIT_MAX_COMMON_CLIENTS='${CLIENTS}' is not a whole number from 1 to ${MAX_CLIENTS}; using ${DEFAULT_CLIENTS}"
        CLIENTS=$DEFAULT_CLIENTS ;;
esac
# Length first, so an absurdly long number cannot overflow the comparison.
if [ "${#CLIENTS}" -gt 4 ] || [ "$CLIENTS" -gt "$MAX_CLIENTS" ]; then
    log "WARNING: CONDUIT_MAX_COMMON_CLIENTS=${CLIENTS} is over ${MAX_CLIENTS}; using ${MAX_CLIENTS}"
    CLIENTS=$MAX_CLIENTS
fi

log "relay up to ${CLIENTS} clients, ${BANDWIDTH} Mbit/s, metrics on :9090"
exec /usr/local/bin/conduit start \
    -d /data \
    -b "$BANDWIDTH" \
    -m "$CLIENTS" \
    --metrics-addr :9090 \
    -v
