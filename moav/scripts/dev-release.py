#!/usr/bin/env python3
"""Build the request for DAPPMANAGER's IPFS-free install, `packageInstallDev`.

A release fetched from IPFS has its extra files folded into the manifest by
DAPPMANAGER (`joinFilesInManifest` in packages/installer): the disclaimer, the
getting-started text, the Prometheus targets and the Grafana dashboards. The DMS
manager reads the last two back from `/package-manifest/<dnpName>`.

`packageInstallDev` takes the manifest as it is given and folds nothing, so a
bare `dappnode_package.json` installs a package with no disclaimer and no
monitoring. This script does the folding, with the same file patterns and the
same field shapes, and prints the JSON-RPC body for `POST /rpc`.

Stdlib only. Used by dev-install.sh; see ../README.md, "Install on a node".

    dev-release.py <imageFileId>     the request body, on stdout
    dev-release.py --images          the image tags the tarball must hold
"""

import json
import re
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
RPC_BODY_LIMIT = 100 * 1024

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


def find(file_id, multiple=False):
    names = sorted(p.name for p in PKG.iterdir() if p.is_file() and re.search(PATTERNS[file_id], p.name))
    if multiple:
        return [PKG / n for n in names]
    if len(names) != 1:
        sys.exit(f"dev-release: expected one {file_id} file in {PKG}, found {names}")
    return PKG / names[0]


def release_manifest():
    manifest = json.loads(find("manifest").read_text())
    manifest["disclaimer"] = {"message": find("disclaimer").read_text()}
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


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    manifest = release_manifest()
    if sys.argv[1] == "--images":
        print("\n".join(image_tags(manifest)))
        return
    request = {
        "method": "packageInstallDev",
        "params": [
            {
                "manifest": manifest,
                # Both are parsed as YAML on the node; JSON is YAML.
                "compose": find("compose").read_text(),
                "setupWizard": find("setupWizard").read_text(),
                "imageFileId": sys.argv[1],
            }
        ],
    }
    body = json.dumps(request, separators=(",", ":"))
    # DAPPMANAGER parses /rpc with body-parser's default limit, 100 kB. The two
    # dashboards are most of the body, so say so here and not as an HTTP 413.
    if len(body.encode()) > RPC_BODY_LIMIT:
        sys.exit(f"dev-release: the request is {len(body.encode())} bytes, over the {RPC_BODY_LIMIT} byte limit of /rpc")
    sys.stdout.write(body)


if __name__ == "__main__":
    main()
