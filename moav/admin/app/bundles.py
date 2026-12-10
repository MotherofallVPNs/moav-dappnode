"""A user's client bundle, rendered on demand and kept in memory.

MoaV's own generate-user.sh and lib/moav-bundle.sh do the work, as they do on a
MoaV server: they read the user's credentials and the server's keys from state
and write the per-protocol files, the README and the `moav://` URL. They write to
/outputs, which here is a link into /dev/shm (memory); the files are read back
and the directory is deleted before this returns. Nothing a bundle holds is kept:
not on a volume, not in the image, not in a cache. A bundle is a working
credential, so it is made when the owner asks and not before.

The one file MoaV does not write is the AmneziaWG-over-wstunnel pair: the same
AmneziaWG config with its endpoint on a local port, and the wstunnel command that
opens that port. MoaV's wstunnel carries plain WireGuard; this package's carries
AmneziaWG, so these two are made here, from the files MoaV did write.
"""

import io
import os
import re
import shutil
import subprocess
import threading
import zipfile
from pathlib import Path

import segno

from settings import PACKAGE_DOMAIN, PORT_REALITY, STATE, enabled, public_host
from users import get_user

OUTPUTS = Path("/dev/shm/outputs")
GENERATE = "/app/generate-user.sh"
WSTUNNEL_LOCAL_PORT = 51820
# One render at a time: they share one output directory, and a bundle is cheap.
_lock = threading.Lock()


class BundleError(Exception):
    pass


# MoaV's generator makes a config for every protocol it knows unless told not to.
# These are the ones this package does not serve, and they stay off.
_NOT_SERVED = [
    "ENABLE_TROJAN", "ENABLE_ANYTLS", "ENABLE_HYSTERIA2", "ENABLE_WIREGUARD", "ENABLE_DNSTT",
    "ENABLE_SLIPSTREAM", "ENABLE_MASTERDNS", "ENABLE_GOOSERELAY", "ENABLE_TRUSTTUNNEL",
    "ENABLE_XDNS", "ENABLE_CDN",
]


# segno scores all eight masks and keeps the best, in Python, which takes about a
# tenth of a second a code on the half core this container gets. Any mask makes a
# valid code every reader takes, so one is fixed: a page of seven codes opens in
# a fraction of the time.
QR_MASK = 4


def qr_svg(data: str, error: str = "m") -> str:
    """An inline SVG QR code, or "" if the data is too long for one. Made here, so a link
    never goes to a QR service."""
    for level in ((error, "l") if error != "l" else ("l",)):
        try:
            return segno.make(data, error=level, micro=False, mask=QR_MASK).svg_inline(scale=4, border=2, dark="#000", light="#fff")
        except (segno.DataOverflowError, ValueError):
            continue
    return ""


def qr_png(data: str) -> bytes | None:
    """A QR code as a PNG, or None if the data is too long for one."""
    for level in ("m", "l"):  # medium reads best; low only for data that does not fit at medium
        buffer = io.BytesIO()
        try:
            segno.make(data, error=level, micro=False, mask=QR_MASK).save(buffer, kind="png", scale=6, border=2)
        except (segno.DataOverflowError, ValueError):
            continue
        return buffer.getvalue()
    return None


def _environment(host: str, donated: tuple[str, ...] = ()) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": "/tmp",
        "MOAV_QR_SPOOL": str(OUTPUTS / ".qr-spool"),  # in memory, removed with OUTPUTS
        "STATE_DIR": str(STATE),
        "SERVER_IP": host,
        "DOMAIN": "",
        "IS_DEMO_USER": "false",
        "REALITY_TARGET": os.environ.get("REALITY_TARGET", "dl.google.com:443"),
        "TELEMT_TLS_DOMAIN": os.environ.get("TELEMT_TLS_DOMAIN", "dl.google.com"),
        "PORT_REALITY": str(PORT_REALITY),
        "PORT_SS": "8388", "PORT_SNELL": "8389", "PORT_XHTTP": "2096",
        "PORT_TELEMT": "993", "PORT_AMNEZIAWG": "51821",
    }
    for name in _NOT_SERVED:
        env[name] = "false"
    for name in ("ENABLE_REALITY", "ENABLE_SS", "ENABLE_SNELL", "ENABLE_XHTTP",
                 "ENABLE_AMNEZIAWG", "ENABLE_TELEMT"):
        env[name] = "true" if enabled(name) else "false"
    if donated:
        # A donated user has Reality and XHTTP, as far as it was donated for them, and nothing
        # else: the generator makes no Shadowsocks, Snell, AmneziaWG or Telegram file for it.
        allowed = {"ENABLE_REALITY" if p == "reality" else "ENABLE_XHTTP" for p in donated}
        for name in list(env):
            if name.startswith("ENABLE_") and name not in allowed:
                env[name] = "false"
    return env


