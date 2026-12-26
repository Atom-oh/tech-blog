#!/usr/bin/env python3
"""Judge what each method saw against targets.tsv and write summary.json. Rules and verdict names follow plan.md.
Usage: summarize.py <results dir> > summary.json"""
import collections, datetime, importlib.util, json, pathlib, statistics, sys

HERE = pathlib.Path(__file__).parent; R = pathlib.Path(sys.argv[1])
s = importlib.util.spec_from_file_location("fp", HERE / "find-package.py"); fp = importlib.util.module_from_spec(s); s.loader.exec_module(fp)
T = {f[0]: dict(zip("id kind os package version how running present trap".split(), f)) for f in (l.split("\t") for l in (HERE.parent / "targets.tsv").read_text().splitlines()) if not f[0].startswith("#")}
CVE, UBU = fp.parse_range(">=2.3-46,<2.3-53.1"), fp.parse_range(">=2.3-46,<2.3-50ubuntu1.1")
inside = lambda v, r: all(fp.OPS[o](fp.deb_cmp(v, x)) for o, x in r)
RULES = {"name_contains": lambda n, v, k, os_: "anacron" in n, "one_range": lambda n, v, k, os_: n == "anacron" and k == "dpkg" and inside(v, CVE),
         "per_release": lambda n, v, k, os_: n == "anacron" and k == "dpkg" and inside(v, UBU if os_ == "ubuntu:26.10" else CVE)}
SCOPE = {"run-command": "server", "inventory": "server", "sbom-export": None, "syft": "image", "pods": "image", "pods-by-tag": "image"}


def judge(row, truth, rule):
    if not row.get("visible"): return "볼 수 없음"
    hit = any(RULES[rule](*p, row.get("os", "")) for p in row.get("packages") or [])
    return ("찾음" if hit else "놓침") if truth else ("잘못 찾음" if hit else "없음 맞음")


def spread(v): return {"n": len(v), "median": round(statistics.median(v), 1), "min": round(min(v), 1), "max": round(max(v), 1), "values": v}


runs = collections.defaultdict(list)
for f in sorted((R / "m").glob("*.jsonl")):
    for l in f.read_text().splitlines(): r = json.loads(l); runs[r["method"]].append(r)
for r in runs["pods"]: runs["pods-by-tag"].append({**r, "rows": {t: ({**x["tag_join"]} if "tag_join" in x else x) for t, x in r["rows"].items()}})
out = {"seconds": {}, "verdicts": {}, "counts": {}, "changed_between_repetitions": {}}
for m, rs in runs.items():
    out["seconds"][m] = spread([r["seconds"] for r in rs])
    if m == "sbom-export":
        for part in ("servers", "images"): out["seconds"][f"{m}-{part}"] = spread([r["rows"]["_parts"][part]["total_s"] for r in rs])
    if m == "finder":
        first = {t: x["verdict"] for t, x in rs[0]["rows"].items()}; out["finder"] = first; out["changed_between_repetitions"][m] = [t for t in first if len({r["rows"].get(t, {}).get("verdict") for r in rs}) > 1]; continue
    out["verdicts"][m] = {}
    for rule in RULES:
        v = {t: ("대상 아님" if SCOPE[m] and x["kind"] != SCOPE[m] else "대상 아님" if m.startswith("pods") and x["running"] != "yes" else judge(rs[0]["rows"].get(t, {}), x["present"] == "yes", rule)) for t, x in T.items()}
        out["verdicts"][m][rule] = v; out["counts"].setdefault(m, {})[rule] = dict(collections.Counter(v.values()))
        diff = [t for t in v if v[t] != "대상 아님" and len({judge(r["rows"].get(t, {}), T[t]["present"] == "yes", rule) for r in rs}) > 1]
        if diff: out["changed_between_repetitions"].setdefault(m, {})[rule] = {t: [judge(r["rows"].get(t, {}), T[t]["present"] == "yes", rule) for r in rs] for t in diff}      # "verdicts" and "counts" hold repetition 1
P = lambda x: datetime.datetime.fromisoformat(x.replace("Z", "+00:00"))
inst = {f"S{n}": next((l.split()[1] for l in (R / f"install-S{n}.txt").read_text().splitlines() if l.startswith("installed_at")), None) for n in range(1, 9)}
delay = {}; watch = [json.loads(l) for l in (R / "inventory-watch.jsonl").read_text().splitlines()]; exports = [json.loads(l) for l in (R / "sbom-watch.jsonl").read_text().splitlines()]
for t in ("S1", "S2", "S3", "S4", "S5", "S7"):
    w = next((x for x in watch if x["server"] == t and x["entries"]), None); e = next((x for x in exports if x.get("servers", {}).get(t)), None)
    delay[t] = {"installed": inst[t], "inventory_captured": w and w["capture"], "inventory_visible_min": w and round((P(w["seen"]) - P(inst[t])).total_seconds() / 60, 1),
                "sbom_last_request_without_it_min": max((round((P(x["start"]) - P(inst[t])).total_seconds() / 60, 1) for x in exports if x.get("servers", {}).get(t) == []), default=None), "sbom_first_request_with_it": e and e["start"]}
out["delay"] = delay      # the export that finally had it followed 6-inspector-scan.sh, not the scanner's own 3-hour timer
f = R / "image-coverage.jsonl"
if f.exists():
    c = [json.loads(l) for l in f.read_text().splitlines()]; out["image_scan"] = {x["target"]: {"reason": x["reason"], "seconds_after_push": x["scanned"] and round((P(x["scanned"]) - P(x["pushed"])).total_seconds())} for x in c}
print(json.dumps(out, ensure_ascii=False, indent=1))
