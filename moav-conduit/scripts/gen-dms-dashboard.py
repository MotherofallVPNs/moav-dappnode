#!/usr/bin/env python3
"""Derive the DMS dashboard from MoaV's Conduit dashboard.

MoaV stays the single source for the panels. This script fetches MoaV's
dashboard at the release pinned below (MOAV_VERSION; the manifest's upstream
list holds Conduit only), checks its SHA-256,
and applies the changes DMS needs:

  * datasource uid "prometheus" -> DMS's Prometheus datasource
  * dashboard uid prefixed with the package short name, so the DMS manager
    imports it unchanged
  * the two lifetime panels read this package's exporter series
    (moav_conduit_relayed_bytes_total) instead of MoaV's
    conduit_bytes_*_lifetime, which come from a Prometheus recording rule that
    DMS cannot load

Everything else, including the native conduit_* queries, is kept as is.

Usage:
    scripts/gen-dms-dashboard.py            # rewrite conduit-grafana-dashboard.json
    scripts/gen-dms-dashboard.py --check    # fail if the committed file is stale
    scripts/gen-dms-dashboard.py --source path/to/conduit.json   # no network

After bumping MoaV, update SOURCE_SHA256 below and run the script again.
"""

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent.parent
OUTPUT = PACKAGE_DIR / "conduit-grafana-dashboard.json"

MOAV_VERSION = "v2.5.2"
SOURCE_PATH = "configs/monitoring/grafana/provisioning/dashboards/conduit.json"
SOURCE_SHA256 = "6e393ff7a40b313d21131d71636fa519c4b3230a3bbf0a3b48114489e9fa9f29"

MOAV_DATASOURCE_UID = "prometheus"
# Grafana derives this from the datasource name "Prometheus" that DMS
# provisions without a uid. See docs/RESEARCH-ANSWERS.md, Q8.
DMS_DATASOURCE_UID = "PBFA97CFB590B2093"

UID_SUFFIX = "overview"

# MoaV expression -> this package's. Each must occur, or MoaV's dashboard has
# changed shape and the script stops.
EXPR_REWRITES = {
    "sum(conduit_bytes_downloaded_lifetime)": 'sum(moav_conduit_relayed_bytes_total{direction="downloaded"})',
    "sum(conduit_bytes_uploaded_lifetime)": 'sum(moav_conduit_relayed_bytes_total{direction="uploaded"})',
}


def manifest():
    return json.loads((PACKAGE_DIR / "dappnode_package.json").read_text())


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


def rewrite_exprs(node, seen):
    if isinstance(node, dict):
        expr = node.get("expr")
        if expr in EXPR_REWRITES:
            node["expr"] = EXPR_REWRITES[expr]
            seen.add(expr)
        for value in node.values():
            rewrite_exprs(value, seen)
    elif isinstance(node, list):
        for value in node:
            rewrite_exprs(value, seen)


def build(local_path=None):
    man = manifest()
    dashboard = load_source(local_path, MOAV_VERSION)

    if "__inputs" in dashboard:
        sys.exit("the MoaV dashboard uses __inputs, which the DMS manager does not substitute")
    if rewrite_datasources(dashboard) == 0:
        sys.exit("no Prometheus datasource references found; has the MoaV dashboard changed shape?")
    seen = set()
    rewrite_exprs(dashboard, seen)
    if seen != set(EXPR_REWRITES):
        sys.exit(f"MoaV's dashboard no longer holds these lifetime queries: {sorted(set(EXPR_REWRITES) - seen)}")

    dashboard["uid"] = f"{short_name(man['name'])}-{UID_SUFFIX}"
    dashboard["id"] = None
    return json.dumps(dashboard, indent=2, ensure_ascii=False) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", help="local copy of MoaV's conduit.json (skips the download)")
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
