#!/usr/bin/env python3
"""summarize.py <rounds dir> [label prefix]: public totals only. One row per rule set and KIND of lookup. Conditions, names and per-lookup verdicts stay in the
private folder: a list of what was missed under which setting would be a guide to getting past the detector."""
import collections, json, pathlib, sys

LEVELS = ["HIGH", "MEDIUM", "LOW"]; T = collections.OrderedDict(); D = pathlib.Path(sys.argv[1])


def count(t, r):
    t["sent"] += 1
    if not r["logged"]: t["not evaluated"] += 1; return            # answered from a cache in front of the resolver, or lost
    t["evaluated"] += 1
    a = r.get("firewall_rule_action"); g = r.get("group")
    if a == "BLOCK": t["blocked by " + ("our list rule" if g and g != "OTHER" else "another rule")] += 1
    if a == "ALERT": t["alert"] += 1; t["first caught at " + g.rsplit("_", 1)[-1]] += rules in ("TUNNEL", "DGA", "DICT")


for f in sorted(D.glob((sys.argv[2] if len(sys.argv) > 2 else "main-") + "*.joined.jsonl")):
    rules = f.name.split(".")[0].split("-")[1]           # main-<RULES>-<round>
    kinds = json.loads((D / f.name.replace(".joined.jsonl", ".groups.json")).read_text())
    for r in map(json.loads, open(f)):
        k = kinds[r["cell"]]; k = "shape" if k.startswith("shape-") else k      # lookalike shapes are one kind
        for t in [T.setdefault((rules, x), collections.Counter()) for x in ([k, "real-all"] if k.startswith("real-") else [k])]: count(t, r)

out = []
for (rules, kind), t in T.items():
    row = {"rules": rules, "kind": kind, **t}; n = 0
    for l in LEVELS: n += t["first caught at " + l]; row[f"alert rate {l}"] = round(n / t["evaluated"], 4) if t["evaluated"] and rules in ("TUNNEL", "DGA", "DICT") else None
    out.append({k: v for k, v in row.items() if v is not None and not (k.startswith('first') and not v)})
R = {(r["rules"], r["kind"]): r for r in out}
frac = lambda r: f'{r.get("blocked by our list rule", 0)}/{r["evaluated"]}'
res = {"rows": out}
if ("ORDER_ALERT", "list-known") in R: res["order"] = {"alert first": frac(R["ORDER_ALERT", "list-known"]), "block first": frac(R["ORDER_BLOCK", "list-known"])}
one, three = [{(json.loads(x)["name"], json.loads(x)["type"]): json.loads(x) for x in open(p)} if p.exists() else {} for p in (D / "main-TUNNEL_LOW-1.joined.jsonl", D / "main-TUNNEL-1.joined.jsonl")]
both = [k for k in one if k in three and one[k]["logged"] and three[k]["logged"]]
if both: hit = lambda r: r.get("firewall_rule_action") == "ALERT"; res["LOW alone vs HIGH+MEDIUM+LOW, same names"] = {"names": len(both), "same verdict": sum(hit(one[k]) == hit(three[k]) for k in both)}
print(json.dumps(res, indent=1, ensure_ascii=False))
