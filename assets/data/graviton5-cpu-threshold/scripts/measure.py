#!/usr/bin/env python3
"""Runs on the load generator. Finds the maximum throughput, then holds the server near each CPU target and records latency.
Usage (lab):     measure.py --server 10.0.0.1 --out r.jsonl --seed 11 [--ramp-min 5] [--db]
Usage (your own service, `loadlab stat` running on the server):
                 measure.py --url http://10.0.0.1/path --stat http://10.0.0.1:9101/stat --out mine.jsonl
Every line of the output is one step. CPU is read on the server right before and after the measured window."""
import argparse, glob, json, os, random, socket, subprocess, sys, threading, time, urllib.request
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
LEVELS = [50, 60, 70, 80, 85, 90, 95]
CONNS = 64
SQL = """\\set a random(1, 100000 * :scale)
\\set b random(1, 100000 * :scale - 2000)
SELECT abalance FROM pgbench_accounts WHERE aid = :a;
SELECT count(*), sum(abalance), max(bid) FROM pgbench_accounts WHERE aid BETWEEN :b AND :b + 1999;
"""


def get(url):
    with urllib.request.urlopen(url, timeout=10) as r: return r.read()


def usage(a, b):
    """CPU use between two /proc/stat readings, in percent of all vCPUs."""
    d = {k: [y - x for x, y in zip(a[k], b[k])] for k in b if k in a}
    pct = {k: 100 * (sum(v) - v[3] - v[4]) / max(1, sum(v)) for k, v in d.items()}
    v = d["cpu"]; t = max(1, sum(v))
    return {"cpu": round(pct.pop("cpu"), 2), "each": [round(pct[k], 1) for k in sorted(pct)], "iowait": round(100 * v[4] / t, 2), "steal": round(100 * v[7] / t, 2), "ticks": t}


