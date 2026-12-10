#!/bin/bash
# The reconcile (docs/DESIGN-control-plane.md, 3.1). One code path, run at every
# start of moav-admin and after every change to users: state in, server configs
# out, and the same result however often it runs.
#
#   1. the server's identity, made once and kept in state/server/
#   2. the users: a requested change to them (create, revoke, regenerate), then
#      the first INITIAL_USERS of them
#   3. every enabled protocol's server config, rendered into configs/ through a
#      temporary name and a rename; a disabled protocol's config is removed
#   4. configs/.generation, last, so that the protocol containers see a whole set
#
# The rendering is MoaV's: its libraries and its config templates, fetched at the
# pinned release (../Dockerfile). Nothing here prints a key, a password or a
# secret; the lines that start with "[moav-admin]" are the only ones the caller
# passes on.
#
#   moav-reconcile                          render what state says
#   moav-reconcile create <name>...         add users, then render once
#   moav-reconcile revoke <name>...         move users to state/revoked/, then render once
#   moav-reconcile regenerate <name>        give a user new secrets, then render
#   moav-reconcile create-donated <protocols> <name>...
#                                           add users donated to MahsaNet (app/donate.py), then
#                                           render once. <protocols> is reality, xhttp or reality,xhttp
#
# A donated user is marked by state/users/<name>/donated (DONATED_PROTOCOLS=...).
# The render gives such a user the protocols named in it and no other: no
# Shadowsocks, no Snell (its key is the server's, and the user's link does not carry
# it), no AmneziaWG peer, no wstunnel, no Telegram secret.
#
# The names are checked by the caller (app/users.py) and again here.
set -euo pipefail
umask 077

export STATE_DIR="${STATE_DIR:-/state}"
CONFIGS="${CONFIGS_DIR:-/configs}"
SERVER_DIR="$STATE_DIR/server"
TEMPLATES=/opt/moav-templates

# MoaV's libraries, as bootstrap.sh sources them (only the ones that render).
source /app/lib/common.sh
source /app/lib/keys.sh
source /app/lib/sing-box.sh
source /app/lib/xray.sh
source /app/lib/amneziawg.sh
source /app/lib/telemt.sh

say() { echo "[moav-admin] $*"; }
die() { echo "[moav-admin] reconcile failed: $*" >&2; exit 1; }
on() { [[ "${!1:-true}" == "true" ]]; }

# ----------------------------------------------------------------------------
# The package's constants. A package cannot learn a remapped host port, so the
# ports are not settings (docs/DESIGN-control-plane.md, section 1).
# ----------------------------------------------------------------------------
PORT_REALITY=4443
export PORT_SS=8388 PORT_SNELL=8389 PORT_XHTTP=2096 PORT_TELEMT=993
export SS_METHOD=2022-blake3-aes-128-gcm SNELL_OBFS=http

# The wizard's values. Anything unusable falls back to the default, and says so.
REALITY_TARGET="${REALITY_TARGET:-dl.google.com:443}"
if ! [[ "$REALITY_TARGET" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?:[0-9]{1,5}$ ]]; then
    say "REALITY_TARGET is not host:port; using dl.google.com:443"
    REALITY_TARGET=dl.google.com:443
fi
export TELEMT_TLS_DOMAIN="${TELEMT_TLS_DOMAIN:-dl.google.com}"
if ! [[ "$TELEMT_TLS_DOMAIN" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$ ]]; then
    say "TELEMT_TLS_DOMAIN is not a host name; using dl.google.com"
    TELEMT_TLS_DOMAIN=dl.google.com
fi
INITIAL_USERS="${INITIAL_USERS:-1}"
if ! [[ "$INITIAL_USERS" =~ ^([1-9]|10)$ ]]; then
    say "INITIAL_USERS is not 1 to 10; using 1"
    INITIAL_USERS=1
fi
REALITY_TARGET_HOST="${REALITY_TARGET%%:*}"
REALITY_TARGET_PORT="${REALITY_TARGET##*:}"
# telemt's config carries a public host only to print links, and the container
# prints none (moav-telemt pins show = []). A constant keeps a change of the
# node's address from changing, and restarting, the server config.
export SERVER_IP=moav.public.dappnode

