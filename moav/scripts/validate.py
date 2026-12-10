#!/usr/bin/env python3
"""Offline checks for the moav package.

Mirrors the DappNode rules this package depends on (docs/RESEARCH-ANSWERS.md)
plus the decisions in docs/DECISIONS.md and the Phase 2 and Phase 3 rules in
docs/ROADMAP.md, so a mistake is caught before a build. It does not replace
DAPPMANAGER's own validation on a node.

Needs PyYAML. Run from anywhere:  moav/scripts/validate.py
"""

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

PKG = Path(__file__).resolve().parent.parent

PACKAGE_NAME = "moav.public.dappnode.eth"
MAIN_SERVICE = "moav-admin"
# docs/ROADMAP.md, Phase 2, and docs/brief.md, B.3. Host port == container port.
PORTS = {
    "moav-admin": [],
    "moav-singbox": ["4443:4443/tcp", "8388:8388/tcp", "8388:8388/udp", "8389:8389/tcp"],
    "moav-xray": ["2096:2096/tcp"],
    "moav-telemt": ["993:993/tcp"],
    "moav-wstunnel": ["8080:8080/tcp"],
    "moav-awg": ["51821:51821/udp"],
    "moav-exporters": [],
}
# docs/ROADMAP.md, Phase 2: nothing beyond NET_BIND_SERVICE. Phase 3 adds
# NET_ADMIN and the tun device, for AmneziaWG and for nothing else. No service
# asks for NET_BIND_SERVICE: telemt binds 993 as uid 2000 without it, see README,
# "Capabilities".
CAPABILITY_CEILING = {"NET_BIND_SERVICE"}
CAP_ADD = {"moav-awg": ["NET_ADMIN"]}
DEVICES = {"moav-awg": ["/dev/net/tun:/dev/net/tun"]}
# Who each service runs as. The Xray and AmneziaWG exporters run as nobody; the
# sing-box exporter runs inside `singbox`, as that container's user. `awg` is
# root, because Docker gives an added capability to root only, with the gid
# that reads the configs volume.
RUN_AS = {
    "moav-admin": "2000:2000",
    "moav-singbox": "2000:2000",
    "moav-xray": "2000:2000",
    "moav-telemt": "2000:2000",
    "moav-wstunnel": "2000:2000",
    "moav-awg": "0:2000",
    "moav-exporters": "65534:65534",
}
# Ports an image exposes on DappNode's network without publishing them on the
# host: the admin page and the four exporters.
INTERNAL_PORTS = {
    "moav-admin": {("8443", "tcp")},
    "moav-singbox": {("9102", "tcp")},
    "moav-xray": set(),
    "moav-telemt": {("9104", "tcp")},
    "moav-wstunnel": set(),
    "moav-awg": set(),
    "moav-exporters": {("9103", "tcp"), ("9587", "tcp")},
}
# The services that read a config from the configs volume.
PROTOCOL_SERVICES = ("moav-singbox", "moav-xray", "moav-telemt", "moav-wstunnel", "moav-awg")
# The ones whose MoaV entrypoint has an EGRESS_ISOLATION switch, pinned on.
# `moav-telemt` has none: a telemt client cannot name a destination (README,
# "Capabilities"). `moav-wstunnel` has none either: its isolation is
# --restrict-to, one destination, AmneziaWG's own port.
EGRESS_SERVICES = ("moav-singbox", "moav-xray", "moav-awg")
# telemt's API and raw metrics: control endpoints, so localhost only (docs/
# DECISIONS.md, section 12). The exporter that polls the API runs in `moav-telemt`.
TELEMT_API_LISTEN, TELEMT_METRICS_LISTEN, TELEMT_PORT = "127.0.0.1:9091", "127.0.0.1:9090", "993"
# wstunnel forwards to AmneziaWG's pinned port and to nothing else.
WSTUNNEL_PORT = "8080"
WSTUNNEL_RESTRICT = "moav-awg.moav.public.dappnode:51821"
# The sing-box Clash API: a control API, so localhost only (docs/DECISIONS.md,
# section 12). The exporter that polls it runs in the same container.
CLASH_LISTEN = "127.0.0.1:9090"
# Reality's published port. Not 443: DappNode's HTTPS package holds it (docs/DECISIONS.md, section 13).
REALITY_PORT = "4443"
# Xray's stats API, the same rule. MoaV's Xray entrypoint queries this address
# and publishes what it reads on the metrics volume.
XRAY_API_LISTEN, XRAY_API_PORT = "127.0.0.1", "10085"
# docs/DECISIONS.md, section 8: AmneziaWG on its own port. 51820 belongs to
# DappNode's WireGuard package, and this package ships no WireGuard.
AWG_PORT, WIREGUARD_PORT = "51821", "51820"
# Where `awg` publishes the interface state and the peer names, and where the
# exporters container mounts the same volume: the directory in which MoaV's
# exporter looks for the names.
AWG_PUBLISH_DIR, AWG_EXPORTER_DIR = "/var/lib/moav-awg", "/etc/amneziawg"
# docs/DECISIONS.md, section 6.
DMS_DATASOURCE_UID = "PBFA97CFB590B2093"
# Secrets are generated in-container and never passed as environment:
# /env/<dnpName> is readable by every package (docs/brief.md, B.4).
SECRET_ENV = re.compile(r"PASSWORD|SECRET|TOKEN|PRIVATE|PSK|_KEY$", re.I)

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
# DNP_DAPPMANAGER packages/types/src/releaseFiles.ts:
# (regex, max bytes, required here, more than one allowed).
# Only the package root is scanned, and a misnamed file is silently left out.
RELEASE_FILES = {
    "manifest": (r"dappnode_package.*\.(json|yaml|yml)$", 100e3, True, False),
    "compose": (r"compose.*\.yml$", 10e3, True, False),
    "avatar": (r"avatar.*\.png$", 100e3, True, False),
    "setupWizard": (r"setup-wizard\..*(json|yaml|yml)$", 100e3, True, False),
    "disclaimer": (r"(?i)disclaimer\.md$", 100e3, True, False),
    "gettingStarted": (r"(?i)getting.*started\.md$", 100e3, True, False),
    "prometheusTargets": (r".*prometheus-targets.(json|yaml|yml)$", 10e3, True, False),
    "grafanaDashboards": (r".*grafana-dashboard.json$", 10e6, True, True),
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
    for file_id, (regex, max_size, required, multiple) in RELEASE_FILES.items():
        matches = [n for n in names if re.search(regex, n)]
        check(matches or not required, f"no {file_id} file in the package root")
        check(multiple or len(matches) <= 1, f"more than one {file_id} file: {matches}")
        for name in matches:
            size = (PKG / name).stat().st_size
            check(size <= max_size, f"{name} is {size} bytes, over the {int(max_size)} byte limit")
        if matches:
            found[file_id] = [PKG / n for n in matches] if multiple else PKG / matches[0]
    return found


def dockerfile(compose, service):
    return (PKG / compose["services"][service]["build"]["context"] / "Dockerfile").read_text()


def mounts(spec):
    """{container path: (volume name, read-only)} for a service."""
    result = {}
    for volume in spec.get("volumes", []):
        parts = str(volume).split(":")
        if len(parts) >= 2:
            result[parts[1]] = (parts[0], parts[2:] == ["ro"])
    return result


def check_manifest(manifest, compose):
    unknown = set(manifest) - MANIFEST_KEYS
    check(not unknown, f"manifest fields DAPPMANAGER does not know: {sorted(unknown)}")
    for key in ("name", "version", "description", "type", "license"):
        check(key in manifest, f"manifest is missing required field {key}")
    check(manifest.get("name") == PACKAGE_NAME, "unexpected package name")
    check(re.fullmatch(r"\d+\.\d+\.\d+", manifest.get("version", "")), "version must be x.y.z")
    check(manifest.get("type") == "service", "type must be service")
    check(manifest.get("mainService") == MAIN_SERVICE, f"mainService must be {MAIN_SERVICE}")
    check("disclaimer" not in manifest, "the disclaimer lives in disclaimer.md, which DAPPMANAGER folds into the manifest")

    backup = manifest.get("backup", [])
    check({b.get("name") for b in backup} == {"state", "configs"}, "backup must cover state and configs")
    for entry in backup:
        spec = compose["services"].get(entry.get("service"), {})
        check(spec, f"backup {entry.get('name')}: unknown service {entry.get('service')}")
        mount = mounts(spec).get(entry.get("path"))
        check(mount, f"backup {entry.get('name')}: {entry.get('path')} is not a volume mount of {entry.get('service')}")
        check(not mount or not mount[1], f"backup {entry.get('name')}: a restore cannot write to a read-only mount")


def check_compose(compose, manifest, raw):
    name, version = manifest["name"], manifest["version"]
    major, minor = (int(x) for x in str(compose.get("version", "0.0")).split(".")[:2])
    check((major, minor) >= (3, 4), "compose version must be 3.4 or higher")
    check("${" not in raw, "compose must not use ${VAR} interpolation")
    check(set(compose["services"]) == set(PORTS), f"services must be exactly {sorted(PORTS)}")
    check(manifest.get("mainService") in compose["services"], "mainService is not a compose service")
    declared_volumes = set(compose.get("volumes") or {})
    used_volumes = set()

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

        # Privilege rules: Phase 2 for every service, and Phase 3's NET_ADMIN
        # and tun device for `awg` alone.
        check(spec.get("cap_drop") == ["ALL"], f"{where}: cap_drop must be [ALL]")
        if service in CAP_ADD:
            check(spec.get("cap_add") == CAP_ADD[service], f"{where}: cap_add must be exactly {CAP_ADD[service]}")
        else:
            extra = set(spec.get("cap_add", [])) - CAPABILITY_CEILING
            check(not extra, f"{where}: capabilities beyond the Phase 2 ceiling: {sorted(extra)}")
        check("no-new-privileges:true" in spec.get("security_opt", []), f"{where}: no-new-privileges must be set")
        check(spec.get("devices", []) == DEVICES.get(service, []), f"{where}: devices must be exactly {DEVICES.get(service, [])}")
        check("user" not in spec, f"{where}: the user is fixed in the image, not in the compose")
        limits = spec.get("deploy", {}).get("resources", {}).get("limits", {})
        check("memory" in limits and "cpus" in limits, f"{where}: deploy.resources.limits needs memory and cpus")

        for volume in spec.get("volumes", []):
            check(isinstance(volume, str), f"{where}: volume long syntax is not allowed")
            source = str(volume).split(":")[0]
            used_volumes.add(source)
            check(source in declared_volumes, f"{where}: {volume} is not a declared named volume (bind mounts are rejected)")
        for port in spec.get("ports", []):
            match = re.fullmatch(r"(\d+):(\d+)/(tcp|udp)", str(port))
            check(match, f"{where}: port {port!r} must be host:container/proto with no range")
            check(not match or match[1] == match[2], f"{where}: {port}: host port must equal container port")
        check(spec.get("ports", []) == PORTS.get(service), f"{where}: ports must be exactly {PORTS.get(service)}")
        check(
            not any(str(port).startswith(f"{WIREGUARD_PORT}:") for port in spec.get("ports", [])),
            f"{where}: {WIREGUARD_PORT} is DappNode's WireGuard port; this package ships AmneziaWG only",
        )

        env = spec.get("environment") or {}
        check(isinstance(env, dict), f"{where}: environment must be a mapping")
        for key, value in (env.items() if isinstance(env, dict) else []):
            check(isinstance(value, str), f"{where}: environment value of {key} must be a string")
            check(not SECRET_ENV.search(key), f"{where}: {key} looks like a secret; secrets are generated in-container")
        check("EGRESS_ISOLATION" not in env, f"{where}: egress isolation is not a setting")

    check(used_volumes == declared_volumes, f"declared but unused volumes: {sorted(declared_volumes - used_volumes)}")
    # The admin UI must never be published: UPnP forwards every published port.
    check(not compose["services"][MAIN_SERVICE].get("ports"), "the admin service must not publish host ports")
    # Only the admin service holds keys and users.
    for service, spec in compose["services"].items():
        if service != MAIN_SERVICE:
            check("state" not in {v[0] for v in mounts(spec).values()}, f"services.{service}: only admin mounts the state volume")
    # The protocol containers read configs; they never write them.
    for service in PROTOCOL_SERVICES:
        mount = mounts(compose["services"][service]).get("/configs")
        check(mount == ("configs", True), f"services.{service}: /configs must be the configs volume, read-only")


def resolve_from(image, defaults):
    for arg, value in defaults.items():
        image = image.replace("${" + arg + "}", value)
    return image


def check_dockerfiles(manifest, compose):
    """SDK rules SPEC-M04 and SPEC-M05, plus pins, users and ports."""
    for upstream in manifest.get("upstream", []):
        arg, version = upstream["arg"], upstream["version"]
        users = {
            s: spec["build"]["args"][arg]
            for s, spec in compose["services"].items()
            if arg in spec.get("build", {}).get("args", {})
        }
        check(users, f"no service declares the upstream build arg {arg}")
        for service, value in users.items():
            check(value == version, f"services.{service}.build.args.{arg} is {value!r}, manifest says {version!r}")

    upstream_args = {u["arg"] for u in manifest.get("upstream", [])}
    for service, spec in compose["services"].items():
        text = dockerfile(compose, service)
        defaults = dict(re.findall(r"^ARG (\w+)=(\S+)$", text, re.M))
        build_args = spec["build"].get("args", {})
        for arg, value in build_args.items():
            check(defaults.get(arg) == value, f"{service}: Dockerfile default for {arg} differs from the compose build arg")
        for arg in set(defaults) & upstream_args:
            check(arg in build_args, f"{service}: Dockerfile uses {arg}, but the compose does not pass it")

        stages = set(re.findall(r"^FROM \S+ AS (\S+)", text, re.M))
        for image in re.findall(r"^FROM (\S+)", text, re.M):
            for arch in ("amd64", "arm64"):
                resolved = resolve_from(image, {**defaults, "TARGETARCH": arch})
                if resolved == "scratch" or resolved in stages:
                    continue
                check(re.search(r"@sha256:[a-f0-9]{64}$", resolved), f"{service}: base image {resolved} is not pinned by digest")
        for add in re.findall(r"^ADD ((?:.*\\\n)*.*)$", text, re.M):
            if "https://" in add:
                check(re.search(r"--checksum=sha256:[a-f0-9]{64}", add), f"{service}: a remote ADD has no --checksum")
        check(not re.search(r"\b(curl|wget)\b", re.sub(r"^#.*$", "", text, flags=re.M)), f"{service}: download with ADD --checksum, not curl or wget")
        for install in re.findall(r"^\s*(?:RUN )?(pip3? install.*)$", text, re.M):
            check(
                "--require-hashes" in install and "--only-binary=:all:" in install,
                f"{service}: a pip install must pin by hash (--require-hashes --only-binary=:all:)",
            )

        users = re.findall(r"^USER (\S+)$", text, re.M)
        check(users and users[-1] == RUN_AS[service], f"{service}: the image must end as USER {RUN_AS[service]}")

        exposed = {
            (port, proto or "tcp")
            for port, proto in re.findall(r"\b(\d+)(?:/(tcp|udp))?", " ".join(re.findall(r"^EXPOSE (.+)$", text, re.M)))
        }
        published = {(m[2], m[3]) for m in (re.fullmatch(r"(\d+):(\d+)/(tcp|udp)", p) for p in spec.get("ports", [])) if m}
        check(
            exposed == published | INTERNAL_PORTS[service],
            f"{service}: EXPOSE in the Dockerfile must be the compose ports plus {sorted(INTERNAL_PORTS[service])}",
        )

    for service in EGRESS_SERVICES:
        entrypoint = (PKG / service.removeprefix("moav-") / "dappnode-entrypoint.sh").read_text()
        check(re.search(r"^export EGRESS_ISOLATION=on$", entrypoint, re.M), f"{service}: the entrypoint must pin EGRESS_ISOLATION=on")

    entrypoint = (PKG / "singbox" / "dappnode-entrypoint.sh").read_text()
    code = re.sub(r"^\s*#.*$", "", entrypoint, flags=re.M)
    # MoaV's sing-box entrypoint skips log scrubbing when its FIFO is left over
    # from the previous run. DappNode has no tmpfs, so the entrypoint clears it.
    # What is written to /tmp for this run has to come after that.
    order = [code.find(step) for step in ("find /tmp -mindepth 1 -delete\n", "> \"$PINNED_CONFIG\"", "\nexec /entrypoint.sh\n")]
    check(
        -1 not in order and order == sorted(order) and code.rstrip().endswith("exec /entrypoint.sh"),
        "singbox: the entrypoint must empty /tmp, then write the pinned config, then run MoaV's entrypoint, "
        "or a restart logs destinations unscrubbed",
    )

    # The Clash API stays on localhost with the exporter beside it. Neither end
    # may come from the image or the compose environment, where the owner or a
    # later edit could move it onto the shared network.
    check(
        re.search(rf"^CLASH_LISTEN={re.escape(CLASH_LISTEN)}$", code, re.M),
        f"singbox: the entrypoint must fix the Clash API at {CLASH_LISTEN}",
    )
    check(
        re.search(r'^export CLASH_API="http://\$\{CLASH_LISTEN\}"$', code, re.M),
        "singbox: the entrypoint must point the exporter at the address it pins sing-box to",
    )
    check(
        re.search(r"\.experimental\.clash_api = \{external_controller: env\.CLASH_LISTEN, secret: env\.CLASH_SECRET\}", code),
        "singbox: the entrypoint must overwrite the rendered config's clash_api with the pinned address and secret",
    )
    check(
        re.search(r'^\s*CLASH_TOKEN="\$CLASH_SECRET" python3 -u /app/singbox/main\.py', code, re.M),
        "singbox: the entrypoint must start MoaV's sing-box exporter with this run's Clash API secret",
    )
    check(not re.search(r"^export CLASH_(SECRET|TOKEN)\b", code, re.M), "singbox: the Clash API secret must not be exported")
    # The Reality inbound listens on the published port, whatever is rendered.
    check(
        re.search(rf"^REALITY_PORT={REALITY_PORT}$", code, re.M)
        and PORTS["moav-singbox"][0] == f"{REALITY_PORT}:{REALITY_PORT}/tcp"
        and 'select(.type == "vless" and .tls.reality.enabled == true) | .listen_port) = (env.REALITY_PORT | tonumber)' in code,
        f"singbox: the entrypoint must pin the Reality inbound's listen_port to the published port, {REALITY_PORT}",
    )
    for service in compose["services"]:
        check(
            not re.search(r"\bCLASH_\w+=", re.sub(r"^#.*$", "", dockerfile(compose, service), flags=re.M)),
            f"{service}: no CLASH_* in the image environment; the singbox entrypoint owns the Clash API address",
        )
        check(
            not any(key.startswith("CLASH_") for key in (compose["services"][service].get("environment") or {})),
            f"services.{service}: no CLASH_* in the compose environment",
        )
    # Xray's stats API stays on localhost as well, read-only. MoaV's entrypoint
    # reads a fixed path, so the pinned copy is written there; `configs` is
    # read-only and cannot hold it.
    entrypoint = (PKG / "xray" / "dappnode-entrypoint.sh").read_text()
    code = re.sub(r"^\s*#.*$", "", entrypoint, flags=re.M)
    check(
        re.search(rf"^API_LISTEN={re.escape(XRAY_API_LISTEN)}$", code, re.M)
        and re.search(rf"^API_PORT={XRAY_API_PORT}$", code, re.M),
        f"xray: the entrypoint must fix the stats API at {XRAY_API_LISTEN}:{XRAY_API_PORT}",
    )
    check(
        re.search(r'\.api = \{tag: "api", services: \["StatsService"\]\}', code) and "HandlerService" not in code,
        "xray: the entrypoint must overwrite the rendered config's api with StatsService alone",
    )
    check(
        re.search(r'\{tag: "api-in", listen: env\.API_LISTEN, port: \(env\.API_PORT \| tonumber\),', code)
        and re.search(r'select\(\.tag != "api-in"\)', code),
        "xray: the entrypoint must replace the rendered config's api-in inbound with the pinned one",
    )
    check(
        re.search(r'\[\{type: "field", inboundTag: \["api-in"\], outboundTag: "api"\}\]', code)
        and re.search(r'select\(\.outboundTag != "api" and \.outboundTag != \$was\)', code),
        "xray: the entrypoint must leave api-in as the only route to the stats API",
    )
    check(
        re.search(r"^PINNED_CONFIG=/etc/xray/config\.json$", code, re.M)
        and re.search(r"^SOURCE_CONFIG=/configs/xray/config\.json$", code, re.M),
        "xray: the entrypoint must read the configs volume and write the pinned copy where MoaV's entrypoint reads",
    )
    order = [code.find(step) for step in ('"$SOURCE_CONFIG" > "$PINNED_CONFIG"', "\nexec /entrypoint.sh\n")]
    check(
        -1 not in order and order == sorted(order) and code.rstrip().endswith("exec /entrypoint.sh"),
        "xray: the entrypoint must write the pinned config, then run MoaV's entrypoint",
    )
    xray_image = re.sub(r"^#.*$", "", dockerfile(compose, "moav-xray"), flags=re.M)
    check(
        f"grep -q 'xray api statsquery -s {XRAY_API_LISTEN}:{XRAY_API_PORT} ' /entrypoint.sh" in xray_image,
        "xray: the build must fail if MoaV's entrypoint stops querying the pinned stats API address",
    )
    check(
        "ln -s" not in xray_image and re.search(r"chown 2000:2000 .*/etc/xray\b", xray_image),
        "xray: /etc/xray must be the container's own directory, owned by uid 2000, not a link into configs",
    )

    check_awg(compose)
    check_telemt(compose)
    check_wstunnel(compose)

    # Each exporter where its data is: sing-box's with sing-box, Xray's and
    # AmneziaWG's reading what their containers publish on a volume.
    check("/app/singbox/main.py" in dockerfile(compose, "moav-singbox"), "singbox: the image must carry MoaV's sing-box exporter")
    check(
        "singbox" not in re.sub(r"^#.*$", "", dockerfile(compose, "moav-exporters"), flags=re.M),
        "exporters: the sing-box exporter lives in the singbox image",
    )
    check(
        mounts(compose["services"]["moav-exporters"])
        == {"/var/lib/moav-metrics": ("metrics", True), AWG_EXPORTER_DIR: ("awgmetrics", True), "/geoip": ("geoip", False)},
        "services.moav-exporters: mounts metrics and awgmetrics read-only and geoip, which it writes, and nothing else",
    )
    check_geoip(compose)


def check_telemt(compose):
    """telemt: the config it reads, the two control endpoints, the exporter beside it."""
    entrypoint = (PKG / "telemt" / "dappnode-entrypoint.sh").read_text()
    code = re.sub(r"^\s*#.*$", "", entrypoint, flags=re.M)
    image = re.sub(r"^#.*$", "", dockerfile(compose, "moav-telemt"), flags=re.M)

    check(
        re.search(r"^SOURCE_CONFIG=/configs/telemt/config\.toml$", code, re.M)
        and re.search(r"^PINNED_CONFIG=/etc/telemt/config\.toml$", code, re.M),
        "telemt: the entrypoint must read the configs volume and write the pinned copy where MoaV's entrypoint reads",
    )
    check(
        "ln -s" not in image and re.search(r"mkdir -m 700 /etc/telemt\b", image),
        "telemt: /etc/telemt must be the container's own directory, mode 700, not a link into configs",
    )
    # The API and the raw metrics stay on localhost, and the API read-only.
    check(
        re.search(rf"^API_LISTEN={re.escape(TELEMT_API_LISTEN)}$", code, re.M)
        and re.search(rf"^METRICS_LISTEN={re.escape(TELEMT_METRICS_LISTEN)}$", code, re.M),
        f"telemt: the entrypoint must fix the API at {TELEMT_API_LISTEN} and the raw metrics at {TELEMT_METRICS_LISTEN}",
    )
    check(
        'print "listen = \\"" api "\\""' in code
        and 'print "read_only = true"' in code
        and 'print "metrics_listen = \\"" metrics "\\""' in code
        and re.search(r"\(enabled\|listen\|whitelist\|read_only\|auth_header\)", code)
        and re.search(r"\(port\|metrics_port\|metrics_listen\|metrics_whitelist\)", code)
        and 'print "show = []"' in code
        and 'print "beobachten = false"' in code
        and 'table == "[general]" && /^[[:space:]]*beobachten[[:space:]]*=/' in code
        and 'table == "[general.links]" && /^[[:space:]]*show[[:space:]]*=/' in code
        and re.search(r"^/\^\[\[:space:\]\]\*show_link\[\[:space:\]\]\*=/ \{ next \}$", code, re.M),
        "telemt: the entrypoint must overwrite the rendered config's API and metrics binds, make the API read-only, show no links in the log, and keep no per-address observation",
    )
    check(
        re.search(rf'-v port="\$LISTEN_PORT"', code) and re.search(rf"^LISTEN_PORT={TELEMT_PORT}$", code, re.M)
        and PORTS["moav-telemt"] == [f"{TELEMT_PORT}:{TELEMT_PORT}/tcp"],
        "telemt: the entrypoint must pin the listen port to the published one",
    )
    check(
        re.search(r'^export TELEMT_API_URL="http://\$\{API_LISTEN\}"$', code, re.M)
        and re.search(r"^\s*python3 -u /app/exporter/main\.py", code, re.M),
        "telemt: the entrypoint must start MoaV's telemt exporter on the address it pins the API to",
    )
    check(
        re.search(r"^umask 077$", code, re.M)
        and [code.find(s) for s in ("umask 077\n", '> "$PINNED_CONFIG"', "\nexec /entrypoint.sh\n")]
        == sorted(code.find(s) for s in ("umask 077\n", '> "$PINNED_CONFIG"', "\nexec /entrypoint.sh\n"))
        and code.rstrip().endswith("exec /entrypoint.sh"),
        "telemt: the entrypoint must set umask 077, write the pinned config, then run MoaV's entrypoint",
    )
    for needle, what in (
        ("""grep -q '^CONFIG_FILE="/etc/telemt/config.toml"$' /entrypoint.sh""", "reading /etc/telemt/config.toml"),
        ("""grep -q '^exec su-exec moav telemt "\\$CONFIG_FILE"$' /entrypoint.sh""", "ending in the one su-exec call"),
    ):
        check(needle in image, f"telemt: the build must fail if MoaV's entrypoint stops {what}")
    check(
        not re.search(r"\bTELEMT_\w+=", re.sub(r"^#.*$", "", dockerfile(compose, "moav-telemt"), flags=re.M).replace("TELEMT_VERSION", "")),
        "telemt: no TELEMT_* in the image environment; the entrypoint owns the API address",
    )
    for service in compose["services"]:
        check(
            not any(key.startswith("TELEMT_API") for key in (compose["services"][service].get("environment") or {})),
            f"services.{service}: no TELEMT_API* in the compose environment",
        )


def check_wstunnel(compose):
    """wstunnel: the one destination it may forward to, the path secret, plain ws:// on the published port."""
    entrypoint = (PKG / "wstunnel" / "dappnode-entrypoint.sh").read_text()
    code = re.sub(r"^\s*#.*$", "", entrypoint, flags=re.M)
    image = re.sub(r"^#.*$", "", dockerfile(compose, "moav-wstunnel"), flags=re.M)
    spec = compose["services"]["moav-wstunnel"]

    # --restrict-to is what keeps this from being a generic forwarder: AmneziaWG's
    # listener, by the awg service's alias, and nothing else.
    check(
        re.search(rf"^export WSTUNNEL_RESTRICT={re.escape(WSTUNNEL_RESTRICT)}$", code, re.M),
        f"wstunnel: the entrypoint must pin the one destination to {WSTUNNEL_RESTRICT}",
    )
    check(
        WSTUNNEL_RESTRICT == f"moav-awg.{short_name(PACKAGE_NAME)}.dappnode:{AWG_PORT}",
        "wstunnel: the destination must be the moav-awg alias and AmneziaWG's pinned port",
    )
    check(
        re.search(rf"^export WSTUNNEL_LISTEN=0\.0\.0\.0:{WSTUNNEL_PORT}$", code, re.M)
        and re.search(r"^export DOMAIN=$", code, re.M)
        and re.search(r"^export RUST_LOG=warn$", code, re.M)
        and PORTS["moav-wstunnel"] == [f"{WSTUNNEL_PORT}:{WSTUNNEL_PORT}/tcp"],
        "wstunnel: the entrypoint must pin plain ws:// on the published port, with no domain, and the log at warn",
    )
    check(
        re.search(r"^SOURCE_SECRET=/configs/wstunnel/path\.secret$", code, re.M)
        and re.search(r"^PINNED_SECRET=/state/keys/wstunnel-path\.secret$", code, re.M)
        and "grep -Eq '^[A-Za-z0-9_-]{16,128}$'" in code,
        "wstunnel: the entrypoint must read the path secret from configs, check its shape, and write it where MoaV's entrypoint reads",
    )
    check(
        [code.find(s) for s in ("umask 077\n", '> "$PINNED_SECRET"', "\nexec /entrypoint.sh\n")]
        == sorted(code.find(s) for s in ("umask 077\n", '> "$PINNED_SECRET"', "\nexec /entrypoint.sh\n"))
        and -1 not in [code.find(s) for s in ("umask 077\n", '> "$PINNED_SECRET"')]
        and code.rstrip().endswith("exec /entrypoint.sh"),
        "wstunnel: the entrypoint must set umask 077, write the pinned secret, then run MoaV's entrypoint",
    )
    for needle, what in (
        ("""grep -q '^    exec setpriv --reuid=moav --regid=moav --init-groups /app/wstunnel "\\$@"$' /entrypoint.sh""", "ending in the one setpriv call"),
        ("""grep -q '^\\[ -f /state/keys/wstunnel-path.secret \\] && SECRET=""", "reading the path secret from /state/keys"),
        ("""grep -q '^set -- server --restrict-to "\\$WSTUNNEL_RESTRICT"$' /entrypoint.sh""", "passing --restrict-to"),
    ):
        check(needle in image, f"wstunnel: the build must fail if MoaV's entrypoint stops {what}")
    # No capability, no device, and only the configs volume, read-only.
    check(not spec.get("cap_add") and not spec.get("devices"), "services.moav-wstunnel: no cap_add and no devices; 8080 is not a privileged port")
    check(
        mounts(spec) == {"/configs": ("configs", True), STATUS_DIR: ("status", False)},
        "services.moav-wstunnel: mounts the configs volume read-only, the status volume, and nothing else",
    )
    check(
        not re.search(r"^\s*ENV\b.*\bWSTUNNEL_\w+=", dockerfile(compose, "moav-wstunnel"), flags=re.M),
        "wstunnel: no WSTUNNEL_* in the image environment; the entrypoint owns the destination",
    )
    for service in compose["services"]:
        check(
            not any(key.startswith(("WSTUNNEL_", "DOMAIN", "RUST_LOG")) for key in (compose["services"][service].get("environment") or {})),
            f"services.{service}: no WSTUNNEL_*, DOMAIN or RUST_LOG in the compose environment",
        )


def check_geoip(compose):
    """GeoIP: one writer, `moav-exporters`; every exporter that looks up countries reads."""
    check(mounts(compose["services"]["moav-singbox"]).get("/geoip") == ("geoip", True), "singbox: /geoip must be the geoip volume, read-only")
    writers = [s for s, spec in compose["services"].items() if mounts(spec).get("/geoip") == ("geoip", False)]
    check(writers == ["moav-exporters"], f"the geoip volume has one writer, moav-exporters; found {writers}")
    for service in ("moav-singbox", "moav-exporters"):
        check(
            not any(key.startswith("GEOIP") for key in (compose["services"][service].get("environment") or {})),
            f"services.{service}: no GEOIP_* in the compose environment; the database path is MoaV's default",
        )
        image = re.sub(r"^#.*$", "", dockerfile(compose, service), flags=re.M)
        check(re.search(r"chown 65534:65534 /geoip\b", image), f"{service}: /geoip must be owned by nobody in the image, whichever container creates the volume")
        check("import geoip, maxminddb" in image, f"{service}: the build must check that MoaV's geoip.py and maxminddb import")
    entrypoint = re.sub(r"^\s*#.*$", "", (PKG / "exporters" / "entrypoint.sh").read_text(), flags=re.M)
    check(
        "GEOIP_DB=/geoip/dbip-country-lite.mmdb" in entrypoint and "python -u /app/geoip-update.py" in entrypoint,
        "exporters: the entrypoint must run the GeoIP updater on MoaV's database path",
    )
    updater = (PKG / "exporters" / "geoip-update.py").read_text()
    check(
        "https://download.db-ip.com/free/dbip-country-lite-{}.mmdb.gz" in updater and "os.replace(TMP, DB)" in updater,
        "exporters: the updater must fetch DB-IP's monthly file and replace the old one by rename",
    )
    check(
        re.search(r"maxminddb==\S+ \\\n(\s+--hash=sha256:[a-f0-9]{64}( \\)?\n?)+", (PKG / "exporters" / "requirements.txt").read_text()),
        "exporters: maxminddb must be pinned by hash in requirements.txt",
    )


def check_awg(compose):
    """AmneziaWG: the listen port, what leaves the container, and the stop."""
    entrypoint = (PKG / "awg" / "dappnode-entrypoint.sh").read_text()
    code = re.sub(r"^\s*#.*$", "", entrypoint, flags=re.M)
    image = re.sub(r"^#.*$", "", dockerfile(compose, "moav-awg"), flags=re.M)

    # MoaV's entrypoint reads a fixed path, so the pinned copy is written
    # there; `configs` is read-only and cannot hold it.
    check(
        re.search(r"^SOURCE_CONFIG=/configs/amneziawg/awg0\.conf$", code, re.M)
        and re.search(r"^PINNED_CONFIG=/etc/amneziawg/awg0\.conf$", code, re.M),
        "awg: the entrypoint must read the configs volume and write the pinned copy where MoaV's entrypoint reads",
    )
    check(
        "ln -s" not in image and re.search(r"mkdir -m 700 /etc/amneziawg\b", image),
        "awg: /etc/amneziawg must be the container's own directory, mode 700, not a link into configs",
    )
    # A package cannot learn a remapped host port, and without a ListenPort the
    # daemon picks one at random.
    check(
        re.search(rf"^LISTEN_PORT={AWG_PORT}$", code, re.M)
        and 'print "ListenPort = " port' in code
        and re.search(r"listenport\[\[:space:\]\]\*=/ \{ next \}", code),
        f"awg: the entrypoint must replace the rendered config's ListenPort with {AWG_PORT}",
    )
    check(PORTS["moav-awg"] == [f"{AWG_PORT}:{AWG_PORT}/udp"], "awg: the published port must be the pinned listen port")

    # What the exporter reads is written here, filtered. `awg show` in full
    # carries the obfuscation parameters, the client addresses and, with header
    # protection on, that key; `dump` and `showconf` carry the private key.
    check(
        re.search(r"^export METRICS_STATE_DIR=/nonexistent$", code, re.M),
        "awg: the entrypoint must point MoaV's own state publishing at nothing",
    )
    check(
        re.search(rf"^PUBLISH_DIR={re.escape(AWG_PUBLISH_DIR)}$", code, re.M)
        and mounts(compose["services"]["moav-awg"]).get(AWG_PUBLISH_DIR) == ("awgmetrics", False),
        f"awg: the entrypoint must publish to the awgmetrics volume at {AWG_PUBLISH_DIR}",
    )
    shown = re.findall(r"\bawg (show\w*)([^|\n]*)", code)
    check(
        shown == [("show", ' "$INTERFACE" 2>/dev/null '), ("show", ' "$INTERFACE" peers 2>/dev/null)" ')],
        "awg: the entrypoint may read the interface with `awg show \"$INTERFACE\"` through the filter, and "
        "with `awg show \"$INTERFACE\" peers` (public keys only, for the re-pin) and no other way",
    )
    kept = re.search(r"/\^  \(([a-z |]+)\): /", code)
    check(
        kept and set(kept[1].split("|")) == {"public key", "listening port", "allowed ips", "latest handshake", "transfer"},
        "awg: the published state keeps the public keys, the port, the allowed addresses, the handshakes and the counters only",
    )
    exporter = re.sub(r"^\s*#.*$", "", (PKG / "exporters" / "entrypoint.sh").read_text(), flags=re.M)
    for file in ("awg-show.txt", "awg0.conf"):
        check(
            f'"$PUBLISH_DIR/{file}"' in code and f'"$AWG_DIR/{file}"' in exporter,
            f"awg: {file} must be published by the awg entrypoint and read by the exporters entrypoint",
        )
    check(
        re.search(rf"^AWG_DIR={re.escape(AWG_EXPORTER_DIR)}$", exporter, re.M)
        and re.search(r'^\s*AWG_STATE_FILE="\$AWG_STATE" python -u /app/amneziawg/main\.py &$', exporter, re.M),
        "exporters: the entrypoint must start MoaV's AmneziaWG exporter on the state file `awg` publishes",
    )

    # MoaV's entrypoint leaves a copy of the config, private key included, in
    # /tmp. DappNode has no tmpfs, so it is cleared before the next run; then
    # the pinned copy is written, then MoaV's entrypoint runs, as a child so
    # that a stop reaches it.
    order = [code.find(step) for step in ("find /tmp -mindepth 1 -delete\n", 'if ! pin_config "$PINNED_CONFIG"', "\n/entrypoint.sh &\n")]
    check(
        -1 not in order and order == sorted(order),
        "awg: the entrypoint must empty /tmp, then write the pinned config, then run MoaV's entrypoint",
    )
    check(
        "exec /entrypoint.sh" not in code
        and re.search(r"^trap stop TERM INT$", code, re.M)
        and 'pkill -TERM -P "$MOAV_PID" sleep' in code,
        "awg: MoaV's entrypoint must run as a child, with a stop handler that ends its sleep",
    )
    for needle, what in (
        ("""grep -q '^CONFIG_FILE="/etc/amneziawg/awg0.conf"$' /entrypoint.sh""", "reading /etc/amneziawg/awg0.conf"),
        ("""grep -q '^INTERFACE="awg0"$' /entrypoint.sh""", "naming the interface awg0"),
        ("""grep -q '^egress_firewall "\\$INTERFACE" || { .*exit 1; }$' /entrypoint.sh""", "failing when the egress rules cannot be installed"),
        ("""grep -q '^    \\[ -d "\\$METRICS_STATE_DIR" \\] || return 0$' /entrypoint.sh""", "skipping its own state file when the directory is missing"),
        ("""grep -q '^    sleep 15$' /entrypoint.sh""", "sleeping in the foreground"),
    ):
        check(needle in image, f"awg: the build must fail if MoaV's entrypoint stops {what}")


def check_wizard(wizard, compose):
    check(wizard.get("version") == "2", 'setup wizard version must be the string "2"')
    ids = [f.get("id") for f in wizard.get("fields", [])]
    check(len(ids) == len(set(ids)), "setup wizard field ids must be unique")
    for field in wizard.get("fields", []):
        for key in ("id", "title", "description"):
            check(key in field, f"wizard field {field.get('id')} is missing {key}")
        target = field.get("target", {})
        check(target.get("type") == "environment", f"wizard field {field['id']}: only environment targets (no portMapping)")
        check(not field.get("secret"), f"wizard field {field['id']}: no secrets in the wizard; they would be readable as environment")
        env = compose["services"].get(target.get("service"), {}).get("environment", {})
        check(target.get("name") in env, f"wizard field {field['id']} targets an env var the compose does not define")
        default = env.get(target.get("name"))
        if default is not None and "pattern" in field:
            check(re.fullmatch(field["pattern"], default), f"wizard field {field['id']}: the compose default does not match its pattern")
        if default is not None and "enum" in field:
            check(default in field["enum"], f"wizard field {field['id']}: the compose default is not one of its enum values")


def check_targets(targets, compose, manifest):
    short = short_name(manifest["name"])
    check(
        {(e.get("labels", {}).get("job"), tuple(e.get("targets", []))) for e in targets}
        == {
            ("singbox-users", (f"moav-singbox.{short}.dappnode:9102",)),
            ("xray-users", (f"moav-exporters.{short}.dappnode:9103",)),
            ("amneziawg", (f"moav-exporters.{short}.dappnode:9587",)),
            ("telemt-api", (f"moav-telemt.{short}.dappnode:9104",)),
        },
        "the Prometheus targets must be the sing-box exporter in moav-singbox (:9102), the Xray (:9103) and AmneziaWG "
        "(:9587) exporters in moav-exporters, and the telemt exporter in moav-telemt (:9104)",
    )
    for entry in targets:
        check(entry.get("labels", {}).get("job"), "every Prometheus target needs a job label")
        for target in entry.get("targets", []):
            match = re.fullmatch(rf"([\w-]+)\.{re.escape(short)}\.dappnode:(\d+)", target)
            check(match, f"target {target} must be <service>.{short}.dappnode:<port>")
            if not match:
                continue
            check(match[1] in compose["services"], f"target {target} names an unknown service")
            if match[1] in compose["services"]:
                exposed = re.findall(r"\b(\d+)\b", " ".join(re.findall(r"^EXPOSE (.+)$", dockerfile(compose, match[1]), re.M)))
                check(match[2] in exposed, f"target {target}: the port is not exposed by the {match[1]} image")


def check_dashboard(path, manifest):
    dashboard = json.loads(path.read_text())
    short = short_name(manifest["name"])
    uid = dashboard.get("uid", "")
    check(uid.startswith(short), f"{path.name}: dashboard uid must start with {short}")
    check(len(re.sub(r"[\W_]+", "-", uid)) <= 40, f"{path.name}: dashboard uid is longer than 40 characters once sanitised")
    check("__inputs" not in dashboard, f"{path.name}: the DMS manager does not substitute __inputs")

    def walk(node):
        if isinstance(node, dict):
            if "datasource" in node:
                check(
                    node["datasource"] == {"type": "prometheus", "uid": DMS_DATASOURCE_UID},
                    f"{path.name}: datasource {node['datasource']!r} is not the DMS Prometheus datasource",
                )
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(dashboard)
    return uid


def check_docs(files):
    """docs/DECISIONS.md, sections 3 and 4, and docs/ROADMAP.md, Phase 2."""
    started = files["gettingStarted"].read_text()
    head = "\n".join(started.splitlines()[:25]).lower()
    check("home ip" in head and "exit" in head, "getting-started.md must state the residential exit near the top")
    lowered = started.lower()
    check("egress isolation" in lowered, "getting-started.md must describe egress isolation")
    check("snowflake" in lowered and "conduit" in lowered, "getting-started.md must say how Snowflake and Conduit differ")
    check("domain" in lowered, "getting-started.md must cover the domainless caveats")

    disclaimer = files["disclaimer"].read_text().lower()
    for word in ("exit", "isp", "law", "abuse"):
        check(word in disclaimer, f"disclaimer.md must cover: {word}")

    control_plane = PKG / "CONTROL_PLANE.md"
    check(control_plane.is_file(), "CONTROL_PLANE.md is missing")
    check("DESIGN-control-plane.md" in control_plane.read_text(), "CONTROL_PLANE.md must point at docs/DESIGN-control-plane.md")
    for path in [PKG / s.removeprefix("moav-") / "dappnode-entrypoint.sh" for s in PROTOCOL_SERVICES]:
        text = path.read_text()
        check("STUB(control-plane)" not in text and "TODO(control-plane)" not in text,
              f"{path.relative_to(PKG)}: a stub marker is left in a built control plane")


STATUS_DIR = "/var/lib/moav-status"


def check_status_plane(compose, manifest):
    """Phase 3 of docs/DESIGN-control-plane.md: status, rotation, address choice, reachability."""
    services = compose["services"]
    check(mounts(services[MAIN_SERVICE]).get(STATUS_DIR) == ("status", True), "moav-admin: the status volume must be mounted read-only")
    for service in ("moav-singbox", "moav-xray", "moav-telemt", "moav-wstunnel"):
        check(mounts(services[service]).get(STATUS_DIR) == ("status", False), f"{service}: the status volume must be mounted writable")
        text = (PKG / service.removeprefix("moav-") / "dappnode-entrypoint.sh").read_text()
        code = re.sub(r"^\s*#.*$", "", text, flags=re.M)
        check(f"STATUS_FILE={STATUS_DIR}/{service}.restart" in code, f"{service}: the watcher must write why it stops to the status volume")
        stops = len(re.findall(r"^\s*kill -TERM 1$", code, re.M))
        notes = len(re.findall(r"^\s*note_restart \"", code, re.M))
        check(stops >= 1 and stops == notes, f"{service}: every stop by the watcher must say why (note_restart before kill -TERM 1)")
        check(f"{STATUS_DIR}" in dockerfile(compose, service), f"{service}: the image must own {STATUS_DIR} for uid 2000")
    check(not services["moav-telemt"].get("cap_add"), "moav-telemt: no cap_add; 993 binds as uid 2000")
    check(STATUS_DIR in dockerfile(compose, MAIN_SERVICE), f"{MAIN_SERVICE}: the image must own {STATUS_DIR} for uid 2000")

    envs = {e for g in manifest.get("globalEnvs", []) if g.get("services") == [MAIN_SERVICE] for e in g.get("envs", [])}
    check({"PUBLIC_IP", "HOSTNAME", "UPNP_AVAILABLE", "NO_NAT_LOOPBACK"} <= envs,
          "globalEnvs must give moav-admin PUBLIC_IP, HOSTNAME, UPNP_AVAILABLE and NO_NAT_LOOPBACK")

    awg = re.sub(r"^\s*#.*$", "", (PKG / "awg" / "dappnode-entrypoint.sh").read_text(), flags=re.M)
    check(re.search(r"^\s*repin_peers$", awg, re.M), "awg: the watcher must re-pin the peer list if the interface was recreated")
    check("ip_forward" in awg and "IP_FORWARD_FILE" in awg, "awg: must publish ip_forward for the status page")
    stops = len(re.findall(r"^\s*kill -TERM 1$", awg, re.M))
    notes = len(re.findall(r"^\s*note_restart \"", awg, re.M))
    check(stops >= 1 and notes >= stops, "awg: every stop must say why (note_restart)")

    app = PKG / "admin" / "app"
    main = (app / "main.py").read_text()
    for route in ('"/status"', '"/settings"', '"/api/admin/password"', '"/api/settings"', '"/api/reachability/check"'):
        check(route in main, f"admin/app/main.py: the route {route} is missing")
    rotate = (app / "rotate.py").read_text()
    check("data_send(\"admin-password\"" in rotate and "write_password_hash" in rotate,
          "rotate.py: a rotation must store the hash and send admin-password again")
    check("data_send(\"reachability\"" in (app / "reach.py").read_text(), "reach.py: must send the reachability summary")
    check("lastseen.json" in (app / "lastseen.py").read_text(), "lastseen.py: the last-seen record must persist")
    check("settings.json" in (app / "settings.py").read_text(), "settings.py: the bundle host choice must persist in settings.json")


def check_control_plane(compose, manifest):
    """Phase 1 of docs/DESIGN-control-plane.md: the admin service, the watchers, the hand-off."""
    # The compose file must stay small: DAPPMANAGER's limit, and the task's.
    check((PKG / "docker-compose.yml").stat().st_size < 10 * 1024, "docker-compose.yml must stay under 10 KB")

    admin = compose["services"][MAIN_SERVICE]
    admin_mounts = mounts(admin)
    check(admin_mounts.get("/state") == ("state", False), "moav-admin: /state must be the state volume, writable")
    check(admin_mounts.get("/configs") == ("configs", False), "moav-admin: /configs must be the configs volume, writable")
    check(admin_mounts.get("/var/lib/moav-awg") == ("awgmetrics", True),
          "moav-admin: /var/lib/moav-awg must be the awgmetrics volume, read-only")
    check(not admin.get("ports"), "moav-admin: the UI port is never published")

    ui = manifest.get("links", {}).get("ui", "")
    check(ui == "http://moav.public.dappnode:8443", "links.ui must be http://moav.public.dappnode:8443")
    envs = {e for g in manifest.get("globalEnvs", []) if g.get("services") == [MAIN_SERVICE] for e in g.get("envs", [])}
    check({"PUBLIC_IP", "HOSTNAME", "UPNP_AVAILABLE"} <= envs, "globalEnvs must give moav-admin PUBLIC_IP, HOSTNAME and UPNP_AVAILABLE")

    # The wizard's toggles and values are read by the reconcile, from this service's environment.
    expected = {"ENABLE_REALITY", "ENABLE_SS", "ENABLE_SNELL", "ENABLE_XHTTP", "ENABLE_AMNEZIAWG", "ENABLE_TELEMT",
                "ENABLE_WSTUNNEL", "REALITY_TARGET", "TELEMT_TLS_DOMAIN", "INITIAL_USERS"}
    reconcile = (PKG / "admin" / "bin" / "reconcile.sh").read_text()
    for name in sorted(expected):
        check(name in reconcile, f"admin/bin/reconcile.sh does not read {name}")
    check(not re.search(r"^\s*set -[a-z]*x", reconcile, re.M), "admin/bin/reconcile.sh must not trace: it handles keys")

    # Every config that is installed is whole when it appears, and the generation comes last.
    check(reconcile.index("install_cfg \"$WORK/sing-box.json\"") < reconcile.index('mv -f "$tmp" "$CONFIGS/.generation"'),
          "the reconcile must write .generation after the configs")

    # A requirements file with a version and no hash is a pin that pip would not check.
    requirements = (PKG / "admin" / "requirements.txt").read_text()
    pinned = re.findall(r"^[A-Za-z0-9_.-]+==\S+", requirements, re.M)
    hashed = re.findall(r"^[A-Za-z0-9_.-]+==\S+ \\\n\s+--hash=sha256:", requirements, re.M)
    check(pinned and len(pinned) == len(hashed), "admin/requirements.txt: every requirement needs a hash")

    # Nothing that holds a password may reach a log or the console.
    for path in sorted((PKG / "admin" / "app").glob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            logging_call = name in {"debug", "info", "warning", "error", "exception", "critical", "print"}
            if not logging_call:
                continue
            for arg in node.args[1:] if name != "print" else node.args:
                names = {n.id for n in ast.walk(arg) if isinstance(n, ast.Name)}
                # In the MahsaNet code the API key and the share links are secrets too.
                secrets = {"password", "pw", "secret", "stored"}
                if path.name in ("mahsanet.py", "donate.py"):
                    secrets |= {"key", "_key", "token", "link", "links"}
                check(not (names & secrets),
                      f"{path.name}:{node.lineno}: a log or print call is given a password")

    # Every protocol container waits for the generation and watches it.
    for service in PROTOCOL_SERVICES:
        text = (PKG / service.removeprefix("moav-") / "dappnode-entrypoint.sh").read_text()
        code = re.sub(r"^\s*#.*$", "", text, flags=re.M)
        check("GENERATION_FILE=/configs/.generation" in code, f"{service}: the entrypoint must read /configs/.generation")
        check(re.search(r"^ready\(\) \{ .*\$GENERATION_FILE.* \}$", code, re.M),
              f"{service}: the idle gate must wait for the generation file as well as the config")
        check(re.search(r"^watch_generation &$", code, re.M), f"{service}: the entrypoint must start the generation watcher")
        check(re.search(r"^WATCH_SECONDS=5$", code, re.M), f"{service}: the watcher must poll every 5 seconds")
    awg = re.sub(r"^\s*#.*$", "", (PKG / "awg" / "dappnode-entrypoint.sh").read_text(), flags=re.M)
    check('awg syncconf "$INTERFACE"' in awg, "awg: a changed peer list must be applied with `awg syncconf`")
    check(awg.index("START_GENERATION=") < awg.index("pin_config \"$PINNED_CONFIG\""),
          "awg: the generation is read before the config is, so that a change in between is seen")


def check_donation(compose, manifest, wizard_raw):
    """0.5.3, MahsaNet donation (app/donate.py): the API key is a secret that only the UI writes,
    and a donated user is rendered with Reality and XHTTP and nothing else."""
    # The key is never configuration: not in the compose file, the manifest or the wizard.
    for what, text in (("docker-compose.yml", (PKG / "docker-compose.yml").read_text()),
                       ("dappnode_package.json", json.dumps(manifest)), ("setup-wizard.json", wizard_raw)):
        check("MAHSANET_API_KEY" not in text and "mahsanet.key" not in text,
              f"{what}: the MahsaNet API key must not be configuration; the UI writes it to state")
    app = PKG / "admin" / "app"
    check((app / "mahsanet.py").is_file() and (app / "donate.py").is_file(), "admin/app: mahsanet.py and donate.py are missing")
    donate_src = (app / "donate.py").read_text()
    check('KEY_FILE = ADMIN_DIR / "mahsanet.key"' in donate_src and "0o600" in donate_src,
          "donate.py: the key file is state/admin/mahsanet.key, written 0600")
    client_src = (app / "mahsanet.py").read_text()
    check("_NoRedirect" in client_src, "mahsanet.py: a redirect must not be followed (the key is in the headers)")
    check("os.environ" not in re.sub(r'os\.environ\.get\("MAHSANET_API_URL"[^)]*\)', "", client_src),
          "mahsanet.py: the only environment variable it reads is MAHSANET_API_URL")
    # The donated user's render: no Shadowsocks, Snell, AmneziaWG, wstunnel or Telegram.
    reconcile = (PKG / "admin" / "bin" / "reconcile.sh").read_text()
    check("create-donated)" in reconcile and "is_donated" in reconcile, "reconcile.sh: donated users are missing")
    loop = reconcile[reconcile.index('for id in "${USER_IDS[@]}"; do\n    unset USER_UUID'):reconcile.index("# --- sing-box")]
    check(loop.index("is_donated") < loop.index("shadowsocks.env") and loop.index("is_donated") < loop.index("TELEMT_USERS_TOML"),
          "reconcile.sh: a donated user must leave the render loop before Shadowsocks and Telegram")
    check(len(re.findall(r'is_donated "\$id" && continue', reconcile)) == 2,
          "reconcile.sh: a donated user gets no per-user secrets and no AmneziaWG peer")
    # The tests are not shipped: the image copies app/ only.
    dockerfile = (PKG / "admin" / "Dockerfile").read_text()
    check("COPY app/ /srv/control/" in dockerfile and (PKG / "admin" / "tests").is_dir() and "tests" not in dockerfile,
          "admin/Dockerfile must copy app/ only, not tests/")
    # And they pass.
    tests = PKG / "admin" / "tests" / "test_mahsanet.py"
    run = subprocess.run([sys.executable, "-I", str(tests)], capture_output=True, text=True, check=False)
    check(run.returncode == 0, "admin/tests/test_mahsanet.py fails:\n" + run.stderr[-1500:])


def main():
    files = release_files()
    if errors:
        return
    manifest = json.loads(files["manifest"].read_text())
    compose_raw = files["compose"].read_text()
    compose = yaml.safe_load(compose_raw)
    wizard = yaml.safe_load(files["setupWizard"].read_text())
    targets = yaml.safe_load(files["prometheusTargets"].read_text())

    check_compose(compose, manifest, compose_raw)
    if errors:
        return
    check_manifest(manifest, compose)
    check_dockerfiles(manifest, compose)
    check_wizard(wizard, compose)
    check_targets(targets, compose, manifest)
    uids = [check_dashboard(path, manifest) for path in files["grafanaDashboards"]]
    check(len(uids) == len(set(uids)), "dashboard uids must be unique")
    check_docs(files)
    check_control_plane(compose, manifest)
    check_status_plane(compose, manifest)
    check_donation(compose, manifest, files["setupWizard"].read_text())
    check(files["avatar"].read_bytes()[:8] == b"\x89PNG\r\n\x1a\n", "avatar is not a PNG")


if __name__ == "__main__":
    main()
    if errors:
        print(f"moav: {len(errors)} problem(s)")
        for error in errors:
            print(f"  - {error}")
        sys.exit(1)
    print("moav: all checks passed")
