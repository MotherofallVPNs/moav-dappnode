# moav-snowflake exporter: MoaV's cumulative Snowflake exporter, unmodified.
#
# It reads the proxy's summary log from the shared `logs` volume and keeps
# lifetime totals in a state file on its own volume, so the counters survive
# restarts of either container. DMS keeps 15 days and runs no recording rules,
# which is why the lifetime totals have to live here.
#
# Stdlib only: no pip dependencies, no network egress at run time.
# Needs BuildKit 0.12 or newer (Docker 24+) for `ADD --checksum`.

FROM python:3.11-alpine@sha256:a10f809ab1427854290907316e1b8a76e4e2ab781cbf1138f42cdeb70f4c665c

ARG MOAV_VERSION=v2.5.2

WORKDIR /app
ADD --checksum=sha256:9b941ec6a58d761b9bf3b1e57dfaece1af69e6bcdc3e85c64f530e464aa02916 \
    --chmod=644 \
    https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}/exporters/snowflake/main.py \
    /app/main.py

# A new named volume takes the ownership of the directory it is mounted on, so
# the unprivileged user below can write its state file.
RUN mkdir -p /var/lib/snowflake-exporter && \
    chown 65534:65534 /var/lib/snowflake-exporter

USER 65534:65534

EXPOSE 9105

CMD ["python", "-u", "main.py"]
