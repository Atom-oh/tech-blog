#!/usr/bin/env python3
"""Score the measurements against targets.tsv. Usage: summarize.py <measured_dir>   Reads the sanitized files, writes summary.json there."""
import csv, datetime, json, pathlib, statistics as st, sys

M = pathlib.Path(sys.argv[1]); T = {r["id"]: r for r in csv.DictReader(open(M.parent / "targets.tsv"), delimiter="\t")}
J = lambda n: [json.loads(l) for l in open(M / n)] if (M / n).exists() else []
span = lambda v: {"n": len(v), "median": round(st.median(v), 1), "min": round(min(v), 1), "max": round(max(v), 1)} if v else {"n": 0}
SESSION = {"S1": "nightly-report"}; S = {}


def verdict(t, rows, by_role):
    """One row that points only at this target = found. Role-only grouping merges targets that share a role."""
    hit = [r for r in rows if r["role"] == t["role"] and (by_role or t["kind"] != "Lambda" or r["name"] == t["name"])]
    if not hit: return "안 보임"
    if t["is_agent"] == "no": return "잘못 의심"
    active = [x for x in T.values() if x["role"] == t["role"] and x["invoked"] == "yes"]
    return "합쳐짐" if by_role and len(active) > 1 else "찾음"


rounds = sorted(M.glob("find-agents-round*.json"))
data = [json.loads(p.read_text())["rows"] for p in rounds]
if data:
    for key, by_role in (("cloudtrail", False), ("cloudtrail_role_only", True)):
        per = {i: [verdict(t, [r for r in d if r["calls"]], by_role) for d in data] for i, t in T.items()}
        S[key] = {"rounds": len(data), "verdicts": {i: v[0] for i, v in per.items()}, "changed_between_rounds": {i: v for i, v in per.items() if len(set(v)) > 1}}
    rows = {r["name"]: r for r in data[0]}
    S["creator"] = {i: {"planted": t["creator"], "tag_owner": rows[t["name"]]["owner"], "from_cloudtrail": rows[t["name"]]["creator"], "match": rows[t["name"]]["creator"] == t["creator"]} for i, t in T.items() if t["name"] in rows}
R = J("rounds.jsonl")
if R:
    S["event_history_delay_seconds"] = span([r["seconds"] for r in R if r["event"] == "seen"])
    S["not_seen_after_seconds"] = {i: [r["waited"] for r in R if r["event"] == "not seen" and r["id"] == i] for i in {r["id"] for r in R if r["event"] == "not seen"}}
G = J("registry.jsonl"); at = lambda e: datetime.datetime.fromisoformat(e["at"]); base = lambda s: s.rsplit("-", 1)[0]
if G:
    ev = lambda k: {base(g["source"]): g for g in reversed(G) if g["event"] == k and "source" in g}          # the first event of each source
    made, seen, dele, gone = ev("created"), ev("appeared"), ev("deleted"), ev("disappeared"); on = next(at(g) for g in G if g["event"] == "on requested")
    for l in J("lab.jsonl"):
        if l["event"] == "created" and l["id"] in ("A3", "M1"): made[T[l["id"]]["name"]] = l          # deployed by lab.py, so its own time is the right one
    tmp = [f"re_09_t{i}" for i in range(1, 6)]; rec = {base(g["source"]): g for g in G if g["event"] == "record"}
    S["registry"] = {"active_seconds": next(g["seconds"] for g in G if g["event"] == "active"),
        "found": {i: t["name"] in seen for i, t in T.items()}, "type": {i: seen[t["name"]]["type"] for i, t in T.items() if t["name"] in seen},
        "owner_in_record": {i: rec[t["name"]]["owner_in_record"] for i, t in T.items() if t["name"] in rec},
        "appear_seconds": span([(at(seen[n]) - at(made[n])).total_seconds() for n in tmp if n in seen]), "disappear_seconds": span([(at(gone[n]) - at(dele[n])).total_seconds() for n in tmp if n in gone]),
        "after_on_seconds": {i: round((at(seen[t["name"]]) - (at(made[t["name"]]) if t["when"] == "after" else on)).total_seconds(), 1) for i, t in T.items() if t["name"] in seen}}
C = J("contain.jsonl")
ended = [c for c in C if c["event"] == "ended"]
for kind in ("stop", "quarantine"):
    e = [c for c in ended if c["kind"] == kind]
    if not e: continue
    o = S[kind] = {"stream_last": span([c["stream_last"] for c in e]), "work_last": span([c["work_last"] for c in e]), "stream_end": sorted({str(c["stream_end"]) for c in e})}
    for phase in sorted({c["phase"] for c in C if c["kind"] == kind and c["event"] == "probe"}):
        for what in ("old session", "new session", "neighbour"):
            first, back, codes, fails = [], [], set(), 0
            for rep in sorted({c["rep"] for c in C if c["kind"] == kind}):
                p = [c for c in C if (c["kind"], c["rep"], c["event"], c.get("phase"), c.get("what")) == (kind, rep, "probe", phase, what)]
                if not p: continue
                want = (lambda r: r == "ok") if phase == "unquarantine" else (lambda r: r != "ok")
                f = next((c["t"] for c in p if want(c["result"])), None)
                if f is not None: first.append(f); back.append(sum(not want(c["result"]) for c in p if c["t"] > f))
                fails += sum(c["result"] != "ok" for c in p); codes |= {c["result"] for c in p if c["result"] != "ok"}
            o[f"{phase}/{what}"] = {"first_change": span(first), "flips_back_after": back, "not_ok": fails, "errors": sorted(codes)}
        q = [c for c in C if c["kind"] == kind and c["event"] == "status" and c["phase"] == phase]
        if q: o[f"{phase}/status"] = {s: span([c["t"] for c in q if c["status"] == s]) for s in dict.fromkeys(c["status"] for c in q)}
(M / "summary.json").write_text(json.dumps(S, ensure_ascii=False, indent=1) + "\n"); print(json.dumps(S, ensure_ascii=False, indent=1))
