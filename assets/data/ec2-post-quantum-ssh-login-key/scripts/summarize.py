#!/usr/bin/env python3
"""Rebuild the article's numbers from measured/. Usage: summarize.py <results_dir>   (P95 = nearest rank)"""
import json, math, statistics, sys
from pathlib import Path

d = Path(sys.argv[1]); load = lambda f: [json.loads(l) for l in (d / f).read_text().splitlines()]
o = {"login": {}, "bench": {}, "sizes": {}}
for f in ("routes-login.jsonl", "route2-eic-login-ed_eic.jsonl", "route2-eic-login-pq_eic.jsonl"):
    for r in load(f): o["login"].setdefault(r["server"], {})[r["key"]] = r["login"]
for r in load("fedora-allow-login.jsonl"): o["login"].setdefault("fedora45 + 10-pqssh.conf", {})[r["key"]] = r["login"]
B = load("bench.jsonl"); G = {}
for r in B:
    if "signature_raw" in r: o["sizes"][r["key"]] = {k: v for k, v in r.items() if k != "key"}
    elif r["kind"] == "sample": assert r["ok"]; G.setdefault((r["server"], r["key"]), []).append(r["ms"])
for (s, k), v in G.items():
    v.sort(); o["bench"].setdefault(s, {})[k] = {"n": len(v), "median": round(statistics.median(v), 1), "p95": round(v[math.ceil(.95 * len(v)) - 1], 1), "min": round(v[0], 1), "max": round(v[-1], 1)}
print(json.dumps(o, ensure_ascii=False, indent=1))
