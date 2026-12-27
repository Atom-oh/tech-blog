#!/usr/bin/env python3
"""Compare the reports. Usage: summarize.py <out folder> <key.tsv> [ledger.jsonl] > summary.json

Counts only. Whether a finding is right is a judgement and lives in judgements.tsv."""
import collections, csv, json, pathlib, re, sys


def report(run):
    found = [p for p in run.rglob("*ara-report.json") if not {".git", "box"} & set(p.relative_to(run).parts) and not p.is_symlink()]
    return (json.loads(found[0].read_text()), found[0]) if len(found) == 1 else (None, None)


def evidence(f, repo):
    """ok | no file named | file missing | lines missing | no lines (file only)"""
    e = f.get("evidence")
    if not isinstance(e, dict) or not e.get("file"): return "no file named"
    p = repo / e["file"]
    if not p.exists() or repo.resolve() not in [p.resolve(), *p.resolve().parents]: return "file missing"
    if not e.get("lines"): return "no lines"
    n = [int(x) for x in re.findall(r"\d+", str(e["lines"]))]
    return "ok" if p.is_file() and n and min(n) >= 1 and max(n) <= len(p.read_text(errors="replace").splitlines()) else "lines missing"


def load(out):
    runs = {}
    for d in sorted(p for p in out.iterdir() if p.is_dir()):
        r, path = report(d); row = {"exit": (d / "exit").read_text().strip() if (d / "exit").exists() else None}
        for k in ("started", "ended"): row[k] = (d / k).read_text().strip() if (d / k).exists() else None
        a = d / "analysis.json"
        if a.exists() and a.stat().st_size: row["agent_minutes"] = sum((json.loads(a.read_text()).get("repo_agent_minutes") or {}).values())
        if r:
            c, m = r.get("classification", {}), r.get("metadata", {}); fs = r.get("findings", [])
            row.update(grade=c.get("tier"), qualifier=c.get("sub_qualifier"), blockers=c.get("blocker_count"), safety=c.get("risk_safety_count"),
                       type=m.get("repo_type"), archetype=m.get("service_archetype"), scope=m.get("agent_scope"), questions=len({x["question_id"] for x in fs + r.get("evaluations", [])}),
                       severity=dict(collections.Counter(f["severity"] for f in fs)), findings={f["question_id"]: f["severity"] for f in fs},
                       evidence=dict(collections.Counter(evidence(f, path.parents[0] if (path.parents[0] / ".git").exists() else next(p for p in path.parents if (p / ".git").exists())) for f in fs)))
        runs[d.name] = row
    return runs


def label(r): return (r["grade"] or "") + (f" ({r['qualifier']})" if r["qualifier"] and r["qualifier"] not in (r["grade"] or "") else "")


def spread(rows):
    """How much repeated checks of the same folder differ."""
    sets = [set(r["findings"].items()) for r in rows]; ids = [set(r["findings"]) for r in rows]
    return {"runs": len(rows), "grades": sorted({label(r) for r in rows}), "in_every_run": len(set.intersection(*ids)), "in_any_run": len(set.union(*ids)),
            "same_severity_every_run": len(set.intersection(*sets)), "not_in_every_run": sorted(set.union(*ids) - set.intersection(*ids)), "severity_changed": sorted(q for q in set.intersection(*ids) if len({r["findings"][q] for r in rows}) > 1)}


def main(out, key, ledger=None):
    runs = load(pathlib.Path(out)); ok = {k: v for k, v in runs.items() if v.get("grade")}; groups = collections.defaultdict(list)
    for k, v in ok.items(): groups[k.rsplit("-", 1)[0]].append(v)
    base = groups.get("base", []); result = {"runs": runs, "spread": {k: spread(v) for k, v in groups.items() if len(v) > 1}, "variants": {}}
    for row in csv.DictReader(open(key), delimiter="\t"):
        rs = groups.get(row["variant"])
        if not rs or not base: continue
        seen, want = set().union(*(b["findings"] for b in base)), set(filter(None, row["target"].split(","))); worst = {q: {b["findings"].get(q) for b in base} for q in seen}
        new = [sorted(set(r["findings"]) - seen) for r in rs]; moved = [sorted(q for q, s in r["findings"].items() if q in seen and s not in worst[q]) for r in rs]
        result["variants"][row["variant"]] = {"target": sorted(want), "target_found": [sorted(want & (set(n) | set(m))) for n, m in zip(new, moved)], "new_findings": new, "severity_moved": moved,
                                              "grade": [label(r) for r in rs], "grade_differs_from_every_base": [label(r) not in {label(b) for b in base} for r in rs], "safety": [r["safety"] for r in rs], "base_safety": [b["safety"] for b in base]}
    if ledger: result["ledger"] = [json.loads(l) for l in open(ledger)]
    return result


if __name__ == "__main__": print(json.dumps(main(*sys.argv[1:]), ensure_ascii=False, indent=1))
