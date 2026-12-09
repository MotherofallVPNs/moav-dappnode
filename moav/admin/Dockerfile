# moav admin: STUB for the package-side control plane.
#
# STUB(control-plane): this image is a placeholder. It keeps the package's main
# service running and answers on http://moav.public.dappnode with a page that
# says the control plane is not built. It renders no config, creates no user
# and generates no key. What the real service has to do, and why it is not
# guessed at here, is in ../CONTROL_PLANE.md.
#
# The real image will layer MoaV's bootstrap and admin code over this base
# (docs/DECISIONS.md, section 5). None of it is fetched yet, so this Dockerfile
# has no MOAV_VERSION argument.

FROM python:3.11-alpine@sha256:a10f809ab1427854290907316e1b8a76e4e2ab781cbf1138f42cdeb70f4c665c

# One fixed identity for the services that share volumes.
RUN addgroup -g 2000 moav && \
    adduser -D -H -u 2000 -G moav -s /sbin/nologin moav

COPY --chmod=755 entrypoint.sh /entrypoint.sh
# The directory is made first, with its own mode: `COPY --chmod=644` would give
# a directory it creates the same 644, and uid 2000 could not enter it.
RUN mkdir -p /app/www
COPY --chmod=644 stub.html /app/www/index.html

# A new named volume takes the ownership of the directory it is mounted on.
# `state` will hold keys and users, so it is private to uid 2000. `configs` is
# read by the moav-singbox and moav-xray containers under the same uid.
RUN mkdir -p /state /configs && \
    chown 2000:2000 /state /configs && \
    chmod 700 /state && chmod 755 /configs

ENV PYTHONDONTWRITEBYTECODE=1

USER 2000:2000

# The package UI. Never host-mapped: every host-mapped port is forwarded by
# UPnP (docs/RESEARCH-ANSWERS.md, Q3).
EXPOSE 80

ENTRYPOINT ["/entrypoint.sh"]
