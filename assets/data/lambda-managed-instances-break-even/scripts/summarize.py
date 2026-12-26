#!/usr/bin/env python3
"""요청 기록을 표로 줄인다. python3 summarize.py <measured 폴더> → summary.json"""
import collections
import datetime
import gzip
import json
import pathlib
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from breakeven import GB_SECOND, INSTANCES, PER_REQUEST  # noqa: E402

FLEET, SLOTS, KIND = 3, 48, "m8g.large"
MEMORY = {"standard": 2, "standard512": 0.5}


def pct(xs, p):
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(len(xs) * p / 100))], 1) if xs else None


def read(path):
    with (gzip.open(path, "rt") if path.suffix == ".gz" else open(path)) as f:
        rows = [json.loads(line) for line in f]
    return [r for r in rows if r.get("type") == "window"], [r for r in rows if "type" not in r]


def cell(rows, windows, arm):
    """같은 단계의 반복을 합친다. 사용률은 함수가 잰 실행 시간의 합 ÷ (자리 수 × 시간)."""
    ok = [r for r in rows if r["ok"]]
    seconds = sum(w["end"] - w["begin"] for w in windows) / 1000
    out = {"sent": len(rows), "ok": len(ok), "errors": dict(collections.Counter(r["err"] for r in rows if not r["ok"])),
           "seconds": seconds, "p50": pct([r["lat"] for r in ok], 50), "p99": pct([r["lat"] for r in ok], 99),
           "fn_p50": pct([r["dur"] for r in ok], 50), "fn_p99": pct([r["dur"] for r in ok], 99), "cpu_p50": pct([r["cpu"] for r in ok], 50), "cpu_p99": pct([r["cpu"] for r in ok], 99),
           "concurrency": round(sum(r["dur"] for r in ok) / 1000 / seconds, 2), "envs": len({r["env"] for r in ok}), "cpu_part": dict(collections.Counter(r["part"] for r in ok))}
    if arm == "managed":
        _, _, ec2, fee = INSTANCES[KIND]
        out["slot_util"] = round(out["concurrency"] / SLOTS * 100, 1)
        out["usd_per_million"] = round((FLEET * (ec2 + fee) / 3600 * seconds / len(ok) + PER_REQUEST) * 1e6, 3)
    else:
        billed = sum(r["billed"] for r in ok) / 1000
        out["cold"] = sum(1 for r in ok if r.get("init"))
        out["billed_ms_mean"] = round(billed / len(ok) * 1000, 1)
        out["usd_per_million"] = round((billed * MEMORY[arm] * GB_SECOND / len(ok) + PER_REQUEST) * 1e6, 3)
    return out


def matrix(path):
    windows, rows = read(path)
    out = {}
    for level in sorted({w["level"] for w in windows}):
        ws = [w for w in windows if w["level"] == level]
        out[level] = {arm: dict(cell([r for r in rows if r["level"] == level and r["arm"] == arm], ws, arm),
                                per_rep=[cell([r for r in rows if r["level"] == level and r["arm"] == arm and r["rep"] == w["rep"]], [w], arm)["usd_per_million"] for w in sorted(ws, key=lambda w: w["rep"])],
                                p99_per_rep=[pct([r["lat"] for r in rows if r["level"] == level and r["arm"] == arm and r["rep"] == w["rep"] and r["ok"]], 99) for w in sorted(ws, key=lambda w: w["rep"])])
                      for arm in ("managed", "standard", "standard512")}
        out[level]["client_lag_p99_ms"] = max(w["lagP99"] for w in ws)
    return out


