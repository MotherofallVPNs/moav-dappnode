#!/bin/sh
# Runs MoaV's sing-box and Xray exporters side by side, as `nobody`.
#
# If either one exits, the container exits, so Docker restarts both and the
# failure shows in the package's state instead of as one silent empty target.
set -eu

log() { echo "[moav-exporters] $*"; }

python -u /app/singbox/main.py &
SINGBOX_PID=$!
python -u /app/xray/main.py &
XRAY_PID=$!

stop() {
    kill "$SINGBOX_PID" "$XRAY_PID" 2>/dev/null || true
    wait "$SINGBOX_PID" "$XRAY_PID" 2>/dev/null || true
}

# PID 1 ignores SIGTERM without a handler.
trap 'stop; exit 0' TERM INT

log "sing-box exporter on :9102 (pid ${SINGBOX_PID}), Xray exporter on :9103 (pid ${XRAY_PID})"

while kill -0 "$SINGBOX_PID" 2>/dev/null && kill -0 "$XRAY_PID" 2>/dev/null; do
    sleep 5 &
    wait "$!" || true
done

log "an exporter exited; stopping so that both are restarted"
stop
exit 1
