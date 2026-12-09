#!/usr/bin/env python3
"""Derive the DMS dashboards from MoaV's sing-box, Xray, AmneziaWG and telemt dashboards.

MoaV stays the single source for the panels. This script fetches each MoaV
dashboard at the release pinned in dappnode_package.json, checks its SHA-256,
and applies the changes DMS needs:

  * datasource uid "prometheus" -> DMS's Prometheus datasource
  * dashboard uid prefixed with the package short name, so the DMS manager
    imports it unchanged

Everything else is kept as is. None of the dashboards filters on a `job` label.

Usage:
    scripts/gen-dms-dashboards.py            # rewrite the *-grafana-dashboard.json files
    scripts/gen-dms-dashboards.py --check    # fail if a committed file is stale
    scripts/gen-dms-dashboards.py --source-dir path/to/dashboards   # no network

After bumping MoaV, update the SHA-256 values below and run the script again.
"""

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent.parent

SOURCE_DIR = "configs/monitoring/grafana/provisioning/dashboards"
# MoaV file name -> (SHA-256, uid suffix, output file name).
DASHBOARDS = {
    "singbox.json": (
        "c1d3744c98e1558bc20a7d3a2839e74cbd608877271d6f40789542a5c180e289",
        "singbox",
        "singbox-grafana-dashboard.json",
    ),
    "xray.json": (
        "da66df56ca40527ac2990acd37365fd37d5ed6eeebaac5751bcef956a9fcdb3b",
        "xray",
        "xray-grafana-dashboard.json",
    ),
    "amneziawg.json": (
        "05c72919818c945ebb3df498646bf752c0d8a4f02c8b9e91a187a362447e1dbd",
        "amneziawg",
        "amneziawg-grafana-dashboard.json",
    ),
    "telemt.json": (
        "e238dd77648cb816958f457335146abfb5e48f03d3ba146220cbfbe326455226",
        "telemt",
        "telemt-grafana-dashboard.json",
    ),
}

MOAV_DATASOURCE_UID = "prometheus"
# Grafana derives this from the datasource name "Prometheus" that DMS
# provisions without a uid. See docs/RESEARCH-ANSWERS.md, Q8.
DMS_DATASOURCE_UID = "PBFA97CFB590B2093"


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


def load_source(name, expected_sha256, local_dir, version):
    if local_dir:
        raw = (Path(local_dir) / name).read_bytes()
    else:
        url = f"https://raw.githubusercontent.com/MotherofallVPNs/MoaV/{version}/{SOURCE_DIR}/{name}"
        with urllib.request.urlopen(url, timeout=30) as resp:
            raw = resp.read()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_sha256:
        sys.exit(
            f"MoaV's {name} at {version} has sha256 {digest}, expected {expected_sha256}.\n"
            "Review the upstream change, then update DASHBOARDS."
        )
    return json.loads(raw)


def rewrite_datasources(node, name):
    """Point every Prometheus datasource reference at DMS. Returns the count."""
    count = 0
    if isinstance(node, dict):
        ds = node.get("datasource")
        if isinstance(ds, dict) and ds.get("type") == "prometheus":
            if ds.get("uid") != MOAV_DATASOURCE_UID:
                sys.exit(f"{name}: unexpected datasource uid in the MoaV dashboard: {ds!r}")
            ds["uid"] = DMS_DATASOURCE_UID
            count += 1
        elif isinstance(ds, str):
            # The legacy name form would have to resolve by name on DMS.
            sys.exit(f"{name}: unsupported datasource reference in the MoaV dashboard: {ds!r}")
        for value in node.values():
            count += rewrite_datasources(value, name)
    elif isinstance(node, list):
        for value in node:
            count += rewrite_datasources(value, name)
    return count


def build(local_dir=None):
    """Return {output file name: generated text}."""
    man = manifest()
    version = moav_version(man)
    generated = {}
    for name, (sha256, uid_suffix, output) in DASHBOARDS.items():
        dashboard = load_source(name, sha256, local_dir, version)
        if "__inputs" in dashboard:
            sys.exit(f"{name}: the MoaV dashboard uses __inputs, which the DMS manager does not substitute")
        if rewrite_datasources(dashboard, name) == 0:
            sys.exit(f"{name}: no Prometheus datasource references found; has the MoaV dashboard changed shape?")
        dashboard["uid"] = f"{short_name(man['name'])}-{uid_suffix}"
        dashboard["id"] = None
        generated[output] = json.dumps(dashboard, indent=2, ensure_ascii=False) + "\n"
    return generated


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source-dir", help="local directory holding MoaV's dashboards (skips the download)")
    parser.add_argument("--check", action="store_true", help="exit 1 if a committed dashboard differs")
    args = parser.parse_args()

    stale = []
    for output, text in build(args.source_dir).items():
        path = PACKAGE_DIR / output
        if args.check:
            if not path.exists() or path.read_text() != text:
                stale.append(output)
            else:
                print(f"{output} is up to date")
            continue
        path.write_text(text)
        print(f"wrote {output} ({len(text)} bytes)")
    if stale:
        sys.exit(f"stale: {', '.join(stale)}; run scripts/gen-dms-dashboards.py")


if __name__ == "__main__":
    main()
