"""Read an exporter's /metrics from inside the package network.

Only the numbers are kept: the series name, its labels and its value. The
exporters publish no address and no secret (see ../../README.md, "Metrics"), and
nothing read here is stored or logged.
"""

import re
import urllib.request

from settings import service_host

_LINE = re.compile(r'^(?P<metric>[a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{(?P<labels>[^}]*)\})?\s+(?P<value>[-+0-9.eE]+)\s*$')
_LABEL = re.compile(r'(\w+)="([^"]*)"')

Series = list[tuple[str, dict, float]]


def fetch(service: str, port: int, timeout: float = 3.0) -> Series | None:
    """Every series the exporter serves, or None if it does not answer."""
    try:
        with urllib.request.urlopen(f"http://{service_host(service)}:{port}/metrics", timeout=timeout) as response:
            if response.status != 200:
                return None
            text = response.read(4_000_000).decode(errors="replace")
    except (OSError, ValueError):
        return None
    rows: Series = []
    for line in text.splitlines():
        match = _LINE.match(line)
        if match:
            try:
                rows.append((match["metric"], dict(_LABEL.findall(match["labels"] or "")), float(match["value"])))
            except ValueError:
                pass
    return rows


def value(rows: Series, metric: str) -> float | None:
    """The value of an unlabelled series, or the first one of that name."""
    return next((v for name, _, v in rows if name == metric), None)
