"""What is running, found by asking and not by listing containers.

There is no Docker here. A protocol is *configured* when its config is on the
`configs` volume, *listening* when its port accepts a TCP connection from this
container, and *serving* is what the exporters report. AmneziaWG is UDP, so it
is read from the interface state moav-awg publishes on `awgmetrics`.
"""

import socket
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from settings import AWG_PUBLISHED, CONFIGS, EXPORTERS, PROTOCOLS, enabled, service_host


def _tcp_open(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _metrics_up(host: str, port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/metrics", timeout=2) as response:
            return response.status == 200
    except (OSError, ValueError):
        return False


def awg_interface() -> dict:
    """Read the filtered state moav-awg publishes: interface up or not, and the peers."""
    try:
        text = (AWG_PUBLISHED / "awg-show.txt").read_text()
    except OSError:
        return {"up": False, "peers": 0, "handshakes": 0}
    return {
        "up": "interface: " in text,
        "peers": sum(1 for line in text.splitlines() if line.startswith("peer: ")),
        "handshakes": sum(1 for line in text.splitlines() if line.strip().startswith("latest handshake:")),
    }


def snapshot() -> dict:
    awg = awg_interface()

    def probe(p: dict) -> dict:
        on = enabled(p["env"])
        configured = (CONFIGS / p["config"]).is_file()
        if p["key"] == "awg":
            listening = awg["up"]
        else:
            listening = _tcp_open(service_host(p["service"]), p["port"]) if configured else False
        if not on:
            state, note = "off", "switched off in the setup"
        elif not configured:
            state = "waiting"
            note = ("needs AmneziaWG switched on" if p["key"] == "wstunnel" and not enabled("ENABLE_AMNEZIAWG")
                    else "no config rendered")
        elif listening:
            state, note = "listening", ""
        else:
            state, note = "starting", "configured, not accepting connections yet"
        row = {**p, "enabled": on, "configured": configured, "listening": listening,
               "state": state, "note": note}
        if p["key"] == "awg" and on:
            row["detail"] = f"{awg['peers']} peers, {awg['handshakes']} with a handshake"
        return row

    with ThreadPoolExecutor(max_workers=12) as pool:
        protocols = list(pool.map(probe, PROTOCOLS))
        exporters = list(pool.map(
            lambda e: {**e, "up": _metrics_up(service_host(e["service"]), e["port"])}, EXPORTERS))
    return {
        "protocols": protocols,
        "exporters": exporters,
        "listening": sum(1 for p in protocols if p["state"] == "listening"),
        "enabled": sum(1 for p in protocols if p["enabled"]),
    }
