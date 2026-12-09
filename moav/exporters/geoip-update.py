#!/usr/bin/env python3
"""Fetch DB-IP's free country database into /geoip, for MoaV's exporters.

MoaV does this with a `geoip-updater` container that runs curl once a month.
The exporters container does it here instead, from its entrypoint, so the
package needs no extra service. The file name, the month stamp and the URL are
MoaV's own.

Fails soft: whatever goes wrong, the database that is already there stays, and
without one the exporters report every country as "XX". The new file is written
beside the old one and renamed over it, and it is opened as a MaxMind database
first, so a bad download never replaces a good file.

Exit status: 0 nothing to do, 10 a new database is in place, 1 it failed.
"""

import datetime
import gzip
import os
import sys
import time
import urllib.request

import maxminddb

DIR = "/geoip"
DB = f"{DIR}/dbip-country-lite.mmdb"
STAMP = f"{DIR}/.dbip-month"
TMP = f"{DIR}/.dbip-download.tmp"
URL = "https://download.db-ip.com/free/dbip-country-lite-{}.mmdb.gz"
# The real file is about 5 MB packed and 10 MB open. A cap keeps a wrong answer
# from filling the volume.
MAX_BYTES = 64 * 1024 * 1024
DEADLINE_SECONDS = int(sys.argv[1]) if len(sys.argv) > 1 else 300


def log(message):
    print(f"[moav-geoip] {message}", flush=True)


def stamp():
    try:
        with open(STAMP) as fh:
            return fh.read().strip()
    except OSError:
        return ""


def have_db():
    try:
        return os.path.getsize(DB) > 0
    except OSError:
        return False


def download(month, deadline):
    request = urllib.request.Request(
        URL.format(month), headers={"User-Agent": "moav-dappnode-geoip"}
    )
    size = 0
    with urllib.request.urlopen(request, timeout=20) as response, open(TMP, "wb") as out:
        with gzip.GzipFile(fileobj=response) as packed:
            while True:
                chunk = packed.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_BYTES:
                    raise ValueError("the database is larger than expected")
                if time.monotonic() > deadline:
                    raise TimeoutError("the download took too long")
                out.write(chunk)
    # It has to be a country database MaxMind's reader can open and query.
    with maxminddb.open_database(TMP) as reader:
        kind = reader.metadata().database_type
        if "country" not in kind.lower():
            raise ValueError(f"not a country database ({kind})")
        reader.get("8.8.8.8")
    os.chmod(TMP, 0o644)
    os.replace(TMP, DB)
    with open(STAMP + ".tmp", "w") as fh:
        fh.write(month + "\n")
    os.replace(STAMP + ".tmp", STAMP)


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    month = now.strftime("%Y-%m")
    if have_db() and stamp() == month:
        log(f"the database is current ({month})")
        return 0

    # DB-IP can be a day or two late with a new month's file. With a database
    # in place the old one keeps serving and the next check tries again; with
    # none, the month before is better than nothing.
    candidates = [month]
    if not have_db():
        candidates.append((now.replace(day=1) - datetime.timedelta(days=1)).strftime("%Y-%m"))

    deadline = time.monotonic() + DEADLINE_SECONDS
    for candidate in candidates:
        log(f"downloading the country database for {candidate}")
        try:
            download(candidate, deadline)
        except Exception as error:  # fail soft, whatever it was
            log(f"{candidate}: {type(error).__name__}: {error}")
            try:
                os.unlink(TMP)
            except OSError:
                pass
            continue
        log(f"the database for {candidate} is in place")
        return 10
    log("no new database; keeping " + ("the one in place" if have_db() else "none: countries show as XX"))
    return 1


if __name__ == "__main__":
    sys.exit(main())
