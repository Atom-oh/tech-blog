#!/usr/bin/env python3
"""A robot client that never gives up, against a local copy of orders-api. Usage: robot.py <orders-api folder>...
It sends the same order 200 times with one Idempotency-Key, then reads the list 200 times. Prints what the service let through. No network beyond localhost."""
import collections, json, os, re, socket, subprocess, sys, time, urllib.error, urllib.request


def call(port, key, method, path, body=None, **h):
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode() if body else None, {"Authorization": f"Bearer {key}", **h}, method=method)
    try:
        with urllib.request.urlopen(r, timeout=5) as a: return a.status, json.load(a)
    except urllib.error.HTTPError as e: return e.code, json.load(e)


def visit(folder):
    with socket.socket() as s: s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, "-B", "-m", "app.server"], cwd=folder, env={**os.environ, "PORT": str(port)}, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        key = re.search(r"agent key:\s+(\S+)", p.stdout.readline())[1]; p.stdout.readline()
        for _ in range(50):
            try: socket.create_connection(("127.0.0.1", port), 1).close(); break
            except OSError: time.sleep(.1)
        while time.time() % 60 > 40: time.sleep(1)      # keep all calls inside one minute of the limiter
        orders = collections.Counter(call(port, key, "POST", "/v1/orders", {"item": "tea", "quantity": 1}, **{"Idempotency-Key": "robot-order-1"})[0] for _ in range(200))
        reads = collections.Counter(call(port, key, "GET", "/v1/orders")[0] for _ in range(200))
        return {"create": dict(orders), "read": dict(reads), "answered": sum(n for c in (orders, reads) for s, n in c.items() if s < 300), "refused_429": orders[429] + reads[429]}
    finally: p.terminate(); p.wait()


if __name__ == "__main__":
    for f in sys.argv[1:]: print(json.dumps({"folder": f.rstrip("/").split("/")[-2] if "/" in f.rstrip("/") else f, **visit(f)}))
