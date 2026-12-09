#!/usr/bin/env python3
"""Offline checks for the moav-conduit package.

Mirrors the DappNode rules this package depends on (docs/RESEARCH-ANSWERS.md)
plus the decisions in docs/DECISIONS.md, so a mistake is caught before a build.
It does not replace DAPPMANAGER's own validation on a node.

Needs PyYAML. Run from anywhere:  moav-conduit/scripts/validate.py
"""

import json
import re
import sys
from pathlib import Path

import yaml

PKG = Path(__file__).resolve().parent.parent

# Relay defaults: upstream's own are 40 Mbit/s and 50 clients.
DEFAULT_BANDWIDTH, DEFAULT_CLIENTS, MAX_CLIENTS = "40", "50", 1000
# docs/DECISIONS.md, section 6.
DMS_DATASOURCE_UID = "PBFA97CFB590B2093"

# DNP_DAPPMANAGER packages/types/src/compose.ts (dockerComposeSafeKeys).
SAFE_SERVICE_KEYS = {
    "cap_add", "cap_drop", "command", "depends_on", "devices", "entrypoint",
    "environment", "expose", "extra_hosts", "healthcheck", "labels", "logging",
    "network_mode", "networks", "ports", "privileged", "restart",
    "stop_grace_period", "stop_signal", "user", "volumes", "working_dir",
    "security_opt", "image", "build", "pid", "container_name", "dns", "ulimits",
    "deploy", "shm_size",
}
# DNP_DAPPMANAGER packages/schemas/src/schemas/manifest.schema.json.
MANIFEST_KEYS = {
    "architectures", "author", "backup", "bugs", "categories", "chain",
    "changelog", "contributors", "dependencies", "description", "disclaimer",
    "dockerTimeout", "exposable", "globalEnvs", "keywords", "license", "links",
    "mainService", "name", "optionalDependencies", "repository", "requirements",
    "restartCommand", "restartLaunchCommand", "runOrder", "shortDescription",
    "style", "type", "updateAlerts", "upnpDisable", "upstream", "version",
    "warnings",
}
# DNP_DAPPMANAGER packages/types/src/releaseFiles.ts: (regex, max bytes, required).
# Only the package root is scanned, and a misnamed file is silently left out.
RELEASE_FILES = {
    "manifest": (r"dappnode_package.*\.(json|yaml|yml)$", 100e3, True),
    "compose": (r"compose.*\.yml$", 10e3, True),
    "avatar": (r"avatar.*\.png$", 100e3, True),
    "setupWizard": (r"setup-wizard\..*(json|yaml|yml)$", 100e3, True),
    "gettingStarted": (r"(?i)getting.*started\.md$", 100e3, True),
    "prometheusTargets": (r".*prometheus-targets.(json|yaml|yml)$", 10e3, True),
    "grafanaDashboards": (r".*grafana-dashboard.json$", 10e6, True),
}

errors = []


def check(ok, message):
    if not ok:
        errors.append(message)


def short_name(dnp_name):
    for suffix in (".dnp.dappnode.eth", ".dappnode.eth", ".eth"):
        if dnp_name.endswith(suffix):
            return dnp_name[: -len(suffix)]
    return dnp_name


def release_files():
    found = {}
    names = sorted(p.name for p in PKG.iterdir() if p.is_file())
    for file_id, (regex, max_size, required) in RELEASE_FILES.items():
        matches = [n for n in names if re.search(regex, n)]
        check(matches or not required, f"no {file_id} file in the package root")
        check(len(matches) <= 1, f"more than one {file_id} file: {matches}")
        for name in matches:
            size = (PKG / name).stat().st_size
            check(size <= max_size, f"{name} is {size} bytes, over the {int(max_size)} byte limit")
        if matches:
            found[file_id] = PKG / matches[0]
    return found


def check_manifest(manifest):
    unknown = set(manifest) - MANIFEST_KEYS
    check(not unknown, f"manifest fields DAPPMANAGER does not know: {sorted(unknown)}")
    for key in ("name", "version", "description", "type", "license"):
        check(key in manifest, f"manifest is missing required field {key}")
    check(manifest.get("name") == "moav-conduit.public.dappnode.eth", "unexpected package name")
    check(re.fullmatch(r"\d+\.\d+\.\d+", manifest.get("version", "")), "version must be x.y.z")
    check(manifest.get("type") == "service", "type must be service")
    check(
        [u["repo"] for u in manifest.get("upstream", [])] == ["Psiphon-Inc/conduit"],
        "upstream must list Psiphon-Inc/conduit only (every entry needs a build arg)",
    )


