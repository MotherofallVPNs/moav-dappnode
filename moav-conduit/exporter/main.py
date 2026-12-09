#!/usr/bin/env python3
"""Conduit cumulative Prometheus exporter.

Conduit serves its own Prometheus metrics (scraped directly by DMS), but its
byte counters live in the relay process and RESET to zero on every restart, so
a dashboard that reads them shows only the traffic since the last restart. DMS
keeps 15 days and loads no recording rules, so lifetime totals have to be kept
here.

This exporter polls the relay's /metrics, accumulates the byte counters across
relay restarts (reset-aware, see accumulate()), persists the totals to a state
file on its own named volume so they survive exporter restarts too, and
republishes them as stable moav_conduit_* series:

  * moav_conduit_relayed_bytes_total{direction}  lifetime bytes, only goes up.
    Reset-aware, so rate()/increase() work normally on it. At most one poll
    interval of traffic is lost each time the relay itself restarts.
  * the relay's live gauges (connected/connecting clients, idle seconds, ...)
    passed through under the moav_conduit_ prefix, so one scrape target is
    enough for a dashboard.
  * moav_conduit_last_client_timestamp_seconds  when a client was last seen
    connected, persisted. 0 until the first one.

Stdlib only.
"""

import json
import os
import re
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

METRICS_URL = os.environ.get("CONDUIT_METRICS_URL", "http://127.0.0.1:9090/metrics")
STATE_FILE = os.environ.get("CONDUIT_STATE_FILE", "/var/lib/conduit-exporter/state.json")
PORT = int(os.environ.get("CONDUIT_EXPORTER_PORT", "9106"))
POLL_INTERVAL = int(os.environ.get("CONDUIT_POLL_INTERVAL", "15"))
HTTP_TIMEOUT = 5

# Conduit's own series, by the name it exposes, to the direction label we use.
BYTES_SERIES = {
    "conduit_bytes_downloaded": "downloaded",
    "conduit_bytes_uploaded": "uploaded",
}
# Live gauges passed through as moav_<name>. (name, help)
GAUGES = {
    "conduit_connected_clients": "Clients currently connected to the relay.",
    "conduit_connecting_clients": "Clients currently connecting to the relay.",
    "conduit_announcing": "Announcement requests in flight to the Psiphon broker.",
    "conduit_idle_seconds": "Seconds the relay has had no connecting and no connected client.",
    "conduit_is_live": "1 when the relay is connected to the Psiphon broker.",
    "conduit_uptime_seconds": "Seconds since the relay process started.",
    "conduit_max_common_clients": "Configured client limit.",
    "conduit_bandwidth_limit_bytes_per_second": "Configured bandwidth limit in bytes per second.",
}

# `name value` or `name{labels} value`; only unlabelled series are used.
SAMPLE_RE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)\s+([-+0-9.eE]+|NaN|[+-]Inf)\s*$")

state = {
    "bytes": {"downloaded": 0, "uploaded": 0},  # lifetime totals
    "last_raw": {"downloaded": 0, "uploaded": 0},  # relay counter at the last poll
    "last_uptime": 0.0,  # relay uptime at the last poll
    "restarts": 0,  # relay restarts seen
    "last_client": 0,  # epoch a client was last seen connected
}
live = {"gauges": {}, "reachable": 0, "last_success": 0, "ready": False}
lock = threading.Lock()


def parse_samples(text):
    """Unlabelled series in a Prometheus text exposition, as {name: float}."""
    samples = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        m = SAMPLE_RE.match(line)
        if m:
            try:
                samples[m.group(1)] = float(m.group(2))
            except ValueError:
                pass
    return samples


def accumulate(st, samples, now):
    """Advance the lifetime totals in `st` from one scrape of the relay.

    A relay restart zeroes its counters. It is detected by the relay's uptime
    going backwards or either byte counter dropping, and then everything the
    new process has counted so far is added: the totals never go down.
    Returns True if `st` changed.
    """
    uptime = samples.get("conduit_uptime_seconds", 0.0)
    raw = {
        d: int(samples[name])
        for name, d in BYTES_SERIES.items()
        if name in samples
    }
    if len(raw) != len(BYTES_SERIES):
        return False  # a partial scrape must not move any counter

    restarted = uptime < st["last_uptime"] or any(raw[d] < st["last_raw"][d] for d in raw)
    changed = False
    for d, value in raw.items():
        delta = value if restarted else value - st["last_raw"][d]
        if delta:
            st["bytes"][d] += delta
            changed = True
        if value != st["last_raw"][d]:
            st["last_raw"][d] = value
            changed = True
    if restarted and st["last_uptime"] > 0:
        st["restarts"] += 1
        changed = True
    if uptime != st["last_uptime"]:
        st["last_uptime"] = uptime
        changed = True
    if samples.get("conduit_connected_clients", 0) > 0:
        st["last_client"] = int(now)
        changed = True
    return changed


