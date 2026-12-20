"""Container baseline on the workstation: same probe app, docker run -> first HTTP 200."""
import json, platform, subprocess, sys, time
import requests

def host():
    rd = lambda p: open(p).read().strip()
    return {"uname_r": platform.release(), "uname_v": platform.version(),
            "boot_id": rd("/proc/sys/kernel/random/boot_id"),
            "uptime_s": float(rd("/proc/uptime").split()[0])}

out = sys.argv[2]
with open(out, "w") as f:
    f.write(json.dumps({"host": host(), "docker": subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True).stdout.strip()}) + "\n")
    for i in range(int(sys.argv[1])):
        name = f"tbri-c{i}"
        t0 = time.time()
        subprocess.run(["docker", "run", "-d", "--rm", "--name", name, "-p", "18080:8080", "tbri-probe"], check=True, capture_output=True)
        t1 = time.time()
        while True:
            try:
                r = requests.get("http://127.0.0.1:18080/", timeout=1)
                if r.status_code == 200:
                    break
            except requests.RequestException:
                pass
            time.sleep(0.01)
        t2 = time.time()
        info = r.json()
        subprocess.run(["docker", "rm", "-f", name], capture_output=True)
        rec = {"trial": i, "docker_run_cli": t1 - t0, "start_to_first_200": t2 - t0, "info": info}
        f.write(json.dumps(rec) + "\n")
        print(i, round(t2 - t0, 3), info["uname_r"], info["boot_id"], info["uptime_s"], flush=True)
