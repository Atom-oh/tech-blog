#!/usr/bin/env python3
"""Turn raw JSONL into summary.json. usage: summarize.py <env_dir>...
P95 is nearest-rank: with 30 samples it is the 29th smallest value."""
import collections, json, math, statistics, sys
from pathlib import Path


def rows(p):
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def stats(v):
    v = sorted(v)
    return {"n": len(v), "median": round(statistics.median(v), 2), "p95": round(v[math.ceil(.95 * len(v)) - 1], 2),
            "min": round(v[0], 2), "max": round(v[-1], 2)} if v else {"n": 0}


def adopted(lat, seen, start="t_api_done"):
    """Seconds (or ms) from `start` until each mode first reported the value of that repetition."""
    first = {}
    for r in seen:
        first.setdefault((r["mode"], r["level"]), r["mono"])
    out = {}
    for m in sorted({r["mode"] for r in seen}):
        hit = [first[(m, x["value"])] - x[start] for x in lat if (m, x["value"]) in first]
        out[m] = {"adopted": len(hit), "of": len(lat), **({"delay_s": stats(hit)} if hit else {})}
    return out


for d in map(Path, sys.argv[1:]):
    s, lat = {}, rows(d / "latency.jsonl")
    app, watch, ann = rows(d / "app.jsonl"), rows(d / "watch.jsonl"), rows(d / "annotate.jsonl")
    if lat:
        s["visible_delay_s"] = stats([r["delay_s"] for r in lat if r["delay_s"] is not None])
        s["missed"] = sum(r["delay_s"] is None for r in lat)
        s["over_60s"] = sum(r["delay_s"] > 60 for r in lat if r["delay_s"] is not None)
        s["patch_call_ms"] = stats([(r["t_api_done"] - r["t_request"]) * 1000 for r in lat])
        s["adoption_after_api"] = adopted(lat, app)
        s["watch_adoption_after_api"] = adopted(lat, watch)
        first = {(r["mode"], r["level"]): r["mono"] for r in reversed(app)}
        s["sighup_to_effective_ms"] = stats([(first[("startup", r["value"])] - r["t_sighup"]) * 1000 for r in lat if ("startup", r["value"]) in first])
        s["watch_minus_visible_ms"] = stats([(r["mono"] - x["t_visible"]) * 1000 for x in lat for r in watch if r["mode"] == "dir-data" and r["level"] == x["value"]])
    if ann:
        s["annotate_delay_s"] = stats([r["delay_s"] for r in ann])
    ev = collections.defaultdict(collections.Counter)
    for r in rows(d / "events.jsonl"):
        ev[r["watcher"]]["|".join(r["events"]) + (" " + ("..<timestamp>" if r["name"].startswith("..2") else r["name"]) if r["name"] else "")] += 1
    if ev: s["inotify_events"] = {k: dict(v) for k, v in ev.items()}
    rs = [r for r in rows(d / "restart.jsonl") if r["phase"] == "restarted"]
    if rs:
        s["container_restart"] = {w: {m: dict(collections.Counter(r["apps"][m]["level"] for r in rs if r["when"] == w)) for m in rs[0]["apps"]} for w in ("wait", "now")}
        s["container_restart_took_s"] = stats([r["mono"] - r["quit"] for r in rs])
    load = collections.defaultdict(list)
    for r in rows(d / "load.jsonl"): load[r["scenario"]].append(r)
    if load:
        s["load"] = {k: {"runs": len(v), "requests": sum(r["requests"] for r in v), "failed": sum(r["failed"] for r in v),
                         "failed_per_run": [r["failed"] for r in v], "runs_with_failures": sum(r["failed"] > 0 for r in v),
                         "errors": dict(collections.Counter(f["error"] for r in v for f in r["failures"])),
                         "first_new_after_s": [r["first_new_after_s"] for r in v], "last_old_after_s": [r["last_old_after_s"] for r in v]} for k, v in load.items()}
    (d / "summary.json").write_text(json.dumps(s, ensure_ascii=False, indent=1) + "\n")
    print(d, json.dumps(s, ensure_ascii=False, indent=1))
