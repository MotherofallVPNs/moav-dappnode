# moav-conduit relay: Psiphon's Conduit CLI, unmodified.
#
# Nothing here is compiled. The release binary is fetched by tag and checked
# against a SHA-256 per architecture (`ADD --checksum` fails the build on a
# mismatch), then placed on a digest-pinned Alpine with a non-root user.
#
# Needs BuildKit 0.12 or newer (Docker 24+) for `ADD --checksum`.
#
# To bump: change CONDUIT_VERSION here and in ../docker-compose.yml (and in
# ../dappnode_package.json), then both checksums. scripts/validate.py checks
# that the versions agree. Checksums are in the release's checksums.txt.

ARG CONDUIT_VERSION=release-cli-2.1.0

FROM scratch AS fetch-amd64
ARG CONDUIT_VERSION
ADD --checksum=sha256:c7807eab4228ce52baad1f5b8be76c95e89448e2575bed51410c433bec7eb7ca \
    --chmod=755 \
    https://github.com/Psiphon-Inc/conduit/releases/download/${CONDUIT_VERSION}/conduit-linux-amd64 \
    /conduit

FROM scratch AS fetch-arm64
ARG CONDUIT_VERSION
ADD --checksum=sha256:41d33d3a7c6288a4ae62c17f01d0667034d8757c26259e338a22544701528227 \
    --chmod=755 \
    https://github.com/Psiphon-Inc/conduit/releases/download/${CONDUIT_VERSION}/conduit-linux-arm64 \
    /conduit

# Only the stage for the target architecture is built.
FROM fetch-${TARGETARCH} AS fetch

FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf

# ca-certificates: Conduit talks TLS to the Psiphon broker. The data directory
# is created and owned here so that a new named volume mounted on it takes this
# ownership, which lets the relay run as an unprivileged user with no
# capabilities at all.
RUN apk add --no-cache ca-certificates && \
    adduser -D -H -u 10001 conduit && \
    mkdir -p /data && chown 10001:10001 /data

COPY --from=fetch /conduit /usr/local/bin/conduit
COPY --chmod=755 dappnode-entrypoint.sh /dappnode-entrypoint.sh

USER 10001:10001

# Native Prometheus metrics, scraped by DMS and read by the exporter. Not
# host-mapped.
EXPOSE 9090

ENTRYPOINT ["/dappnode-entrypoint.sh"]
