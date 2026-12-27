#!/usr/bin/env python3
"""Turn run folders into one JSON line per run, then print averages and permutation tests.

usage: summarize.py collect OUT.jsonl RUNS_DIR [RUNS_DIR...]
       summarize.py report RUNS.jsonl
       summarize.py extra MEASURED_DIR      causes, time and token ratios, API-price conversion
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
                    meta["first_turn"] = json.loads((root / "turn1" / f"{d.name}.json").read_text())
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


# USD per million tokens (input, output, cached input), public price pages read on 2026-12-26.
PRICE = {"claude": (2, 10, .1), "gemini": (1.5, 7.5, .075)}
JUDGE_CALLS = 17  # 15 documents, 1 pilot, 1 that timed out; their tokens were not recorded
CAUSE = {"b04": "sign lost", "b06": "sign lost", "b07": "sign lost", "b09": "report field", "b11": "report field",
         "b20": "empty master", "b24": "report field", "b26": "untouched bytes"}


def cause(case, files):
    """Grouped by input case and by which files differ; one example of each pair was read field by field."""
    if case == "b12":
        return "sign lost" if "ACCTOUT" in files else "report field"
    if case == "b28":
        return "tax field" if "ACCTOUT" in files else "report field"
    return CAUSE[case]


def cost(r):
    i, o, c = PRICE[r["model"].split("-")[0]]
    u = r["turns"][-1]["usage"]
    return (u["input_tokens"] * i + u["output_tokens"] * o + u["cache_read_tokens"] * c) / 1e6


def extra(folder):
    load = lambda n: [json.loads(line) for line in (Path(folder) / n).read_text().splitlines()]
    runs = load("runs.jsonl")
    pick = lambda level, m: [r for r in runs if r["model"].endswith(level) and r["method"] == m]
    mean = lambda f, rs: sum(map(f, rs)) / len(rs)
    n = Counter(cause(k.split("/")[1][:3], v) for m in ORDER[:3] for r in pick("low", m) for k, v in r["different"].items())
    print("causes, low, direct+spec+review:", sum(n.values()), dict(n.most_common()))
    spec, direct = pick("low", "spec"), pick("low", "direct")
    out = lambda r: r["turns"][-1]["usage"]["output_tokens"]
    print(f"spec/direct: seconds x{mean(lambda r: r['seconds'], spec) / mean(lambda r: r['seconds'], direct):.2f}"
          f" output tokens x{mean(out, spec) / mean(out, direct):.2f}")
    first = [int(r["first_turn"]["same"]["boundary"].split("/")[0]) if "first_turn" in r else int(r["same"]["boundary"].split("/")[0]) for r in pick("low", "review")]
    print(f"review, first turn only: mean {sum(first) / len(first):.1f}")
    judge = JUDGE_CALLS * mean(cost, pick("medium", "docs-only"))
    total = sum(map(cost, runs + load("change.jsonl") + load("pilot.jsonl")))
    print(f"API price: runs {total:.2f} + judge about {judge:.2f} (guess: each call like a medium docs-only run) = {total + judge:.2f} USD;"
          f" one direct {mean(cost, direct):.2f}, one spec {mean(cost, spec):.2f}")


if __name__ == "__main__":
    if sys.argv[1] == "collect":
        collect(sys.argv[2], sys.argv[3:])
    else:
        {"report": report, "extra": extra}[sys.argv[1]](sys.argv[2])
