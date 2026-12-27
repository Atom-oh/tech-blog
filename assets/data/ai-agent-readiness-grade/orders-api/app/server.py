"""Local server with an in-memory store. Prints one key per demo client."""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

from . import auth, core
from .store import Memory

STORE = Memory()


def log(entry):
    print(json.dumps(entry), file=sys.stderr, flush=True)


class Handler(BaseHTTPRequestHandler):
    def _do(self):
        url = urlsplit(self.path)
        size = min(int(self.headers.get("Content-Length") or 0), 65536)
        status, headers, body = core.handle(STORE, lambda e: log({"audit": e}), log, self.command, url.path, dict(parse_qsl(url.query)),
                                            dict(self.headers), self.rfile.read(size).decode("utf-8", "replace"))
        self.send_response(status)
        for k, v in {**headers, "Content-Length": str(len(body.encode()))}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body.encode())

    do_GET = do_POST = _do

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    print("agent key:   ", auth.new_client(STORE, "demo-agent", ["orders:read", "orders:write"]))
    print("reviewer key:", auth.new_client(STORE, "demo-reviewer", ["orders:read", "orders:approve"]), flush=True)
    ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", "8080"))), Handler).serve_forever()
