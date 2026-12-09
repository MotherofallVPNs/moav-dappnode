"""What the package is: its ports, its protocols, and the owner's settings.

The ports are constants of the package (docs/DESIGN-control-plane.md, section 1):
a package cannot learn a remapped host port, so every client config carries
these and no others. The toggles and the three values come from the setup
wizard, as environment on this service. None of them is a secret.
"""

import ipaddress
import json
import os
import re
import threading
from pathlib import Path

STATE = Path(os.environ.get("STATE_DIR", "/state"))
CONFIGS = Path(os.environ.get("CONFIGS_DIR", "/configs"))
# The `awgmetrics` volume, mounted read-only: what moav-awg publishes about its interface.
AWG_PUBLISHED = Path(os.environ.get("AWG_PUBLISHED_DIR", "/var/lib/moav-awg"))
# The `status` volume, mounted read-only: each protocol container writes there why it last stopped itself.
STATUS_DIR = Path(os.environ.get("STATUS_DIR", "/var/lib/moav-status"))
ADMIN_DIR = STATE / "admin"
SETTINGS_FILE = ADMIN_DIR / "settings.json"

PACKAGE_DOMAIN = "moav.public.dappnode"
UI_PORT = 8443
PORT_REALITY = 4443

# One row per protocol. `config` is where the reconcile puts the config that
# makes it listen (under CONFIGS); `service` is the container that serves it.
# A TCP port is probed from here. AmneziaWG is UDP and is read from the state
# file moav-awg publishes.
PROTOCOLS = [
    {"key": "reality", "name": "Reality", "env": "ENABLE_REALITY", "service": "moav-singbox",
     "port": 4443, "proto": "tcp", "config": "sing-box/config.json", "exporter": "singbox"},
    {"key": "ss", "name": "Shadowsocks-2022", "env": "ENABLE_SS", "service": "moav-singbox",
     "port": 8388, "proto": "tcp+udp", "config": "sing-box/config.json", "exporter": "singbox"},
    {"key": "snell", "name": "Snell", "env": "ENABLE_SNELL", "service": "moav-singbox",
     "port": 8389, "proto": "tcp", "config": "sing-box/config.json", "exporter": "singbox"},
    {"key": "xhttp", "name": "XHTTP", "env": "ENABLE_XHTTP", "service": "moav-xray",
     "port": 2096, "proto": "tcp", "config": "xray/config.json", "exporter": "xray"},
    {"key": "awg", "name": "AmneziaWG", "env": "ENABLE_AMNEZIAWG", "service": "moav-awg",
     "port": 51821, "proto": "udp", "config": "amneziawg/awg0.conf", "exporter": "awg"},
    {"key": "wstunnel", "name": "AmneziaWG over wstunnel", "env": "ENABLE_WSTUNNEL",
     "service": "moav-wstunnel", "port": 8080, "proto": "tcp", "config": "wstunnel/path.secret",
     "exporter": None},
    {"key": "telemt", "name": "Telegram MTProxy", "env": "ENABLE_TELEMT", "service": "moav-telemt",
     "port": 993, "proto": "tcp", "config": "telemt/config.toml", "exporter": "telemt"},
]

# What each exporter serves, probed from here. The sing-box exporter runs inside
# moav-singbox (it needs the Clash API, which stays on localhost). `series` is a
# metric that exists only while the thing it reports on does: it is what
# "serving" means for the protocols that exporter covers, and `needs` a value
# it must have.
EXPORTERS = [
    {"key": "singbox", "name": "sing-box users", "service": "moav-singbox", "port": 9102,
     "series": "singbox_active_connections", "needs": None},
    {"key": "xray", "name": "Xray users", "service": "moav-exporters", "port": 9103,
     "series": "xray_total_users", "needs": None},
    {"key": "awg", "name": "AmneziaWG", "service": "moav-exporters", "port": 9587,
     "series": "amneziawg_interface_info", "needs": None},
    {"key": "telemt", "name": "Telegram MTProxy", "service": "moav-telemt", "port": 9104,
     "series": "telemt_api_up", "needs": 1.0},
]


def service_host(service: str) -> str:
    """The name DappNode gives a service on its network."""
    return f"{service}.{PACKAGE_DOMAIN}"


def enabled(env_name: str) -> bool:
    return os.environ.get(env_name, "true").strip().lower() == "true"


_HOST_OK = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
BUNDLE_HOSTS = ("ip", "hostname")
_settings_lock = threading.Lock()


def _global(name: str) -> str:
    return os.environ.get(f"_DAPPNODE_GLOBAL_{name}", "").strip()


def host_options() -> dict[str, str]:
    """What DappNode says the node's address is, as an IP and as a name. An
    empty string is "not known". A value that is not a plain IPv4 address or
    host name is dropped: it goes into client configs and shell scripts."""
    ip = _global("PUBLIC_IP")
    try:
        ip = str(ipaddress.IPv4Address(ip))
    except ValueError:
        ip = ""
    name = _global("HOSTNAME")
    return {"ip": ip, "hostname": name if _HOST_OK.match(name) else ""}


def read_settings() -> dict:
    try:
        data = json.loads(SETTINGS_FILE.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def bundle_host_choice() -> str:
    choice = read_settings().get("bundle_host")
    return choice if choice in BUNDLE_HOSTS else "ip"


def set_bundle_host(choice: str) -> None:
    """Raises ValueError for a choice that is unknown or that DappNode gave no value for."""
    if choice not in BUNDLE_HOSTS:
        raise ValueError("the choice is ip or hostname")
    if not host_options()[choice]:
        raise ValueError("DappNode has not told this package its " + ("public IP" if choice == "ip" else "host name"))
    with _settings_lock:
        data = read_settings()
        data["bundle_host"] = choice
        ADMIN_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = SETTINGS_FILE.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, SETTINGS_FILE)


def public_host() -> str:
    """Where clients connect: the owner's choice (`ip`, the default, or `hostname`),
    and the other one if DappNode gave no value for the chosen one."""
    options = host_options()
    choice = bundle_host_choice()
    other = "hostname" if choice == "ip" else "ip"
    return options[choice] or options[other]


def published_ports() -> list[dict]:
    """Every port the package publishes for the protocols that are switched on:
    {"port", "proto": "tcp" or "udp", "names": [protocol names]}."""
    ports: dict[tuple[int, str], list[str]] = {}
    for p in PROTOCOLS:
        if not enabled(p["env"]) or (p["key"] == "wstunnel" and not enabled("ENABLE_AMNEZIAWG")):
            continue
        for proto in p["proto"].split("+"):
            ports.setdefault((p["port"], proto), []).append(p["name"])
    return [{"port": port, "proto": proto, "names": names} for (port, proto), names in sorted(ports.items())]
