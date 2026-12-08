# moav exporters: MoaV's sing-box and Xray exporters, unmodified, in one
# container. sing-box metrics on :9102, Xray metrics on :9103.
#
# Both read what the protocol containers publish on shared volumes (sing-box's
# scrubbed log, Xray's stats snapshots and access log), so neither needs the
# Docker socket. The sing-box exporter also polls the Clash API; see
# ../CONTROL_PLANE.md for what that needs from the control plane.
#
# Stdlib only. MoaV installs `maxminddb` for country lookups; it is left out
# here because this phase ships no GeoIP database, and MoaV's geoip.py reports
# the country as "XX" without it. MoaV's opt-in site analytics module
# (exporters/lib/sitestats.py) is not included at all.
#
# Needs BuildKit 0.12 or newer (Docker 24+) for `ADD --checksum`.

FROM python:3.11-alpine@sha256:a10f809ab1427854290907316e1b8a76e4e2ab781cbf1138f42cdeb70f4c665c

ARG MOAV_VERSION=v2.5.2

# Made first, with their own mode: `ADD --chmod=644` would give a directory it
# creates the same 644, and `nobody` could not enter it.
RUN mkdir -p /app/singbox /app/xray /app/lib

ADD --checksum=sha256:a2826bc2c77840a1fd9f212a3f3261858973ee9adb49353e8d955060b591202b \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/exporters/singbox/main.py \
    /app/singbox/main.py
ADD --checksum=sha256:3f03fc2177994d0e1efd04fe70c686034cb9bde192ddd79827487781efb4559b \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/exporters/xray/main.py \
    /app/xray/main.py
ADD --checksum=sha256:50248e0f1f7a9180e95fe3ac8752e87116f73e0ac54326fbcadd666a7d5a89b0 \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/exporters/lib/geoip.py \
    /app/lib/geoip.py

COPY --chmod=755 entrypoint.sh /entrypoint.sh

# Both volumes are mounted read-only here, but whichever container Docker
# creates first decides who owns a new named volume. The directories carry the
# owner the writers need (uid 2000 in the singbox and xray images), so the
# result is the same either way.
RUN mkdir -p /var/log/sing-box /var/lib/moav-metrics && \
    chown 2000:2000 /var/log/sing-box /var/lib/moav-metrics

# CLASH_API: full alias, never the bare service name (docs/DECISIONS.md, section
# 12). MoaV's default is its own container name. Kept out of the compose
# environment so it is not offered as a setting. scripts/validate.py checks it
# against the package name.
ENV PYTHONPATH=/app/lib \
    PYTHONDONTWRITEBYTECODE=1 \
    CLASH_API=http://singbox.moav.public.dappnode:9090

USER 65534:65534

EXPOSE 9102 9103

ENTRYPOINT ["/entrypoint.sh"]
