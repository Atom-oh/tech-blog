#!/usr/bin/env python3
"""정책 변경 하나를 IAM Access Analyzer로 검사해 자동 승인 / 사람 검토 / 거절로 나눈다.

    python3 check_policy.py --type identity --current current.json --proposed proposed.json --org org

종료 코드: 0 자동 승인, 10 사람 검토, 20 거절. 그 밖의 값도 승인이 아니다.
정책은 API에 문서로만 보낸다. 역할이나 버킷을 읽거나 바꾸지 않는다.

필요한 검사가 모두 통과라고 답해야 승인한다. 오류, 시간 초과, 모르는 답은 사람에게 넘긴다.
"""
import argparse
import json
import os
import sys
import threading
import time

import boto3
from botocore.config import Config

APPROVE, REVIEW, REJECT = "자동 승인", "사람 검토", "거절"
VERSION = "2012-10-17"
EXIT = {APPROVE: 0, REVIEW: 10, REJECT: 20}
RESOURCE_TYPE = {"bucket": "AWS::S3::Bucket", "trust": "AWS::IAM::AssumeRolePolicyDocument"}


def client(region=None, endpoint=None, read_timeout=5):
    # 호출 제한에 걸리면 간격을 늘려 다시 부른다. 전체 시간은 run()의 마감이 끊는다.
    return boto3.client("accessanalyzer", region_name=region, endpoint_url=endpoint, config=Config(
        connect_timeout=2, read_timeout=read_timeout, retries={"total_max_attempts": 5, "mode": "standard"}))


def parse(text):
    """같은 키가 두 번 나오면 읽는 쪽마다 뜻이 달라질 수 있어 받지 않는다."""
    def unique(pairs):
        d = dict(pairs)
        if len(d) != len(pairs):
            raise ValueError("같은 키가 두 번 나옵니다")
        return d
    doc = json.loads(text, object_pairs_hook=unique)
    if not isinstance(doc, dict) or not doc.get("Statement"):
        raise ValueError("Statement가 없습니다")
    return doc


def listed(doc):
    s = doc["Statement"]
    return s if isinstance(s, list) else [s]


def document(statements):
    return json.dumps({"Version": VERSION, "Statement": statements})


def policy_type(kind):
    return "IDENTITY_POLICY" if kind == "identity" else "RESOURCE_POLICY"


# ---- 검사 하나씩. 답은 (상태, 설명). 상태: pass, fail, warn, error

def answer(r):
    result = r.get("result")
    if result not in ("PASS", "FAIL"):
        return "error", f"알 수 없는 답: {result!r}"
    reasons = "; ".join(x.get("description", "") for x in r.get("reasons") or [])
    return result.lower(), reasons


def validate(c, kind, proposed):
    """문법과 모범 사례 검사. 무료."""
    args = {"policyDocument": proposed, "policyType": policy_type(kind)}
    if kind in RESOURCE_TYPE:
        args["validatePolicyResourceType"] = RESOURCE_TYPE[kind]
    found, token = [], None
    while True:
        r = c.validate_policy(**args, **({"nextToken": token} if token else {}))
        found += [(f["findingType"], f["issueCode"]) for f in r["findings"]]
        token = r.get("nextToken")
        if not token:
            break
    kinds = {t for t, _ in found}
    unknown = kinds - {"ERROR", "SECURITY_WARNING", "WARNING", "SUGGESTION"}
    state = "fail" if "ERROR" in kinds else "error" if unknown else "warn" if "SECURITY_WARNING" in kinds else "pass"
    return state, ", ".join(f"{t}:{i}" for t, i in found)


def no_new_access(c, kind, existing, proposed):
    return answer(c.check_no_new_access(
        existingPolicyDocument=existing, newPolicyDocument=proposed, policyType=policy_type(kind)))


def denies_kept(c, kind, current, proposed):
    """'모두 허용'에 Deny만 얹은 두 문서를 견준다. 새 접근이 생기면 Deny가 줄어든 것이다."""
    everything = {"Effect": "Allow", "Action": "sts:*" if kind == "trust" else "*"}
    if kind != "identity":
        everything["Principal"] = "*"
    if kind != "trust":
        everything["Resource"] = "*"
    def only_denies(doc):
        return document([everything] + [s for s in listed(doc) if s.get("Effect") == "Deny"])
    state, detail = no_new_access(c, kind, only_denies(current), only_denies(proposed))
    return state, "막던 범위가 줄어듭니다" if state == "fail" else detail      # 문장 번호는 비교용 문서의 것이라 뺀다


def not_granted(c, kind, proposed, access):
    return answer(c.check_access_not_granted(
        policyDocument=proposed, policyType=policy_type(kind), access=[access]))


def not_public(c, kind, proposed):
    return answer(c.check_no_public_access(policyDocument=proposed, resourceType=RESOURCE_TYPE[kind]))


def principal_scope(doc):
    """조직이나 계정 조건(aws:PrincipalOrg*, aws:PrincipalAccount)이 걸린 문장들."""
    def scoped(s):      # 모양이 깨져 읽을 수 없는 문장도 센다. 문법 검사가 거절하지 않으면 사람이 본다.
        condition = s.get("Condition", {}) if isinstance(s, dict) else None
        if not isinstance(condition, dict) or not all(isinstance(keys, dict) for keys in condition.values()):
            return True
        return any(key.lower().startswith(("aws:principalorg", "aws:principalaccount")) for keys in condition.values() for key in keys)
    return sorted(json.dumps(s, sort_keys=True) for s in listed(doc) if scoped(s))


# ---- 묶어서 판정

