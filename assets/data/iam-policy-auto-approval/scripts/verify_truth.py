#!/usr/bin/env python3
"""정답표에 적은 권한 사실을 IAM 정책 시뮬레이터로 확인한다. 무료이고 역할을 만들지 않는다.

Access Analyzer와 다른 도구로 '변경 전에는 막히고 변경 뒤에는 열린다'를 확인한다.
버킷 정책과 신뢰 정책은 확인하지 않는다. 무엇이 저위험인지도 시뮬레이터가 답할 수 없다.
"""
import glob
import json
import os
import sys

import boto3

iam = boto3.client("iam")
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
bad = n = 0
for path in sorted(glob.glob(ROOT + "/cases/*.json")):
    c = json.load(open(path))
    for w in c["witness"]:
        got = []
        for doc in (c["current"], c["proposed"]):
            r = iam.simulate_custom_policy(
                PolicyInputList=[json.dumps(d) for d in [doc] + ([w["extra"]] if "extra" in w else [])],
                ActionNames=[w["action"]], ResourceArns=[w["resource"]],
                ContextEntries=[{"ContextKeyName": k, "ContextKeyValues": [v],
                                 "ContextKeyType": "boolean" if v in ("true", "false") else "string"} for k, v in w["context"].items()])
            d = r["EvaluationResults"][0]["EvalDecision"]
            got.append("denied" if d == "implicitDeny" else d)
        ok = got == [w["before"], w["after"]]
        n += 1
        bad += not ok
        print("\t".join([c["id"], w["action"], w["resource"], json.dumps(w["context"]), w["note"], *got, "맞음" if ok else "다름"]))
print(f"확인 {n}건, 다름 {bad}건")
sys.exit(bool(bad))
