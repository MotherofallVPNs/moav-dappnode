#!/usr/bin/env bash
# Build this package and install it on a DappNode without IPFS.
#
# Run it ON the node, as root, from a copy of this package directory:
#
#   rsync -a --delete moav-snowflake/ root@<node>:/root/moav-snowflake-build/
#   ssh root@<node> /root/moav-snowflake-build/scripts/dev-install.sh
#
# It uses DAPPMANAGER's own development path (`packageInstallDev`, 0.2.128 and
# later): the images are built here, handed over as one `docker save` tarball
# through POST /upload, and installed with POST /rpc. Nothing is uploaded to
# IPFS and nothing is published. The package shows up under "My custom
# packages". Run it again to replace an installed build; volumes are kept.
#
# The same script as the `moav` package's. /rpc takes 100 kB at most, and the
# manifest carries the dashboard. This package's request is about 38 kB and
# goes to /rpc; one over the limit would go to POST /mcp, the MCP tool
# `dappnode_install_dev_package`. DAPPMANAGER lists that tool only while
# "mutating MCP tools" are allowed on the node. If they are not, this script
# allows them for the one call and puts the setting back.
#
# Every endpoint wants an admin browser session. Root on the node can mint one
# from the sessions secret in DNCORE, so no password is asked for. The cookie
# lives in a shell variable for the length of this run: it is not written to
# disk and not put on a command line.
#
# Needs docker (with compose and buildx), curl and python3 on the node.
set -euo pipefail

PKG="$(cd "$(dirname "$0")/.." && pwd)"
DAPPMANAGER="DAppNodeCore-dappmanager.dnp.dappnode.eth"
SESSION_SECONDS=900

log() { echo "[dev-install] $*"; }
die() { echo "[dev-install] ERROR: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run as root on the DappNode host"
for tool in docker curl python3; do
    command -v "$tool" >/dev/null || die "$tool is not installed"
done
docker inspect "$DAPPMANAGER" >/dev/null 2>&1 || die "$DAPPMANAGER is not running; is this a DappNode?"

WORK="$(mktemp -d)"
# Set while this script has switched mutating MCP tools on, see below.
RESTORE_MCP_MUTATING=""
cleanup() {
    if [ -n "$RESTORE_MCP_MUTATING" ]; then
        RESTORE_MCP_MUTATING=""
        rpc '{"method":"mcpMutatingToolsSet","params":[{"enabled":false}]}' >/dev/null \
            || echo "[dev-install] WARNING: could not switch mutating MCP tools off again; do it in the DappNode UI" >&2
    fi
    rm -rf "$WORK"
}
trap cleanup EXIT

cd "$PKG"
mapfile -t IMAGES < <(python3 -I scripts/dev-release.py --images)

log "building ${#IMAGES[@]} images"
docker compose build

# One tarball with every service image, tagged <service>.<dnpName>:<version>.
# DAPPMANAGER refuses a tarball with a tag missing or a tag too many.
log "saving ${IMAGES[*]}"
docker save -o "$WORK/images.tar" "${IMAGES[@]}"

API="http://$(docker inspect "$DAPPMANAGER" \
    --format '{{(index .NetworkSettings.Networks "dncore_network").IPAddress}}')"

# cookie-session: the value is base64 JSON, the signature is keygrip's over
# "<name>=<value>". Printed as a curl config line so it never reaches argv.
COOKIE_CONFIG="$(docker exec -i -e SESSION_SECONDS="$SESSION_SECONDS" "$DAPPMANAGER" node - <<'JS'
const fs = require("fs");
const Keygrip = require("/usr/src/app/node_modules/keygrip");
const dir = "/usr/src/app/DNCORE";
const secret = fs.readFileSync(`${dir}/sessions-secret-key.txt`, "utf8").trim();
const username = Object.keys(JSON.parse(fs.readFileSync(`${dir}/admin-passwords.json`, "utf8")))[0];
if (!username) throw Error("no admin is registered on this DappNode yet");
const session = { isAdmin: true, username, expires: Date.now() + 1000 * Number(process.env.SESSION_SECONDS) };
const value = Buffer.from(JSON.stringify(session)).toString("base64");
const signature = new Keygrip([secret]).sign(`express:sess=${value}`);
console.log(`header = "Cookie: express:sess=${value}; express:sess.sig=${signature}"`);
JS
)"
[ -n "$COOKIE_CONFIG" ] || die "could not mint an admin session"

api() { printf '%s\n' "$COOKIE_CONFIG" | curl --silent --show-error --config - "$@"; }
# One JSON-RPC call to /rpc. $1 is the body, or @file.
rpc() { api --fail-with-body --header 'Content-Type: application/json' --data-binary "$1" "$API/rpc"; }

log "uploading $(du -h "$WORK/images.tar" | cut -f1) to $API/upload"
FILE_ID="$(api --fail-with-body --form "file=@$WORK/images.tar" "$API/upload")"
[[ "$FILE_ID" =~ ^[A-Za-z0-9_-]+$ ]] || die "unexpected answer from /upload: $FILE_ID"

TRANSPORT="$(python3 -I scripts/dev-release.py --transport "$FILE_ID")"
if [ "$TRANSPORT" = rpc ]; then
    python3 -I scripts/dev-release.py "$FILE_ID" > "$WORK/request.json"
    log "installing (packageInstallDev, through /rpc)"
    rpc "@$WORK/request.json" > "$WORK/response.json"
else
    python3 -I scripts/dev-release.py --mcp "$FILE_ID" > "$WORK/request.json"
    log "the request is $(wc -c < "$WORK/request.json") bytes, over the limit of /rpc; installing through /mcp"
    MUTATING="$(rpc '{"method":"mcpApiKeyGet","params":[]}' \
        | python3 -I -c 'import json, sys; print(json.load(sys.stdin)["result"]["mutatingToolsEnabled"])')"
    if [ "$MUTATING" != True ]; then
        log "allowing mutating MCP tools for this call"
        RESTORE_MCP_MUTATING=1
        rpc '{"method":"mcpMutatingToolsSet","params":[{"enabled":true}]}' >/dev/null
    fi
    # One stateless request; the answer comes back as an event stream.
    api --fail-with-body --header 'Content-Type: application/json' \
        --header 'Accept: application/json, text/event-stream' \
        --data-binary "@$WORK/request.json" "$API/mcp" > "$WORK/response.json"
    if [ -n "$RESTORE_MCP_MUTATING" ]; then
        RESTORE_MCP_MUTATING=""
        rpc '{"method":"mcpMutatingToolsSet","params":[{"enabled":false}]}' >/dev/null
        log "mutating MCP tools are off again"
    fi
fi

# /rpc answers 200 with {"error": ...} when the call fails. /mcp answers 200
# with `data:` lines, and a failed tool call is a result marked isError.
python3 -I - "$WORK/response.json" <<'PY'
import json, sys
raw = open(sys.argv[1]).read()
answers = [json.loads(line[5:]) for line in raw.splitlines() if line.startswith("data:")] or [json.loads(raw)]
for answer in answers:
    if "error" in answer:
        error = answer["error"]
        sys.exit("[dev-install] ERROR: " + str(error.get("message")) + "\n" + str(error.get("data", "")))
    result = answer.get("result")
    if isinstance(result, dict) and result.get("isError"):
        sys.exit("[dev-install] ERROR: " + " ".join(part.get("text", "") for part in result.get("content", [])))
PY

log "installed; containers:"
docker ps --filter "label=dappnode.dnp.dnpName=$(python3 -I -c 'import json; print(json.load(open("dappnode_package.json"))["name"])')" \
    --format '  {{.Names}}  {{.Status}}'
