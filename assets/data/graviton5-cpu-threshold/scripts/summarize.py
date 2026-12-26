#!/usr/bin/env python3
"""Turn the per-server step logs into one summary. Usage: summarize.py <out dir with *.r.jsonl> <launch.txt> <ssm-events.jsonl> [cloudwatch.jsonl] > summary.json
Rules (what is excluded, what counts as different, "held CPU") are the ones fixed in plan.md."""
import json, re, statistics as st, sys
from datetime import datetime
from pathlib import Path

PRICE = {"m7g.xlarge": .2006, "m8g.xlarge": .22068, "m9g.xlarge": .24056, "m7i.xlarge": .2478}      # Seoul, Linux on-demand, USD per hour, 2026-12-26
med = st.median
rng = lambda v: {"median": round(med(v), 4), "min": round(min(v), 4), "max": round(max(v), 4), "n": len(v)}


def r_warm(r): return 3 if r["kind"] == "calibrate" else 5 if r["kind"] in ("max", "max-fewer-clients", "overload-open") else 10


def interp(pts, x):
    pts = sorted(pts)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= x <= x1 and x1 > x0: return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def scale_out(folder):
    ts = lambda x: datetime.fromisoformat(x.replace("Z", "+00:00")).timestamp(); rows = []
    for f in sorted(Path(folder).glob("scale-out-*.txt")):
        t = f.read_text(); g = lambda p: ts(re.search(p, t)[1])
        if "FIRST_ANSWER" not in t: continue
        t0 = g(r"(\S+) LOAD"); rows.append({"round": f.stem[10:], "metric": re.search(r"metric=(\S+)", t)[1] if "metric=" in t else "ASGAverageCPUUtilization",
            "alarm_s": round(g(r"At (\S+) a monitor alarm") - t0, 1), "launch_s": round(g(r"SECOND_LAUNCH (\S+)") - t0, 1), "answer_s": round(g(r"FIRST_ANSWER\s+(\S+)") - t0, 1)})
    return rows


