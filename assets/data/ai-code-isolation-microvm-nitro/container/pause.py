"""Container state across docker pause/unpause and stop/start (same probe app)."""
import json, subprocess, sys, time
import requests
U = "http://127.0.0.1:18080/"
def sh(*a): return subprocess.run(a, check=True, capture_output=True, text=True).stdout.strip()
def wait200():
    while True:
        try:
            r = requests.get(U, timeout=1)
            if r.status_code == 200: return r.json()
        except requests.RequestException: pass
        time.sleep(0.01)
out = []
sh("docker", "run", "-d", "--name", "tbri-pause", "-p", "18080:8080", "tbri-probe"); wait200()
for _ in range(3): requests.post(U + "incr")
before = wait200()
for i in range(5):
    sh("docker", "pause", "tbri-pause")
    try:
        requests.get(U, timeout=1); frozen = "answered"
    except requests.RequestException as e: frozen = type(e).__name__
    t = time.time(); sh("docker", "unpause", "tbri-pause"); after = wait200()
    out.append({"op": "pause/unpause", "unpause_to_200": time.time() - t, "while_paused": frozen,
                "counter": after["counter"], "pid": after["pid"], "file_lines": len(after["file"].splitlines())})
t = time.time(); sh("docker", "stop", "-t", "1", "tbri-pause"); sh("docker", "start", "tbri-pause"); after = wait200()
out.append({"op": "stop/start", "stop_start_to_200": time.time() - t, "counter": after["counter"],
            "file_lines": len(after["file"].splitlines()), "process_age_s": after["process_age_s"]})
sh("docker", "rm", "-f", "tbri-pause")
json.dump({"before": {k: before[k] for k in ("counter", "pid", "boot_id")}, "results": out}, open(sys.argv[1], "w"), indent=1)
for o in out: print(o)
