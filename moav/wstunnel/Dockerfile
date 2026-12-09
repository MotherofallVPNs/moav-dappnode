# moav wstunnel: wstunnel's server under MoaV's entrypoint, carrying AmneziaWG
# in a WebSocket on 8080/tcp, for networks that block UDP.
#
# Nothing here is compiled. Pinned inputs:
#   1. the official wstunnel release tarball (a static binary), by tag and
#      SHA-256 per architecture
#   2. MoaV's wstunnel entrypoint, by release tag and SHA-256
#   3. the two small DappNode scripts in this directory
#
# The container runs as uid 2000 and holds no capabilities: 8080 is not a
# privileged port. See ../README.md, "Capabilities".
#
# Needs BuildKit 0.13 or newer (Docker 26+) for `ADD --checksum` and the
# `${VAR#v}` expansion.
#
# To bump: change the versions in ../docker-compose.yml and
# ../dappnode_package.json, then the checksums below. scripts/validate.py checks
# that the versions agree.

ARG WSTUNNEL_VERSION=v11.1.0

# One stage per architecture, because each tarball has its own checksum.
FROM scratch AS fetch-amd64
ARG WSTUNNEL_VERSION
ADD --checksum=sha256:512edf4e7bb64fc133522220123514868fae75b5bae4124b53e396787276aa23 \
    https://github.com/erebe/wstunnel/releases/download/${WSTUNNEL_VERSION}/wstunnel_${WSTUNNEL_VERSION#v}_linux_amd64.tar.gz \
    /wstunnel.tar.gz

FROM scratch AS fetch-arm64
ARG WSTUNNEL_VERSION
ADD --checksum=sha256:148895f957a68be39e2b65d28c5f2065b9c58c4a0cfd48c560b2b3267f398464 \
    https://github.com/erebe/wstunnel/releases/download/${WSTUNNEL_VERSION}/wstunnel_${WSTUNNEL_VERSION#v}_linux_arm64.tar.gz \
    /wstunnel.tar.gz

FROM fetch-${TARGETARCH} AS fetch

# The release binary is static, so the small base MoaV's other Alpine images
# use is enough. MoaV's own image is Debian; its entrypoint is plain sh.
FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf

ARG MOAV_VERSION=v2.5.2

# One fixed identity for the services that share volumes. MoaV's entrypoint
# refers to the user by the name `moav`.
RUN addgroup -g 2000 moav && \
    adduser -D -H -u 2000 -G moav -s /sbin/nologin moav

RUN --mount=type=bind,from=fetch,source=/wstunnel.tar.gz,target=/tmp/wstunnel.tar.gz \
    mkdir /app && \
    tar -xzf /tmp/wstunnel.tar.gz -C /app wstunnel && \
    chmod 755 /app/wstunnel && \
    /app/wstunnel --version

# MoaV's entrypoint, unmodified.
ADD --checksum=sha256:e86777d205767adf47719dcaaa43c316fe29a67d67ca6de0595b83b026cf3edc \
    --chmod=755 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/scripts/wstunnel-entrypoint.sh \
    /entrypoint.sh

COPY --chmod=755 dappnode-entrypoint.sh /dappnode-entrypoint.sh
# Ahead of any setpriv on PATH. Fail the build if MoaV's entrypoint stops
# ending in the one setpriv call the shim stands in for, or stops reading the
# path secret and the two settings from where dappnode-entrypoint.sh puts them.
COPY --chmod=755 setpriv-shim.sh /usr/local/bin/setpriv
RUN [ "$(grep -c 'setpriv' /entrypoint.sh)" = 4 ] && \
    grep -q '^    exec setpriv --reuid=moav --regid=moav --init-groups /app/wstunnel "\$@"$' /entrypoint.sh && \
    grep -q '^\[ -f /state/keys/wstunnel-path.secret \] && SECRET=\$(cat /state/keys/wstunnel-path.secret 2>/dev/null)$' /entrypoint.sh && \
    grep -q '^WSTUNNEL_RESTRICT="\${WSTUNNEL_RESTRICT:-moav-wireguard:51820}"$' /entrypoint.sh && \
    grep -q '^set -- server --restrict-to "\$WSTUNNEL_RESTRICT"$' /entrypoint.sh && \
    [ "$(command -v setpriv)" = /usr/local/bin/setpriv ]

# MoaV's entrypoint reads the path secret from /state/keys, a fixed path.
# `state` belongs to the admin service and is not mounted here, so /state is
# this container's own directory and holds a copy, written at every start. A
# new named volume takes the owner of the directory it lands on, so `configs`
# (read-only here) carries uid 2000 for the admin service.
RUN mkdir -p /configs /var/lib/moav-status && \
    mkdir -m 700 /state /state/keys && \
    chown 2000:2000 /configs /var/lib/moav-status /state /state/keys

USER 2000:2000

# The port in docker-compose.yml.
EXPOSE 8080/tcp

ENTRYPOINT ["/dappnode-entrypoint.sh"]
