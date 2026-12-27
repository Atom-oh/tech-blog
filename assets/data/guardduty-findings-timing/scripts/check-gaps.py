#!/usr/bin/env python3
"""Read-only: what is GuardDuty watching in this Region, and which findings would reach an EventBridge target?

  check-gaps.py --region us-east-2 [--bucket NAME ...]
Needs guardduty:ListDetectors, GetDetector, ListFilters, GetFilter, ListMalwareProtectionPlans, GetMalwareProtectionPlan,
events:ListRules, ListTargetsByRule, TestEventPattern. Exit code: 0 no gap found, 10 gap found, 30 something could not be read."""
import argparse, json, sys

# Severity bands: the edges and one value between, with one real finding type for each. TestEventPattern only evaluates the pattern; no event is sent.
BANDS = [("Low", (1, 2, 3.9), "Policy:S3/BucketBlockPublicAccessDisabled"), ("Medium", (4, 5, 6.9), "Recon:IAMUser/TorIPCaller"), ("High", (7, 8, 8.9), "Object:S3/MaliciousFile"), ("Critical", (9, 9.5, 10), "AttackSequence:S3/CompromisedData")]
KNOWN = {"CLOUD_TRAIL": "CloudTrail 관리 이벤트", "DNS_LOGS": "DNS 로그(EC2)", "FLOW_LOGS": "VPC 흐름 로그(EC2)", "S3_DATA_EVENTS": "S3 보호", "EKS_AUDIT_LOGS": "EKS 감사 로그", "EBS_MALWARE_PROTECTION": "EC2 악성 코드 검사",
         "RDS_LOGIN_EVENTS": "RDS 로그인", "LAMBDA_NETWORK_LOGS": "Lambda 네트워크", "RUNTIME_MONITORING": "런타임 모니터링", "AI_PROTECTION": "AI 보호"}


def pages(call, key, **kw):
    while True:
        r = call(**kw); yield from r.get(key, [])
        if not r.get("NextToken"): return
        kw["NextToken"] = r["NextToken"]


def narrow(pattern):
    """Does the rule filter on anything except severity? BANDS tries one finding type per band, so such a rule cannot be counted as covering the band."""
    p = json.loads(pattern); return bool(set(p) - {"source", "detail-type", "account", "region", "detail"} or set(p.get("detail", {})) - {"severity"})


def alert_rules(ev, region, account):
    """Enabled rules on the default bus that have a target: name, bands let through in full, bands let through in part, whether other conditions apply."""
    def hit(pattern, sev, typ):
        e = {"version": "0", "id": "0", "detail-type": "GuardDuty Finding", "source": "aws.guardduty", "account": account, "time": "2026-01-01T00:00:00Z", "region": region, "resources": [],
             "detail": {"schemaVersion": "2.0", "accountId": account, "region": region, "id": "test", "type": typ, "severity": sev, "service": {"archived": False, "count": 1}}}
        return ev.test_event_pattern(EventPattern=pattern, Event=json.dumps(e))["Result"]
    for r in pages(ev.list_rules, "Rules"):
        p = r.get("EventPattern", "")
        if r.get("State") == "DISABLED" or "guardduty" not in p.lower() or "GuardDuty Finding" not in json.loads(p).get("detail-type", ["GuardDuty Finding"]): continue
        hits = {n: [hit(p, s, typ) for s in sevs] for n, sevs, typ in BANDS}; full = [n for n, h in hits.items() if all(h)]; some = [n for n, h in hits.items() if any(h) and not all(h)]; part = narrow(p)
        if (full or some or part) and ev.list_targets_by_rule(Rule=r["Name"])["Targets"]: yield r["Name"], full, some, part


def check(gd, ev, region, account, buckets, say=print):
    gap = unknown = False
    def line(state, name, note=""):
        nonlocal gap, unknown; gap |= state in ("빈틈", "꺼짐"); unknown |= state == "확인 불가"; say(f"{state:<6} {name}{'  ' + note if note else ''}")
    def read(name, f):
        try: return f()
        except Exception as e: line("확인 불가", name, getattr(e, "response", {}).get("Error", {}).get("Code", type(e).__name__)); return None
    ids = read("detector", lambda: gd.list_detectors()["DetectorIds"])
    d = read("detector 설정", lambda: gd.get_detector(DetectorId=ids[0])) if ids else None
    if ids == [] or d and d["Status"] != "ENABLED": line("빈틈", "detector", f"{region}에서 GuardDuty가 꺼져 있음")
    elif d:
        line("켜짐", "detector", f"이미 나온 탐지의 갱신 알림 주기 {d['FindingPublishingFrequency']}")
        for f in d.get("Features", []):
            if f["Name"] in KNOWN: line("켜짐" if f["Status"] == "ENABLED" else "꺼짐", KNOWN[f["Name"]])
        names = read("억제 규칙", lambda: list(pages(gd.list_filters, "FilterNames", DetectorId=ids[0])))
        arch = read("억제 규칙", lambda: [n for n in names if gd.get_filter(DetectorId=ids[0], FilterName=n)["Action"] == "ARCHIVE"]) if names else []
        if arch: line("참고", f"억제 규칙 {len(arch)}개", "일치하는 탐지는 알림이 나가지 않음")
    plans = read("S3 악성 코드 검사", lambda: {p["ProtectedResource"]["S3Bucket"]["BucketName"]: p for x in pages(gd.list_malware_protection_plans, "MalwareProtectionPlans") for p in [gd.get_malware_protection_plan(MalwareProtectionPlanId=x["MalwareProtectionPlanId"])]})
    if plans is not None:
        say(f"{'참고':<6} S3 악성 코드 검사를 켠 버킷 {len(plans)}개")
        for b in buckets:
            p = plans.get(b); pre = p and p["ProtectedResource"]["S3Bucket"].get("ObjectPrefixes")
            line("켜짐" if p and p["Status"] == "ACTIVE" else "빈틈", f"버킷 {b}", (f"접두사 {', '.join(pre)}만 검사" if pre else "") if p and p["Status"] == "ACTIVE" else (p or {}).get("Status", "올라오는 파일을 검사하지 않음"))
    rules = read("알림 규칙", lambda: list(alert_rules(ev, region, account)))
    if rules is not None:
        for n, full, some, part in rules: line("참고" if part or not full else "켜짐", f"알림 규칙 {n}", "심각도 말고 다른 조건도 있어 일부 탐지만 받음. 세지 않음" if part else ", ".join(full + [f"{x} 일부만(세지 않음)" for x in some]))
        miss = [n for n, _, _ in BANDS if not any(n in full and not part for _, full, _, part in rules)]
        if miss: line("빈틈", "알림", f"{', '.join(miss)} 등급의 모든 탐지를 받는 EventBridge 규칙이 없음")
    return 30 if unknown else 10 if gap else 0


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("--region", required=True); a.add_argument("--bucket", nargs="*", default=[]); o = a.parse_args()
    import boto3
    acct = boto3.client("sts", region_name=o.region).get_caller_identity()["Account"]
    sys.exit(check(boto3.client("guardduty", region_name=o.region), boto3.client("events", region_name=o.region), o.region, acct, o.bucket))
