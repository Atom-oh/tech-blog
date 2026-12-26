#!/usr/bin/env python3
"""Turn run folders into one JSON line per run, then print averages and permutation tests.

usage: summarize.py collect OUT.jsonl RUNS_DIR [RUNS_DIR...]
       summarize.py report RUNS.jsonl
"""
import json
import random
import sys
from collections import Counter, defaultdict
from itertools import combinations
from math import comb
from pathlib import Path

ORDER = ["direct", "spec", "review", "docs-only"]
UNDEFINED = {"boundary/b03-ten-withdrawals", "boundary/b28-tax-overflow"}


def collect(out, roots):
    from audit import audit
    with open(out, "w") as f:
        for root in map(Path, roots):
            for d in sorted(p.parent for p in root.glob("*/run.json")):
                meta, sc = json.loads((d / "run.json").read_text()), json.loads((d / "score.json").read_text())
                if meta["model"].endswith("low") and "review" in d.name and (root / "turn1" / f"{d.name}.json").exists():
                    meta["first_turn"] = json.loads((root / "turn1" / f"{d.name}.json").read_text())["same"]
                row = {"run": d.name, **meta, "compiled": sc["compiled"], "same": sc["same"],
                       "different": sc["different"], "audit": audit(d)}
                f.write(json.dumps(row, ensure_ascii=False) + "\n")


def permutation(a, b, tries=200000):
    """Two-sided test on the difference of means; exact when the number of splits is small."""
    pool, n, want = a + b, len(a), abs(sum(a) / len(a) - sum(b) / len(b)) - 1e-9
    total = sum(pool)

    def far(s):
        return abs(s / n - (total - s) / (len(pool) - n)) >= want
    if comb(len(pool), n) <= tries:
        hits = [far(sum(pool[i] for i in c)) for c in combinations(range(len(pool)), n)]
        return sum(hits) / len(hits)
    r = random.Random(30)
    return (1 + sum(far(sum(r.sample(pool, n))) for _ in range(tries))) / (tries + 1)


def report(path):
    by_model = defaultdict(lambda: defaultdict(list))
    for line in open(path):
        r = json.loads(line)
        by_model[r["model"]][r["method"]].append(r)
    for model, methods in by_model.items():
        print(f"== {model}")
        count = {}
        for m in ORDER:
            rs = methods.get(m)
            if not rs:
                continue
            hit = lambda r, g: int(r["same"][g].split("/")[0])
            b = count[m] = [hit(r, "boundary") for r in rs]
            defined = [26 - sum(k.startswith("boundary/") and k not in UNDEFINED for k in r["different"]) for r in rs]
            tok = [r["turns"][-1]["usage"]["output_tokens"] for r in rs if r["turns"]]
            print(f"{m:9} n={len(rs):2} compiled={sum(r['compiled'] for r in rs)} ordinary={sum(hit(r, 'ordinary') for r in rs)}/{20 * len(rs)}"
                  f" boundary mean={sum(b) / len(b):.1f}/28 runs={sorted(b)} without-undefined={sum(defined) / len(defined):.1f}/26"
                  f" seconds={sum(r['seconds'] for r in rs) / len(rs):.0f} output-tokens={sum(tok) / len(tok):.0f}")
            miss = Counter(k.split("/")[1][:3] for r in rs for k in r["different"])
            print("          missed:", " ".join(f"{k}x{v}" for k, v in miss.most_common()))
        for x, y in (("spec", "direct"), ("spec", "review"), ("review", "direct"), ("docs-only", "spec")):
            if x in count and y in count:
                a, b = count[x], count[y]
                print(f"{x} - {y}: {sum(a) / len(a) - sum(b) / len(b):+.2f} cases, p={permutation(a, b):.4f}")


if __name__ == "__main__":
    if sys.argv[1] == "collect":
        collect(sys.argv[2], sys.argv[3:])
    else:
        report(sys.argv[2])
