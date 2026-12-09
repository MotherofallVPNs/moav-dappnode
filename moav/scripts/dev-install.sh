#!/usr/bin/env bash
# Build this package and install it on a DappNode without IPFS.
#
# Run it ON the node, as root, from a copy of this package directory:
#
#   rsync -a --delete moav/ root@<node>:/root/moav-build/
#   ssh root@<node> /root/moav-build/scripts/dev-install.sh
#
# It uses DAPPMANAGER's own development path (`packageInstallDev`, 0.2.128 and
# later): the images are built here, handed over as one `docker save` tarball
# through POST /upload, and installed with POST /rpc. Nothing is uploaded to
# IPFS and nothing is published. The package shows up under "My custom
# packages". Run it again to replace an installed build; volumes are kept.
#
# Both endpoints want an admin browser session. Root on the node can mint one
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
trap 'rm -rf "$WORK"' EXIT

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

log "uploading $(du -h "$WORK/images.tar" | cut -f1) to $API/upload"
FILE_ID="$(api --fail-with-body --form "file=@$WORK/images.tar" "$API/upload")"
[[ "$FILE_ID" =~ ^[A-Za-z0-9_-]+$ ]] || die "unexpected answer from /upload: $FILE_ID"

python3 -I scripts/dev-release.py "$FILE_ID" > "$WORK/request.json"

log "installing (packageInstallDev)"
api --fail-with-body --header 'Content-Type: application/json' \
    --data-binary "@$WORK/request.json" "$API/rpc" > "$WORK/response.json"

# /rpc answers 200 with {"error": ...} when the call fails.
python3 -I - "$WORK/response.json" <<'PY'
import json, sys
response = json.load(open(sys.argv[1]))
if "error" in response:
    error = response["error"]
    sys.exit("[dev-install] ERROR: " + str(error.get("message")) + "\n" + str(error.get("data", "")))
PY

log "installed; containers:"
docker ps --filter "label=dappnode.dnp.dnpName=$(python3 -I -c 'import json; print(json.load(open("dappnode_package.json"))["name"])')" \
    --format '  {{.Names}}  {{.Status}}'