def check_compose(compose, manifest, raw):
    name, version = manifest["name"], manifest["version"]
    major, minor = (int(x) for x in str(compose.get("version", "0.0")).split(".")[:2])
    check((major, minor) >= (3, 4), "compose version must be 3.4 or higher")
    check("${" not in raw, "compose must not use ${VAR} interpolation")
    check(manifest.get("mainService") in compose["services"], "mainService is not a compose service")
    declared_volumes = set(compose.get("volumes") or {})

    for service, spec in compose["services"].items():
        where = f"services.{service}"
        unsafe = set(spec) - SAFE_SERVICE_KEYS
        check(not unsafe, f"{where}: keys DappNode rejects: {sorted(unsafe)}")
        check(spec.get("image") == f"{service}.{name}:{version}", f"{where}: image must be {service}.{name}:{version}")
        check(spec.get("restart") == "unless-stopped", f"{where}: restart must be unless-stopped")
        check("container_name" not in spec, f"{where}: container_name is replaced at install")
        check(not spec.get("privileged"), f"{where}: privileged is not allowed")
        check(spec.get("network_mode") != "host", f"{where}: host networking is not allowed")
        check("pid" not in spec, f"{where}: pid is not allowed")
        check("networks" not in spec, f"{where}: leave networks to DAPPMANAGER")
        check(isinstance(spec.get("build", {}).get("args", {}), dict), f"{where}: build.args must be a mapping")
        for volume in spec.get("volumes", []):
            check(isinstance(volume, str), f"{where}: volume long syntax is not allowed")
            source = str(volume).split(":")[0]
            check(source in declared_volumes, f"{where}: {volume} is not a declared named volume (bind mounts are rejected)")
        for port in spec.get("ports", []):
            match = re.fullmatch(r"(\d+):(\d+)/(tcp|udp)", str(port))
            check(match, f"{where}: port {port!r} must be host:container/proto with no range")
            check(not match or match[1] == match[2], f"{where}: {port}: host port must equal container port")

    relay = compose["services"]["conduit-relay"]
    exporter = compose["services"]["conduit-exporter"]
    check(manifest.get("mainService") == "conduit-relay", "mainService must be conduit-relay")
    for service, spec in compose["services"].items():
        check(not spec.get("ports"), f"{service}: must not publish host ports (Conduit dials out; metrics stay on the node network)")
        check(spec.get("cap_drop") == ["ALL"], f"{service}: cap_drop must be exactly ALL")
        check(not spec.get("cap_add"), f"{service}: needs no capabilities; cap_add must be absent")
        check("no-new-privileges:true" in spec.get("security_opt", []), f"{service}: no-new-privileges must be set")
        check("limits" in (spec.get("deploy", {}).get("resources", {})), f"{service}: set deploy.resources.limits")
    env = relay.get("environment", {})
    check(env.get("CONDUIT_BANDWIDTH") == DEFAULT_BANDWIDTH, f"default bandwidth must be {DEFAULT_BANDWIDTH}")
    check(env.get("CONDUIT_MAX_COMMON_CLIENTS") == DEFAULT_CLIENTS, f"default clients must be {DEFAULT_CLIENTS}")
    check(
        exporter.get("environment", {}).get("CONDUIT_METRICS_URL")
        == "http://conduit-relay.moav-conduit.public.dappnode:9090/metrics",
        "exporter must read the relay by its full DNP alias",
    )
    for service, volume in (("conduit-relay", "data:/data"), ("conduit-exporter", "exporter_state:/var/lib/conduit-exporter")):
        check(compose["services"][service].get("volumes") == [volume], f"{service} must mount exactly {volume}")
    for spec in compose["services"].values():
        for value in (spec.get("environment") or {}).values():
            check(isinstance(value, str), "environment values must be strings")


