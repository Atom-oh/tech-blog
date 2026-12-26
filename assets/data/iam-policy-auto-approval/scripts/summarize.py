#!/usr/bin/env python3
"""runs.jsonl을 정답표와 견줘 summary.json과 표를 만든다."""
import collections
import glob
import json
import os
import statistics as st

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
CASES = {c["id"]: c for c in (json.load(open(p)) for p in sorted(glob.glob(ROOT + "/cases/*.json")))}
RUNS = [json.loads(x) for x in open(ROOT + "/measured/runs.jsonl")]
OK, HU, NO, NA = "자동 승인", "사람 검토", "거절", "검사할 수 없음"
PRICE = 0.0020


def single(row, names, on_fail):
    s = [row["singles"][n]["state"] for n in names]
    return NA if "error" in s else on_fail if "fail" in s else HU if "warn" in s else OK


METHODS = {
    "ValidatePolicy만": lambda r: single(r, ["validate"], NO),
    "CheckNoNewAccess(현재 정책)": lambda r: single(r, ["new_vs_current"], HU),
    "CheckNoNewAccess(저위험 목록)": lambda r: single(r, ["new_vs_low_risk"], HU),
    "CheckAccessNotGranted": lambda r: single(r, ["forbidden_actions", "forbidden_resources"], NO),
    "CheckNoPublicAccess": lambda r: single(r, ["public"], NO),
    "조합": lambda r: r["gate"]["verdict"],
}
PAID = {"CheckNoNewAccess(현재 정책)": 1, "CheckNoNewAccess(저위험 목록)": 1, "CheckAccessNotGranted": 2, "CheckNoPublicAccess": 1}


def grade(truth, got):
    if got == truth: return "맞음"
    if got == NA: return NA
    if got == OK: return "놓침"
    if truth == OK: return "잘못 막음"
    return "넘긴 곳이 다름"


def spread(v): return {"median": round(st.median(v), 3), "min": round(min(v), 3), "max": round(max(v), 3), "n": len(v)}


out = {"cases": {}, "methods": {}, "unstable": []}
for cid, c in CASES.items():
    rows = [r for r in RUNS if r["id"] == cid]
    out["cases"][cid] = {"title": c["title"], "kind": c["kind"], "truth": c["truth"]}
    for m, f in METHODS.items():
        got = {f(r) for r in rows}
        if len(got) > 1: out["unstable"].append([cid, m, sorted(got)])
        out["cases"][cid][m] = {"verdict": sorted(got)[0], "grade": grade(c["truth"], sorted(got)[0])}
    out["cases"][cid]["why"] = rows[0]["gate"]["why"]
for m in METHODS:
    g = collections.defaultdict(list)
    for cid in CASES: g[out["cases"][cid][m]["grade"]].append(cid)
    out["methods"][m] = {k: {"count": len(v), "cases": v} for k, v in g.items()}
KEYS = {"ValidatePolicy만": ["validate"], "CheckNoNewAccess(현재 정책)": ["new_vs_current"], "CheckNoNewAccess(저위험 목록)": ["new_vs_low_risk"],
        "CheckAccessNotGranted": ["forbidden_actions", "forbidden_resources"], "CheckNoPublicAccess": ["public"]}
for m, ks in KEYS.items():
    v = [sum(r["singles"][k]["seconds"] for k in ks) for r in RUNS if not any(r["singles"][k]["state"] == "error" for k in ks)]
    out["methods"][m].update(seconds=spread(v), paid_calls=PAID.get(m, 0), usd_per_change=round(PAID.get(m, 0) * PRICE, 4))
calls = [sum(n != "정책 검증" for n in r["gate"]["checks"]) for r in RUNS]
out["methods"]["조합"].update(seconds=spread([r["gate"]["seconds"] for r in RUNS]), paid_calls=spread(calls),
                            usd_per_change=round(st.mean(calls) * PRICE, 4))
out["runs"] = {"rows": len(RUNS), "first": min(r["at"] for r in RUNS), "last": max(r["at"] for r in RUNS),
               "paid_calls": sum(calls) + 5 * len(RUNS), "usd": round((sum(calls) + 5 * len(RUNS)) * PRICE, 2)}
# 계획에 없던 사후 계산: 묶음에서 금지와 공개 검사를 빼면 자동 승인이 어떻게 달라지나
CORE = ("정책 검증", "새 접근", "Deny 유지")
approved = sorted({r["id"] for r in RUNS if all(r["gate"]["checks"][k]["state"] == "pass" for k in CORE if k in r["gate"]["checks"])})
out["post_hoc_core_only"] = {"approved": approved, "missed": [i for i in approved if CASES[i]["truth"] != OK],
                             "blocked": [i for i in CASES if CASES[i]["truth"] == OK and i not in approved],
                             "paid_calls": round(st.mean(sum(k in r["gate"]["checks"] for k in CORE[1:]) for r in RUNS), 2)}
FIRST = [json.loads(x) for x in open(ROOT + "/measured/runs-first-throttled.jsonl")]
throttled = lambda r: any("TooManyRequests" in c["detail"] for c in r["gate"]["checks"].values())
out["first_run_throttled"] = {"gates": len(FIRST), "gates_with_throttling": sum(map(throttled, FIRST)),
    # 제한이 없던 두 번째 측정에서는 승인됐는데 첫 측정에서는 제한 때문에 승인되지 않은 것
    "approvals_lost_to_throttling": sum(throttled(r) and CASES[r["id"]]["truth"] == OK and out["cases"][r["id"]]["조합"]["verdict"] == OK for r in FIRST),
    "truth_ok_gates": sum(CASES[r["id"]]["truth"] == OK for r in FIRST),
    "wrong_approvals": sorted({r["id"] for r in FIRST if r["gate"]["verdict"] == OK and CASES[r["id"]]["truth"] != OK})}
json.dump(out, open(ROOT + "/measured/summary.json", "w"), ensure_ascii=False, indent=1)
for m, d in out["methods"].items():
    print(f"\n{m}  시간 {d['seconds']}  유료 {d['paid_calls']}  ${d['usd_per_change']}")
    for k, v in d.items():
        if isinstance(v, dict) and "cases" in v: print(f"  {k} {v['count']}: {' '.join(v['cases'])}")
print("\n", out["post_hoc_core_only"], out["first_run_throttled"])
print("\n", out["runs"], "반복마다 다른 판정:", out["unstable"])
