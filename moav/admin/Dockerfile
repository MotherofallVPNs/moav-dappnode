# moav admin: the package's control plane (docs/DESIGN-control-plane.md).
#
# Python (FastAPI, uvicorn) for the web UI and the API; bash, jq and openssl for
# the reconcile, which sources MoaV's own libraries. Nothing from MoaV is copied
# into this repo: every file is fetched at MOAV_VERSION and checked against a
# SHA-256, so a changed release fails the build instead of changing the package.
#
# Needs BuildKit 0.12 or newer (Docker 24+) for `ADD --checksum`.

FROM python:3.11-alpine@sha256:a10f809ab1427854290907316e1b8a76e4e2ab781cbf1138f42cdeb70f4c665c

ARG MOAV_VERSION=v2.5.2

# bash: MoaV's libraries are bash. jq and openssl: the reconcile's whole toolbox
# (X25519 keys come from openssl, as in MoaV's lib/keys.sh). envsubst: how
# MoaV's bootstrap fills its config templates.
RUN apk add --no-cache bash jq openssl gettext-envsubst

# One fixed identity for the services that share volumes.
RUN addgroup -g 2000 moav && \
    adduser -D -H -u 2000 -G moav -s /sbin/nologin moav

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/requirements.txt && \
    rm /tmp/requirements.txt

# MoaV's libraries and bundle generator, at the paths its scripts source them
# from (/app/lib, /templates). Directories are made first with their own mode:
# `ADD --chmod=644` would give a directory it creates the same 644.
RUN mkdir -p /app/lib /templates /opt/moav-templates
ARG RAW=https://raw.githubusercontent.com/MotherofallVPNs/MoaV/${MOAV_VERSION}
ADD --checksum=sha256:2c2e336c6bfc9a86fbb734e9eb798e6fbe39f4cb5740dc595e3d8357a5460e5f --chmod=755 ${RAW}/scripts/generate-user.sh /app/generate-user.sh
ADD --checksum=sha256:5e6a1622db993cd5a0cb6d0fe02e142584feeadb98c4708976f6b06c8e178ad8 --chmod=644 ${RAW}/scripts/lib/common.sh /app/lib/common.sh
ADD --checksum=sha256:1ab63c89aff784c5ac445ee932be8627721068450179800e760718f018418d6b --chmod=644 ${RAW}/scripts/lib/keys.sh /app/lib/keys.sh
ADD --checksum=sha256:aef6a69f7d3412d3eb1e7038e268db5f1ac2d13ef7a656835bb914eff07b0eaf --chmod=644 ${RAW}/scripts/lib/wireguard.sh /app/lib/wireguard.sh
ADD --checksum=sha256:f0d908994e9b177f3a2b328b4d9fd71dc33669b16a3e35f51097ac32ec7a4516 --chmod=644 ${RAW}/scripts/lib/amneziawg.sh /app/lib/amneziawg.sh
ADD --checksum=sha256:eeb26ca99baa4a471e9198f049753d2573524a2ab30faa3d82971c3e7fe320c1 --chmod=644 ${RAW}/scripts/lib/dnstt.sh /app/lib/dnstt.sh
ADD --checksum=sha256:b74dcf6ba28c5ee1cba09d5e1a631573feba55eb30d4303481fb753961dbbe24 --chmod=644 ${RAW}/scripts/lib/slipstream.sh /app/lib/slipstream.sh
ADD --checksum=sha256:a3965e7bf70ee9c51ec12eb49436bcf915e4f9df0efb6afb2e8f88c23e81fba3 --chmod=644 ${RAW}/scripts/lib/masterdns.sh /app/lib/masterdns.sh
ADD --checksum=sha256:984932c29383d9d3e44fe55942228feea41de2b7e1b1d8b59586b6afce1856a4 --chmod=644 ${RAW}/scripts/lib/gooserelay.sh /app/lib/gooserelay.sh
ADD --checksum=sha256:3ebfcd3f34351c039349e9dd9004137f573ea1f18b5e2dd96a0d0c1fe73b7865 --chmod=644 ${RAW}/scripts/lib/telemt.sh /app/lib/telemt.sh
ADD --checksum=sha256:6494fd76b7008ca59bf20ddce73081d286be3010fb1e008c8e56860fc8b27da2 --chmod=644 ${RAW}/scripts/lib/sing-box.sh /app/lib/sing-box.sh
ADD --checksum=sha256:97e98b361b3b76d896b7b7a01913d1cdc1707a726640b040959d09b09f56c3e1 --chmod=644 ${RAW}/scripts/lib/moav-bundle.sh /app/lib/moav-bundle.sh
ADD --checksum=sha256:52c69d3cba57fadd84a1983a36156cca6e1040cd4ea0273bc4af2aede416972f --chmod=644 ${RAW}/scripts/lib/trusttunnel.sh /app/lib/trusttunnel.sh
ADD --checksum=sha256:e74376a0c997bddd8694a49c6b834837a0090c482f8d2540f99ecebb8d5e8ebd --chmod=644 ${RAW}/scripts/lib/xray.sh /app/lib/xray.sh
ADD --checksum=sha256:d68a867bcc531069cf401fffa107d3ab6092448f973d6c5d7b0b34ad5bce57a2 --chmod=644 ${RAW}/scripts/lib/bundle-readme.sh /app/lib/bundle-readme.sh
ADD --checksum=sha256:c51d6806b4973e411f3ca6c797a887e5ec9b9bf60bac956bed59d52850c6c85c --chmod=644 ${RAW}/scripts/lib/bundle_readme.py /app/lib/bundle_readme.py
ADD --checksum=sha256:d187b4782bdfb06518ff7f94cbec90643e174ff70cb56926fa93e5154867f250 --chmod=644 ${RAW}/templates/client-guide-template.html /templates/client-guide-template.html
ADD --checksum=sha256:b21ca5e75759fb4c4ebaf0e12ed43e2ad2b37737f8ba1ca0e780cf93030cd423 --chmod=644 ${RAW}/configs/sing-box/config.json.template /opt/moav-templates/sing-box.json.template
ADD --checksum=sha256:68e1726a1c8e05c3306b78ddd086956607a8ac9817b03ad2d9e26d4010db2f23 --chmod=644 ${RAW}/configs/xray/config.json.template /opt/moav-templates/xray.json.template
ADD --checksum=sha256:d5a13b788b235740c8f8da495e29f7b94a5321cabe0d8793c65160a20830db06 --chmod=644 ${RAW}/admin/templates/dashboard.html /tmp/moav-dashboard.html