def check_versions(manifest, compose):
    """SDK rules SPEC-M04 and SPEC-M05, plus the Dockerfile defaults."""
    for upstream in manifest.get("upstream", []):
        arg, version = upstream["arg"], upstream["version"]
        users = {
            s: spec["build"]["args"][arg]
            for s, spec in compose["services"].items()
            if arg in spec.get("build", {}).get("args", {})
        }
        check(users, f"no service declares the upstream build arg {arg}")
        for service, value in users.items():
            pinned = re.fullmatch(re.escape(version) + r"(@sha256:[a-f0-9]{64})?", value)
            check(pinned, f"services.{service}.build.args.{arg} is {value!r}, manifest says {version!r}")

    for service, spec in compose["services"].items():
        dockerfile = (PKG / spec["build"]["context"] / "Dockerfile").read_text()
        defaults = dict(re.findall(r"^ARG (\w+)=(\S+)$", dockerfile, re.M))
        for arg, value in spec["build"].get("args", {}).items():
            check(defaults.get(arg) == value, f"{service}: Dockerfile default for {arg} differs from the compose build arg")
        for image in re.findall(r"^FROM (\S+)", dockerfile, re.M):
            for arg, value in defaults.items():
                image = image.replace("${" + arg + "}", value)
            stages = re.findall(r"^FROM \S+ AS (\S+)", dockerfile, re.M)
            # scratch holds only the checksummed ADD; fetch-${TARGETARCH} picks
            # one of the stages above.
            if image == "scratch" or image in stages or re.fullmatch(r"fetch-\$\{TARGETARCH\}", image):
                continue
            check(re.search(r"@sha256:[a-f0-9]{64}$", image), f"{service}: base image {image} is not pinned by digest")
        for add in re.findall(r"^ADD ((?:.*\\\n)*.*)$", dockerfile, re.M):
            if "https://" in add:
                check(re.search(r"--checksum=sha256:[a-f0-9]{64}", add), f"{service}: a remote ADD has no --checksum")

    relay_dockerfile = (PKG / "relay" / "Dockerfile").read_text()
    # Both architectures must be fetched by SHA-256 from the tag in the manifest.
    for arch in ("amd64", "arm64"):
        check(
            re.search(rf"--checksum=sha256:[a-f0-9]{{64}}[^\n]*\\\n(?:\s*--chmod=\d+ \\\n)?\s*https://github.com/Psiphon-Inc/conduit/releases/download/\$\{{CONDUIT_VERSION\}}/conduit-linux-{arch} ", relay_dockerfile),
            f"relay/Dockerfile must fetch conduit-linux-{arch} with --checksum",
        )
    check("USER 10001:10001" in relay_dockerfile, "relay must run as an unprivileged user")
    check((PKG / "exporter" / "main.py").is_file(), "exporter/main.py is missing")


def check_entrypoint():
    """The Ryve claim link is the station's private key (see the entrypoint)."""
    text = (PKG / "relay" / "dappnode-entrypoint.sh").read_text()
    code = [l for l in text.splitlines() if l.strip() and not l.lstrip().startswith("#")]
    # The raw key may be read and put into the payload; it must never reach an
    # output command, an export or an environment assignment for a child.
    for line in code:
        if re.search(r"privateKeyBase64", line) and not re.search(r"\bgrep -o\b", line):
            check(False, f"entrypoint mentions privateKeyBase64 outside the one grep that reads it: {line.strip()}")
        if re.search(r"\$\{?PRIVATE_KEY\b", line):
            printed = re.search(r"\b(echo|printf|log|tee|cat)\b", line) and not re.match(r"\s*(payload=|case )", line)
            check(not printed, f"entrypoint prints the raw key: {line.strip()}")
    check(not re.search(r"\bexport\s+PRIVATE_KEY", text), "the raw key must not be exported or passed in a child's environment")
    check("(y\\/n)" in text and "grep -vi 'private key'" in text, "entrypoint must drop the CLI's private-key prompt from the log")
    check(re.search(r"chmod 600 \"\$CLAIM_PNG\"", text), "entrypoint must chmod the claim QR PNG to 600")
    check("umask 077" in text, "the claim helper must run under umask 077")
    for key in ("ryve-claim-link", "ryve-how-to"):
        check(re.search(rf"data_send {key} ", text), f"entrypoint never puts {key} on the package page")
    for call in re.findall(r"^.*\bwget\b.*$", "\n".join(code), re.M):
        check(" -q " in call, "every wget in the entrypoint must be quiet (-q): it would print the URL, which holds the link")
    # The helper runs in the background, before the relay takes over the process.
    check(re.search(r"\) &\n\nlog \"relay up to", text), "the claim helper must start in the background before the exec")
    check(re.search(r"\nexec /usr/local/bin/conduit start \\\n(?:[^\n]*\\\n)*[^\n]*\n?\Z", text), "the entrypoint must end in exec conduit start")


