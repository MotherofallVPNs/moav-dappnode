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

# --- Ryve claim link -------------------------------------------------------
# Psiphon's Ryve app manages a station once it has claimed it with a deep link.
# MoaV prints that link at start (scripts/conduit-entrypoint.sh, show_ryve_link);
# this does the same, and also hands it to the node's admin through DAPPMANAGER.
#
# THE LINK IS THE STATION'S PRIVATE KEY, base64url-wrapped. It is for the
# operator only. It goes to the two places only the node admin can read: this
# container's log and the package's page in the admin UI (`data-send`). It is
# never put in an environment variable, a metric, a label or a file. The one
# file this writes is the QR image the CLI makes, kept 0600 next to the key it
# encodes. A user is given a Personal Pairing link made inside Ryve instead.
STATION_NAME="MoaV Conduit on DappNode"
KEY_FILE=/data/conduit_key.json
CLAIM_PNG=/data/ryve-claim-qr.png
DATA_SEND_URL=http://my.dappnode/data-send
KEY_WAIT_SECONDS=60
SEND_ATTEMPTS=6
SEND_PAUSE=10
HOW_TO="Claim this station in the Ryve app with ryve-claim-link (open it on your phone, or scan the QR in this package's Logs tab), then share Personal Pairing links from Ryve. Never share the claim link itself. How-to: https://moav.sh/docs/protocols/#psiphon-conduit"

# busybox wget has no encoder. Every character a link or the line above can
# hold that is not safe in a query string is listed.
percent_encode() {
    printf '%s' "$1" | sed \
        -e 's/%/%25/g' -e 's/ /%20/g' -e 's/(/%28/g' -e 's/)/%29/g' \
        -e 's/:/%3A/g' -e 's#/#%2F#g' -e 's/?/%3F/g' -e 's/=/%3D/g' \
        -e 's/,/%2C/g' -e 's/&/%26/g' -e 's/+/%2B/g' -e 's/#/%23/g' \
        -e 's/;/%3B/g' -e "s/'/%27/g"
}

# DAPPMANAGER may not be listening yet at a package's first start, so a failed
# call is retried. Neither the value nor wget's output is logged.
data_send() {
    key=$1
    value=$2
    attempt=1
    while [ "$attempt" -le "$SEND_ATTEMPTS" ]; do
        if wget -q -T 10 -O /dev/null --post-data '' \
                "${DATA_SEND_URL}?key=${key}&data=$(percent_encode "$value")" 2>/dev/null; then
            log "put '${key}' on the package page"
            return 0
        fi
        attempt=$((attempt + 1))
        [ "$attempt" -le "$SEND_ATTEMPTS" ] && sleep "$SEND_PAUSE"
    done
    log "WARNING: could not put '${key}' on the package page (DAPPMANAGER did not take it); the Logs tab has the link"
    return 1
}

# Runs in the background: the relay must not wait for any of it.
publish_claim_link() {
    # Conduit makes the key on the very first start; wait for it.
    PRIVATE_KEY=""
    waited=0
    while [ "$waited" -lt "$KEY_WAIT_SECONDS" ]; do
        if [ -s "$KEY_FILE" ]; then
            # `|| true`: grep exits 1 on no match, and an unfinished file is retried.
            PRIVATE_KEY=$(grep -o '"privateKeyBase64"[[:space:]]*:[[:space:]]*"[^"]*"' "$KEY_FILE" \
                | sed 's/.*:.*"\([^"]*\)".*/\1/' || true)
            [ -n "$PRIVATE_KEY" ] && break
        fi
        sleep 1
        waited=$((waited + 1))
    done
    if [ -z "$PRIVATE_KEY" ]; then
        log "WARNING: no station key in ${KEY_FILE} after ${KEY_WAIT_SECONDS}s; no Ryve claim link"
        return 0
    fi
    # The value goes into a JSON string: only base64 characters are accepted.
    case "$PRIVATE_KEY" in
        *[!A-Za-z0-9+/=_-]*)
            log "WARNING: the station key is not base64; no Ryve claim link"
            return 0 ;;
    esac

    payload="{\"version\":1,\"data\":{\"key\":\"${PRIVATE_KEY}\",\"name\":\"${STATION_NAME}\"}}"
    PRIVATE_KEY=""
    encoded=$(printf '%s' "$payload" | base64 | tr -d '\n' | tr '+/' '-_')
    payload=""
    link="network.ryve.app://(app)/conduits?claim=${encoded}"
    encoded=""

    # The CLI's QR (and the PNG next to the key) is the same link as an image. It
    # asks first, on stdin, whether to reveal the private key; that prompt is
    # dropped. Collected first and printed in one write, so the relay's own
    # lines do not cut the picture.
    qr=""
    if qr=$(printf 'y\n' | /usr/local/bin/conduit ryve-claim -d /data -n "$STATION_NAME" 2>&1); then
        # The prompt has no newline, so "Station Name" follows it on the same line.
        qr=$(printf '%s\n' "$qr" | sed 's/^This command will reveal.*(y\/n) *//' | grep -vi 'private key')
    else
        qr=""
    fi
    chmod 600 "$CLAIM_PNG" 2>/dev/null || true

    banner=$(
        echo ""
        echo "[moav-conduit] =============================================================="
        echo "[moav-conduit]   RYVE CLAIM LINK: for the operator only."
        echo "[moav-conduit]   It holds this station's PRIVATE KEY. Never share it."
        echo "[moav-conduit]   To give someone access, make a Personal Pairing link in Ryve."
        echo "[moav-conduit]   Open the link on your phone (Ryve installed) or scan the QR."
        echo "[moav-conduit]   It is also on this package's page as 'ryve-claim-link'."
        echo "[moav-conduit] =============================================================="
        echo "$link"
        if [ -n "$qr" ]; then
            printf '%s\n' "$qr"
        else
            echo "[moav-conduit] (no QR: the Conduit CLI could not make one; the link above is enough)"
        fi
        echo "[moav-conduit] =============================================================="
    )
    printf '%s\n\n' "$banner"

    data_send ryve-claim-link "$link" || true
    data_send ryve-how-to "$HOW_TO" || true
}

( set +e; umask 077; publish_claim_link ) &

log "relay up to ${CLIENTS} clients, ${BANDWIDTH} Mbit/s, metrics on :9090"
exec /usr/local/bin/conduit start \
    -d /data \
    -b "$BANDWIDTH" \
    -m "$CLIENTS" \
    --metrics-addr :9090 \
    -v
