#!/usr/bin/env python3
"""Recompute every number in the article from the raw files. usage: summarize.py <raw dir> > summary.json"""
import json, statistics, sys
from pathlib import Path

D = Path(sys.argv[1]); L = lambda p: [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
FIX = {"kernel": "6.1.193-244.422", "eks": "6.12.120-145.220"}


def stat(v):
    v = [x for x in v if x is not None]
    return {"n": len(v), "median": round(statistics.median(v), 2), "min": round(min(v), 2), "max": round(max(v), 2)} if v else None


def phases(f): return {p["phase"]: p for part in L(f) for p in part}
def verdict(p, k="check"): return json.loads(p["checks"][k]["out"])["verdict"]
def out(p, k): return p["checks"][k]["out"]
def lists_kernel(t):   # None: the saved output was cut at 60 lines, so a missing row proves nothing
    return True if any(" kernel-1:" in " " + l for l in t.splitlines()) else None if len(t.splitlines()) >= 60 else False


def ec2(kind):
    runs, probe = [], L(D / f"{kind}-probe.jsonl")
    for f in sorted(D.glob(f"{kind}-[0-9].jsonl")):
        ph, seg = phases(f), [s for s in probe if s["target"] == f.stem]
        t0 = ph["before"]["t"]; seg = [s for s in seg if s["last"] >= t0]
        end = ph["after_reboot" if kind == "ab" else "after_livepatch"]["t"]
        fails = sum(s["n"] for s in seg if s["r"][0] == "fail" and s["first"] < end); r = {"run": f.stem, "failed_requests": fails}
        for name in ("before", "after_upgrade", "after_reboot", "after_livepatch"):
            if name in ph:
                p = ph[name]; r[name] = {"running": out(p, "uname"), "installed": out(p, "installed").split(), "verdict": verdict(p), "verdict_other_cve": verdict(p, "check_other_cve"),
                    "dnf_update_nothing_to_do": "Nothing to do" in out(p, "update_dry_run"), "dnf_default_lists_kernel_advisory": lists_kernel(out(p, "updateinfo_default")),
                    "dnf_latest_lists_kernel_advisory": lists_kernel(out(p, "updateinfo_latest")), "needs_restarting_says_reboot": p["checks"]["needs_restarting"]["rc"] == 1,
                    "livepatch_loaded": [l for l in out(p, "kpatch").splitlines() if "[enabled]" in l], "tls_module_loaded": p["checks"]["tls_module"]["rc"] == 0, "boot_id": out(p, "boot_id")}
        if kind == "ab":
            old = [s for s in seg if s["r"][0] == "ok" and s["r"][2] == r["before"]["boot_id"]]; new = [s for s in seg if s["r"][0] == "ok" and s["r"][2] == r["after_reboot"]["boot_id"]]
            r["upgrade_s"] = ph["upgrade"]["seconds"]; r["reboot_to_fixed_response_s"] = round(new[0]["first"] - ph["reboot"]["t"], 1); r["outage_s"] = round(new[0]["first"] - old[-1]["last"], 1)
            r["total_s"] = round(r["upgrade_s"] + r["reboot_to_fixed_response_s"], 1); r["first_new_kernel"] = new[0]["r"][1]
        else: r["enable_and_apply_s"] = ph["livepatch"]["seconds"]; r["boot_ids_seen"] = len({s["r"][2] for s in seg if s["r"][0] == "ok"})
        runs.append(r)
    return {"runs": runs, **{k: stat([r[k] for r in runs]) for k in ("upgrade_s", "reboot_to_fixed_response_s", "total_s", "outage_s", "enable_and_apply_s") if k in runs[0]}}


def spans(times, rps):
    """Join failures less than 1 s apart; each request stands for 1/rps seconds."""
    o = []
    for t in sorted(times):
        if o and t - o[-1][1] < 1: o[-1][1] = t
        else: o.append([t, t])
    return [round(b - a + 1 / rps, 2) for a, b in o]


def eks(d):
    ev = {e["event"]: e["t"] for e in L(d / "events.jsonl")}; w, load, t0 = L(d / "watch.jsonl"), L(d / "load.jsonl"), ev["nodegroup_update"]
    total = next(l for l in load if l["kind"] == "total"); r = {"round": d.name, "image_update_s": round(ev["image_updated"] - ev["image_update"], 1), "seconds_from_update_request": {}}
    T = r["seconds_from_update_request"]; ok = [x for x in w if "nodes" in x]; old = lambda x: [n for n in x["nodes"] if FIX["eks"] not in n["kernel"]]; new = lambda x: [n for n in x["nodes"] if FIX["eks"] in n["kernel"]]
    T["first_fixed_node_ready"] = round(next(x["t"] for x in ok if any(n["ready"] == "True" for n in new(x))) - t0, 1)
    T["last_seen_old_node"] = round([x["t"] for x in ok if old(x)][-1] - t0, 1); T["update_finished"] = round(ev["nodegroup_updated"] - t0, 1)
    says = [x["t"] for x in w if x.get("nodegroup", {}).get("releaseVersion", "").endswith("20261220")]; T["api_shows_new_release"] = round(says[0] - t0, 1) if says else None
    r["max_nodes_at_once"] = max(len(x["nodes"]) for x in ok); r["old_nodes_while_api_shows_new_release"] = max([len(old(x)) for x in ok if says and x["t"] >= says[0]] or [0])
    for s in ("web", "single"):
        f = [l for l in load if l["kind"] == "fail" and l["service"] == s and l["t"] >= t0]; o = [l for l in load if l["kind"] == "ok" and l["service"] == s]; sp = spans([l["t"] for l in f], total["rps"])
        r[s] = {"requests": total["requests_per_service"], "failed": len(f), "failed_before_update": sum(l["kind"] == "fail" and l["service"] == s and l["t"] < t0 for l in load), "outages_s": sp, "outage_total_s": round(sum(sp), 2),
                "errors": sorted({l["error"] for l in f}), "last_answer_from_old_kernel_s": round(max(l["last"] for l in o if FIX["eks"] not in l["kernel"]) - t0, 1), "pods_that_answered": len({l["pod"] for l in o})}
    return r


if __name__ == "__main__":
    S = {k: ec2(k) for k in ("ab", "c1", "c2") if (D / f"{k}-probe.jsonl").exists() and (D / f"{k}-probe.jsonl").stat().st_size}
    R = [eks(d) for d in sorted(D.glob("eks-[0-9]")) if any(e["event"] == "nodegroup_updated" for e in L(d / "events.jsonl")) and (d / "load.jsonl").exists() and (d / "load.jsonl").stat().st_size]
    if R: S["eks"] = {"rounds": R, **{k: stat([r["seconds_from_update_request"][k] for r in R]) for k in R[0]["seconds_from_update_request"]}, "image_update_s": stat([r["image_update_s"] for r in R]),
                      **{f"{s}_{k}": stat([r[s][k] for r in R]) for s in ("web", "single") for k in ("failed", "outage_total_s", "last_answer_from_old_kernel_s")}}
    json.dump(S, sys.stdout, ensure_ascii=False, indent=1); print()
