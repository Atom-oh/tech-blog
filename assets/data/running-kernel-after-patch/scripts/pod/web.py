"""HTTP app for the node replacement test. Each answer names the Pod, the image's Python, and the NODE's kernel and boot."""
import http.server, json, os, signal, sys, threading

BODY = json.dumps({"pod": os.environ["POD"], "python": sys.version.split()[0], "kernel": os.uname().release,
                   "boot_id": open("/proc/sys/kernel/random/boot_id").read().strip()}).encode()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Length", str(len(BODY))); self.end_headers(); self.wfile.write(BODY)

    def log_message(self, *a): pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads, block_on_close = False, True


srv = Server(("", 8080), Handler)
signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=srv.shutdown).start())
srv.serve_forever(); srv.server_close()                  # finish open requests, then exit
