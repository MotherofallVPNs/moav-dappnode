# moav singbox: sing-box (Reality, Shadowsocks-2022, Snell) under MoaV's entrypoint.
#
# Nothing here is compiled. Pinned inputs:
#   1. the official sing-box release tarball, by tag and SHA-256 per architecture
#   2. MoaV's sing-box entrypoint and egress-isolation library, by release tag
#      and SHA-256
#   3. the two small DappNode scripts in this directory
#
# The container runs as uid 2000 from its first process and holds no
# capabilities. See ../README.md, "Capabilities".
#
# Needs BuildKit 0.13 or newer (Docker 26+) for `ADD --checksum` and the
# `${VAR#v}` expansion.
#
# To bump: change the versions in ../docker-compose.yml and
# ../dappnode_package.json, then the checksums below. scripts/validate.py checks
# that the versions agree.

ARG SINGBOX_VERSION=v1.14.6

# One stage per architecture, because each tarball has its own checksum.
# BuildKit only builds the stage the target platform selects.
FROM scratch AS fetch-amd64
ARG SINGBOX_VERSION
ADD --checksum=sha256:273e16c1c7881bee94d71e2e38f5bbb5e14971995fd8dd4e145394bf6d23311b \
    https://github.com/SagerNet/sing-box/releases/download/${SINGBOX_VERSION}/sing-box-${SINGBOX_VERSION#v}-linux-amd64.tar.gz \
    /sing-box.tar.gz

FROM scratch AS fetch-arm64
ARG SINGBOX_VERSION
ADD --checksum=sha256:7c38264607307de3d2d715f231833b329d84720da4cfd820400ff7ec7ca0d5ea \
    https://github.com/SagerNet/sing-box/releases/download/${SINGBOX_VERSION}/sing-box-${SINGBOX_VERSION#v}-linux-arm64.tar.gz \
    /sing-box.tar.gz

FROM fetch-${TARGETARCH} AS fetch

# Same base as MoaV's sing-box image: the release binary is linked against glibc
# and MoaV's entrypoint is tested under dash.
FROM debian:bookworm-slim@sha256:e67eeead736ff7bbe258ef088bff683635c561b1fcfefad0806c1df4ab49ce0e

ARG MOAV_VERSION=v2.5.2

# jq: the egress-isolation rewrite of the config. No iptables: without NET_ADMIN
# the UDP backstop cannot be installed (see ../README.md, "Open points").
RUN apt-get update && \
    apt-get install -y --no-install-recommends ca-certificates jq && \
    rm -rf /var/lib/apt/lists/*

# One fixed identity for the services that share volumes. MoaV's entrypoint
# refers to the user by the name `moav`.
RUN groupadd -g 2000 moav && \
    useradd -u 2000 -g moav -M -d /nonexistent -s /usr/sbin/nologin moav

RUN --mount=type=bind,from=fetch,source=/sing-box.tar.gz,target=/tmp/sing-box.tar.gz \
    tar -xzf /tmp/sing-box.tar.gz -C /usr/local/bin --strip-components=1 --wildcards '*/sing-box' && \
    chmod 755 /usr/local/bin/sing-box && \
    sing-box version

# MoaV's entrypoint (config check, egress isolation, log scrubbing) and the
# shared block list, unmodified.
ADD --checksum=sha256:facd3086310a99a7a98d14bec56318235e8e561bbc0b4bf45d5a0824cf71fb1a \
    --chmod=755 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/scripts/sing-box-entrypoint.sh \
    /entrypoint.sh
ADD --checksum=sha256:5902228a0c60923edf084b54ccf0ec4b8a3a70f2b2ddbe9d099ad305e459125d \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/scripts/lib/egress-isolation.sh \
    /egress-isolation.sh

COPY --chmod=755 dappnode-entrypoint.sh /dappnode-entrypoint.sh
# Ahead of /usr/bin/setpriv on PATH. Fail the build if MoaV's entrypoint stops
# ending in the one setpriv call the shim stands in for.
COPY --chmod=755 setpriv-shim.sh /usr/local/bin/setpriv
RUN [ "$(grep -c 'setpriv' /entrypoint.sh)" = 1 ] && \
    grep -q '^exec setpriv --reuid=moav --regid=moav --init-groups' /entrypoint.sh && \
    [ "$(command -v setpriv)" = /usr/local/bin/setpriv ]
# dappnode-entrypoint.sh empties /tmp at every start because MoaV's entrypoint
# skips log scrubbing when its FIFO already exists. Fail the build if the FIFO
# moves out of /tmp, where that clean-up would no longer reach it.
RUN grep -q '^RAW_LOG="/tmp/sing-box-raw.fifo"$' /entrypoint.sh && \
    grep -q 'mkfifo -m 600 "$RAW_LOG"' /entrypoint.sh

# A new named volume takes the ownership of the directory it is mounted on, in
# whichever container Docker creates first. So every image that mounts a shared
# volume carries the same owner on that directory: uid 2000 writes the log the
# exporter reads, and `configs` (read-only here) stays writable for the admin
# service.
RUN mkdir -p /configs /var/log/sing-box && \
    chown 2000:2000 /configs /var/log/sing-box

# Not in the compose environment, so neither is offered as a setting.
# sing-box's official builds already link with multipathtcp=0; this is the same
# belt and braces MoaV applies to its other Go services.
ENV CONFIG_FILE=/configs/sing-box/config.json \
    GODEBUG=multipathtcp=0

USER 2000:2000

# Must equal the ports listed in docker-compose.yml.
EXPOSE 443/tcp 8388/tcp 8388/udp 8389/tcp

ENTRYPOINT ["/dappnode-entrypoint.sh"]
