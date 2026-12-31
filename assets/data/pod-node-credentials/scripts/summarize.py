#!/usr/bin/env python3
"""원자료(JSONL)를 본문과 그림이 쓰는 숫자로 줄인다. 사용법: summarize.py <measured 폴더> > summary.json"""
import collections, datetime, gzip, json, statistics as st, sys
from pathlib import Path

D = Path(sys.argv[1])


def rows(name):
    p, z = D / f"{name}.jsonl", D / f"{name}.jsonl.gz"
    if z.exists(): return [json.loads(l) for l in gzip.open(z, "rt")]
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []


def ts(s): return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
def spread(v): return {"n": len(v), "median": round(st.median(v), 2), "min": round(min(v), 2), "max": round(max(v), 2)} if v else {"n": 0}


def table(name, *keys):
    c = collections.defaultdict(collections.Counter)
    for r in rows(name): c[" ".join(str(r[k]) for k in keys if k in r)][r.get("s3") or r.get("result")] += 1
    return {k: dict(v) for k, v in sorted(c.items())}


out = {"matrix": table("matrix", "tokens", "hop", "app"), "policy": table("policy", "policy", "app")}

# 정책을 걸고 푸는 데 걸린 시간: 명령을 시작한 때부터 파드가 달라진 때까지
flips, f = {}, rows("flips")
for p in sorted({r["policy"] for r in f}):
    acts, seen = [r for r in f if r["policy"] == p and "verb" in r], [r for r in f if r["policy"] == p and "at" in r]
    for verb, want in (("apply", False), ("delete", True)):
        lag = [next((s["at"] - a["begun"] for s in seen if s["at"] > a["begun"] and s["reach"] is want), None) for a in acts if a["verb"] == verb]
        flips[f"{p} {verb}"] = {**spread([x for x in lag if x is not None]), "missing": lag.count(None)}
out["flips"] = flips

g = collections.defaultdict(list)
for r in rows("gap"): g[f"{r['policy']} {r['case']}"].append(r)
out["gap"] = {k: {"pods": len(v), "reached": sum(r["ok"] > 0 for r in v), "last_reach": spread([r["last"] for r in v if r["ok"]])} for k, v in g.items()}

acts, end = rows("leaked-actions"), {}
if acts:
    a = ts(acts[0]["done"]) + 2
    for r in rows("leaked"):
        if "kind" in r and r["api"] == "s3": end.setdefault(r["kind"] + (" after" if ts(r["t"]) > a else " before" if ts(r["t"]) < ts(acts[0]["begun"]) else " during"), collections.Counter())[r["r"]] += 1
out["leaked"] = {k: dict(v) for k, v in end.items()}

