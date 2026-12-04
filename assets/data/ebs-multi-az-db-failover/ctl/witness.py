"""Witness: independent 1s protocol-level check of the current primary, served over HTTP with an HMAC-signed body."""
import hashlib, hmac, json, os, socket, threading, time
from urllib.parse import parse_qs, urlparse
from http.server import BaseHTTPRequestHandler, HTTPServer

from ctl.health import db_ok

TARGET = os.environ["WITNESS_TARGET"]  # ip:port of the primary to watch
KEY = os.environ["WITNESS_KEY"].encode()
BIND = os.environ.get("WITNESS_BIND", "127.0.0.1")
state = {"primary_ok": True, "ts": 0.0}


def loop():
    host, port = TARGET.split(":")
    while True:
        ok = db_ok("mysql" if port == "3306" else "pg", host)
        state.update(primary_ok=ok, ts=time.time()); time.sleep(1)


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        nonce = parse_qs(urlparse(self.path).query).get("n", [""])[0][:64]
        body = json.dumps({**state, "nonce": nonce}, sort_keys=True).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("X-Sig", hmac.new(KEY, body, hashlib.sha256).hexdigest()); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a):
        pass


threading.Thread(target=loop, daemon=True).start()
HTTPServer((BIND, 8099), H).serve_forever()
