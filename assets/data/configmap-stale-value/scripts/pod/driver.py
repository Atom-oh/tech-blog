"""Changes the ConfigMap from inside the Pod that reads it, so cause and effect share one clock.
usage: driver.py latency <n> <gap_min> <gap_max> <seed> <out>
       driver.py annotate <n> <gap_min> <gap_max> <seed> <out>   also touch a Pod annotation after the change
       driver.py snapshot <out>                                  INFO -> DEBUG, dump links, inodes, fds, mounts
       driver.py restart <wait|now> <out>                        change, then restart only the containers"""
import glob, json, os, random, signal, sys, time, urllib.request
from common import SA, api_patch, log, mono, read, set_level

PORTS = {"env": 8001, "reopen": 8002, "keepfd": 8003, "subpath": 8004, "startup": 8005}
CM, POD = os.environ["CM"], os.environ["POD"]
DATA, FILE = "/config/..data", "/config/log_level"


def ask(port, path="/"):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=2) as r:
        return json.loads(r.read())


def wait_visible(value, limit=300):
    """Poll the volume every 5 ms until the file reads `value`."""
    end = mono() + limit
    while mono() < end:
        if read(FILE) == value:
            return mono()
        time.sleep(0.005)
    return None


def touch_pod():
    ns = read(f"{SA}/namespace")
    return api_patch(f"/api/v1/namespaces/{ns}/pods/{POD}", {"metadata": {"annotations": {"touched": str(time.time())}}})[1]


def latency(n, lo, hi, seed, out, annotate=False):
    rng = random.Random(int(seed))
    for i in range(1, int(n) + 1):
        gap = rng.uniform(float(lo), float(hi)); time.sleep(gap)
        value, old = f"{'annotate' if annotate else 'rep'}-{seed}-{i:02d}", os.readlink(DATA)
        t0, t1, obj = set_level(CM, value)
        t_touch = touch_pod() if annotate else None
        seen = wait_visible(value)
        os.kill(ask(PORTS["startup"])["pid"], signal.SIGHUP); hup = mono(); time.sleep(0.5)
        log(out, i=i, value=value, gap_s=round(gap, 3), t_request=t0, t_api_done=t1, t_touch=t_touch, t_visible=seen,
            t_sighup=hup, delay_s=None if seen is None else round(seen - t1, 4), data_before=old,
            data_after=os.readlink(DATA), wall=time.strftime("%FT%TZ", time.gmtime()))


def snapshot():
    s = {"data_link": os.readlink(DATA), "file_link": os.readlink(FILE), "resolved": os.path.realpath(FILE),
         "inode": os.stat(FILE).st_ino, "content": read(FILE), "dir": sorted(os.listdir("/config")), "apps": {}}
    for mode, port in PORTS.items():
        a = ask(port); pid = a["pid"]
        a["fds"] = []
        for f in glob.glob(f"/proc/{pid}/fd/*"):
            try:
                target = os.readlink(f)
            except FileNotFoundError:
                continue
            if "log_level" in target:
                st = os.stat(f)                     # follows the magic link to the open inode, even when unlinked
                a["fds"].append({"fd": int(f.split("/")[-1]), "target": target, "inode": st.st_ino, "nlink": st.st_nlink})
        a["mountinfo"] = [l.strip() for l in open(f"/proc/{pid}/mountinfo") if " /config" in l]
        p = f"/proc/{pid}/root{FILE}"               # the path as this container's mount namespace sees it
        if a["mountinfo"]:
            real = p if mode == "subpath" else f"/proc/{pid}/root/config/{os.readlink(f'/proc/{pid}/root{DATA}')}/log_level"
            st = os.stat(real); a["path_inode"], a["path_nlink"] = st.st_ino, st.st_nlink
        s["apps"][mode] = a
    return s


def snap(out):
    set_level(CM, "INFO"); wait_visible("INFO")
    log(out, phase="before", **snapshot())
    _, t1, _ = set_level(CM, "DEBUG")
    log(out, phase="api-done", api_done=t1, **snapshot())
    seen = wait_visible("DEBUG"); time.sleep(1)
    log(out, phase="after", api_done=t1, visible=seen, **snapshot())
    os.kill(ask(PORTS["startup"])["pid"], signal.SIGHUP); time.sleep(0.5)
    log(out, phase="after-sighup", **snapshot())


def restart(when, out):
    log(out, phase="before", when=when, **snapshot())
    _, t1, _ = set_level(CM, "DEBUG")
    seen = wait_visible("DEBUG") if when == "wait" else None
    if seen:
        time.sleep(1); log(out, phase="after", when=when, **snapshot())
    old = {m: ask(p)["pid"] for m, p in PORTS.items()}
    t_quit = mono()
    for p in PORTS.values():
        try:
            ask(p, "/quit")
        except Exception:
            pass
    for m, p in PORTS.items():
        while True:
            try:
                if ask(p)["pid"] != old[m]: break
            except Exception:
                pass
            time.sleep(0.05)
    log(out, phase="restarted", when=when, api_done=t1, quit=t_quit, **snapshot())


cmd, args = sys.argv[1], sys.argv[2:]
if cmd == "latency": latency(*args)
elif cmd == "annotate": latency(*args, annotate=True)
elif cmd == "snapshot": snap(*args)
elif cmd == "restart": restart(*args)
open(args[-1] + ".done", "w").close()
