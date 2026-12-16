"""Demo only: /work runs for 51 seconds so shutdown can be observed."""
import signal
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Server(ThreadingHTTPServer):
    daemon_threads = False  # server_close waits for in-flight handlers


stopping = threading.Event()


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def end_headers(self):
        # Keep the responding Pod identifiable on both success and error responses.
        self.send_header("X-Demo-Pod", socket.gethostname())
        super().end_headers()

    def do_GET(self):
        if stopping.is_set():
            self.send_error(503)
            return
        if self.path == "/work":
            print("long request started", flush=True)
            time.sleep(51)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok\n")


with Server(("0.0.0.0", 8080), Handler) as server:
    signal.signal(signal.SIGTERM, lambda *_: stopping.set())
    server.timeout = 0.2
    while not stopping.is_set():
        server.handle_request()
    print("SIGTERM: rejecting new requests and finishing active ones", flush=True)
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        server.handle_request()
