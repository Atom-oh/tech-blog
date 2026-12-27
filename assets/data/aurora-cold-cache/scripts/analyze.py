#!/usr/bin/env python3
"""Turn the raw files of each trial into the numbers of the article.  analyze.py <out dir> <measured dir> [name prefix]
The rules (what counts as an outage, what counts as "back to normal") are fixed in ../plan.md; change them there first."""
import gzip, json, math, statistics as st, sys
from collections import Counter
from datetime import datetime
from pathlib import Path

STEP, BASE, WIN, HOLD = 1.02, 120, 10, 3      # seconds of baseline before the failover, seconds per window, windows in a row
HOLD_S = 10   # the second-by-second count: this many good seconds in a row
FACTOR, SLACK, HITGAP = 1.5, .5, .01      # SLACK in ms: another server of the same zone can be 0.3 ms further away, cache or not


def q(h, p):
    n = sum(h.values()); want = math.ceil(p * n)
    for b in sorted(h):
        want -= h[b]
        if want <= 0: return STEP ** (b + .5) / 1000
    return None


def load(path):
    rows = [json.loads(l) for l in gzip.open(path, "rt")]
    i = next(n for n, r in enumerate(rows) if r["k"] == "meta")   # what comes before belongs to connecting
    return rows[i], rows[i + 1:]


def first(rows, t, **want):
    return next((r["t"] for r in rows if r["t"] >= t and all(r.get(k) == v for k, v in want.items())), None)


def rate(a, b, hit, miss):
    if not a or not b or a.get("node") != b.get("node") or hit not in a or hit not in b: return None
    h, m = b[hit] - a[hit], b[miss] - a[miss]
    return h / (h + m) if h >= 0 and m >= 0 and h + m > 0 else None


def trial(meta_path):
    m = json.loads(meta_path.read_text()); name = m["name"]
    meta, rows = load(meta_path.with_name(f"{name}.jsonl.gz"))
    t0 = (datetime.fromisoformat(m["failover_at"]) - datetime.fromisoformat(meta["start"].replace("Z", "+00:00"))).total_seconds()
    new = m["reader"] - 1
    kind = lambda k: [r for r in rows if r["k"] == k]
    hb = kind("hb"); d = [r for r in hb if r["via"] == "direct"]; e = [r for r in hb if r["via"] == "endpoint"]
    # Write outage: from the first failed heartbeat to the first successful one that is not followed by another failure within 30 s.
    def outage(x):
        x = [r for r in x if r["t"] >= t0]; bad = next((r for r in x if r["state"] != "ok"), None)
        if not bad: return None, None
        for i, r in enumerate(x):
            if r["t"] > bad["t"] and r["state"] == "ok" and not any(y["state"] != "ok" and y["t"] < r["t"] + 30 for y in x[i + 1:]): return bad["sent"], r["t"]
        return bad["sent"], None
    down, up = outage(d); edown, eup = outage(e)
    dns = first(kind("dns"), t0, node=str(new)); n = meta["conns"]
    pool = first([r for r in kind("pool") if r["s"] == "app"], up, n=n)
    sec = {round(r["t"]): r for r in rows if r["k"] == "sec" and r["s"] == "app"}
    smp = [r for r in rows if r["k"] == "sample"]
    ser = []
    byt = {round(r["t"]): r for r in smp}
    for t in sorted(sec):
        r = sec[t]; a, b = byt.get(t), byt.get(t + 1)
        ser.append({"t": round(t - t0, 1), "ok": r["ok"], "fail": r["due"] - r["ok"], "p50": r["p50"], "p99": r["p99"], "w99": r["w99"],
                    "hit_table": rate(a, b, "thit", "tread"), "hit_db": rate(a, b, "hit", "read"),
                    "reads": (b["read"] - a["read"]) if a and b and a.get("node") == b.get("node") and "read" in a and "read" in b else None,
                    "cpu": (b or {}).get("cpu"), "lag_ms": r["lag_ms"]})
    def window(lo, hi):   # pooled over the seconds [lo, hi) counted from the failover call
        h, due, ok = Counter(), 0, 0
        for t in range(math.ceil(lo + t0), math.ceil(hi + t0)):
            if t in sec:
                h.update({int(k): v for k, v in sec[t]["h"].items()}); due += sec[t]["due"]; ok += sec[t]["ok"]
        s = [r for r in smp if lo + t0 <= r["t"] < hi + t0 + 1 and "thit" in r]
        return {"p50": q(h, .5), "p99": q(h, .99), "fail": due - ok, "due": due, "hit_table": rate(s[0], s[-1], "thit", "tread") if len(s) > 1 else None,
                "hit_db": rate(s[0], s[-1], "hit", "read") if len(s) > 1 else None} if h else None
    base = window(-BASE, 0)
    start = up - t0; end = m["after_s"] - 5
    wins = []; k = 0
    while start + (k + 1) * WIN <= end: wins.append((start + k * WIN, window(start + k * WIN, start + (k + 1) * WIN))); k += 1
    def back(ok):   # seconds after the first successful write at which the first of HOLD good windows in a row begins
        for i in range(len(wins) - HOLD + 1):
            if all(w and ok(w) for _, w in wins[i:i + HOLD]): return round(wins[i][0] - start)
        return None
    # Added after the main runs (see plan.md): the rule for p99 turned out to be noisy, so two plain counts stand next to it.
    after = [x for x in ser if x["t"] >= start]; lim = max(FACTOR * base["p50"], base["p50"] + SLACK)
    # Whole seconds are judged, but the time runs from the first successful write itself, not from the next whole second.
    good = next((i for i in range(len(after) - HOLD_S) if all(x["p50"] is not None and x["p50"] <= lim for x in after[i:i + HOLD_S])), None)
    p50_slow = None if good is None else round(after[good]["t"] - start, 1)
    over = [round(a - start) + WIN for a, w in wins if w and (w["p99"] or 0) > 10]
    R = lambda a, b: round(a - b, 1) if a is not None and b is not None else None
    pg = m["before"]["reader"]["orders_pages"]
    return {"name": name, "cluster": m["cluster"], "condition": m["condition"], "new_writer": m["reader"], "start_ok": m["start_ok"], "stayed": m["roles_after"][0] == m["reader"],
            "reader_held": round(m["before"]["reader"]["orders"] / pg, 4), "writer_held": round(m["before"]["writer"]["orders"] / pg, 4),
            "call_to_down": R(down, t0), "outage": R(up, down), "endpoint_extra": R(eup, up), "dns_after_up": R(dns, up), "pool_after_up": R(pool, up),
            "base": base, "first10": wins[0][1], "worst_p99": max((w["p99"] for _, w in wins if w), default=None),
            "failed_after_call": sum(s["fail"] for s in ser if s["t"] > -1), "failed_after_up": sum(w["fail"] for _, w in wins if w), "slow_requests": sum(1 for s in ser if s["t"] >= start and (s["p99"] or 0) > FACTOR * base["p99"]),
            "back_p50": back(lambda w: w["p50"] <= max(FACTOR * base["p50"], base["p50"] + SLACK)), "back_p99": back(lambda w: w["p99"] <= FACTOR * base["p99"] and w["fail"] == 0),
            "p50_slow_s": p50_slow, "p99_over_10ms_until": max(over, default=0), "p99_over_10ms_windows": len(over), "back_hit": back(lambda w: w["hit_table"] is not None and w["hit_table"] >= base["hit_table"] - HITGAP),
            "gen_lag_ms": round(max(s["lag_ms"] for s in ser[5:]), 1), "gen_cpu": max((s["cpu"] or 0) for s in ser[5:]), "up_at": round(start, 1), "down_at": R(down, t0),
            "fill": m["fill"], "windows": [{"after": round(a - start), **{x: (round(w[x], 4) if w[x] is not None else None) for x in ("p50", "p99", "hit_table", "hit_db", "fail")}} for a, w in wins if w]}, ser


