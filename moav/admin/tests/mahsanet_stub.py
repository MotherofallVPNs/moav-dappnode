#!/usr/bin/env python3
"""A stand-in for MahsaNet's config API, for the tests (not shipped in the image).

It speaks the contract in app/mahsanet.py: `Authorization: Token <key>`, GET ?limit=N
(&is_active=true), POST (201 with an id and a hash), DELETE <id>/ (204, 404 when it is not
there), and a 429 on demand. It keeps a log of what was asked, and for each posted config
only a fingerprint of the link (a hash, the scheme and the length), never the link.

As a script, for a throwaway container on the package network:

    python3 mahsanet_stub.py --port 8099 --key <a made-up test key>

Besides the API, `GET /_log` returns the request log and the configs held, as JSON, with
the same fingerprints. The key it accepts is whatever --key says: it is not a real one.
"""

import argparse
import hashlib
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

PREFIX = "/backend/api/v1/config/"


class Stub:
    def __init__(self, key: str = "stub-test-key-0000", port: int = 0, host: str = "127.0.0.1"):
        self.key = key
        self.lock = threading.Lock()
        self.configs: dict[str, dict] = {}
        self.log: list[dict] = []
        self.next_id = 1
        self.throttle_posts = 0       # the next N posts answer 429
        self.fail_posts: dict[int, tuple[int, dict]] = {}  # the Nth post (1-based) answers this
        self.on_post = None           # called with the number of the post, before it is answered
        self.redirect_to = None       # answer every request with a 302 to this URL
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # noqa: D102
                pass

            def _send(self, status, body=None, headers=None):
                raw = json.dumps(body).encode() if body is not None else b""
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(raw)

            def _handle(self):
                parts = urlsplit(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                entry = {"method": self.command, "path": parts.path + ("?" + parts.query if parts.query else ""),
                         "auth": self.headers.get("Authorization", "")[:6] + ("ok" if self.headers.get("Authorization") == f"Token {stub.key}" else "bad")}
                if parts.path == "/_log":
                    with stub.lock:
                        return self._send(200, {"log": stub.log, "configs": stub.state()})
                if stub.redirect_to:
                    entry["status"] = 302
                    stub.log.append(entry)
                    return self._send(302, None, {"Location": stub.redirect_to})
                if self.headers.get("Authorization") != f"Token {stub.key}":
                    entry["status"] = 401
                    stub.log.append(entry)
                    return self._send(401, {"detail": "Invalid token."})
                if not parts.path.startswith(PREFIX):
                    entry["status"] = 404
                    stub.log.append(entry)
                    return self._send(404, {"detail": "Not found."})
                rest = parts.path[len(PREFIX):]
                with stub.lock:
                    status, out, headers = stub.route(self.command, rest, parse_qs(parts.query), body, entry)
                    entry["status"] = status
                    stub.log.append(entry)
                self._send(status, out, headers)

            do_GET = do_POST = do_DELETE = _handle

        self.server = ThreadingHTTPServer((host, port), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=0.02), daemon=True)

    def state(self):
        return [{"id": c["id"], "hash": c["hash"], "active": c["is_active"], "fingerprint": c["fingerprint"],
                 "ads_url": c["ads_url"], "pool": c["pool"], "use_mux": c["use_mux"],
                 "use_fragment": c["use_fragment"]} for c in self.configs.values()]

    def route(self, method, rest, query, body, entry):
        if method == "GET" and rest == "":
            limit = int(query.get("limit", ["10"])[0])
            items = list(self.configs.values())
            if query.get("is_active", [""])[0] == "true":
                items = [c for c in items if c["is_active"]]
            return 200, {"count": len(items), "results": [
                {"id": c["id"], "hash": c["hash"], "url": "stub://hidden", "is_active": c["is_active"]}
                for c in items[:limit]]}, {}
        if method == "POST" and rest == "":
            number = sum(1 for e in self.log if e["method"] == "POST") + 1
            if self.on_post:
                self.on_post(number)
            if self.throttle_posts > 0:
                self.throttle_posts -= 1
                return 429, {"detail": "Request was throttled. Expected available in 1 second."}, {}
            if number in self.fail_posts:
                code, answer = self.fail_posts[number]
                return code, answer, {}
            url = (body or {}).get("url", "")
            config_id = str(self.next_id)
            self.next_id += 1
            self.configs[config_id] = {
                "id": int(config_id), "hash": "h" + hashlib.sha256(config_id.encode()).hexdigest()[:10],
                "is_active": True, "ads_url": body.get("ads_url"), "pool": body.get("pool"),
                "use_mux": body.get("use_mux"), "use_fragment": body.get("use_fragment"),
                "fingerprint": {"sha256": hashlib.sha256(url.encode()).hexdigest(), "scheme": url.split("://")[0],
                                "length": len(url)}}
            return 201, {"id": self.configs[config_id]["id"], "hash": self.configs[config_id]["hash"]}, {}
        match = re.fullmatch(r"([A-Za-z0-9_-]+)/", rest)
        if method == "DELETE" and match:
            ident = match.group(1)
            found = next((k for k, c in self.configs.items() if ident in (k, c["hash"])), None)
            if found is None:
                return 404, {"detail": "Not found."}, {}
            del self.configs[found]
            return 204, None, {}
        return 404, {"detail": "Not found."}, {}

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}{PREFIX}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8099)
    ap.add_argument("--key", required=True)
    ap.add_argument("--host", default="0.0.0.0")
    args = ap.parse_args()
    s = Stub(args.key, args.port, args.host)
    print(f"stub MahsaNet on :{s.port}", flush=True)
    s.server.serve_forever()
