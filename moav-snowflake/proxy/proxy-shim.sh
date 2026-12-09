#!/bin/sh
# Run by MoaV's entrypoint in place of /bin/proxy (through SNOWFLAKE_PROXY_BIN),
# already as the unprivileged proxy user. Adds the one flag DappNode needs:
# client connections must use the UDP ports the package publishes.
exec /bin/proxy \
    -ephemeral-ports-range "${SNOWFLAKE_PORT_MIN}:${SNOWFLAKE_PORT_MAX}" \
    "$@"
