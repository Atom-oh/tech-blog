"""Tiny HTTP service for the load test. Config is read once at start.
RELOAD=watch re-reads it when ..data is replaced. ON_TERM=exit dies on SIGTERM at once;
ON_TERM=drain stops accepting and finishes open requests first."""
import http.server, json, os, signal, threading, time
from common import read

FILE, READY = "/config/log_level", {"ok": False}
memory = {"v": read(FILE)}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/ready":
            code, body = (200 if READY["ok"] else 503), b"{}"
        else:
            time.sleep(0.02)                        # some work, so requests are in flight at any moment
            code, body = 200, json.dumps({"pod": os.environ["POD"], "level": memory["v"]}).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a): pass


class Server(http.server.ThreadingHTTPServer):
    request_queue_size, daemon_threads, block_on_close = 1024, False, True


def reload_loop():                                  # polling the link target is enough here; watch.py covers inotify
    seen = os.readlink("/config/..data")
    while True:
        now = os.readlink("/config/..data")
        if now != seen:
            seen, memory["v"] = now, read(FILE)
        time.sleep(0.1)


time.sleep(2)                                       # application start-up time
srv = Server(("", 8080), Handler)
if os.environ["ON_TERM"] == "exit":
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))
else:
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=srv.shutdown).start())
if os.environ["RELOAD"] == "watch":
    threading.Thread(target=reload_loop, daemon=True).start()
READY["ok"] = True
srv.serve_forever()
srv.server_close()                                  # joins request threads (block_on_close)
