# moav-conduit exporter: lifetime counters for the Conduit relay.
#
# Polls the relay's own /metrics, accumulates the byte counters across relay
# restarts and keeps the totals in a state file on its own volume, so they
# survive restarts of either container. DMS keeps 15 days and runs no recording
# rules, which is why the lifetime totals have to live here.
#
# Stdlib only: no pip dependencies, no network egress beyond the relay.

FROM python:3.11-alpine@sha256:a10f809ab1427854290907316e1b8a76e4e2ab781cbf1138f42cdeb70f4c665c

WORKDIR /app
COPY --chmod=644 main.py /app/main.py

# A new named volume takes the ownership of the directory it is mounted on, so
# the unprivileged user below can write its state file.
RUN mkdir -p /var/lib/conduit-exporter && \
    chown 65534:65534 /var/lib/conduit-exporter

USER 65534:65534

EXPOSE 9106

CMD ["python", "-u", "main.py"]
