#!/bin/sh
# Runs MoaV's Xray exporter, as `nobody`.
#
# The exporter is a child and not PID 1: PID 1 ignores SIGTERM without a
# handler, Python installs none, and `docker stop` would wait out its timeout.
# When the exporter exits, the container exits, so Docker restarts it and the
# failure shows in the package's state instead of as a silent empty target.
set -eu

log() { echo "[moav-exporters] $*"; }

python -u /app/xray/main.py &
XRAY_PID=$!

stop() {
    kill "$XRAY_PID" 2>/dev/null || true
    wait "$XRAY_PID" 2>/dev/null || true
}

trap 'stop; exit 0' TERM INT

log "Xray exporter on :9103 (pid ${XRAY_PID})"

while kill -0 "$XRAY_PID" 2>/dev/null; do
    sleep 5 &
    wait "$!" || true
done

log "the exporter exited; stopping so that it is restarted"
stop
exit 1
