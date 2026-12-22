#!/usr/bin/env python3
"""How the sampling scheme shifts the delay statistics.
Each repetition waits gap_s starting right after the previous sync, so when no other sync fits in the gap,
gap_s + delay_s is one observed kubelet sync interval. Then a model (not a measurement) compares the scheme used
here with changes made at a fully random moment, assuming intervals drawn uniformly from 60-90 s.
usage: phase_check.py <latency.jsonl>..."""
import json, random, sys

for p in sys.argv[1:]:
    x = sorted(r["gap_s"] + r["delay_s"] for r in map(json.loads, open(p)) if r["gap_s"] < 60)
    print(f"{p}: gap<60s in {len(x)} runs, gap+delay {x[0]:.1f}-{x[-1]:.1f} s")
rng = random.Random(1)
for label, lo, hi, n in (("model, gap 5-95 s", 5, 95, 200000), ("model, random moment", 1000, 5000, 50000)):
    v = []
    for _ in range(n):
        gap, t = rng.uniform(lo, hi), 0
        while t < gap: t += rng.uniform(60, 90)
        v.append(t - gap)
    v.sort()
    print(f"{label}: median {v[n // 2]:.1f} s, P95 {v[int(.95 * n)]:.1f} s, over 60 s {100 * sum(a > 60 for a in v) / n:.0f}%")
