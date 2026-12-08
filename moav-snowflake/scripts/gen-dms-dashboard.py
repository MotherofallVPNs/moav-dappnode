#!/usr/bin/env python3
"""Derive the DMS dashboard from MoaV's Snowflake dashboard.

MoaV stays the single source for the panels. This script fetches MoaV's
dashboard at the release pinned in dappnode_package.json, checks its SHA-256,
and applies the changes DMS needs:

  * datasource uid "prometheus" -> DMS's Prometheus datasource
  * dashboard uid prefixed with the package short name, so the DMS manager
    imports it unchanged

Everything else, including the `job="snowflake-proxy"` filter, is kept as is.
prometheus-targets.json sets that job label on the proxy target.

Usage:
    scripts/gen-dms-dashboard.py            # rewrite snowflake-grafana-dashboard.json
    scripts/gen-dms-dashboard.py --check    # fail if the committed file is stale
    scripts/gen-dms-dashboard.py --source path/to/snowflake.json   # no network

After bumping MoaV, update SOURCE_SHA256 below and run the script again.
"""

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent.parent
OUTPUT = PACKAGE_DIR / "snowflake-grafana-dashboard.json"

SOURCE_PATH = "configs/monitoring/grafana/provisioning/dashboards/snowflake.json"
SOURCE_SHA256 = "f5890294285dbf6fe8fcee2efda15ab4ef7515e7ac2fcbad39cd3f2c4d9dd28d"

MOAV_DATASOURCE_UID = "prometheus"
# Grafana derives this from the datasource name "Prometheus" that DMS
# provisions without a uid. See docs/RESEARCH-ANSWERS.md, Q8.
DMS_DATASOURCE_UID = "PBFA97CFB590B2093"

UID_SUFFIX = "overview"


def manifest():
    return json.loads((PACKAGE_DIR / "dappnode_package.json").read_text())


def moav_version(man):
    for upstream in man.get("upstream", []):
        if upstream["repo"] == "MotherofallVPNs/MoaV":
            return upstream["version"]
    sys.exit("dappnode_package.json has no MotherofallVPNs/MoaV upstream entry")


def short_name(dnp_name):
    """The DMS manager's getShortDnpName."""
    for suffix in (".dnp.dappnode.eth", ".dappnode.eth", ".eth"):
        if dnp_name.endswith(suffix):
            return dnp_name[: -len(suffix)]
    return dnp_name


def load_source(local_path, version):
    if local_path:
        raw = Path(local_path).read_bytes()
    else:
        url = f"https://raw.githubusercontent.com/MotherofallVPNs/MoaV/{version}/{SOURCE_PATH}"
        with urllib.request.urlopen(url, timeout=30) as resp:
            raw = resp.read()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != SOURCE_SHA256:
        sys.exit(
            f"MoaV dashboard at {version} has sha256 {digest}, expected {SOURCE_SHA256}.\n"
            "Review the upstream change, then update SOURCE_SHA256."
        )
    return json.loads(raw)


def rewrite_datasources(node):
    """Point every Prometheus datasource reference at DMS. Returns the count."""
    count = 0
    if isinstance(node, dict):
        ds = node.get("datasource")
        if isinstance(ds, dict) and ds.get("type") == "prometheus":
            if ds.get("uid") != MOAV_DATASOURCE_UID:
                sys.exit(f"unexpected datasource uid in the MoaV dashboard: {ds!r}")
            ds["uid"] = DMS_DATASOURCE_UID
            count += 1
        elif isinstance(ds, str):
            # The legacy name form would have to resolve by name on DMS.
            sys.exit(f"unsupported datasource reference in the MoaV dashboard: {ds!r}")
        for value in node.values():
            count += rewrite_datasources(value)
    elif isinstance(node, list):
        for value in node:
            count += rewrite_datasources(value)
    return count


def build(local_path=None):
    man = manifest()
    dashboard = load_source(local_path, moav_version(man))

    if "__inputs" in dashboard:
        sys.exit("the MoaV dashboard uses __inputs, which the DMS manager does not substitute")
    if rewrite_datasources(dashboard) == 0:
        sys.exit("no Prometheus datasource references found; has the MoaV dashboard changed shape?")

    dashboard["uid"] = f"{short_name(man['name'])}-{UID_SUFFIX}"
    dashboard["id"] = None
    return json.dumps(dashboard, indent=2, ensure_ascii=False) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", help="local copy of MoaV's snowflake.json (skips the download)")
    parser.add_argument("--check", action="store_true", help="exit 1 if the committed dashboard differs")
    args = parser.parse_args()

    generated = build(args.source)
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text() != generated:
            sys.exit(f"{OUTPUT.name} is stale; run scripts/gen-dms-dashboard.py")
        print(f"{OUTPUT.name} is up to date")
        return
    OUTPUT.write_text(generated)
    print(f"wrote {OUTPUT.name} ({len(generated)} bytes)")


if __name__ == "__main__":
    main()