def burst(path):
    windows, rows = read(path)
    out = {}
    for policy in sorted({w["policy"] for w in windows}):
        rs = [r for r in rows if r["policy"] == policy]
        ok = [r for r in rs if r["ok"]]
        direct = [r["lat"] for r in ok if r.get("via") == "managed" and r["attempt"] == 0]
        rescued = [r["lat"] for r in ok if r.get("via") == "managed" and r["attempt"] > 0]
        spilled = [r["lat"] for r in ok if r.get("via") == "standard"]
        reps = sorted({r["rep"] for r in rs})
        rate = lambda sel: [round(sum(1 for r in rs if r["rep"] == k and sel(r)) / sum(1 for r in rs if r["rep"] == k) * 100, 1) for k in reps]
        stat = lambda xs: {"n": len(xs), "p50": pct(xs, 50), "p99": pct(xs, 99)}
        out[policy] = {"sent": len(rs), "failed": len(rs) - len(ok), "failed_pct": round((len(rs) - len(ok)) / len(rs) * 100, 2), "errors": dict(collections.Counter(r["err"] for r in rs if not r["ok"])),
                       "all": stat([r["lat"] for r in ok]), "direct": stat(direct), "rescued": stat(rescued), "spilled": stat(spilled),
                       "first_try_429_pct": round((len(rs) - len(direct)) / len(rs) * 100, 1) if policy != "standard-only" else None,
                       "spill_pct": round(len(spilled) / len(rs) * 100, 1), "spill_pct_per_rep": rate(lambda r: r["ok"] and r.get("via") == "standard"), "failed_pct_per_rep": rate(lambda r: not r["ok"]),
                       "attempts": dict(sorted(collections.Counter(r["attempt"] for r in ok if "attempt" in r).items()))}
        # 서버 3대의 요금 + 일반 Lambda로 간 요청의 실행 요금(측정한 약 201.5 ms로 계산) + 요청 요금
        seconds = sum(w["end"] - w["begin"] for w in windows if w["policy"] == policy) / 1000
        _, _, ec2, fee = INSTANCES[KIND]
        paid = len(ok) if policy == "standard-only" else len(spilled)
        fixed = 0 if policy == "standard-only" else FLEET * (ec2 + fee) / 3600 * seconds
        out[policy]["usd_per_million"] = round(((fixed + paid * 0.2015 * MEMORY["standard"] * GB_SECOND) / len(ok) + PER_REQUEST) * 1e6, 3)
        if direct and spilled:
            out[policy]["spill_added_p50"] = round(statistics.median(spilled) - statistics.median(direct), 1)
    return out


def autoscale(path, fleet_file):
    """확장을 풀어 둔 구간. 새 실행 환경이 처음 답한 시각과 대수가 바뀐 뒤의 비용을 구한다."""
    (window,), rows = read(path)
    ok = [r for r in rows if r["ok"]]
    first = {}
    for r in ok:
        first.setdefault(r["env"], round((r["t"] - window["begin"]) / 1000, 1))
    fleet = [line.split() for line in open(fleet_file) if " running " in line]
    iso = lambda ms: datetime.datetime.fromtimestamp(ms / 1000, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    during = [int(f[3]) for f in fleet if iso(window["begin"] + 60000) <= f[0] <= iso(window["end"])]
    late = [r for r in ok if r["t"] >= window["begin"] + 60000]
    seconds, n = (window["end"] - window["begin"]) / 1000 - 60, statistics.mean(during)
    _, _, ec2, fee = INSTANCES[KIND]
    busy = sum(r["dur"] for r in late) / 1000 / seconds
    return {"sent": len(rows), "failed": len(rows) - len(ok), "first_answer_s": sorted(first.values()), "instances_after_60s": sorted(set(during)), "envs": len(first),
            "concurrency": round(busy, 2), "slot_util_of_48": round(busy / 48 * 100, 1), "slot_util_after": round(busy / (n * 16) * 100, 1),
            "p50": pct([r["lat"] for r in late], 50), "p99": pct([r["lat"] for r in late], 99), "usd_per_million_after": round((n * (ec2 + fee) / 3600 * seconds / len(late) + PER_REQUEST) * 1e6, 3)}


if __name__ == "__main__":
    root = pathlib.Path(sys.argv[1])
    find = lambda name: next((p for p in (root / f"{name}.jsonl.gz", root / f"{name}.jsonl") if p.exists()), None)
    result = {name: fn(find(name)) for name, fn in (("matrix", matrix), ("cpu", matrix), ("burst", burst)) if find(name)}
    for name, fleet_file in (("autoscale", "fleet.txt"), ("autoscale-uncapped", "fleet-uncapped.txt"), ("autoscale-quiet", "fleet-uncapped.txt")):
        if find(name):
            result[name] = autoscale(find(name), root / fleet_file)
    if find("shared"):
        result["shared"] = [json.loads(line) for line in open(find("shared"))]
    (root / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=1))