# MoaV's bundle code writes the Reality port as 443 in three places and has no
# setting for it. DappNode's HTTPS package holds 443, so the package serves
# Reality on 4443 and the three places read PORT_REALITY instead (default 443,
# so the code is unchanged where the variable is not set). Each edit must hit
# exactly one line, or the build fails: the files above are pinned, so a count
# that is not one means the patch no longer says what it was written to say.
RUN set -eu; \
    sed -i 's|@${host}:443?encryption=none&flow=xtls-rprx-vision|@${host}:${PORT_REALITY:-443}?encryption=none\&flow=xtls-rprx-vision|' /app/lib/sing-box.sh; \
    sed -i 's|p=reality,443,|p=reality,${PORT_REALITY:-443},|' /app/lib/moav-bundle.sh; \
    sed -i '112,135s|"server_port": 443,|"server_port": ${PORT_REALITY:-443},|' /app/generate-user.sh; \
    [ "$(grep -c 'PORT_REALITY' /app/lib/sing-box.sh)" = 1 ]; \
    [ "$(grep -c 'PORT_REALITY' /app/lib/moav-bundle.sh)" = 1 ]; \
    [ "$(grep -c 'PORT_REALITY' /app/generate-user.sh)" = 1 ]

# Every QR PNG MoaV asks for is drawn in one go, just before the README is made
# (it embeds them); see bin/qrencode. One line, checked like the edits above.
RUN set -eu; \
    sed -i 's|^TEMPLATE_FILE="/templates/client-guide-template.html"$|qrencode --flush \|\| true\n&|' /app/generate-user.sh; \
    [ "$(grep -c '^qrencode --flush || true$' /app/generate-user.sh)" = 1 ]; \
    [ "$(grep -A1 '^qrencode --flush' /app/generate-user.sh | tail -1)" = 'TEMPLATE_FILE="/templates/client-guide-template.html"' ]

# The look of MoaV's own admin page: the stylesheet is cut out of its dashboard
# template at build time, so the pages here share its variables and classes.
RUN set -eu; \
    mkdir -p /srv/control/static && \
    sed -n '/<style>/,/<\/style>/p' /tmp/moav-dashboard.html | sed '1d;$d' > /srv/control/static/moav.css && \
    [ "$(wc -c < /srv/control/static/moav.css)" -gt 10000 ] && \
    rm /tmp/moav-dashboard.html

COPY --chmod=755 bin/wg /usr/local/bin/wg
# MoaV's generator calls `qrencode` for every QR PNG (and its README embeds them).
COPY --chmod=755 bin/qrencode /usr/local/bin/qrencode
COPY --chmod=755 bin/qrencode-flush /usr/local/bin/qrencode-flush
COPY --chmod=755 bin/reconcile.sh /usr/local/bin/moav-reconcile
COPY --chmod=755 entrypoint.sh /entrypoint.sh
COPY app/ /srv/control/
# `COPY --chmod=644` would give the directories it creates 644 as well, which
# uid 2000 cannot enter; so the modes are set after the copy.
RUN chmod -R u=rwX,go=rX /srv/control

# What the reconcile and the bundle generator rely on in MoaV's code. Fail the
# build if it moves.
RUN grep -q 'AWG_CONFIG_DIR="/configs/amneziawg"' /app/lib/amneziawg.sh && \
    grep -q 'TELEMT_CONFIG_DIR="/configs/telemt"' /app/lib/telemt.sh && \
    grep -q 'OUTPUT_DIR="/outputs/bundles/$USER_ID"' /app/generate-user.sh

# `state` holds keys and users, so it is private to uid 2000. `configs` is read
# by the protocol containers (uid 2000, and gid 2000 for moav-awg). A new named
# volume takes the ownership of the directory it is mounted on. /outputs is a
# link into /dev/shm: a bundle is written there for the second it takes to read
# it back, and never reaches a volume or the image layer. /dev/shm is memory.
RUN mkdir -p /state /configs /var/lib/moav-status && \
    chown 2000:2000 /state /configs /var/lib/moav-status && \
    chmod 700 /state && chmod 755 /configs && \
    ln -s /dev/shm/outputs /outputs

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER 2000:2000

# The package UI. Never host-mapped: every host-mapped port is forwarded by
# UPnP (docs/RESEARCH-ANSWERS.md, Q3).
EXPOSE 8443

ENTRYPOINT ["/entrypoint.sh"]
