"""The hand-off to the node's owner: DAPPMANAGER's `data-send`.

`POST http://my.dappnode/data-send?key=<k>&data=<v>` puts a string on this
package's page in the DappNode admin UI, visible to the node admin only. The
caller is identified by its container address. 700 characters and 20 keys at
most. It is how the admin password and the admin URL reach the owner without
passing through the setup wizard or an environment variable, both of which every
other package can read.
"""

import logging
import time
import urllib.error
import urllib.parse
import urllib.request

from settings import PACKAGE_DOMAIN, UI_PORT

log = logging.getLogger("moav.dappnode")
DATA_SEND = "http://my.dappnode/data-send"
ADMIN_URL = f"http://{PACKAGE_DOMAIN}:{UI_PORT}"


def data_send(key: str, value: str) -> bool:
    """True once DAPPMANAGER has taken the value. Never logs the value."""
    if len(value) > 700:
        raise ValueError("data-send takes 700 characters at most")
    url = DATA_SEND + "?" + urllib.parse.urlencode({"key": key, "data": value})
    request = urllib.request.Request(url, data=b"", method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return 200 <= response.status < 300
    except urllib.error.HTTPError as error:
        log.warning("data-send of %s was refused: HTTP %s", key, error.code)
    except (urllib.error.URLError, OSError) as error:
        log.warning("data-send of %s failed: %s", key, getattr(error, "reason", error))
    return False


def data_send_retry(key: str, value: str, attempts: int = 6, pause: float = 5.0) -> bool:
    for attempt in range(attempts):
        if data_send(key, value):
            return True
        if attempt + 1 < attempts:
            time.sleep(pause)
    return False
