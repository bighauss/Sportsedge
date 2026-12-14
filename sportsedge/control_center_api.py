"""Loopback-only authenticated transport for the shared paper-command ingress."""
from __future__ import annotations

import argparse
from collections import deque
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
import stat
import sqlite3
from threading import BoundedSemaphore, Lock
from time import monotonic

from sportsedge.control_center import RunRegistry
from sportsedge.control_center_command import submit_command
from sportsedge.control_center_capabilities import capability_report
from sportsedge.control_center_pipeline import _json, _pack, _private

_MAX_BODY = 2048


def _load_token(root):
    _private(root)
    fd = os.open(root / "command-api.token", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(stream.fileno())
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid()
                or st.st_mode & 0o077 or st.st_nlink != 1 or st.st_size > 129):
            raise ValueError("PRIVATE_TOKEN_REQUIRED")
        token = stream.read(130).removesuffix(b"\n")
    if re.fullmatch(rb"[A-Za-z0-9_-]{43,128}", token) is None:
        raise ValueError("PRIVATE_TOKEN_INVALID")
    return b"Bearer " + token


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 16

    def __init__(self, port, handler, registry, expected):
        self.registry = registry
        self.expected = expected
        self._slots = BoundedSemaphore(8)
        self._rate_lock = Lock()
        self._recent = deque()
        super().__init__(("127.0.0.1", port), handler)

    def get_request(self):
        sock, addr = super().get_request()
        sock.settimeout(3)
        return sock, addr

    def process_request(self, request, addr):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, addr)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request, addr):
        try:
            super().process_request_thread(request, addr)
        finally:
            self._slots.release()

    def handle_error(self, request, client_address):
        # Never reflect internal exceptions, paths, headers, or credentials.
        pass

    def allowed_rate(self):
        with self._rate_lock:
            now = monotonic()
            while self._recent and now - self._recent[0] >= 1:
                self._recent.popleft()
            if len(self._recent) >= 16:
                return False
            self._recent.append(now)
            return True


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def _reply(self, code, obj):
        raw = _pack(obj)
        self.close_connection = True
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        if code == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        self.end_headers()
        self.wfile.write(raw)

    def send_error(self, code, message=None, explain=None):
        self._reply(code, {"status": "REQUEST_REJECTED"})

    def _authorized(self):
        allowed = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get_all("Host") != [allowed] or self.headers.get_all("Origin"):
            self._reply(400, {"status": "HOST_OR_ORIGIN_REJECTED"})
            return False
        auth = self.headers.get_all("Authorization")
        if not auth or len(auth) != 1 or not auth[0].isascii() or not hmac.compare_digest(
                auth[0].encode("ascii"), self.server.expected):
            self._reply(401, {"status": "AUTH_REQUIRED"})
            return False
        return True

    def do_GET(self):
        if not self._authorized():
            return
        if self.path != "/v1/capabilities":
            return self._reply(404, {"status": "ROUTE_NOT_FOUND"})
        if self.headers.get_all("Expect"):
            return self._reply(417, {"status": "EXPECT_UNSUPPORTED"})
        if self.headers.get_all("Transfer-Encoding") or self.headers.get_all("Content-Length") not in (None,["0"]):
            return self._reply(400, {"status": "GET_BODY_NOT_ACCEPTED"})
        if not self.server.allowed_rate():
            return self._reply(429, {"status": "RATE_LIMITED"})
        self._reply(200, capability_report())

    def do_POST(self):
        if not self._authorized():
            return
        if self.path != "/v1/commands":
            return self._reply(404, {"status": "ROUTE_NOT_FOUND"})
        if not self.server.allowed_rate():
            return self._reply(429, {"status": "RATE_LIMITED"})
        if self.headers.get_all("Expect"):
            return self._reply(417, {"status": "EXPECT_UNSUPPORTED"})
        size = self.headers.get_all("Content-Length")
        if (self.headers.get_all("Transfer-Encoding") or not size or len(size) != 1
                or re.fullmatch(r"[0-9]{1,9}", size[0]) is None):
            return self._reply(400, {"status": "BODY_LENGTH_INVALID"})
        n = int(size[0])
        if n > _MAX_BODY:
            return self._reply(413, {"status": "REQUEST_TOO_LARGE"})
        ct = self.headers.get_all("Content-Type")
        if not ct or len(ct) != 1 or ct[0].split(";", 1)[0].strip().lower() != "application/json":
            return self._reply(415, {"status": "JSON_REQUIRED"})
        try:
            body = self.rfile.read(n)
            if len(body) != n:
                raise ValueError
            doc = _json(body)
            if not isinstance(doc, dict) or set(doc) != {"command"} or not isinstance(doc["command"], str):
                raise ValueError
        except (OSError, ValueError, RecursionError):
            return self._reply(400, {"status": "COMMAND_BODY_INVALID"})
        try:
            result = submit_command(self.server.registry, doc["command"])
        except (OSError, sqlite3.Error, ValueError, RuntimeError):
            return self._reply(503, {"status": "COMMAND_SERVICE_UNAVAILABLE"})
        code = {"RESOLVED": 200, "HELD": 409, "COMMAND_UNSUPPORTED": 422,
                "REGISTRY_UNAVAILABLE": 503, "PIN_CATALOG_REJECTED": 503}.get(result["status"], 500)
        self._reply(code, result)


def create_server(root: Path, *, port: int):
    root = Path(root).absolute()
    expected = _load_token(root)
    return _Server(port, _Handler, RunRegistry(root), expected)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--port", type=int, default=8178)
    a = p.parse_args(argv)
    try:
        with create_server(a.root, port=a.port) as server:
            server.serve_forever()
    except (OSError, ValueError, sqlite3.Error):
        print("LOCAL_API_START_FAILED")
        return 1
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
