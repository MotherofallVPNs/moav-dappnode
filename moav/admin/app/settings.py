"""What the package is: its ports, its protocols, and the owner's settings.

The ports are constants of the package (docs/DESIGN-control-plane.md, section 1):
a package cannot learn a remapped host port, so every client config carries
these and no others. The toggles and the three values come from the setup
wizard, as environment on this service. None of them is a secret.
"""

import os
from pathlib import Path

STATE = Path(os.environ.get("STATE_DIR", "/state"))
CONFIGS = Path(os.environ.get("CONFIGS_DIR", "/configs"))
# The `awgmetrics` volume, mounted read-only: what moav-awg publishes about its interface.
AWG_PUBLISHED = Path(os.environ.get("AWG_PUBLISHED_DIR", "/var/lib/moav-awg"))

PACKAGE_DOMAIN = "moav.public.dappnode"
UI_PORT = 8443
PORT_REALITY = 4443

# One row per protocol. `config` is where the reconcile puts the config that
# makes it listen (under CONFIGS); `service` is the container that serves it.
# A TCP port is probed from here. AmneziaWG is UDP and is read from the state
# file moav-awg publishes.
PROTOCOLS = [
    {"key": "reality", "name": "Reality", "env": "ENABLE_REALITY", "service": "moav-singbox",
     "port": 4443, "proto": "tcp", "config": "sing-box/config.json"},
    {"key": "ss", "name": "Shadowsocks-2022", "env": "ENABLE_SS", "service": "moav-singbox",
     "port": 8388, "proto": "tcp+udp", "config": "sing-box/config.json"},
    {"key": "snell", "name": "Snell", "env": "ENABLE_SNELL", "service": "moav-singbox",
     "port": 8389, "proto": "tcp", "config": "sing-box/config.json"},
    {"key": "xhttp", "name": "XHTTP", "env": "ENABLE_XHTTP", "service": "moav-xray",
     "port": 2096, "proto": "tcp", "config": "xray/config.json"},
    {"key": "awg", "name": "AmneziaWG", "env": "ENABLE_AMNEZIAWG", "service": "moav-awg",
     "port": 51821, "proto": "udp", "config": "amneziawg/awg0.conf"},
    {"key": "wstunnel", "name": "AmneziaWG over wstunnel", "env": "ENABLE_WSTUNNEL",
     "service": "moav-wstunnel", "port": 8080, "proto": "tcp", "config": "wstunnel/path.secret"},
    {"key": "telemt", "name": "Telegram MTProxy", "env": "ENABLE_TELEMT", "service": "moav-telemt",
     "port": 993, "proto": "tcp", "config": "telemt/config.toml"},
]

# What each exporter serves, probed from here. The sing-box exporter runs inside
# moav-singbox (it needs the Clash API, which stays on localhost).
EXPORTERS = [
    {"name": "sing-box users", "service": "moav-singbox", "port": 9102},
    {"name": "Xray users", "service": "moav-exporters", "port": 9103},
    {"name": "AmneziaWG", "service": "moav-exporters", "port": 9587},
    {"name": "Telegram MTProxy", "service": "moav-telemt", "port": 9104},
]


def service_host(service: str) -> str:
    """The name DappNode gives a service on its network."""
    return f"{service}.{PACKAGE_DOMAIN}"


def enabled(env_name: str) -> bool:
    return os.environ.get(env_name, "true").strip().lower() == "true"


def public_host() -> str:
    """Where clients connect: DappNode's global PUBLIC_IP, else its HOSTNAME."""
    for name in ("_DAPPNODE_GLOBAL_PUBLIC_IP", "_DAPPNODE_GLOBAL_HOSTNAME"):
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""
