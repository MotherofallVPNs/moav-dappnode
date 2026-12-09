"""What is running, found by asking and not by listing containers.

There is no Docker here (docs/DESIGN-control-plane.md, 3.4). For each protocol:

  enabled     the owner's toggle in the setup wizard (this service's environment)
  configured  its config is on the `configs` volume
  listening   its port accepts a TCP connection from this container; AmneziaWG
              is UDP, so it is the interface moav-awg publishes on `awgmetrics`
  serving     its exporter answers /metrics and the series that exporter has for
              this protocol exists (wstunnel has no exporter: it says "no exporter")
  restart     why the protocol's container last stopped itself, if its watcher did

AmneziaWG adds its peers (name, last handshake, transfer: the filtered state
file has no endpoint to read) and whether ip_forward is 1 in moav-awg's own
network namespace. Telemt adds its live numbers from its exporter. The answer is
kept for ten seconds, so a refresh is cheap and a page that is reloaded shows
the change within that.
"""

import re
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import metrics
from settings import AWG_PUBLISHED, CONFIGS, EXPORTERS, PROTOCOLS, STATUS_DIR, enabled, service_host

CACHE_SECONDS = 10.0

_cache: dict = {"at": 0.0, "value": None}
_lock = threading.Lock()


def _tcp_open(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


# ---- AmneziaWG: read from what moav-awg publishes ---------------------------

_UNITS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800, "year": 31536000}
_PEER_NAME = re.compile(r"^# ([A-Za-z0-9._@-]+)$")


def _handshake_seconds(text: str) -> int | None:
    """`awg show` words: "5 minutes, 55 seconds ago" is 355. None if never."""
    total = 0
    found = False
    for number, unit in re.findall(r"(\d+) (second|minute|hour|day|week|year)s?", text):
        total += int(number) * _UNITS[unit]
        found = True
    return total if found else None


def _read(path) -> str | None:
    try:
        return path.read_text()
    except OSError:
        return None


def awg_interface() -> dict:
    """The interface and its peers, from the filtered state file.

    The file keeps the interface name and public key, the listen port, and per peer
    the public key, the allowed addresses, the last handshake and the transfer
    counters: no endpoint, no obfuscation parameter, no key but public ones. Only the
    name, the handshake and the transfer are used here. The names come from the copy
    of the peer list moav-awg publishes next to it (a `# name` line above each
    PublicKey).
    """
    text = _read(AWG_PUBLISHED / "awg-show.txt")
    forward = (_read(AWG_PUBLISHED / "ip-forward") or "").strip()
    result = {"up": False, "peers": [], "ip_forward": int(forward) if forward in ("0", "1") else None}
    if text is None:
        return result
    result["up"] = "interface: " in text
    names: dict[str, str] = {}
    pending = None
    for line in (_read(AWG_PUBLISHED / "awg0.conf") or "").splitlines():
        line = line.strip()
        if line == "[Peer]":
            pending = None
        elif (m := _PEER_NAME.match(line)):
            pending = m.group(1)
        elif line.lower().startswith("publickey") and "=" in line and pending:
            names[line.split("=", 1)[1].strip()] = pending
    peer = None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("peer: "):
            peer = {"name": names.get(line[6:].strip(), "?"), "handshake": None, "handshake_seconds": None,
                    "transfer": ""}
            result["peers"].append(peer)
        elif peer is not None and line.startswith("latest handshake: "):
            peer["handshake_seconds"] = _handshake_seconds(line[18:])
            peer["handshake"] = line[18:].strip()
        elif peer is not None and line.startswith("transfer: "):
            peer["transfer"] = line[10:].strip()
    result["peers"].sort(key=lambda p: p["name"])
    return result


# ---- why a service last stopped itself --------------------------------------

def _restart_of(path) -> dict | None:
    """One line, "<epoch> <reason>", written by the container's watcher before it stops."""
    line = (_read(path) or "").strip()
    epoch, _, reason = line.partition(" ")
    if not epoch.isdigit() or not reason:
        return None
    reason = "".join(c for c in reason if c.isprintable())[:160]
    return {"at": int(epoch), "reason": reason}


def restart_reason(service: str) -> dict | None:
    if service == "moav-awg":
        return _restart_of(AWG_PUBLISHED / "restart-reason")
    return _restart_of(STATUS_DIR / f"{service}.restart")


def ago(epoch: float, now: float | None = None) -> str:
    seconds = max(0, int((now or time.time()) - epoch))
    if seconds < 90:
        return "just now"
    if seconds < 5400:
        return f"{round(seconds / 60)} min ago"
    if seconds < 172800:
        return f"{round(seconds / 3600)} h ago"
    return f"{seconds // 86400} days ago"


def _human_bytes(n: float) -> str:
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or unit == "TiB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


# ---- the snapshot -----------------------------------------------------------

def _build() -> dict:
    now = time.time()
    awg = awg_interface()

    with ThreadPoolExecutor(max_workers=12) as pool:
        fetched = dict(zip((e["key"] for e in EXPORTERS),
                           pool.map(lambda e: metrics.fetch(e["service"], e["port"], timeout=2), EXPORTERS)))

        def probe(p: dict) -> dict:
            on = enabled(p["env"])
            configured = (CONFIGS / p["config"]).is_file()
            if p["key"] == "awg":
                listening = awg["up"]
            else:
                listening = _tcp_open(service_host(p["service"]), p["port"]) if configured else False
            rows = fetched.get(p["exporter"]) if p["exporter"] else None
            if p["exporter"] is None:
                serving = None
            else:
                exporter = next(e for e in EXPORTERS if e["key"] == p["exporter"])
                got = metrics.value(rows, exporter["series"]) if rows is not None else None
                serving = bool(listening and got is not None and (exporter["needs"] is None or got == exporter["needs"]))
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
            restart = restart_reason(p["service"])
            if restart:
                restart = {**restart, "ago": ago(restart["at"], now)}
            return {**p, "enabled": on, "configured": configured, "listening": listening, "serving": serving,
                    "state": state, "note": note, "restart": restart}

        protocols = list(pool.map(probe, PROTOCOLS))

    exporters = [{**e, "up": fetched[e["key"]] is not None} for e in EXPORTERS]

    telemt = None
    rows = fetched.get("telemt")
    if rows is not None and metrics.value(rows, "telemt_api_up") == 1.0:
        connections = metrics.value(rows, "telemt_api_connections_current")
        octets = metrics.value(rows, "telemt_api_octets_total")
        accepting = metrics.value(rows, "telemt_api_gate_accepting")
        telemt = {"connections": None if connections is None else int(connections),
                  "traffic": None if octets is None else _human_bytes(octets),
                  "accepting": None if accepting is None else accepting == 1.0}

    awg_on = enabled("ENABLE_AMNEZIAWG")
    return {
        "protocols": protocols,
        "exporters": exporters,
        "listening": sum(1 for p in protocols if p["state"] == "listening"),
        "enabled": sum(1 for p in protocols if p["enabled"]),
        "awg": {**awg, "enabled": awg_on, "with_handshake": sum(1 for p in awg["peers"] if p["handshake_seconds"] is not None)},
        "telemt": telemt,
        "at": int(now),
    }


def snapshot() -> dict:
    """Cached for ten seconds. The lock is held while it is built, so a burst of
    requests makes one round of probes."""
    with _lock:
        if _cache["value"] is None or time.time() - _cache["at"] > CACHE_SECONDS:
            _cache["value"] = _build()
            _cache["at"] = time.time()
        return _cache["value"]