def main(out, launch, events, cw=None):
    busy = {}      # when management commands ran on either machine of a pair
    for v in map(json.loads, Path(events).read_text().splitlines()): busy.setdefault(v["server"], []).append((datetime.fromisoformat(v["start"]).timestamp(), datetime.fromisoformat(v["end"]).timestamp(), v["on"]))
    old = any(Path(out).glob("w-*.r.jsonl")); fresh = lambda r: r.get("again", not old)      # w-* files exist only when open-loop web steps had to be measured again
    servers = {}
    for l in Path(launch).read_text().splitlines():
        m = re.match(r"\S+ (\S+) (\S+) (ap-\S+) .*?seed=(\d+)(.*)", l)
        if m: servers[m[1]] = {"type": m[2] + (" ht-off" if m[2] == "m7i.2xlarge" else ""), "az": m[3]}
    excluded, flags, data, connect, first_web = [], [], {}, {}, {}
    for name, s in servers.items():
        f = Path(out, f"{name}.r.jsonl")
        if name.startswith("p") or not f.exists(): continue
        g2 = Path(out, f"w-{name}.r.jsonl")      # open-loop web steps measured again after the load generator was fixed (see plan.md)
        for r in [json.loads(x) for x in f.read_text().splitlines()] + [{**json.loads(x), "again": True} for x in (g2.read_text().splitlines() if g2.exists() else [])]:
            if r["kind"] == "connect" and r.get("again"): continue
            if r["kind"] == "level" and r["work"] == "web" and not r.get("again"): first_web.setdefault((name, s["type"]), []).append(r)
            if r["kind"] == "connect": connect.setdefault(s["type"], []).append(r["p50_ms"]); continue
            g, why = max(r["generator"]["each"]), None
            if r["kind"] == "max" and (r["server"]["cpu"] < 95 or r["server"]["iowait"] > 2): why = "server CPU is not the bottleneck"
            if g > 90: why = "generator too busy"
            if r["mode"] == "open" and r["work"] == "web" and r["server"]["cpu"] <= 90 and r["lag_p99_ms"] > 1: why = "requests left late"
            hit = [w for a, b, w in busy.get(name, []) if b - a >= 1 and a < r["start"] + r["seconds"] and b > r["start"] - r_warm(r)]
            if r["work"] == "web" and r["mode"] == "open" and not fresh(r): why = "web generator before the fix"
            if hit: why = "management command on the " + " and ".join(sorted(set(hit), reverse=True))
            if r["errors"] or r["ena"]: flags.append({"server": name, "kind": r["kind"], "work": r["work"], "target": r["target_cpu"], "errors": r["errors"], "ena": r["ena"]})
            if why: excluded.append({"server": name, "kind": r["kind"], "work": r["work"], "target": r["target_cpu"], "why": why, "p99": round(r["p99_ms"], 2)}); continue
            data.setdefault(s["type"], {}).setdefault(r["work"], {}).setdefault(name, []).append(r)
    res = {"throughput": {}, "curve": {}, "held_cpu": {}, "share_at_cpu": {}, "ramp": [], "overload": [], "smt": {}, "excluded": excluded, "flags": flags, "connect_ms": {t: rng(v) for t, v in connect.items()}}
    for t, works in data.items():
        for w, by in works.items():
            peak = {n: med([r["done_rps"] for r in rows if r["kind"] == "max" and not r.get("again")]) for n, rows in by.items() if any(r["kind"] == "max" and not r.get("again") for r in rows)}
            peak2 = {n: med([r["done_rps"] for r in rows if r["kind"] == "max" and fresh(r)] or [peak.get(n, 0)]) for n, rows in by.items()}      # same run as the levels
            x = {"each": {n: round(v, 1) for n, v in peak.items()}, **rng(list(peak.values()))}
            if t in PRICE: x["per_dollar_million"] = rng([v * 3600 / PRICE[t] / 1e6 for v in peak.values()])
            res["throughput"].setdefault(w, {})[t] = x
            curve, held, share = {}, {}, {}
            for n, rows in by.items():
                lv = {r["target_cpu"]: r for r in rows if r["kind"] == "level"}
                for k, r in lv.items(): curve.setdefault(k, []).append({"server": n, "cpu": r["server"]["cpu"], "share": round(r["offered_rps"] / peak2[n], 4), "rps": round(r["offered_rps"], 1), "p50": round(r["p50_ms"], 3), "p99": round(r["p99_ms"], 3), "start": r["start"]})
                if 50 in lv:
                    base, best = lv[50]["p99_ms"], None
                    for k in sorted(lv):
                        if abs(lv[k]["server"]["cpu"] - k) > 4: continue
                        if lv[k]["p99_ms"] <= 2 * base: best = k
                        else: break
                    held[n] = best
                pts = [(0, 0)] + [(r["server"]["cpu"], r["offered_rps"] / peak2[n]) for r in lv.values()] + [(100, 1)]
                if not lv: continue
                share[n] = {c: interp(pts, c) for c in (50, 70, 85)}
            res["curve"].setdefault(w, {})[t] = {k: {"points": v, "cpu": rng([p["cpu"] for p in v]), "share": rng([p["share"] for p in v]), "p50": rng([p["p50"] for p in v]), "p99": rng([p["p99"] for p in v])} for k, v in sorted(curve.items())}
            res["held_cpu"].setdefault(w, {})[t] = held
            res["share_at_cpu"].setdefault(w, {})[t] = {c: rng([s[c] for s in share.values()]) for c in (50, 70, 85)} if share else {}
            for n, rows in by.items():
                for r in rows:
                    if r["kind"] == "ramp":
                        base = med([x["p99_ms"] for x in r["windows"][:6]]); over = next((x["start"] - 10 for x in r["windows"] if x["p99_ms"] > 2 * base), None)
                        res["ramp"].append({"type": t, "server": n, "from": r["target_cpu"], "base_p99": round(base, 2), "over_after_s": over, "last_minute_p99": round(max(x["p99_ms"] for x in r["windows"][-6:]), 1), "cpu_whole": r["server"]["cpu"], "p99": [round(x["p99_ms"], 2) for x in r["windows"]]})
                    if r["kind"] == "overload-open":
                        c = [x for x in rows if x["kind"] == "max" and fresh(x)]
                        res["overload"].append({"type": t, "server": n, "open_offered": r["offered_rps"], "open_done": r["done_rps"], "open_p50": round(r["p50_ms"], 1), "open_p99": round(r["p99_ms"], 1), "closed_rps": round(med([x["done_rps"] for x in c]), 1), "closed_p50": round(med([x["p50_ms"] for x in c]), 2), "closed_p99": round(med([x["p99_ms"] for x in c]), 2)})
    for n, s in servers.items():
        f = Path(out, f"{n}.info")
        if n.startswith("p") or not f.exists(): continue
        v = {}
        for l in f.read_text().split("processes:")[0].splitlines():
            k, _, x = l.partition("=")
            if k in ("one_vcpu", "same_core", "two_cores"): v.setdefault(k, []).append(float(x))
        one = med(v["one_vcpu"]); res["smt"].setdefault(s["type"], []).append({"server": n, **{k: round(med(x) / one, 3) for k, x in v.items()}, "one": one})
    if cw:
        d = []
        for r in map(json.loads, Path(cw).read_text().splitlines()):
            for (n, t), rows in first_web.items():      # CPU only; the generator fault does not touch it
                if n == r["server"]:
                    for x in rows:
                        if x["start"] - 1 <= r["minute"] and r["minute"] + 60 <= x["start"] + x["seconds"] + 1: d.append({"type": t, "server": r["server"], "target": x["target_cpu"], "guest": x["server"]["cpu"], "cloudwatch": round(r["cpu"], 2)})
        res["cloudwatch"] = d
    res["generator_fix"] = [{"server": n, "type": t, "target": x["target_cpu"], "lag_p99": [round(v["lag_p99_ms"], 2) for v in (x, y)], "p99": [round(v["p99_ms"], 2) for v in (x, y)]}
        for (n, t), rows in first_web.items() for x in rows for y in data.get(t, {}).get("web", {}).get(n, []) if y.get("again") and y["kind"] == "level" and y["target_cpu"] == x["target_cpu"]]
    res["scale_out"] = scale_out(Path(launch).parent)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__": main(*sys.argv[1:])
