#!/bin/sh
# DappNode layer over MoaV's Snowflake entrypoint.
#
# MoaV runs the proxy with host networking. DappNode does not allow that, so the
# proxy sits behind Docker's bridge and can only be reached on the UDP ports the
# package publishes. This script does the two things that follow from it, then
# hands over to MoaV's unmodified entrypoint:
#
#   1. keeps the client limit within what the published port block can carry
#   2. points the supervisor at a shim that adds -ephemeral-ports-range
set -eu

PORT_MIN="${SNOWFLAKE_PORT_MIN:?set in the image}"
PORT_MAX="${SNOWFLAKE_PORT_MAX:?set in the image}"
DEFAULT_CAPACITY=20

log() { echo "[moav-snowflake] $*"; }

# Upstream asks for a range at least twice as wide as the client limit.
MAX_CAPACITY=$(( (PORT_MAX - PORT_MIN + 1) / 2 ))

CAPACITY="${SNOWFLAKE_CAPACITY:-$DEFAULT_CAPACITY}"
case "$CAPACITY" in
    ''|*[!0-9]*|0*)
        log "WARNING: SNOWFLAKE_CAPACITY='${CAPACITY}' is not a whole number from 1 to ${MAX_CAPACITY}; using ${DEFAULT_CAPACITY}"
        CAPACITY=$DEFAULT_CAPACITY ;;
esac
# Length first, so an absurdly long number cannot overflow the comparison.
if [ "${#CAPACITY}" -gt 4 ] || [ "$CAPACITY" -gt "$MAX_CAPACITY" ]; then
    log "WARNING: SNOWFLAKE_CAPACITY=${CAPACITY} is more than ${PORT_MIN}-${PORT_MAX}/udp can carry; using ${MAX_CAPACITY}"
    CAPACITY=$MAX_CAPACITY
fi

log "UDP ports ${PORT_MIN}-${PORT_MAX}, up to ${CAPACITY} clients"

export SNOWFLAKE_CAPACITY="$CAPACITY"
export SNOWFLAKE_PROXY_BIN=/usr/local/bin/snowflake-proxy-dappnode
exec /entrypoint.sh
