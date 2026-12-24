"""Tiny web service on the test server. Every answer names the kernel and the boot it came from."""
import http.server, json, os

BODY = json.dumps({"kernel": os.uname().release, "boot_id": open("/proc/sys/kernel/random/boot_id").read().strip()}).encode()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Length", str(len(BODY))); self.end_headers(); self.wfile.write(BODY)

    def log_message(self, *a): pass


http.server.ThreadingHTTPServer(("", 8080), Handler).serve_forever()