if __name__ == "__main__":
    src, dst = Path(sys.argv[1]), Path(sys.argv[2]); pre = sys.argv[3] if len(sys.argv) > 3 else "t"
    dst.mkdir(parents=True, exist_ok=True); (dst / "series").mkdir(exist_ok=True); all_ = []
    for p in sorted(src.glob(f"{pre}*.meta.json")):
        r, ser = trial(p); all_.append(r)
        cols = list(ser[0]); (dst / "series" / f"{r['name']}.csv").write_text("\n".join([",".join(cols)] + [",".join("" if s[c] is None else f"{s[c]:.4g}" if isinstance(s[c], float) and c != "t" else str(s[c]) for c in cols) for s in ser]) + "\n")
    keys = ("reader_held", "call_to_down", "outage", "endpoint_extra", "dns_after_up", "pool_after_up", "back_p50", "back_p99", "back_hit", "p50_slow_s", "p99_over_10ms_until", "p99_over_10ms_windows", "worst_p99", "failed_after_call", "failed_after_up")
    summ = {}
    for c in dict.fromkeys(r["condition"] for r in all_):
        x = [r for r in all_ if r["condition"] == c and r["start_ok"] and r["stayed"]]; summ[c] = {"n": len(x)}
        for k in keys:
            v = [r[k] for r in x if r[k] is not None]; summ[c][k] = {"median": round(st.median(v), 4), "min": min(v), "max": max(v), "n": len(v)} if v else None
        for k in ("p50", "p99", "hit_table", "hit_db"):
            for w in ("base", "first10"):
                v = [r[w][k] for r in x if r[w] and r[w][k] is not None]; summ[c][f"{w}_{k}"] = {"median": round(st.median(v), 4), "min": round(min(v), 4), "max": round(max(v), 4), "n": len(v)} if v else None
    (dst / "summary.json").write_text(json.dumps({"conditions": summ, "trials": all_}, indent=1) + "\n")
    for r in all_: print(*(f"{k}={r[k]}" for k in ("name", "condition", "new_writer", "start_ok", *keys)), "base", {k: r["base"][k] and round(r["base"][k], 3) for k in ("p50", "p99", "hit_table", "hit_db")}, "first10", {k: r["first10"][k] and round(r["first10"][k], 3) for k in ("p50", "p99", "hit_table", "hit_db", "fail")}, f"gen lag {r['gen_lag_ms']} ms cpu {r['gen_cpu']}%", sep="  ")
