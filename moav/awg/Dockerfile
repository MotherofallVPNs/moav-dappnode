# moav awg: AmneziaWG (userspace amneziawg-go) under MoaV's entrypoint.
#
# This is the one image in the package that compiles something. AmneziaWG
# publishes no amneziawg-go binaries, and its amneziawg-tools binaries are
# amd64 only, so both are built here, as in MoaV's image, from pinned inputs:
#   1. the amneziawg-go and amneziawg-tools source archives, by release tag and
#      SHA-256. The Go modules are pinned by the go.sum inside the archive, and
#      the build fails if a module does not match it
#   2. MoaV's AmneziaWG entrypoint and egress-isolation library, by release tag
#      and SHA-256
#   3. the small DappNode script in this directory
#
# MoaV's image clones both repositories by tag. A tag can move; an archive
# checked against a SHA-256 cannot.
#
# The container runs as root with NET_ADMIN and nothing else: a tun device and
# the forwarding rules need both. See ../README.md, "Capabilities".
#
# Needs BuildKit 0.13 or newer (Docker 26+) for `ADD --checksum` and the
# `${VAR#v}` expansion.
#
# To bump: change the versions in ../docker-compose.yml and
# ../dappnode_package.json, then the checksums below. scripts/validate.py checks
# that the versions agree.

ARG AMNEZIAWG_GO_VERSION=v3.1.20261116
ARG AWGTOOLS_VERSION=v3.1.20260812

FROM scratch AS source
ARG AMNEZIAWG_GO_VERSION
ARG AWGTOOLS_VERSION
ADD --checksum=sha256:5390f79949b9972669d006de95778ea9883fc16f7712a8b9ebfe63f96b52cf57 \
    https://github.com/amnezia-vpn/amneziawg-go/archive/refs/tags/${AMNEZIAWG_GO_VERSION}.tar.gz \
    /amneziawg-go.tar.gz
ADD --checksum=sha256:dbd8ce0748d835d18f30bb76720246b7bfc80bd09cd17c379b1c59f683a18493 \
    https://github.com/amnezia-vpn/amneziawg-tools/archive/refs/tags/${AWGTOOLS_VERSION}.tar.gz \
    /amneziawg-tools.tar.gz

# Same builder as MoaV's AmneziaWG image.
FROM golang:1.27-alpine@sha256:cf2fc05a29c7c40e7e14c6528ed5ca016d2b82daa1104c8004d9679589c7ed4d AS build

RUN apk add --no-cache gcc linux-headers make musl-dev

# The toolchain in this image and no other; modules only as go.sum lists them.
ENV GOTOOLCHAIN=local \
    GOFLAGS=-mod=readonly

RUN --mount=type=bind,from=source,source=/amneziawg-go.tar.gz,target=/tmp/amneziawg-go.tar.gz \
    --mount=type=bind,from=source,source=/amneziawg-tools.tar.gz,target=/tmp/amneziawg-tools.tar.gz \
    mkdir -p /src/go /src/tools /out && \
    tar -xzf /tmp/amneziawg-go.tar.gz -C /src/go --strip-components=1 && \
    tar -xzf /tmp/amneziawg-tools.tar.gz -C /src/tools --strip-components=1

# The link flags are MoaV's: a static binary, so it does not depend on the
# runtime image's libc.
WORKDIR /src/go
RUN go mod verify && \
    go build -trimpath -ldflags '-linkmode external -extldflags "-fno-PIC -static"' -o /out/amneziawg-go

# amneziawg-tools builds `wg`; it is installed as `awg`, the name MoaV's
# entrypoint calls.
WORKDIR /src/tools/src
RUN make && cp wg /out/awg

# Same base as MoaV's AmneziaWG runtime image.
FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf

ARG MOAV_VERSION=v2.5.2

# iproute2 and iptables: MoaV's entrypoint sets the address, the forwarding
# rules and the egress block list with them. MoaV's image also installs bash,
# curl and jq; nothing here calls them.
RUN apk add --no-cache ip6tables iproute2 iptables

# The gid the services that share volumes run as. This container is root, and
# root without DAC_OVERRIDE reads `configs` through this group.
RUN addgroup -g 2000 moav

COPY --from=build --chmod=755 /out/amneziawg-go /out/awg /usr/bin/
RUN awg --version && \
    amneziawg-go --version

# MoaV's entrypoint (interface, peers, egress isolation, forwarding, the
# monitor loop) and the shared block list, unmodified.
ADD --checksum=sha256:4d40c99f5176872d94704aa7640d180a0ef2d57a87c48754dd9b7d93f89b6a0d \
    --chmod=755 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/scripts/amneziawg-entrypoint.sh \
    /entrypoint.sh
ADD --checksum=sha256:5902228a0c60923edf084b54ccf0ec4b8a3a70f2b2ddbe9d099ad305e459125d \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/scripts/lib/egress-isolation.sh \
    /egress-isolation.sh

COPY --chmod=755 dappnode-entrypoint.sh /dappnode-entrypoint.sh

# What dappnode-entrypoint.sh relies on in MoaV's entrypoint. Fail the build if
# any of it moves:
#   - it reads /etc/amneziawg/awg0.conf, a fixed path, and names the interface
#     awg0. `configs` is mounted read-only, so /etc/amneziawg is this
#     container's own directory and holds the pinned copy
#   - a failure to install the egress rules is fatal
#   - it writes `awg show` for the exporter only when METRICS_STATE_DIR exists.
#     dappnode-entrypoint.sh points that at nothing and publishes a filtered
#     copy itself
#   - its loop sleeps in the foreground, which is what the stop handler ends
RUN grep -q '^CONFIG_FILE="/etc/amneziawg/awg0.conf"$' /entrypoint.sh && \
    grep -q '^INTERFACE="awg0"$' /entrypoint.sh && \
    grep -q '^egress_firewall "\$INTERFACE" || { .*exit 1; }$' /entrypoint.sh && \
    grep -q '^METRICS_STATE_DIR="\${METRICS_STATE_DIR:-/var/lib/moav-metrics}"$' /entrypoint.sh && \
    grep -q '^    \[ -d "\$METRICS_STATE_DIR" \] || return 0$' /entrypoint.sh && \
    grep -q '^    sleep 15$' /entrypoint.sh

# A new named volume takes the ownership of the directory it is mounted on, in
# whichever container Docker creates first. So every image that mounts a shared
# volume carries the same owner on that directory: `configs` (read-only here)
# stays writable for the moav-admin service, and `awgmetrics` belongs to root, the
# only writer.
RUN mkdir -p /configs /var/lib/moav-awg && \
    chown 2000:2000 /configs && \
    mkdir -m 700 /etc/amneziawg

# Not in the compose environment, so it is not offered as a setting. MoaV sets
# the same on this service.
ENV GODEBUG=multipathtcp=0

USER 0:2000

# Must equal the port listed in docker-compose.yml.
EXPOSE 51821/udp

ENTRYPOINT ["/dappnode-entrypoint.sh"]