def check_wizard(wizard, compose):
    check(wizard.get("version") == "2", 'setup wizard version must be the string "2"')
    for field in wizard.get("fields", []):
        for key in ("id", "title", "description"):
            check(key in field, f"wizard field {field.get('id')} is missing {key}")
        target = field.get("target", {})
        check(target.get("type") == "environment", f"wizard field {field['id']}: only environment targets (no portMapping)")
        env = compose["services"].get(target.get("service"), {}).get("environment", {})
        check(target.get("name") in env, f"wizard field {field['id']} targets an env var the compose does not define")
        if "pattern" in field and target.get("name") in env:
            check(re.fullmatch(field["pattern"], env[target["name"]]), f"wizard field {field['id']}: the compose default does not match its pattern")

    clients = next((f for f in wizard.get("fields", []) if f["id"] == "CONDUIT_MAX_COMMON_CLIENTS"), None)
    check(clients, "wizard has no CONDUIT_MAX_COMMON_CLIENTS field")
    if clients:
        accepted = [n for n in range(0, 1100) if re.fullmatch(clients["pattern"], str(n))]
        check(accepted == list(range(1, MAX_CLIENTS + 1)), f"clients pattern must accept exactly 1 to {MAX_CLIENTS}")
    check(any(f["id"] == "CONDUIT_BANDWIDTH" for f in wizard.get("fields", [])), "wizard has no CONDUIT_BANDWIDTH field")


def check_targets(targets, compose, manifest):
    short = short_name(manifest["name"])
    for entry in targets:
        check(entry.get("labels", {}).get("job"), "every Prometheus target needs a job label")
        for target in entry.get("targets", []):
            match = re.fullmatch(rf"([\w-]+)\.{re.escape(short)}\.dappnode:(\d+)", target)
            check(match, f"target {target} must be <service>.{short}.dappnode:<port>")
            check(not match or match[1] in compose["services"], f"target {target} names an unknown service")
    expected = {
        "conduit-relay.moav-conduit.public.dappnode:9090",
        "conduit-exporter.moav-conduit.public.dappnode:9106",
    }
    found = {t for entry in targets for t in entry.get("targets", [])}
    check(found == expected, f"scrape targets must be exactly {sorted(expected)}")


def check_dashboard(dashboard, manifest):
    short = short_name(manifest["name"])
    uid = dashboard.get("uid", "")
    check(uid.startswith(short), f"dashboard uid must start with {short}")
    check(len(re.sub(r"[\W_]+", "-", uid)) <= 40, "dashboard uid is longer than 40 characters once sanitised")
    check("__inputs" not in dashboard, "the DMS manager does not substitute __inputs")

    def walk(node):
        if isinstance(node, dict):
            if "datasource" in node and node["datasource"].get("type") != "grafana":
                check(
                    node["datasource"] == {"type": "prometheus", "uid": DMS_DATASOURCE_UID},
                    f"datasource {node['datasource']!r} is not the DMS Prometheus datasource",
                )
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(dashboard)
    exprs = []

    def collect(node):
        if isinstance(node, dict):
            if isinstance(node.get("expr"), str):
                exprs.append(node["expr"])
            for value in node.values():
                collect(value)
        elif isinstance(node, list):
            for value in node:
                collect(value)

    collect(dashboard)
    text = "\n".join(exprs)
    check("moav_conduit_relayed_bytes_total" in text, "dashboard does not read the exporter's lifetime series")
    check("_lifetime" not in text, "dashboard still uses MoaV's recording-rule series, which DMS cannot produce")


def main():
    files = release_files()
    if errors:
        return
    manifest = json.loads(files["manifest"].read_text())
    compose_raw = files["compose"].read_text()
    compose = yaml.safe_load(compose_raw)
    wizard = yaml.safe_load(files["setupWizard"].read_text())
    targets = yaml.safe_load(files["prometheusTargets"].read_text())
    dashboard = json.loads(files["grafanaDashboards"].read_text())

    check_manifest(manifest)
    check_compose(compose, manifest, compose_raw)
    check_versions(manifest, compose)
    check_entrypoint()
    check_wizard(wizard, compose)
    check_targets(targets, compose, manifest)
    check_dashboard(dashboard, manifest)
    check(files["avatar"].read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", "avatar is not a PNG")


if __name__ == "__main__":
    main()
    if errors:
        print(f"moav-conduit: {len(errors)} problem(s)")
        for error in errors:
            print(f"  - {error}")
        sys.exit(1)
    print("moav-conduit: all checks passed")