# 세션 끊기. 0은 명령을 시작한 때, 호출이 끝난 시각으로 센다.
# old는 처음 받아 둔 자격 증명을 연결을 유지한 채, new는 메타데이터가 주는 것을 매번 새로 연결해서 쓴다
def cuts(name):
    acts, calls, runs, curve = rows(f"{name}-actions"), collections.defaultdict(list), [], collections.defaultdict(lambda: [0, 0])
    for r in rows(name):
        if "kind" in r: calls[(r["node"], f"{r['kind']} {r['api']}")].append((ts(r["t"]), r["r"] != "ok"))
    for i, a in enumerate(acts):
        t0 = ts(a["begun"]); stop = ts(acts[i + 1]["begun"]) if i + 1 < len(acts) else t0 + (t0 - ts(acts[i - 1]["begun"]))
        for (node, what), v in sorted(calls.items()):
            mine = [(t - t0, denied == (a["do"] == "attach")) for t, denied in v if t0 <= t < stop]   # 둘째 값: 명령이 반영된 결과인가
            if not mine: continue
            for t, x in mine: c = curve[(a["do"], what, int(t // 10) * 10)]; c[0] += x; c[1] += 1
            late = max((t for t, x in mine if not x), default=0)
            runs.append({"run": a["run"], "do": a["do"], "node": node, "what": what, "first": min((t for t, x in mine if x), default=None), "last_other": late, "settled": stop - t0 - late > 15})
    g = collections.defaultdict(list)
    for r in runs: g[f"{r['do']} {r['what']}"].append(r)
    return {k: {"n": len(v), "unsettled": sum(not r["settled"] for r in v), "first": spread([r["first"] for r in v if r["first"] is not None]), "last_other": spread([r["last_other"] for r in v])} for k, v in g.items()}, \
        [{k: round(x, 2) if isinstance(x, float) else x for k, x in r.items()} for r in runs], \
        {f"{d} {w}": [[b, round(x / n, 3)] for (d2, w2, b), (x, n) in sorted(curve.items()) if (d2, w2) == (d, w)] for d, w in sorted({k[:2] for k in curve})}


out["cut"], out["cut_runs"], out["cut_curve"] = cuts("cut")
out["cut_60s"] = cuts("cut-60s")[0]

# 정상 노드의 피해와 회복. 0은 정책을 붙인 때, 단위는 분
ia = rows("impact-actions")
if ia:
    t0 = ts(ia[0]["begun"]); m = lambda t: round((ts(t) - t0) / 60, 1)
    out["impact_actions"] = [{"do": r["do"], "min": m(r["begun"])} for r in ia]
    # 정책을 떼지 않고 본 꼬리: 옛 자격 증명으로 부른 것만, 30초 묶음
    q = collections.defaultdict(lambda: [0, 0]); last = collections.defaultdict(float)
    starts = collections.defaultdict(list)
    for r in rows("tail"):
        if r.get("event") == "start": starts[r["node"]].append(ts(r["t"]))
    for r in rows("tail"):   # 관찰 파드가 다시 시작한 뒤에는 새 자격 증명을 들고 있으므로 뺀다
        if "kind" not in r or ts(r["t"]) >= min([x for x in starts[r["node"]] if x > t0], default=9e99) or ts(r["t"]) < t0 or (r["kind"] == "new" and (not r.get("issued") or ts(r["issued"]) >= ts(ia[0]["cutoff"]))): continue
        x = ts(r["t"]) - t0; k = f"{r['node']} {r['kind']} {r['api']}"; b = q[(k, int(x // 30) * 30)]; b[0] += r["r"] != "ok"; b[1] += 1
        if r["r"] == "ok": last[k] = max(last[k], round(x, 1))
    out["tail"] = {k: {"last_ok": last[k], "denied": [[b, round(x / n, 3)] for (kk, b), (x, n) in sorted(q.items()) if kk == k and b < 900]} for k in sorted({k for k, _ in q})}
    by = collections.defaultdict(list)
    for r in rows("impact"): by[(r["node"], r["arm"], r["kind"])].append((m(r["t"]), r["result"]))
    res = []
    for (n, arm, kind), v in sorted(by.items()):
        good = lambda x: x in ("ok", "True") or (kind == "fill" and int(x.split("/")[0]) >= min(11, int(x.split("/")[1])))   # 재부팅한 노드는 끝난 파드가 목록에 남는다
        skipped = sum(x == "pending" for _, x in v); v = [(t, x) for t, x in v if x != "pending"]   # 파드 수 한도(OutOfpods)로 뜨지 못한 것은 판정하지 않는다
        bad = [t for t, x in v if t > 0 and not good(x)]
        res.append({"node": n, "arm": arm, "kind": kind, "before": [x for t, x in v if t <= 0], "n_after": sum(t > 0 for t, _ in v), "not_judged": skipped, "bad": len(bad), "first_bad": min(bad, default=None), "last_bad": max(bad, default=None),
                    "ok_from": min((t for t, x in v if t > max(bad, default=0) and good(x)), default=None), "what": dict(collections.Counter(x for t, x in v if t > 0))})
    out["impact"] = res
    lg = collections.defaultdict(list)
    for r in rows("long"):
        if "kind" in r and r["api"] == "s3": lg[(r["node"], r["kind"])].append(r)
    out["long"] = []
    for (n, kind), v in sorted(lg.items()):
        v.sort(key=lambda r: r["t"]); bad = [m(r["t"]) for r in v if ts(r["t"]) > t0 and r["r"] != "ok"]
        issued = sorted({(r["issued"], r["expires"]) for r in v if r.get("issued")})
        out["long"].append({"node": n, "kind": kind, "first_bad": min(bad, default=None), "last_bad": max(bad, default=None), "ok_from": min((m(r["t"]) for r in v if r["r"] == "ok" and m(r["t"]) > max(bad, default=0)), default=None),
                            "end": m(v[-1]["t"]), "last": v[-1]["r"], "issued": [{"issued": m(a), "expires": m(b)} for a, b in issued]})
# 정책을 12분 유지한 회차(cut-long)와 회복 관찰의 처음 12분을 합친 꼬리. 끊기 전에 발급된 자격 증명으로 부른 호출만, 30초 묶음
def held():
    span, first = 720, []
    for r in rows("cut-long-actions"):
        if r["do"] == "attach": first.append((ts(r["begun"]), ts(r["cutoff"]), "cut-long"))
    if ia: first.append((ts(ia[0]["begun"]), ts(ia[0]["cutoff"]), "tail"))
    b, last = collections.defaultdict(lambda: [0, 0]), collections.defaultdict(list)
    by_client = collections.defaultdict(list)
    for t0, cutoff, name in first:
        ok, per = {}, {}
        for r in rows(name):
            if "kind" not in r or not 0 <= ts(r["t"]) - t0 < span or (r["kind"] == "new" and (not r.get("issued") or ts(r["issued"]) >= cutoff)): continue
            x = ts(r["t"]) - t0; c = b[(r["api"], int(x // 30) * 30)]; c[0] += r["r"] != "ok"; c[1] += 1
            key = (r["api"], r["node"]); ok[key] = max(ok.get(key, 0), x if r["r"] == "ok" else 0)
            key = (r["api"], r["kind"], r["node"]); per[key] = max(per.get(key, 0), x if r["r"] == "ok" else 0)
        for (api, _), x in ok.items(): last[api].append(round(x, 1))
        for (api, kind, _), x in per.items(): by_client[f"{api} {kind}"].append(round(x, 1))
    return {"runs": len(first), "span": span, "last_ok": {a: {**spread(v), "each": sorted(v)} for a, v in last.items()},
            "last_ok_by_client": {k: {**spread(v), "each": sorted(v)} for k, v in sorted(by_client.items())},
            "denied": {a: [[s, round(x / n, 4), n] for (a2, s), (x, n) in sorted(b.items()) if a2 == a] for a in sorted({k[0] for k in b})}}


out["held"] = held()
json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