class Lab:
    def __init__(self, o):
        self.o, self.out, self.rng = o, open(o.out, "a", buffering=1), random.Random(o.seed)
        self.stat_url = o.stat or f"http://{o.server}:8080/stat"
        self.web = ["-url", o.url, "-raw"] if o.url else ["-url", f"http://{o.server}:8080"]
        b = HERE / "loadlab"; self.local = str(b / "loadlab" if b.is_dir() else b)      # the lab copies the binary next to this file; in the repository it is built inside loadlab/
        self.me = subprocess.Popen([self.local, "stat", "-addr", "127.0.0.1:9101"], stdout=subprocess.DEVNULL)
        time.sleep(1)

    def distance(self):
        """Median time to open a connection: the network share of every latency below."""
        u = urlsplit(self.stat_url); v = []
        for _ in range(200):
            t = time.perf_counter(); socket.create_connection((u.hostname, u.port or 80), 5).close(); v.append(1e3 * (time.perf_counter() - t))
        self.out.write(json.dumps({"kind": "connect", "p50_ms": round(sorted(v)[100], 3), "p99_ms": round(sorted(v)[198], 3)}) + "\n")

    def stats(self): return json.loads(get(self.stat_url)), json.loads(get("http://127.0.0.1:9101/stat"))

    def step(self, kind, work, rate, warm, dur, target=None, grow=0, window=0, conns=CONNS, note=None):
        """rate 0 = closed loop."""
        box = {}; t0 = time.time()
        def watch():
            time.sleep(max(0, t0 + warm - time.time())); box["a"] = self.stats()
            time.sleep(max(0, t0 + warm + dur - .3 - time.time())); box["b"] = self.stats()
        w = threading.Thread(target=watch); w.start()
        if work == "web":
            cmd = [self.local, "load", *self.web, "-rate", f"{rate:.3f}", "-warm", f"{warm}s", "-t", f"{dur}s", "-conns", str(conns), "-grow", str(grow), "-window", f"{window}s"]
            r = json.loads(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout)
        else:
            for f in glob.glob("/dev/shm/pgl.*"): os.unlink(f)
            cmd = ["pgbench", "-h", self.o.server, "-U", "bench", "-n", "-M", "prepared", "-f", "/dev/shm/mix.sql", "-D", f"scale={self.o.scale}", "-c", str(conns), "-j", "4", "-T", str(warm + dur), "--log", "--log-prefix=/dev/shm/pgl", "bench"] + (["-R", f"{rate:.3f}"] if rate else [])
            p = subprocess.run(cmd, capture_output=True, text=True); assert p.returncode == 0, p.stderr
            r = json.loads(subprocess.run([self.local, "pglog", "-from", str(t0 + warm), "-to", str(t0 + warm + dur)] + sorted(glob.glob("/dev/shm/pgl.*")), check=True, capture_output=True, text=True).stdout)
            assert " 0 failed" in p.stdout or "failed transactions: 0" in p.stdout, p.stdout
        w.join()
        (sa, ga), (sb, gb) = box["a"], box["b"]
        s, g = usage(sa["cpu"], sb["cpu"]), usage(ga["cpu"], gb["cpu"])
        procs = {k: sb["procs"].get(k, 0) - sa["procs"].get(k, 0) for k in sb["procs"]}
        top = {k: round(100 * v / s["ticks"], 2) for k, v in sorted(procs.items(), key=lambda x: -x[1])[:8] if v > 0}
        ena = {f"{who}:{k}": y[k] - x[k] for who, x, y in (("server", sa["ena"], sb["ena"]), ("generator", ga["ena"], gb["ena"])) for k in y if y[k] != x.get(k, 0)}
        row = {"kind": kind, "work": work, "target_cpu": target, "rate": round(rate, 1), "conns": conns, "start": round(t0 + warm, 1), "seconds": dur, "server": s, "generator": g, "top": top, "ena": ena, **r}
        if note: row["note"] = note
        self.out.write(json.dumps(row) + "\n"); print(kind, work, target, f"rate={rate:.0f} done={r['done_rps']:.0f} cpu={s['cpu']} gen={max(g['each'])} p50={r['p50_ms']:.2f} p99={r['p99_ms']:.2f}", flush=True)
        return row

    def run(self, work, align):
        peak = [self.step("max", work, 0, 5, 25) for _ in range(3)]
        self.step("max-fewer-clients", work, 0, 5, 15, conns=16)
        top = sorted(r["done_rps"] for r in peak)[1]
        pts = [(0, 0)] + [(self.step("calibrate", work, top * f, 3, 10)["server"]["cpu"], top * f) for f in (.35, .65, .88)] + [(100, top)]
        def rate_for(cpu):
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                if cpu <= x1: return y0 + (y1 - y0) * (cpu - x0) / max(1e-6, x1 - x0)
            return top
        levels = LEVELS[:]; self.rng.shuffle(levels)
        for lv in levels:
            if align: time.sleep(max(0, 60 - time.time() % 60))      # 10 s warm-up + 110 s: one whole CloudWatch minute fits inside
            self.step("level", work, rate_for(lv), 10, 110 if align else 60, target=lv, window=10 if work == "web" else 0)
        if work == "web":
            self.step("overload-open", work, top * 1.1, 5, 30); time.sleep(3)
            for lv in self.o.ramp and self.rng.sample(self.o.ramp, len(self.o.ramp)):
                self.step("ramp", work, rate_for(lv), 10, int(60 * self.o.ramp_min), target=lv, grow=self.o.grow, window=10); time.sleep(5)
        return top


def main():
    p = argparse.ArgumentParser(); a = p.add_argument
    a("--server"); a("--url"); a("--stat"); a("--out", required=True); a("--seed", type=int, default=1); a("--db", action="store_true"); a("--scale", type=int, default=50)
    a("--ramp", type=int, nargs="*", default=[]); a("--ramp-min", type=float, default=5); a("--grow", type=float, default=.05); a("--no-align", action="store_true")
    o = p.parse_args(); lab = Lab(o)
    try:
        lab.distance(); works = ["web"] + (["db"] if o.db else []); lab.rng.shuffle(works)
        if o.db: Path("/dev/shm/mix.sql").write_text(SQL)
        for w in works: lab.run(w, align=(w == "web" and not o.no_align))
    finally: lab.me.terminate()


if __name__ == "__main__": main()
