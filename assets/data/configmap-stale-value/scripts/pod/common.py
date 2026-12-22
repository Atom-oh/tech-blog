"""Shared helpers. Every timestamp is CLOCK_MONOTONIC, which all containers on one node share."""
import http.server, json, os, ssl, threading, time, urllib.request

SA = "/var/run/secrets/kubernetes.io/serviceaccount"
mono = time.monotonic


def read(path):
    with open(path) as f:
        return f.read().strip()


def log(path, **row):
    with open(path, "a") as f:                      # one short O_APPEND write per line
        f.write(json.dumps({"mono": mono(), **row}, ensure_ascii=False) + "\n")


def api_patch(path, body):
    """PATCH the API server. Returns (t_before_send, t_after_full_response, object)."""
    ctx = ssl.create_default_context(cafile=f"{SA}/ca.crt")
    req = urllib.request.Request(
        "https://kubernetes.default.svc" + path, data=json.dumps(body).encode(), method="PATCH",
        headers={"Authorization": "Bearer " + read(f"{SA}/token"),
                 "Content-Type": "application/strategic-merge-patch+json"})
    t0 = mono()
    with urllib.request.urlopen(req, context=ctx, timeout=30) as r:
        obj = json.loads(r.read())
    return t0, mono(), obj


def set_level(cm, value):
    ns = read(f"{SA}/namespace")
    return api_patch(f"/api/v1/namespaces/{ns}/configmaps/{cm}", {"data": {"log_level": value}})


def serve(port, answer):
    """Answer GET / with whatever `answer()` returns at that moment; GET /quit ends the process."""
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/quit":
                os._exit(0)
            body = json.dumps(answer()).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a): pass
    threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever, daemon=True).start()
