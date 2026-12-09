# moav exporters: MoaV's Xray exporter, unmodified, on :9103.
#
# It reads what the `xray` container publishes on the shared `metrics` volume
# (stats snapshots and the access log), so it needs neither the Docker socket
# nor Xray's API. The sing-box exporter is not here: it needs sing-box's Clash
# API, which stays on localhost, so it runs inside the `singbox` container.
#
# Stdlib only. MoaV installs `maxminddb` for country lookups; it is left out
# here because this phase ships no GeoIP database, and MoaV's geoip.py reports
# the country as "XX" without it.
#
# Needs BuildKit 0.12 or newer (Docker 24+) for `ADD --checksum`.

FROM python:3.11-alpine@sha256:a10f809ab1427854290907316e1b8a76e4e2ab781cbf1138f42cdeb70f4c665c

ARG MOAV_VERSION=v2.5.2

# Made first, with their own mode: `ADD --chmod=644` would give a directory it
# creates the same 644, and `nobody` could not enter it.
RUN mkdir -p /app/xray /app/lib

ADD --checksum=sha256:3f03fc2177994d0e1efd04fe70c686034cb9bde192ddd79827487781efb4559b \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/exporters/xray/main.py \
    /app/xray/main.py
ADD --checksum=sha256:50248e0f1f7a9180e95fe3ac8752e87116f73e0ac54326fbcadd666a7d5a89b0 \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/exporters/lib/geoip.py \
    /app/lib/geoip.py

COPY --chmod=755 entrypoint.sh /entrypoint.sh

# The volume is mounted read-only here, but whichever container Docker creates
# first decides who owns a new named volume. The directory carries the owner
# the writer needs (uid 2000 in the xray image), so the result is the same
# either way.
RUN mkdir -p /var/lib/moav-metrics && \
    chown 2000:2000 /var/lib/moav-metrics

ENV PYTHONPATH=/app/lib \
    PYTHONDONTWRITEBYTECODE=1

USER 65534:65534

EXPOSE 9103/tcp

ENTRYPOINT ["/entrypoint.sh"]
