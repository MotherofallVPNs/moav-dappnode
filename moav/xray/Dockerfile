# moav xray: Xray-core (VLESS + XHTTP + Reality) under MoaV's entrypoint.
#
# Nothing here is compiled. Pinned inputs:
#   1. the official Xray-core release zip, by tag and SHA-256 per architecture
#   2. MoaV's Xray entrypoint and egress-isolation library, by release tag and
#      SHA-256
#   3. the small DappNode script in this directory
#
# The stats API listens on 127.0.0.1 of this container only. MoaV's entrypoint
# reads it there and publishes snapshots on the `metrics` volume, where the
# exporter picks them up. See ../README.md, "Metrics".
#
# MoaV's image compiles Xray from source when the release download fails. That
# fallback is left out: an unpinned build is not what this package ships.
#
# The container runs as uid 2000 and holds no capabilities, as in MoaV.
#
# Needs BuildKit 0.12 or newer (Docker 24+) for `ADD --checksum`.
#
# To bump: change the versions in ../docker-compose.yml and
# ../dappnode_package.json, then the checksums below. scripts/validate.py checks
# that the versions agree.

ARG XRAY_VERSION=v26.11.9

# One stage per architecture, because each zip has its own checksum.
FROM scratch AS fetch-amd64
ARG XRAY_VERSION
ADD --checksum=sha256:b651f7e1d9966ee2c1b1ee1bf8b52c72771824d3065dce96bbc8bcc19ed95f82 \
    https://github.com/XTLS/Xray-core/releases/download/${XRAY_VERSION}/Xray-linux-64.zip \
    /xray.zip

FROM scratch AS fetch-arm64
ARG XRAY_VERSION
ADD --checksum=sha256:64ed6858982a7f5eb85d88b811089063bd4f17561f4c8f44e0f1dc8e6f6430be \
    https://github.com/XTLS/Xray-core/releases/download/${XRAY_VERSION}/Xray-linux-arm64-v8a.zip \
    /xray.zip

FROM fetch-${TARGETARCH} AS fetch

# Same base as MoaV's Xray runtime image.
FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf

ARG MOAV_VERSION=v2.5.2

# bash: MoaV's entrypoint. jq: the egress-isolation rewrite of the config, and
# the stats API pin in dappnode-entrypoint.sh.
RUN apk add --no-cache bash ca-certificates jq tzdata

# One fixed identity for the services that share volumes.
RUN addgroup -g 2000 moav && \
    adduser -D -H -u 2000 -G moav -s /sbin/nologin moav

# Static Go binary. busybox unzip reads the zip the release ships.
RUN --mount=type=bind,from=fetch,source=/xray.zip,target=/tmp/xray.zip \
    unzip -j /tmp/xray.zip xray -d /usr/local/bin && \
    chmod 755 /usr/local/bin/xray && \
    xray version

# MoaV's entrypoint (egress isolation, stats snapshots, access-log cap) and the
# shared block list, unmodified.
ADD --checksum=sha256:24e0ac9bdf0f018a5dc521daf1f0143ce4c985bc2ae0e740e7fb6d00610223f4 \
    --chmod=755 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/scripts/xray-entrypoint.sh \
    /entrypoint.sh
ADD --checksum=sha256:5902228a0c60923edf084b54ccf0ec4b8a3a70f2b2ddbe9d099ad305e459125d \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/scripts/lib/egress-isolation.sh \
    /egress-isolation.sh

COPY --chmod=755 dappnode-entrypoint.sh /dappnode-entrypoint.sh

# MoaV's entrypoint reads /etc/xray/config.json, a fixed path, and asks the
# stats API for its counters on 127.0.0.1:10085, also fixed. `configs` is
# mounted read-only, so /etc/xray is this container's own directory:
# dappnode-entrypoint.sh writes a copy of the rendered config there with the
# stats API pinned to that address. Fail the build if either moves.
#
# A new named volume takes the ownership of the directory it is mounted on, in
# whichever container Docker creates first. So every image that mounts a shared
# volume carries the same owner on that directory: uid 2000 writes its stats
# snapshots and access log, and `configs` (read-only here) stays writable for
# the moav-admin service.
RUN grep -q '^CONFIG_FILE="/etc/xray/config.json"$' /entrypoint.sh && \
    grep -q 'xray api statsquery -s 127.0.0.1:10085 ' /entrypoint.sh && \
    mkdir -p /configs /var/lib/moav-metrics /var/lib/moav-status && \
    mkdir -m 700 /etc/xray && \
    chown 2000:2000 /configs /var/lib/moav-metrics /var/lib/moav-status /etc/xray

# Not in the compose environment, so it is not offered as a setting. Xray
# v26.11.9 already keeps MPTCP off on its listeners; MoaV sets this as well.
ENV GODEBUG=multipathtcp=0

USER 2000:2000

# Must equal the port listed in docker-compose.yml.
EXPOSE 2096/tcp

ENTRYPOINT ["/dappnode-entrypoint.sh"]
