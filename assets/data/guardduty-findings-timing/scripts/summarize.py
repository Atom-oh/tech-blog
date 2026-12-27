#!/usr/bin/env python3
"""Match findings and alerts to the recorded actions. Usage: summarize.py <workdir> > summary.json
A finding counts for a round only when it names that round's resource (and, for uploaded files, that object).
created_s is when that version of the finding was made; new_finding is false when the round was merged into an earlier finding."""
import json, statistics as st, sys
from datetime import datetime
from pathlib import Path

LIMIT = 180 * 60
rows = lambda w, n: [json.loads(l) for l in (Path(w) / f"{n}.jsonl").read_text().splitlines()] if (Path(w) / f"{n}.jsonl").exists() else []
ts = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
TITLES = {"A1": "버킷의 퍼블릭 액세스 차단 끄기", "A2": "서버 액세스 로깅 끄기", "A3": "검사를 켠 버킷에 EICAR 업로드", "B1": "로깅을 켠 적 없는 버킷", "B2": "검사를 켜지 않은 버킷에 EICAR 업로드",
          "B3": "검사를 켜기 전에 올린 EICAR", "B4": "검사를 켠 버킷에 정상 파일 업로드", "C1": "새 역할이 객체 200개 읽기", "C2": "같은 역할이 200개 지우기", "C3": "Lambda가 시험용 C&C 도메인 조회", "C4": "Lambda가 내 위협 목록의 주소로 연결 시도"}


def lower(o):      # the API answers in PascalCase and EventBridge in camelCase
    if isinstance(o, dict): return {k[:1].lower() + k[1:]: lower(v) for k, v in o.items()}
    return [lower(x) for x in o] if isinstance(o, list) else o


def is_sample(f): return f.get("title", "").startswith("[SAMPLE]") or '"sample"' in json.dumps(f).replace("\\", "")


def names(f, a):
    """Does finding f (lower-cased keys) name the resource of action a?"""
    r = json.dumps(f.get("resource", {}))
    if is_sample(f): return False
    if a["id"] in ("C1", "C2"): return f'"{a["role"]}"' in r or f'"{a["resource"]}"' in r
    if f'"{a["resource"]}"' not in r: return False
    if a["id"] == "C3": return "dns" in f["type"].lower() or "C&C" in f["type"]
    if a["id"] == "C4": return f["type"].endswith("MaliciousIPCaller.Custom")
    return f'"{a["key"]}"' in json.dumps(f) if "key" in a else True


def summarize(w):
    actions, found = rows(w, "actions"), {}
    for x in rows(w, "findings"): f = lower(x["finding"]); found.setdefault((f["id"], f["updatedAt"]), f)      # every version of every finding: a repeated finding keeps its id
    alerts = [(x["queue"], x["sent_ms"] / 1000, x["event"]["detail"]) for x in rows(w, "alerts") if x["queue"] in ("all", "sev4")]
    scans = {}
    for x in rows(w, "alerts"):
        if x["queue"] == "scan": d = x["event"]["detail"]; scans.setdefault((d["s3ObjectDetails"]["bucketName"], d["s3ObjectDetails"]["objectKey"]), (x["sent_ms"] / 1000, d["scanStatus"], (d.get("scanResultDetails") or {}).get("scanResultStatus")))
    end, used, out = max(ts(p["at"]) for p in rows(w, "polls") if "n" in p), set(), {}
    for a in actions:
        if a["id"] == "S": continue
        t0 = ts(a["at"]); e = out.setdefault(a["id"], {"what": TITLES[a["id"]], "rounds": []}); r = {"round": a["round"], "action_utc": a["at"][:23] + "Z", "waited_min": round((end - t0) / 60), "findings": []}
        for (i, _), f in found.items():
            if not names(f, a) or ts(f["updatedAt"]) < t0 - 60 or i in {x["n"] for x in r["findings"]}: continue
            got = {q: min([m for k, m, d in alerts if k == q and d["id"] == i and names(d, a) and m > t0 - 60], default=None) for q in ("all", "sev4")}
            used.add(i); r["findings"].append({"n": i, "type": f["type"], "severity": f["severity"], "new_finding": f["createdAt"] == f["updatedAt"], "count": f.get("service", {}).get("count"), "created_s": round(ts(f["updatedAt"]) - t0, 1),
                                               "alert_s": got["all"] and round(got["all"] - t0, 1), "severity4_rule": got["sev4"] is not None, "within_limit": ts(f["updatedAt"]) - t0 <= LIMIT})
        k = (a["resource"], a.get("key"))
        if k in scans: r["scan"] = {"after_s": round(scans[k][0] - t0, 1), "status": scans[k][1], "result": scans[k][2]}
        e["rounds"].append(r)
    for e in out.values():
        hits = [min(r["findings"], key=lambda f: f["created_s"]) for r in e["rounds"] if any(f["within_limit"] for f in r["findings"])]
        e["caught"] = f'{len(hits)}/{len(e["rounds"])}'; e["new_findings"] = sum(h["new_finding"] for h in hits); on_time = [h for h in hits if h["alert_s"] is not None and h["alert_s"] <= LIMIT]; e["new_alerts"] = sum(h["new_finding"] for h in on_time); e["update_alerts"] = len(on_time) - e["new_alerts"]; e["waited_min_at_least"] = min(r["waited_min"] for r in e["rounds"])
        for k in ("created_s", "alert_s"):
            v = [h[k] for h in hits if h[k] is not None and (k == "created_s" or h["new_finding"])]      # update alerts follow a fixed schedule, so they are not averaged
            if v: e[k] = {"min": min(v), "median": round(st.median(v), 1), "max": max(v), "n": len(v)}
    s = []
    for n, a in enumerate((a for a in actions if a["id"] == "S"), 1):      # one row per request and finding version. "at" is logged after the API answers, so allow a few seconds before it
        for (i, up), f in found.items():
            if not is_sample(f) or not -10 <= ts(up) - ts(a["at"]) <= 60: continue
            used.add(i); m = [m for q, m, d in alerts if q == "all" and d["id"] == i and d.get("updatedAt") == up]
            s.append({"request": n, "type": f["type"], "severity": f["severity"], "title": f["title"], "count": f.get("service", {}).get("count"), "new_finding": f["createdAt"] == up, "alert_after_finding_s": round(min(m) - ts(up), 1) if m else None})
    other = [{"type": f["type"], "severity": f["severity"]} for i, f in {i: f for (i, _), f in found.items()}.items() if i not in used]
    order = {i: f"F{n}" for n, i in enumerate(dict.fromkeys(i for i, _ in found), 1)}      # publish a short name instead of the finding ID
    for e in out.values():
        for r in e["rounds"]:
            for f in r["findings"]: f["finding"] = order[f.pop("n")]
    errs = sum("error" in p for p in rows(w, "polls"))
    return {"region": "us-east-2", "observed_until_utc": datetime.utcfromtimestamp(end).isoformat(timespec="seconds") + "Z", "limit_min": LIMIT // 60, "actions": dict(sorted(out.items())), "samples": s, "other_findings": other, "polls": len(rows(w, "polls")), "poll_errors": errs}


if __name__ == "__main__": print(json.dumps(summarize(sys.argv[1]), ensure_ascii=False, indent=1))
