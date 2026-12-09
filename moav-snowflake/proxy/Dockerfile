# moav-snowflake proxy: Tor's snowflake-proxy with MoaV's supervisor on top.
#
# Nothing here is compiled. Three pinned inputs are assembled:
#   1. the official proxy image, by tag and digest (binary and Tor geoip files)
#   2. MoaV's entrypoint and Snowflake-only limiter, by release tag and SHA-256
#   3. the two small DappNode scripts in this directory
#
# Needs BuildKit 0.12 or newer (Docker 24+) for `ADD --checksum`.
#
# To bump: change the two versions in ../docker-compose.yml (and MOAV_VERSION in
# ../dappnode_package.json), then the checksums below. scripts/validate.py
# checks that the versions agree.

# Tag plus manifest-list digest, so amd64 and arm64 resolve to the same release.
ARG SNOWFLAKE_VERSION=v2.15.4@sha256:7d442bc13392fd3f4ab67ff7c457773ccfc4996e25f14c67081b9375c690e367

FROM thetorproject/snowflake-proxy:${SNOWFLAKE_VERSION} AS upstream

FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf

ARG MOAV_VERSION=v2.5.2

# iproute2 + nftables: the limiter. su-exec: drop the proxy to its own UID.
# The check fails the build if this tc cannot drive CAKE; the kernel modules
# (sch_cake, ifb, cls_fw, act_mirred) come from the host at run time.
RUN apk add --no-cache \
    iproute2 \
    nftables \
    su-exec \
    ca-certificates && \
    tc qdisc add cake help 2>&1 | grep -q bandwidth && \
    nft --version >/dev/null

# Same UID as MoaV. The limiter matches the proxy's packets by this number.
RUN addgroup -g 60999 snowflake && \
    adduser -D -H -u 60999 -G snowflake -s /sbin/nologin snowflake

# Static Go binary, plus the Tor-format geoip files the official image ships.
# They feed the per-country metrics, so no download is needed at start.
COPY --from=upstream /bin/proxy /bin/proxy
COPY --from=upstream /usr/share/tor/geoip /usr/share/tor/geoip6 /usr/share/tor/
# Fail the build if a future upstream drops the flag this package depends on.
RUN chmod 755 /bin/proxy && chmod 644 /usr/share/tor/geoip /usr/share/tor/geoip6 && \
    /bin/proxy -help 2>&1 | grep -q -- '-ephemeral-ports-range'

# MoaV's supervisor (limiter, privilege drop, log tee) and limiter, unmodified.
ADD --checksum=sha256:d40a47cfc8b09c99c66202ee73eb60083cd2dad1d196db81d8cd7e25986ae62e \
    --chmod=755 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/scripts/snowflake-entrypoint.sh \
    /entrypoint.sh
ADD --checksum=sha256:3e5c86c405a96441e98daef901ceff3e9b52d3da31fbf2b0b66de071b3886edf \
    --chmod=755 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/scripts/snowflake-shaper.sh \
    /usr/local/bin/snowflake-shaper

COPY --chmod=755 dappnode-entrypoint.sh /dappnode-entrypoint.sh
COPY --chmod=755 proxy-shim.sh /usr/local/bin/snowflake-proxy-dappnode

# The published UDP block. Must equal the ports listed in docker-compose.yml.
# Kept out of the compose environment so it is not offered as a setting: a
# package cannot learn a remapped host port, so host port == container port.
ENV SNOWFLAKE_PORT_MIN=28000 \
    SNOWFLAKE_PORT_MAX=28063 \
    GODEBUG=multipathtcp=0

# Native metrics, scraped by DMS at /internal/metrics. Not host-mapped.
EXPOSE 9998

# Starts as root on purpose: the supervisor installs the limiter, then runs the
# proxy as uid 60999 with no capabilities.
ENTRYPOINT ["/dappnode-entrypoint.sh"]