# Write stdin to a file through a temporary name and a rename, mode 600.
put() {
    local dest="$1" tmp
    tmp="$(mktemp "$dest.XXXXXX")"
    cat > "$tmp"
    mv -f "$tmp" "$dest"
}

b64url() { tr '+/' '-_' | tr -d '='; }

# ----------------------------------------------------------------------------
# 1. Server identity. Made only when absent: existing state always wins, so a
#    restored backup is the same server. Everything is made whether or not its
#    protocol is switched on, so that switching it on later changes no key.
# ----------------------------------------------------------------------------
mkdir -p "$SERVER_DIR" "$STATE_DIR/users" "$STATE_DIR/admin"
chmod 700 "$STATE_DIR" "$SERVER_DIR" "$STATE_DIR/users" "$STATE_DIR/admin" 2>/dev/null || true
# MoaV's libraries look for the keys in state/keys/. The directory is state/server/.
[[ -e "$STATE_DIR/keys" ]] || ln -s server "$STATE_DIR/keys"

if [[ ! -s "$SERVER_DIR/reality.env" ]]; then
    pair="$(_keys_openssl_keypair)" || die "no X25519 key from openssl"
    priv="$(printf '%s\n' "$pair" | sed -n 1p | b64url)"
    pub="$(printf '%s\n' "$pair" | sed -n 2p | b64url)"
    [[ ${#priv} -eq 43 && ${#pub} -eq 43 ]] || die "bad Reality key length"
    put "$SERVER_DIR/reality.env" <<KEYS
REALITY_PRIVATE_KEY=$priv
REALITY_PUBLIC_KEY=$pub
REALITY_SHORT_ID=$(openssl rand -hex 4)
KEYS
    unset pair priv pub
    say "made the Reality identity"
fi
if [[ ! -s "$SERVER_DIR/shadowsocks-server.psk" ]]; then
    openssl rand -base64 16 | put "$SERVER_DIR/shadowsocks-server.psk"
    say "made the Shadowsocks-2022 key"
fi
if [[ ! -s "$SERVER_DIR/snell-server.psk" ]]; then
    openssl rand -hex 16 | put "$SERVER_DIR/snell-server.psk"
    say "made the Snell key"
fi
if [[ ! -s "$SERVER_DIR/wstunnel-path.secret" ]]; then
    openssl rand -hex 16 | put "$SERVER_DIR/wstunnel-path.secret"
    say "made the wstunnel path secret"
fi
# The AmneziaWG key pair and parameters are made by MoaV's own function, below,
# which keeps what state already holds.

source "$SERVER_DIR/reality.env"
SS_SERVER_PSK="$(cat "$SERVER_DIR/shadowsocks-server.psk")"
SNELL_SERVER_PSK="$(cat "$SERVER_DIR/snell-server.psk")"

# ----------------------------------------------------------------------------
# 2. Users. The credentials are MoaV's format (bootstrap.sh), so that its
#    generate-user.sh reads them as they are. A request to change them is made
#    here, in the same run that renders the result: one code path.
# ----------------------------------------------------------------------------
shopt -s nullglob
NAME_RE='^[A-Za-z0-9_-]{1,32}$'
mkdir -p "$STATE_DIR/revoked"; chmod 700 "$STATE_DIR/revoked" 2>/dev/null || true

# user_new <id>: a new user's universal credentials. It fails if the user is there.
user_new() {
    local id="$1"
    [[ "$id" =~ $NAME_RE ]] || die "not a user name: $id"
    mkdir "$STATE_DIR/users/$id" 2>/dev/null || die "user $id exists"
    put "$STATE_DIR/users/$id/credentials.env" <<CREDS
USER_ID=$id
USER_UUID=$(cat /proc/sys/kernel/random/uuid)
USER_PASSWORD=$(openssl rand -base64 48 | tr -d '/+=\n' | cut -c1-24)
CREATED_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)
CREDS
}

# A donated user is one the owner made for MahsaNet's pool: strangers use its link,
# so it gets the protocols named in its marker and nothing else.
is_donated() { [[ -s "$STATE_DIR/users/$1/donated" ]]; }
donated_has() { grep -qE "^DONATED_PROTOCOLS=(.*,)?$2(,.*)?\$" "$STATE_DIR/users/$1/donated" 2>/dev/null; }

ACTION="${1:-}"
[[ $# -gt 0 ]] && shift
case "$ACTION" in
    "") ;;
    create)
        (( $# > 0 )) || die "create needs a name"
        for id in "$@"; do user_new "$id"; done
        say "created $# user(s)"
        ;;
    create-donated)
        protocols="${1:-}"
        [[ $# -gt 1 && "$protocols" =~ ^(reality|xhttp|reality,xhttp|xhttp,reality)$ ]] || die "create-donated needs protocols and names"
        shift
        # Always in the order reality,xhttp, so that the marker reads the same however it was asked.
        [[ "$protocols" == *reality* && "$protocols" == *xhttp* ]] && protocols="reality,xhttp"
        for id in "$@"; do
            [[ "$id" =~ ^mahsa-[0-9]{2,4}$ ]] || die "not a donated user name: $id"
            user_new "$id"
            printf 'DONATED_PROTOCOLS=%s\n' "$protocols" | put "$STATE_DIR/users/$id/donated"
        done
        say "created $# donated user(s)"
        ;;
    revoke)
        (( $# > 0 )) || die "revoke needs a name"
        for id in "$@"; do
            [[ "$id" =~ $NAME_RE && -s "$STATE_DIR/users/$id/credentials.env" ]] || die "no such user"
        done
        for id in "$@"; do
            # Kept for audit, and out of every render: the render reads state/users/ only.
            dest="$STATE_DIR/revoked/$id-$(date -u +%Y%m%dT%H%M%SZ)"
            mv "$STATE_DIR/users/$id" "$dest"
        done
        say "revoked $# user(s)"
        ;;
    regenerate)
        id="${1:-}"
        [[ "$id" =~ $NAME_RE && -s "$STATE_DIR/users/$id/credentials.env" ]] || die "no such user"
        d="$STATE_DIR/users/$id"
        created="$(sed -n 's/^CREATED_AT=//p' "$d/credentials.env")"
        put "$d/credentials.env" <<CREDS
USER_ID=$id
USER_UUID=$(cat /proc/sys/kernel/random/uuid)
USER_PASSWORD=$(openssl rand -base64 48 | tr -d '/+=\n' | cut -c1-24)
CREATED_AT=$created
REGENERATED_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)
CREDS
        # A donated user has no Shadowsocks, Telegram or AmneziaWG secret to renew.
        if ! is_donated "$id"; then
            printf 'SS_USER_PSK=%s\n' "$(openssl rand -base64 16)" | put "$d/shadowsocks.env"
            printf 'TELEMT_SECRET=%s\n' "$(openssl rand -hex 16)" | put "$d/telemt.env"
        fi
        # A new AmneziaWG key pair, on the address the user already has.
        if [[ -s "$d/amneziawg.env" ]]; then
            unset AWG_PRIVATE_KEY AWG_PUBLIC_KEY AWG_CLIENT_IP AWG_CLIENT_IP_V6
            source "$d/amneziawg.env"
            { read -r new_priv && read -r new_pub; } < <(wg_keypair) || die "no key from openssl"
            put "$d/amneziawg.env" <<AWGENV
AWG_PRIVATE_KEY=$new_priv
AWG_PUBLIC_KEY=$new_pub
AWG_CLIENT_IP=${AWG_CLIENT_IP:-}
AWG_CLIENT_IP_V6=${AWG_CLIENT_IP_V6:-}
AWGENV
            unset new_priv new_pub AWG_PRIVATE_KEY AWG_PUBLIC_KEY
        fi
        say "regenerated a user's credentials"
        ;;
    *) die "unknown action" ;;
esac

# INITIAL_USERS is a first-start value that can be raised later. state/admin/
# initial-users holds the highest value applied, so that a user the owner has
# revoked is not made again by a restart, and a lower value deletes nobody. A
# state from before this file existed counts as having applied the highest
# userNN it holds.
applied=0
if [[ -s "$STATE_DIR/admin/initial-users" ]]; then
    applied="$(cat "$STATE_DIR/admin/initial-users")"
    [[ "$applied" =~ ^[0-9]+$ ]] || applied=0
else
    for f in "$STATE_DIR"/users/user[0-9][0-9] "$STATE_DIR"/revoked/user[0-9][0-9]-*; do
        n="$(basename "$f")"; n="${n:4:2}"; n=$((10#$n))
        (( n > applied )) && applied=$n
    done
fi
made=0
for ((i = applied + 1; i <= INITIAL_USERS; i++)); do
    id="$(printf 'user%02d' "$i")"
    [[ -d "$STATE_DIR/users/$id" ]] && continue
    user_new "$id"; made=$((made + 1))
done
(( made > 0 )) && say "created $made user(s) up to INITIAL_USERS=$INITIAL_USERS"
(( INITIAL_USERS > applied )) && applied=$INITIAL_USERS
echo "$applied" | put "$STATE_DIR/admin/initial-users"

creds=("$STATE_DIR"/users/*/credentials.env)

# Per-user secrets that are not in credentials.env, made when absent.
USER_IDS=()
for f in "${creds[@]}"; do
    id="$(basename "$(dirname "$f")")"
    USER_IDS+=("$id")
    is_donated "$id" && continue
    if [[ ! -s "$STATE_DIR/users/$id/shadowsocks.env" ]]; then
        printf 'SS_USER_PSK=%s\n' "$(openssl rand -base64 16)" | put "$STATE_DIR/users/$id/shadowsocks.env"
    fi
    telemt_generate_secret "$id" > /dev/null
done

# ----------------------------------------------------------------------------
# 3. Render, into a work directory on the same volume so that the last step is
#    a rename. MoaV's functions write to fixed directories that are variables.
# ----------------------------------------------------------------------------
WORK="$(mktemp -d "$CONFIGS/.render.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

REALITY_USERS="[]"
SS_USERS="[]"
XRAY_USERS=()
TELEMT_USERS_TOML="" TELEMT_CONNS_TOML="" TELEMT_IPS_TOML=""
TELEMT_MAX_TCP_CONNS="${TELEMT_MAX_TCP_CONNS:-100}"
TELEMT_MAX_UNIQUE_IPS="${TELEMT_MAX_UNIQUE_IPS:-10}"
for id in "${USER_IDS[@]}"; do
    unset USER_UUID USER_PASSWORD SS_USER_PSK TELEMT_SECRET
    source "$STATE_DIR/users/$id/credentials.env"
    creds_valid "${USER_UUID:-}" "${USER_PASSWORD:-}" || die "credentials for $id are malformed"
    if is_donated "$id"; then
        # Only the protocols the owner donated: Reality in sing-box, XHTTP in Xray.
        if donated_has "$id" reality; then
            REALITY_USERS="$(jq -c --arg n "$id" --arg u "$USER_UUID" \
                '. + [{name: $n, uuid: $u, flow: "xtls-rprx-vision"}]' <<< "$REALITY_USERS")"
        fi
        if donated_has "$id" xhttp; then
            XRAY_USERS+=("$(jq -cn --arg i "$USER_UUID" --arg e "${id}@moav" '{id: $i, email: $e, flow: ""}')")
        fi
        continue
    fi
    source "$STATE_DIR/users/$id/shadowsocks.env"
    source "$STATE_DIR/users/$id/telemt.env"
    REALITY_USERS="$(jq -c --arg n "$id" --arg u "$USER_UUID" \
        '. + [{name: $n, uuid: $u, flow: "xtls-rprx-vision"}]' <<< "$REALITY_USERS")"
    SS_USERS="$(jq -c --arg n "$id" --arg p "$SS_USER_PSK" \
        '. + [{name: $n, password: $p}]' <<< "$SS_USERS")"
    XRAY_USERS+=("$(jq -cn --arg i "$USER_UUID" --arg e "${id}@moav" '{id: $i, email: $e, flow: ""}')")
    TELEMT_USERS_TOML+="${id} = \"${TELEMT_SECRET}\""$'\n'
    TELEMT_CONNS_TOML+="${id} = ${TELEMT_MAX_TCP_CONNS}"$'\n'
    TELEMT_IPS_TOML+="${id} = ${TELEMT_MAX_UNIQUE_IPS}"$'\n'
done
unset USER_UUID USER_PASSWORD SS_USER_PSK TELEMT_SECRET

# --- sing-box: Reality, Shadowsocks-2022, Snell ------------------------------
(
    export LOG_LEVEL=info CLASH_API_SECRET="" DOMAIN="" \
        REALITY_USERS_JSON="$REALITY_USERS" SHADOWSOCKS_USERS_JSON="$SS_USERS" \
        TROJAN_USERS_JSON="[]" ANYTLS_USERS_JSON="[]" HYSTERIA2_USERS_JSON="[]" VLESS_WS_USERS_JSON="[]" \
        PORT_ANYTLS=8445 HYSTERIA2_OBFS_TYPE=salamander HYSTERIA2_OBFS_PASSWORD="" \
        CDN_TRANSPORT=ws CDN_WS_PATH=/ws \
        REALITY_SERVER_NAME="$REALITY_TARGET_HOST" REALITY_TARGET_HOST REALITY_TARGET_PORT \
        REALITY_PRIVATE_KEY REALITY_SHORT_ID SS_SERVER_PSK SNELL_SERVER_PSK
    # Only what the package serves stays. The template's mixed-in (an open
    # proxy on 1080), Trojan, AnyTLS, Hysteria2 and CDN inbounds need a domain
    # and a certificate, or are not published, and the Clash API is moav-singbox's
    # own business (CONTROL_PLANE.md). Nothing is written when nothing is on.
    envsubst < "$TEMPLATES/sing-box.json.template" | jq \
        --argjson reality "$(on ENABLE_REALITY && echo true || echo false)" \
        --argjson ss "$(on ENABLE_SS && echo true || echo false)" \
        --argjson snell "$(on ENABLE_SNELL && echo true || echo false)" \
        --argjson rport "$PORT_REALITY" '
        .inbounds |= map(select(
            (.tag == "vless-reality-in" and $reality)
            or (.tag == "shadowsocks-in" and $ss)
            or (.tag == "snell-in" and $snell)))
        | del(.experimental.clash_api)
        | (.inbounds[] | select(.tag == "vless-reality-in") | .listen_port) = $rport
        | select((.inbounds | length) > 0)' > "$WORK/sing-box.json"
) || die "sing-box render"

# --- Xray: XHTTP -------------------------------------------------------------
if on ENABLE_XHTTP; then
    (
        export XRAY_USERS_JSON
        XRAY_USERS_JSON="$(IFS=,; echo "${XRAY_USERS[*]}")"
        export XHTTP_REALITY_TARGET="$REALITY_TARGET" XHTTP_REALITY_TARGET_HOST="$REALITY_TARGET_HOST"
        export PORT_XHTTP REALITY_PRIVATE_KEY REALITY_SHORT_ID
        envsubst < "$TEMPLATES/xray.json.template" | jq . > "$WORK/xray.json"
    ) || die "xray render"
fi

# --- AmneziaWG ---------------------------------------------------------------
# generate_amneziawg_config makes the server key pair and the obfuscation
# parameters when state has none, and keeps them when it has. It runs whether or
# not AmneziaWG is on, so that the keys exist. Each peer's key and address are
# in state, so a re-render gives every user the same ones.
AWG_CONFIG_DIR="$WORK/amneziawg"
ensure_dir "$AWG_CONFIG_DIR"
generate_amneziawg_config > /dev/null
# A new user's address is the next one after those already in the config being
# built, so every user that has an address of their own goes in first: otherwise a
# new user could be handed an address that is still to be added for someone else.
NEW_PEERS=()
for id in "${USER_IDS[@]}"; do
    is_donated "$id" && continue
    if [[ -s "$STATE_DIR/users/$id/amneziawg.env" ]]; then
        amneziawg_add_peer "$id" > /dev/null || die "AmneziaWG peer for $id"
    else
        NEW_PEERS+=("$id")
    fi
done
for id in "${NEW_PEERS[@]}"; do
    amneziawg_add_peer "$id" > /dev/null || die "AmneziaWG peer for $id"
done

# --- telemt ------------------------------------------------------------------
TELEMT_CONFIG_DIR="$WORK/telemt"
ensure_dir "$TELEMT_CONFIG_DIR"
telemt_write_config > /dev/null

# --- install -----------------------------------------------------------------
# A config is installed through a temporary name and a rename, so that a service
# that starts the moment the file exists reads a whole one. Directories 750 and
# files 640: uid 2000 owns them, and moav-awg reads through gid 2000.
install_cfg() {
    local src="$1" dest="$2" mode="${3:-640}" dir tmp
    dir="$(dirname "$dest")"
    mkdir -p "$dir"; chmod 750 "$dir"
    if [[ -f "$dest" ]] && cmp -s "$src" "$dest"; then chmod "$mode" "$dest"; return 0; fi
    tmp="$(mktemp "$dest.XXXXXX")"
    cat "$src" > "$tmp"; chmod "$mode" "$tmp"
    mv -f "$tmp" "$dest"
}
remove_cfg() {
    local f
    for f in "$@"; do rm -f "$f"; rmdir "$(dirname "$f")" 2>/dev/null || true; done
}

if [[ -s "$WORK/sing-box.json" ]]; then
    install_cfg "$WORK/sing-box.json" "$CONFIGS/sing-box/config.json"
else
    remove_cfg "$CONFIGS/sing-box/config.json"
fi
if on ENABLE_XHTTP; then
    install_cfg "$WORK/xray.json" "$CONFIGS/xray/config.json"
else
    remove_cfg "$CONFIGS/xray/config.json"
fi
if on ENABLE_AMNEZIAWG; then
    # server.pub is public, and MoaV's generate-user.sh reads it for every bundle.
    install_cfg "$WORK/amneziawg/awg0.conf" "$CONFIGS/amneziawg/awg0.conf"
    install_cfg "$WORK/amneziawg/server.pub" "$CONFIGS/amneziawg/server.pub" 644
else
    remove_cfg "$CONFIGS/amneziawg/awg0.conf" "$CONFIGS/amneziawg/server.pub"
fi
if on ENABLE_TELEMT; then
    install_cfg "$WORK/telemt/config.toml" "$CONFIGS/telemt/config.toml"
else
    remove_cfg "$CONFIGS/telemt/config.toml"
fi
# wstunnel forwards to AmneziaWG and to nothing else, so it is on only when both are.
if on ENABLE_WSTUNNEL && on ENABLE_AMNEZIAWG; then
    install_cfg "$SERVER_DIR/wstunnel-path.secret" "$CONFIGS/wstunnel/path.secret"
else
    remove_cfg "$CONFIGS/wstunnel/path.secret"
fi

# ----------------------------------------------------------------------------
# 4. The generation: a digest of what is installed. It changes when a config
#    does and not otherwise, so a restart of moav-admin restarts nothing. It is
#    written last, and the protocol containers wait for it before they start.
# ----------------------------------------------------------------------------
gen="$(cd "$CONFIGS" && find sing-box xray amneziawg telemt wstunnel -type f 2>/dev/null \
        | LC_ALL=C sort | xargs -r sha256sum | sha256sum | cut -c1-32)"
if [[ "$(cat "$CONFIGS/.generation" 2>/dev/null || true)" != "$gen" ]]; then
    # Readable by every protocol container, moav-awg included (root, without
    # DAC_OVERRIDE, so the mode is what lets it in): set before the rename.
    tmp="$(mktemp "$CONFIGS/.generation.XXXXXX")"
    printf '%s\n' "$gen" > "$tmp"; chmod 644 "$tmp"
    mv -f "$tmp" "$CONFIGS/.generation"
    say "configs changed: generation ${gen:0:8}"
else
    say "configs unchanged: generation ${gen:0:8}"
fi
