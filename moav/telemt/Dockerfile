# moav telemt: Telegram MTProxy (Fake-TLS) under MoaV's entrypoint, with MoaV's
# telemt API exporter beside it on :9104.
#
# Nothing here is compiled. Pinned inputs:
#   1. the official telemt release tarball (a static musl binary), by tag and
#      SHA-256 per architecture
#   2. MoaV's telemt entrypoint and telemt exporter, by release tag and SHA-256
#   3. the two small DappNode scripts in this directory
#
# The exporter lives here, not in the `moav-exporters` container, because it polls
# telemt's API, and that API only listens on 127.0.0.1 of this container. See
# ../README.md, "Metrics".
#
# The container runs as uid 2000 from its first process, with every capability
# dropped. See ../README.md, "Capabilities".
#
# Needs BuildKit 0.13 or newer (Docker 26+) for `ADD --checksum`.
#
# To bump: change the versions in ../docker-compose.yml and
# ../dappnode_package.json, then the checksums below. scripts/validate.py checks
# that the versions agree.

ARG TELEMT_VERSION=3.5.17

# One stage per architecture, because each tarball has its own checksum.
FROM scratch AS fetch-amd64
ARG TELEMT_VERSION
ADD --checksum=sha256:f1591635849e0aad31f147692b21726da2f49499aae3ece79f8760c92925133a \
    https://github.com/telemt/telemt/releases/download/${TELEMT_VERSION}/telemt-x86_64-linux-musl.tar.gz \
    /telemt.tar.gz

FROM scratch AS fetch-arm64
ARG TELEMT_VERSION
ADD --checksum=sha256:c80b0159b41cf410b2a87cf62676d67a16a537bd7207602b60dd9ce56e14d1f6 \
    https://github.com/telemt/telemt/releases/download/${TELEMT_VERSION}/telemt-aarch64-linux-musl.tar.gz \
    /telemt.tar.gz

FROM fetch-${TARGETARCH} AS fetch

# Same base as MoaV's telemt image.
FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf

ARG MOAV_VERSION=v2.5.2

# bash: MoaV's entrypoint. python3: the exporter, which is stdlib-only.
# ca-certificates: telemt fetches the front site's certificate chain over TLS.
RUN apk add --no-cache bash ca-certificates python3

# One fixed identity for the services that share volumes. MoaV's entrypoint
# refers to the user by the name `moav`.
RUN addgroup -g 2000 moav && \
    adduser -D -H -u 2000 -G moav -s /sbin/nologin moav

RUN --mount=type=bind,from=fetch,source=/telemt.tar.gz,target=/tmp/telemt.tar.gz \
    tar -xzf /tmp/telemt.tar.gz -C /usr/local/bin telemt && \
    chmod 755 /usr/local/bin/telemt

# MoaV's entrypoint, unmodified.
ADD --checksum=sha256:91ed2f47de777f8549668c9c33d383c7717e1c704a187d67227a4d62f0be7e81 \
    --chmod=755 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/scripts/telemt-entrypoint.sh \
    /entrypoint.sh

# MoaV's telemt exporter, unmodified. The directory is made first, with its own
# mode: `ADD --chmod=644` would give a directory it creates the same 644.
RUN mkdir -p /app/exporter
ADD --checksum=sha256:278668180f620b148937a6eb81246cda1da4921d7405f9c98c212b4d6724e095 \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/exporters/telemt/main.py \
    /app/exporter/main.py
RUN python3 -c 'import ast; ast.parse(open("/app/exporter/main.py").read())'

COPY --chmod=755 dappnode-entrypoint.sh /dappnode-entrypoint.sh
# Ahead of any su-exec on PATH. Fail the build if MoaV's entrypoint stops
# ending in the one su-exec call the shim stands in for, or stops reading the
# fixed config path the pinned copy is written to.
COPY --chmod=755 su-exec-shim.sh /usr/local/bin/su-exec
RUN [ "$(grep -c 'su-exec' /entrypoint.sh)" = 1 ] && \
    grep -q '^exec su-exec moav telemt "\$CONFIG_FILE"$' /entrypoint.sh && \
    grep -q '^CONFIG_FILE="/etc/telemt/config.toml"$' /entrypoint.sh && \
    grep -q '^cd /app/cache$' /entrypoint.sh && \
    [ "$(command -v su-exec)" = /usr/local/bin/su-exec ]

# MoaV runs the container read-only with tmpfs on /app/cache and /app/tlsfront;
# DappNode accepts neither compose key, so they are this container's own
# directories, owned by uid 2000. /etc/telemt is the container's own directory
# too: `configs` is read-only, and MoaV's entrypoint reads that fixed path, so
# dappnode-entrypoint.sh writes the pinned copy there (mode 700: the config
# holds every user's secret). `configs` is mounted read-only here; a new named
# volume takes the owner of the directory it lands on, so that one carries
# uid 2000 for the admin service.
RUN mkdir -p /configs /app/cache /app/tlsfront /var/lib/moav-status && \
    mkdir -m 700 /etc/telemt && \
    chown 2000:2000 /configs /app/cache /app/tlsfront /var/lib/moav-status /etc/telemt

ENV PYTHONDONTWRITEBYTECODE=1

USER 2000:2000

# The port in docker-compose.yml, and 9104 for the exporter, which is reached
# over DappNode's network only and is not published on the host.
EXPOSE 993/tcp 9104/tcp

ENTRYPOINT ["/dappnode-entrypoint.sh"]
