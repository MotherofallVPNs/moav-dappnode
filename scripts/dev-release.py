#!/usr/bin/env python3
"""Build the request for DAPPMANAGER's IPFS-free install, `packageInstallDev`.

Run from inside a package directory (dev-install.sh does the cd). The same
script serves moav, moav-snowflake and moav-conduit.

A release fetched from IPFS has its extra files folded into the manifest by
DAPPMANAGER (`joinFilesInManifest` in packages/installer): the disclaimer, the
getting-started text, the Prometheus targets and the Grafana dashboards. The DMS
manager reads the last two back from `/package-manifest/<dnpName>`.

`packageInstallDev` takes the manifest as it is given and folds nothing, so a
bare `dappnode_package.json` installs a package with no disclaimer and no
monitoring. This script does the folding, with the same file patterns and the
same field shapes, and prints the request body.

There are two ways in, and the same call behind both. `POST /rpc` takes 100 kB
at most, and the dashboards alone can be close to that. `POST /mcp` takes far
more; there the call is the MCP tool `dappnode_install_dev_package`.

Stdlib only. Used by dev-install.sh; see docs/INSTALL.md.

    dev-release.py <imageFileId>               the /rpc body; fails if over its limit
    dev-release.py --mcp <imageFileId>         the /mcp body
    dev-release.py --transport <imageFileId>   "rpc" if the /rpc body fits, else "mcp"
    dev-release.py --images                    the image tags the tarball must hold
"""

import json
import re
import sys
from pathlib import Path

# The package is the current directory: dev-install.sh changes into it first.
PKG = Path.cwd()
# DNP_DAPPMANAGER packages/dappmanager/src/api/startHttpApi.ts: /rpc is parsed
# with body-parser's default limit, /mcp with one image-upload chunk (1 MiB as
# base64) plus 256 kB.
RPC_BODY_LIMIT = 100 * 1024
MCP_BODY_LIMIT = -(-1024 * 1024 // 3) * 4 + 256 * 1024

# DNP_DAPPMANAGER packages/types/src/releaseFiles.ts. Only the package root is
# scanned, as on a node.
PATTERNS = {
    "manifest": r"dappnode_package.*\.json$",
    "compose": r"compose.*\.yml$",
    "setupWizard": r"setup-wizard\..*json$",
    "disclaimer": r"(?i)disclaimer\.md$",
    "gettingStarted": r"(?i)getting.*started\.md$",
    "prometheusTargets": r".*prometheus-targets.json$",
    "grafanaDashboards": r".*grafana-dashboard.json$",
}


def find(file_id, multiple=False, optional=False):
    names = sorted(p.name for p in PKG.iterdir() if p.is_file() and re.search(PATTERNS[file_id], p.name))
    if multiple:
        return [PKG / n for n in names]
    if optional and not names:
        return None
    if len(names) != 1:
        sys.exit(f"dev-release: expected one {file_id} file in {PKG}, found {names}")
    return PKG / names[0]


def release_manifest():
    if not (PKG / "dappnode_package.json").is_file():
        sys.exit(f"dev-release: {PKG} is not a package directory (no dappnode_package.json)")
    manifest = json.loads(find("manifest").read_text())
    # The relay packages are not an exit and ship no disclaimer; moav does.
    disclaimer = find("disclaimer", optional=True)
    if disclaimer:
        manifest["disclaimer"] = {"message": disclaimer.read_text()}
    manifest["gettingStarted"] = find("gettingStarted").read_text()
    manifest["prometheusTargets"] = json.loads(find("prometheusTargets").read_text())
    dashboards = [json.loads(p.read_text()) for p in find("grafanaDashboards", multiple=True)]
    if dashboards:
        manifest["grafanaDashboards"] = dashboards
    return manifest


def image_tags(manifest):
    """`<service>.<dnpName>:<version>`, the tag DAPPMANAGER forces on every service."""
    services = re.findall(r"^  ([A-Za-z0-9_-]+):\s*$", find("compose").read_text(), re.M)
    return [f"{service}.{manifest['name']}:{manifest['version']}" for service in services]


def install_params(manifest, image_file_id):
    return {
        "manifest": manifest,
        # Both are parsed as YAML on the node; JSON is YAML.
        "compose": find("compose").read_text(),
        "setupWizard": find("setupWizard").read_text(),
        "imageFileId": image_file_id,
    }


def rpc_body(manifest, image_file_id):
    request = {"method": "packageInstallDev", "params": [install_params(manifest, image_file_id)]}
    return json.dumps(request, separators=(",", ":"))


def mcp_body(manifest, image_file_id):
    """The same call as one stateless MCP request. The tool is listed only
    while the node allows mutating MCP tools; dev-install.sh sees to that."""
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "dappnode_install_dev_package", "arguments": install_params(manifest, image_file_id)},
    }
    return json.dumps(request, separators=(",", ":"))


def main():
    args = sys.argv[1:]
    mode = "rpc"
    if args and args[0] in ("--images", "--mcp", "--transport"):
        mode = args.pop(0)[2:]
    if len(args) != (0 if mode == "images" else 1) or args and args[0].startswith("-"):
        sys.exit(__doc__)
    manifest = release_manifest()
    if mode == "images":
        print("\n".join(image_tags(manifest)))
        return
    rpc = rpc_body(manifest, args[0])
    fits = len(rpc.encode()) <= RPC_BODY_LIMIT
    if mode == "transport":
        print("rpc" if fits else "mcp")
        return
    if mode == "rpc":
        # Say so here and not as an HTTP 413.
        if not fits:
            sys.exit(
                f"dev-release: the request is {len(rpc.encode())} bytes, over the {RPC_BODY_LIMIT} byte limit of /rpc; "
                "use --mcp"
            )
        sys.stdout.write(rpc)
        return
    mcp = mcp_body(manifest, args[0])
    if len(mcp.encode()) > MCP_BODY_LIMIT:
        sys.exit(f"dev-release: the request is {len(mcp.encode())} bytes, over the {MCP_BODY_LIMIT} byte limit of /mcp")
    sys.stdout.write(mcp)


if __name__ == "__main__":
    main()
