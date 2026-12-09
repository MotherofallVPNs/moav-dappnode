# moav exporters: MoaV's Xray exporter on :9103 and its AmneziaWG exporter on
# :9587, both unmodified.
#
# Each reads what its protocol container publishes on a volume: `moav-xray` the
# stats snapshots and the access log on `metrics`, `moav-awg` the interface state
# and the peer names on `awgmetrics`. So this container needs neither the
# Docker socket, nor Xray's API, nor the AmneziaWG interface. The sing-box
# exporter is not here: it needs sing-box's Clash API, which stays on
# localhost, so it runs inside the `moav-singbox` container.
#
# Country lookups: MoaV's geoip.py reads a DB-IP database from /geoip, and
# `maxminddb` opens it (pinned by hash in requirements.txt). This container is
# also the one writer of that volume: geoip-update.py, run from entrypoint.sh,
# downloads the database at start and once a month. See ../README.md, "GeoIP".
#
# Needs BuildKit 0.12 or newer (Docker 24+) for `ADD --checksum`.

FROM python:3.11-alpine@sha256:a10f809ab1427854290907316e1b8a76e4e2ab781cbf1138f42cdeb70f4c665c

ARG MOAV_VERSION=v2.5.2

# Made first, with their own mode: `ADD --chmod=644` would give a directory it
# creates the same 644, and `nobody` could not enter it.
RUN mkdir -p /app/xray /app/amneziawg /app/lib

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/requirements.txt && \
    rm /tmp/requirements.txt

ADD --checksum=sha256:3f03fc2177994d0e1efd04fe70c686034cb9bde192ddd79827487781efb4559b \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/exporters/xray/main.py \
    /app/xray/main.py
ADD --checksum=sha256:986d39165a5ab45ead4a0aeb7a5aaff9bc01c57785648724dfc68c0183bf5b07 \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/exporters/amneziawg/main.py \
    /app/amneziawg/main.py
ADD --checksum=sha256:50248e0f1f7a9180e95fe3ac8752e87116f73e0ac54326fbcadd666a7d5a89b0 \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/exporters/lib/geoip.py \
    /app/lib/geoip.py

COPY --chmod=755 entrypoint.sh /entrypoint.sh
COPY --chmod=644 geoip-update.py /app/geoip-update.py

# What entrypoint.sh relies on in MoaV's AmneziaWG exporter. Fail the build if
# either moves: the state file is named by AWG_STATE_FILE, and the peer names
# come from /etc/amneziawg/awg0.conf, a fixed path.
RUN grep -q '"AWG_STATE_FILE", "/var/lib/moav-metrics/awg-show.txt")' /app/amneziawg/main.py && \
    grep -q "open('/etc/amneziawg/awg0.conf', 'r')" /app/amneziawg/main.py

# Both volumes are mounted read-only here, but whichever container Docker
# creates first decides who owns a new named volume. Each directory carries the
# owner its writer needs, so the result is the same either way: uid 2000 for
# `metrics` (the moav-xray image), root for `awgmetrics` (the moav-awg image).
# `awgmetrics` is mounted on /etc/amneziawg, where MoaV's exporter looks for
# the peer names; what `moav-awg` puts there is not the AmneziaWG config.
#
# `geoip` is written here, by `nobody`, and read by `moav-singbox`: the directory is
# `nobody`'s, and the image that mounts it read-only carries the same owner.
RUN mkdir -p /var/lib/moav-metrics /etc/amneziawg /geoip && \
    chown 2000:2000 /var/lib/moav-metrics && \
    chown 65534:65534 /geoip

ENV PYTHONPATH=/app/lib \
    PYTHONDONTWRITEBYTECODE=1

RUN python -c 'import geoip, maxminddb'

USER 65534:65534

EXPOSE 9103/tcp 9587/tcp

ENTRYPOINT ["/entrypoint.sh"]
