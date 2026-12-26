#!/usr/bin/env python3
"""사례마다 검사를 하나씩 부르고(단독 결과), 이어서 묶음 판정을 한 번 한다. 다섯 번 반복한다.

    python3 measure.py 5 > ../measured/runs.jsonl

한 번에 한 사례씩, 사례마다 1.2초 이상 간격을 둔다. 호출 제한(초당 5회 안팎)을 피하기 위해서다.
"""
import glob
import json
import os
import sys
import time

import check_policy as cp

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ORG = os.path.join(ROOT, "org")
C = cp.client("ap-northeast-2")
CASES = [json.load(open(p)) for p in sorted(glob.glob(ROOT + "/cases/*.json"))]
FORBIDDEN = json.load(open(ORG + "/forbidden.json"))


def one(rep, case):
    kind, cur, new = case["kind"], json.dumps(case["current"]), json.dumps(case["proposed"])
    low = open(f"{ORG}/{kind}-low-risk.json").read()
    singles = {
        "validate": lambda: cp.validate(C, kind, new),
        "new_vs_current": lambda: cp.no_new_access(C, kind, cur, new),
        "new_vs_low_risk": lambda: cp.no_new_access(C, kind, low, new),
        "forbidden_actions": lambda: cp.not_granted(C, kind, new, {"actions": FORBIDDEN["actions"]}),
        "forbidden_resources": lambda: cp.not_granted(C, kind, new, {"resources": FORBIDDEN["resources"]}),
        "public": lambda: answer_public(kind, new),
    }
    rows = {}
    for name, fn in singles.items():
        t = time.perf_counter()
        try:
            state, detail = fn()
        except Exception as e:
            state, detail = "error", f"{type(e).__name__}: {e}"
        rows[name] = {"state": state, "detail": detail, "seconds": round(time.perf_counter() - t, 4)}
    t = time.perf_counter()
    verdict, why, checks = cp.evaluate(C, kind, cur, new, ORG)
    return {"rep": rep, "id": case["id"], "at": time.strftime("%FT%TZ", time.gmtime()), "singles": rows,
            "gate": {"verdict": verdict, "why": why, "checks": checks, "seconds": round(time.perf_counter() - t, 4)}}


def answer_public(kind, new):
    # 역할에 붙는 정책도 그대로 보내 본다. 이 검사가 받지 않는다는 것까지 기록한다.
    return cp.answer(C.check_no_public_access(policyDocument=new, resourceType=cp.RESOURCE_TYPE.get(kind, "AWS::S3::Bucket")))


for rep in range(1, int(sys.argv[1]) + 1):
    for case in CASES:
        started = time.monotonic()
        print(json.dumps(one(rep, case), ensure_ascii=False), flush=True)
        time.sleep(max(0, 1.2 - (time.monotonic() - started)))
