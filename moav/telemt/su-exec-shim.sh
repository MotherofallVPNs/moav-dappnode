#!/bin/sh
# Stands in for su-exec, for one caller: the last line of MoaV's telemt
# entrypoint,
#
#   exec su-exec moav telemt "$CONFIG_FILE"
#
# MoaV starts that entrypoint as root and drops to `moav` there. On DappNode the
# container already runs as `moav` (uid 2000), so there is nothing to drop, and
# the real su-exec would fail: it needs CAP_SETUID and CAP_SETGID. This shim
# skips the user and runs the command.
#
# The Dockerfile fails the build if MoaV's entrypoint stops matching the call
# above.
set -eu

if [ "$(id -u)" = 0 ]; then
    echo "[moav] su-exec shim: refusing to run as root; this image must run as uid 2000" >&2
    exit 1
fi

if [ "$#" -lt 2 ]; then
    echo "[moav] su-exec shim: usage: su-exec <user> <command> [args]" >&2
    exit 1
fi
shift

exec "$@"