def _wstunnel_files(files: dict[str, bytes], host: str) -> None:
    """Add the two files that carry AmneziaWG over wstunnel, when both are on."""
    if not (enabled("ENABLE_AMNEZIAWG") and enabled("ENABLE_WSTUNNEL")):
        return
    secret_file = STATE / "server" / "wstunnel-path.secret"
    source = next((n for n in files if n.endswith("awg.conf")), None)
    if source is None or not secret_file.is_file():
        return
    secret = secret_file.read_text().strip()
    base = source[: -len("awg.conf")] + "aws"  # keeps the file name under Linux's 15-character interface limit
    conf = re.sub(r"(?m)^Endpoint = .*$", f"Endpoint = 127.0.0.1:{WSTUNNEL_LOCAL_PORT}",
                  files[source].decode(), count=1)
    files[f"{base}.conf"] = conf.encode()
    command = (
        f"wstunnel client -L udp://127.0.0.1:{WSTUNNEL_LOCAL_PORT}:{'moav-awg.' + PACKAGE_DOMAIN}:51821 "
        f"--http-upgrade-path-prefix {secret} ws://{host}:8080\n"
    )
    files[f"{base}-command.txt"] = command.encode()


def _qr_files(files: dict[str, bytes]) -> None:
    """The QR PNGs MoaV's generator has no file for, in MoaV's naming (`*-qr.png`)."""
    for name, source in (("moav-qr.png", "moav-bundle.txt"),
                         ("amneziawg-wstunnel-qr.png", next((n for n in files if n.endswith("aws.conf")), ""))):
        if source in files and name not in files:
            png = qr_png(files[source].decode(errors="replace").strip())
            if png:
                files[name] = png


def render(user_id: str) -> dict[str, bytes]:
    """The bundle's files, by name. Raises BundleError if there is none to make."""
    user = get_user(user_id)
    if user is None:
        raise BundleError("no such user")
    host = public_host()
    if not host:
        raise BundleError("DappNode has not told this package its public address")
    with _lock:
        shutil.rmtree(OUTPUTS, ignore_errors=True)
        OUTPUTS.mkdir(mode=0o700, parents=True)
        try:
            run = subprocess.run(
                ["bash", GENERATE, user_id, "force"],
                env=_environment(host, user.donated), cwd="/", capture_output=True, timeout=90, check=False,
            )
            out_dir = OUTPUTS / "bundles" / user_id
            if run.returncode != 0 or not out_dir.is_dir():
                # The generator's output is not passed on: it names the user.
                raise BundleError("the bundle could not be generated")
            files = {p.name: p.read_bytes() for p in sorted(out_dir.iterdir()) if p.is_file()}
        except subprocess.TimeoutExpired as error:
            raise BundleError("the bundle took too long to generate") from error
        finally:
            shutil.rmtree(OUTPUTS, ignore_errors=True)
    _wstunnel_files(files, host)
    _qr_files(files)
    return files


def as_text(files: dict[str, bytes], name: str) -> str:
    return files.get(name, b"").decode(errors="replace").strip()


def zip_bundle(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


# What the user page shows a QR for: (key, title, what it is, the file, how to find it).
# A link is shown as text beside its QR; a config is a file, so the page points at it.
_QR_SOURCES = [
    ("reality", "Reality", "VLESS + Reality: v2rayNG, Hiddify, Streisand, Shadowrocket and most V2Ray apps", "link",
     lambda n: n == "reality.txt"),
    ("xhttp", "XHTTP", "VLESS + Reality over XHTTP: the same apps; use it where plain Reality is blocked", "link",
     lambda n: n == "xhttp-vless.txt"),
    ("shadowsocks", "Shadowsocks-2022", "ss:// link: Shadowrocket, v2rayNG, Hiddify, Outline-style apps", "link",
     lambda n: n == "shadowsocks.txt"),
    ("amneziawg", "AmneziaWG", "scan it in the AmneziaWG or AmneziaVPN app (Add tunnel, Scan QR)", "conf",
     lambda n: n.endswith("-awg.conf")),
    ("amneziawg-wstunnel", "AmneziaWG over wstunnel",
     "the same tunnel, through a WebSocket. Run the wstunnel command from the -aws-command.txt file first, "
     "then bring the tunnel up", "conf", lambda n: n.endswith("-aws.conf")),
    ("telegram", "Telegram proxy", "open the link in a phone that has Telegram", "link",
     lambda n: n == "telegram-proxy-link.txt"),
]


def qr_sections(files: dict[str, bytes]) -> list[dict]:
    """One entry per protocol link or config the bundle holds, with its QR as inline SVG.

    A payload too long for a QR code is shown without one, not as an error."""
    sections = []
    for key, title, about, kind, match in _QR_SOURCES:
        name = next((n for n in sorted(files) if match(n)), None)
        if name is None:
            continue
        text = files[name].decode(errors="replace").strip()
        if not text:
            continue
        sections.append({"key": key, "title": title, "about": about, "kind": kind, "file": name,
                         "text": text if kind == "link" else "",
                         "qr": qr_svg(text)})
    return sections