def load_state():
    try:
        with open(STATE_FILE) as fh:
            saved = json.load(fh)
        with lock:
            for k in state:
                if k in saved:
                    if isinstance(state[k], dict):
                        state[k].update(saved[k])
                    else:
                        state[k] = saved[k]
        print(f"conduit-exporter: resumed state from {STATE_FILE}", flush=True)
    except FileNotFoundError:
        print(f"conduit-exporter: no state file yet at {STATE_FILE}; starting from zero", flush=True)
    except (OSError, ValueError) as exc:
        # A corrupt file must not stop the exporter; totals restart from zero.
        print(f"conduit-exporter: ignoring unreadable state file {STATE_FILE}: {exc}", flush=True)


def save_state():
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        tmp = STATE_FILE + ".tmp"
        with lock:
            snapshot = json.dumps(state)
        with open(tmp, "w") as fh:
            fh.write(snapshot)
        os.replace(tmp, STATE_FILE)
    except OSError as exc:
        print(f"conduit-exporter: could not persist state: {exc}", flush=True)


def fetch():
    with urllib.request.urlopen(METRICS_URL, timeout=HTTP_TIMEOUT) as resp:
        return resp.read().decode("utf-8", "replace")


def poll_once():
    try:
        samples = parse_samples(fetch())
    except (OSError, ValueError) as exc:
        with lock:
            live["reachable"] = 0
        print(f"conduit-exporter: cannot read {METRICS_URL}: {exc}", flush=True)
        return
    now = time.time()
    with lock:
        changed = accumulate(state, samples, now)
        live["gauges"] = {n: samples[n] for n in GAUGES if n in samples}
        live["reachable"] = 1
        live["last_success"] = int(now)
    if changed:
        save_state()


def poll_loop():
    while True:
        poll_once()
        live["ready"] = True
        time.sleep(POLL_INTERVAL)


def fmt(value):
    return repr(int(value)) if float(value).is_integer() else repr(float(value))


def render():
    with lock:
        st = json.loads(json.dumps(state))
        gauges = dict(live["gauges"])
        reachable, last_success, ready = live["reachable"], live["last_success"], live["ready"]
    out = [
        "# HELP moav_conduit_relayed_bytes_total Lifetime bytes relayed, across relay and exporter restarts. 'downloaded' and 'uploaded' are Conduit's own directions.",
        "# TYPE moav_conduit_relayed_bytes_total counter",
    ]
    for d in ("downloaded", "uploaded"):
        out.append(f'moav_conduit_relayed_bytes_total{{direction="{d}"}} {st["bytes"][d]}')
    out += [
        "# HELP moav_conduit_relay_restarts_total Relay restarts seen by the exporter.",
        "# TYPE moav_conduit_relay_restarts_total counter",
        f'moav_conduit_relay_restarts_total {st["restarts"]}',
        "# HELP moav_conduit_last_client_timestamp_seconds Unix time a client was last seen connected; 0 if never.",
        "# TYPE moav_conduit_last_client_timestamp_seconds gauge",
        f'moav_conduit_last_client_timestamp_seconds {st["last_client"]}',
    ]
    for name, help_text in GAUGES.items():
        if name in gauges:
            mname = "moav_" + name
            out += [f"# HELP {mname} {help_text}", f"# TYPE {mname} gauge", f"{mname} {fmt(gauges[name])}"]
    out += [
        "# HELP moav_conduit_relay_reachable 1 if the last poll of the relay's metrics worked.",
        "# TYPE moav_conduit_relay_reachable gauge",
        f"moav_conduit_relay_reachable {reachable}",
        "# HELP moav_conduit_last_poll_timestamp_seconds Unix time of the last successful poll of the relay.",
        "# TYPE moav_conduit_last_poll_timestamp_seconds gauge",
        f"moav_conduit_last_poll_timestamp_seconds {last_success}",
        "# HELP moav_conduit_exporter_up 1 once the exporter has completed a poll.",
        "# TYPE moav_conduit_exporter_up gauge",
        f"moav_conduit_exporter_up {1 if ready else 0}",
    ]
    return "\n".join(out) + "\n"


class MetricsHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/metrics":
            self.send_response(404)
            self.end_headers()
            return
        body = render().encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    load_state()
    threading.Thread(target=poll_loop, daemon=True).start()
    print(f"conduit-exporter: serving /metrics on :{PORT}, relay={METRICS_URL}", flush=True)
    HTTPServer(("0.0.0.0", PORT), MetricsHandler).serve_forever()


if __name__ == "__main__":
    main()
