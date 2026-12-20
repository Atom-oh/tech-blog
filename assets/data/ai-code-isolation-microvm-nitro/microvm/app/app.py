"""State probe for Lambda MicroVMs: app on :8080, lifecycle hooks on :9000 (stdlib only)."""
import json, os, platform, secrets, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATE = {"counter": 0, "run_token": None, "hooks": []}
STATE_FILE = "/tmp/state.txt"
PROCESS_START = time.time()
P = "/aws/lambda-microvms/runtime/v1"


def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError as e:
        return f"<{e.__class__.__name__}>"


def info():
    mem = read("/proc/meminfo").splitlines()
    return {
        "uname_r": platform.release(),
        "uname_v": platform.version(),
        "machine": platform.machine(),
        "boot_id": read("/proc/sys/kernel/random/boot_id"),
        "uptime_s": float(read("/proc/uptime").split()[0]),
        "product_name": read("/sys/class/dmi/id/product_name"),
        "block_devices": sorted(os.listdir("/sys/block")) if os.path.isdir("/sys/block") else [],
        "nproc": os.cpu_count(),
        "mem_total": mem[0] if mem else None,
        "pid": os.getpid(),
        "hostname": platform.node(),
        "process_age_s": round(time.time() - PROCESS_START, 3),
        "wall_time": time.time(),
        "counter": STATE["counter"],
        "file": read(STATE_FILE),
        "run_token": STATE["run_token"],
        "hooks": STATE["hooks"][-10:],
    }


class App(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def reply(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.reply(200, info())

    def do_POST(self):
        if self.path.startswith("/incr"):
            STATE["counter"] += 1
            with open(STATE_FILE, "a") as f:
                f.write(f"write#{STATE['counter']} at {time.time():.3f}\n")
            self.reply(200, {"counter": STATE["counter"], "file": read(STATE_FILE)})
        else:
            self.reply(404, {})


class Hooks(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        name = self.path.rsplit("/", 1)[-1]
        STATE["hooks"].append({"hook": name, "at": time.time()})
        if name == "run":
            # per-MicroVM uniqueness: the snapshot is shared, so mint randomness after run
            STATE["run_token"] = secrets.token_hex(8)
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()


if __name__ == "__main__":
    threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", 9000), Hooks).serve_forever,
                     daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", 8080), App).serve_forever()
