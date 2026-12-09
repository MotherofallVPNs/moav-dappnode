"""Can the node's published ports be reached from outside? (docs/DESIGN-control-plane.md, 3.5)

DappNode forwards the published ports on the owner's router by UPnP, when the
router has it (the global UPNP_AVAILABLE). When it does not, or the provider
shares one address between customers (CGNAT), the protocols are up and nobody
can reach them. The owner should be told, and told which ports.

The check is a connection from this container to each published port on the
node's public IP (the global PUBLIC_IP), which goes out through DappNode's own
network and back in through the same forward a client would use. Two limits,
both said on the page:

  * A router that does not loop traffic back to the node's own public address
    (the global NO_NAT_LOOPBACK is `true`) makes the check fail for every port
    whether it is forwarded or not. It is not run then, and the answer is
    "cannot tell from here".
  * UDP does not answer a probe. A UDP port is "not refused" when no ICMP port
    unreachable comes back, which is all that can be said from inside; a UDP
    port nothing listens on is refused.

The result is kept in memory. A one-line summary of it goes to the package page
through data-send as `reachability`, when it changes.
"""

import ipaddress
import logging
import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import dappnode
from settings import host_options, published_ports

log = logging.getLogger("moav.reach")

CGNAT = ipaddress.ip_network("100.64.0.0/10")
RECHECK_SECONDS = 600.0
FIRST_CHECK_DELAY = 45.0
TCP_TIMEOUT = 3.0
UDP_TIMEOUT = 1.5

# Per port: ok (reached, or for UDP not refused), refused (the node answered and
# nothing listens: the protocol is not running, not a router problem), closed
# (no answer: not forwarded, or blocked), unknown (cannot be checked from here).


def _global(name: str) -> str:
    return os.environ.get(f"_DAPPNODE_GLOBAL_{name}", "").strip().lower()


def _probe_tcp(ip: str, port: int) -> str:
    try:
        with socket.create_connection((ip, port), timeout=TCP_TIMEOUT):
            return "ok"
    except ConnectionRefusedError:
        return "refused"
    except OSError:
        return "closed"


def _probe_udp(ip: str, port: int) -> str:
    """One empty datagram. The services drop what they cannot read."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(UDP_TIMEOUT)
            s.connect((ip, port))
            s.send(b"\x00")
            try:
                s.recv(16)
            except socket.timeout:
                return "ok"
            except ConnectionRefusedError:
                return "refused"
            return "ok"
    except OSError:
        return "closed"


def _explain(state: str, proto: str) -> str:
    return {
        "ok": ("reachable from outside" if proto == "tcp"
               else "reachable from outside (UDP gives no answer to a probe: nothing refused it)"),
        "refused": "the node answers, but nothing listens on this port yet",
        "closed": "not reachable: forward it on your router",
        "unknown": "cannot be checked from here",
    }[state]


def run_check() -> dict:
    """A round of probes. Never raises; the result says what it could not do."""
    options = host_options()
    ip = options["ip"]
    upnp = _global("UPNP_AVAILABLE")
    result = {"at": int(time.time()), "ip": ip, "upnp": {"true": True, "false": False}.get(upnp),
              "loopback_blocked": _global("NO_NAT_LOOPBACK") == "true", "ports": [], "cgnat": False,
              "all_ok": False, "note": ""}
    ports = published_ports()
    if not ip:
        result["note"] = "DappNode has not told this package its public IP, so there is nothing to check."
        result["ports"] = [{**p, "state": "unknown", "text": _explain("unknown", p["proto"])} for p in ports]
        return result
    in_cgnat = ipaddress.IPv4Address(ip) in CGNAT
    if result["loopback_blocked"]:
        states = ["unknown"] * len(ports)
    else:
        with ThreadPoolExecutor(max_workers=12) as pool:
            states = list(pool.map(lambda p: (_probe_tcp if p["proto"] == "tcp" else _probe_udp)(ip, p["port"]), ports))
    tcp = [s for p, s in zip(ports, states) if p["proto"] == "tcp"]
    if tcp and "ok" not in tcp:
        # No TCP port gets through, so "nothing refused the UDP probe" says nothing.
        states = ["unknown" if s == "ok" and p["proto"] == "udp" else s for p, s in zip(ports, states)]
    result["ports"] = [{**p, "state": s, "text": _explain(s, p["proto"])} for p, s in zip(ports, states)]
    # UDP never fails a probe, so "no port answers" is judged on the TCP ones.
    all_tcp_closed = bool(tcp) and all(s == "closed" for s in tcp)
    result["cgnat"] = in_cgnat or (all_tcp_closed and not result["loopback_blocked"])
    # Nothing to tell the owner: every port answered and nothing in the way.
    result["all_ok"] = bool(ports) and all(s == "ok" for s in states) and not result["cgnat"]
    return result


def summary(result: dict) -> str:
    """One line for the package page: at most 700 characters, no secret in it."""
    ports = result["ports"]
    if not ports:
        return "No protocol is switched on, so no port is published."
    if result["loopback_blocked"]:
        return ("Cannot be checked from the node: the router does not loop traffic back to the node's own "
                "public address. Test a port from another network.")
    if not result["ip"]:
        return result["note"]
    closed = [f"{p['port']}/{p['proto']}" for p in ports if p["state"] == "closed"]
    refused = [f"{p['port']}/{p['proto']}" for p in ports if p["state"] == "refused"]
    upnp = {True: "UPnP is available", False: "UPnP is not available", None: "UPnP status unknown"}[result["upnp"]]
    if not closed and not refused:
        udp = sum(1 for p in ports if p["proto"] == "udp")
        tail = f" ({udp} UDP: nothing refused them, which is all a UDP probe can show)" if udp else ""
        return f"All {len(ports)} published ports are reachable from outside{tail}."
    text = f"{len(ports) - len(closed) - len(refused)} of {len(ports)} published ports reachable from outside."
    if closed:
        text += f" Not reachable: {', '.join(closed)}."
        text += " Forward them on your router to this DappNode." if result["upnp"] is not True else \
            " DappNode asked the router to forward them and it did not."
    if refused:
        text += f" Nothing listening on: {', '.join(refused)}."
    if result["cgnat"]:
        text += " This looks like carrier-grade NAT: ask your provider for a public address."
    return (text + f" {upnp}.")[:700]


class Watcher:
    """Holds the last result, and sends its summary when it changes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._result: dict | None = None
        self._sent: str | None = None

    def get(self, max_age: float = RECHECK_SECONDS) -> dict:
        with self._lock:
            result = self._result
        if result is None or time.time() - result["at"] > max_age:
            return self.check(send=False)  # a page request does not wait for DAPPMANAGER
        return result

    def peek(self) -> dict | None:
        """The last result, if there is one. Never probes."""
        with self._lock:
            return self._result

    def check(self, send: bool = True) -> dict:
        result = run_check()
        with self._lock:
            self._result = result
        if send:
            self._send(result)
        return result

    def _send(self, result: dict) -> None:
        text = summary(result)
        with self._lock:
            if text == self._sent:
                return
        if dappnode.data_send("reachability", text):
            with self._lock:
                self._sent = text
            log.info("sent the reachability summary to DAPPMANAGER")


watcher = Watcher()


def _loop() -> None:
    time.sleep(FIRST_CHECK_DELAY)  # the protocol services are still coming up after a start
    while True:
        try:
            watcher.check()
        except Exception:  # noqa: BLE001 - a failed round must not end the loop
            log.exception("the reachability check failed")
        time.sleep(RECHECK_SECONDS)


def start() -> None:
    threading.Thread(target=_loop, daemon=True, name="reach").start()
