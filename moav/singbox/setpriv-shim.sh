#!/bin/sh
# Stands in for util-linux setpriv, for one caller: the last line of MoaV's
# sing-box entrypoint,
#
#   exec setpriv --reuid=moav --regid=moav --init-groups \
#       --inh-caps=+net_admin,+net_bind_service \
#       --ambient-caps=+net_admin,+net_bind_service \
#       sing-box run -c "$RUNTIME_CONFIG"
#
# MoaV starts that entrypoint as root and drops to `moav` there. On DappNode the
# container already runs as `moav` (uid 2000) with every capability dropped, so
# there is nothing to drop and nothing to raise, and the real setpriv would fail
# on --init-groups. This shim skips the options and runs the command.
#
# The Dockerfile fails the build if MoaV's entrypoint stops matching the call
# above.
set -eu

if [ "$(id -u)" = 0 ]; then
    echo "[moav] setpriv shim: refusing to run as root; this image must run as uid 2000" >&2
    exit 1
fi

while [ "$#" -gt 0 ]; do
    case "$1" in
        --*) shift ;;
        *) break ;;
    esac
done

if [ "$#" -eq 0 ]; then
    echo "[moav] setpriv shim: no command given" >&2
    exit 1
fi

exec "$@"