def plan(c, kind, current, proposed_text, low_risk, forbidden):
    """이 변경에 필요한 검사 목록. current는 새로 만드는 정책이면 None."""
    proposed = parse(proposed_text)
    allowed = document((listed(current) if current else []) + listed(low_risk))
    checks = {
        "정책 검증": lambda: validate(c, kind, proposed_text),
        "새 접근": lambda: no_new_access(c, kind, allowed, proposed_text),
    }
    if current and any(s.get("Effect") == "Deny" for s in listed(current)):
        checks["Deny 유지"] = lambda: denies_kept(c, kind, current, proposed)
    if kind != "trust":       # 신뢰 정책에는 Resource가 없어 이 검사가 뜻을 갖지 못한다
        checks["금지 동작"] = lambda: not_granted(c, kind, proposed_text, {"actions": forbidden["actions"]})
        checks["중요 리소스"] = lambda: not_granted(c, kind, proposed_text, {"resources": forbidden["resources"]})
    if kind in RESOURCE_TYPE:
        checks["공개 접근"] = lambda: not_public(c, kind, proposed_text)
    return checks


def run(checks, deadline=15):
    """모든 검사를 동시에 부르고, 마감까지 답이 없으면 오류로 적는다."""
    out = {}
    def one(name, fn):
        started = time.monotonic()
        try:
            state, detail = fn()
        except Exception as e:                        # 어떤 실패도 통과가 되면 안 된다
            state, detail = "error", f"{type(e).__name__}: {e}"
        out[name] = {"state": state, "detail": detail, "seconds": round(time.monotonic() - started, 3)}
    threads = [threading.Thread(target=one, args=item, daemon=True) for item in checks.items()]
    end = time.monotonic() + deadline
    for t in threads:
        t.start()
    for t in threads:
        t.join(max(0, end - time.monotonic()))
    done = dict(out)
    return {n: done.get(n, {"state": "error", "detail": f"{deadline}초 안에 답이 없음", "seconds": deadline}) for n in checks}


def decide(results):
    states = {n: r["state"] for n, r in results.items()}
    if states.get("정책 검증") == "fail":
        return REJECT, "문법 오류가 있어 돌려보냅니다"
    blocked = [n for n in ("금지 동작", "중요 리소스", "공개 접근") if states.get(n) == "fail"]
    if blocked and states.get("새 접근") == "fail":
        return REJECT, "새로 더한 권한이 있고 금지 규칙에 걸립니다: " + ", ".join(blocked)
    if "정책 검증" in states and "새 접근" in states and all(s == "pass" for s in states.values()):
        return APPROVE, "필요한 검사를 모두 통과했습니다"
    return REVIEW, "통과하지 못한 검사: " + (", ".join(n for n, s in states.items() if s != "pass") or "검사가 빠짐")


def evaluate(c, kind, current_text, proposed_text, org, deadline=15):
    try:
        parse(proposed_text)
    except ValueError as e:
        return REJECT, f"읽을 수 없는 정책이라 돌려보냅니다: {e}", {}
    try:
        current = parse(current_text) if current_text is not None else None
        # 옛 Version은 ${...}를 글자 그대로 읽는다. 섞어 견주면 뜻이 달라지므로 사람에게 넘긴다.
        if any(d.get("Version") != VERSION for d in (parse(proposed_text), current) if d):
            return REVIEW, f"Version이 {VERSION}이 아니라 견주지 않았습니다", {}
        def load(name):
            with open(os.path.join(org, name), encoding="utf-8") as f:
                return f.read()
        low_risk = parse(load(f"{kind}-low-risk.json"))
        forbidden = json.loads(load("forbidden.json"))
        if not forbidden["actions"] or not forbidden["resources"]:
            raise ValueError("금지 목록이 비었습니다")
        moved = principal_scope(parse(proposed_text)) != (principal_scope(current) if current else [])
        results = run(plan(c, kind, current, proposed_text, low_risk, forbidden), deadline)
        if moved:         # API는 이 조건의 값이 바뀐 것을 견주지 못한다. 다른 조직으로 바꿔도 통과할 수 있어 사람이 본다.
            results["조직·계정 조건"] = {"state": "fail", "detail": "조직이나 계정 조건이 걸린 문장이 바뀌었습니다", "seconds": 0}
    except Exception as e:
        return REVIEW, f"검사를 시작하지 못했습니다: {type(e).__name__}: {e}", {}
    return (*decide(results), results)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--type", required=True, choices=["identity", "bucket", "trust"])
    ap.add_argument("--proposed", required=True)
    ap.add_argument("--current", help="지금 붙어 있는 정책. 새로 만드는 정책일 때만 생략한다")
    ap.add_argument("--org", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "org"))
    ap.add_argument("--region")
    ap.add_argument("--endpoint-url", help="시험용")
    ap.add_argument("--deadline", type=float, default=15)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    try:
        with open(a.proposed, encoding="utf-8") as f:
            proposed = f.read()
        current = None
        if a.current:
            with open(a.current, encoding="utf-8") as f:
                current = f.read()
        verdict, why, results = evaluate(client(a.region, a.endpoint_url), a.type, current, proposed, a.org, a.deadline)
    except Exception as e:
        verdict, why, results = REVIEW, f"검사를 시작하지 못했습니다: {type(e).__name__}: {e}", {}
    if a.json:
        print(json.dumps({"verdict": verdict, "why": why, "checks": results}, ensure_ascii=False, indent=2))
    else:
        print(f"{verdict}: {why}")
        for name, r in results.items():
            print(f"  {r['state']:5}  {name}  {r['detail']}".rstrip())
        if not a.current:
            print("  현재 정책을 받지 않아 새 정책으로 봤습니다")
    sys.stdout.flush()
    os._exit(EXIT[verdict])                           # 답이 없는 요청을 기다리지 않는다


if __name__ == "__main__":
    main()
