#!/usr/bin/env python3
"""시간, 동시 환불, 고장, 기록을 잰다. 사용법: probes.py latency|race|failures|audit"""
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import boto3

from cases import build
from direct import clear_books, records
from gateway import REGION, STACK, Client, credentials, urls

SMALL, LARGE = "shop___issue_refund", "shop___issue_large_refund"
GOOD, BAD = (SMALL, {"orderId": "O-1001", "amountKrw": 30000}), (LARGE, {"orderId": "O-1006", "amountKrw": 120000})


def out(**row):
    print(json.dumps(row, ensure_ascii=False), flush=True)


def latency():
    url, creds = urls(), credentials("cs")
    clients = {g: Client(url[g], creds) for g in ("none", "allow")}
    for i in range(220):
        for g in (("none", "allow") if i % 2 else ("allow", "none")):     # 순서를 번갈아 바꿔 한쪽만 유리하지 않게 한다
            r = clients[g].call("shop___get_order", {"orderId": "O-1001"}, f"l|{g}|{i}")
            if i >= 20:
                out(gateway=g, i=i, ms=r["ms"], status=r["status"])


def race():
    url, creds, prefix = urls(), credentials("cs"), f"r{int(time.time())}"
    for rep in range(10):
        clear_books()
        for g in ("allow", "ledger"):
            clients = [Client(url[g], creds) for _ in range(5)]
            for c in clients:                                             # 연결을 미리 열어 다섯 개가 함께 출발하게 한다
                c.send("ping", {}, "warm")
            with ThreadPoolExecutor(5) as pool:
                list(pool.map(lambda k: clients[k].call(SMALL, {"orderId": "O-1006", "amountKrw": 40000}, f"{prefix}|{g}|{rep}|{k}"), range(5)))
    time.sleep(2)
    hit = records(prefix)
    for g in ("allow", "ledger"):
        for rep in range(10):
            done = sum(x["done"] for k in range(5) for x in hit.get(f"{prefix}|{g}|{rep}|{k}", []))
            out(gateway=g, rep=rep, sent=5, done=done, refundedKrw=done * 40000)


def failures():
    url, prefix, rows = urls(), f"f{int(time.time())}", []
    iam, ctl = boto3.client("iam"), boto3.client("bedrock-agentcore-control", region_name=REGION)
    res = {r["LogicalResourceId"]: r["PhysicalResourceId"] for p in boto3.client("cloudformation", region_name=REGION).get_paginator("list_stack_resources").paginate(StackName=STACK) for r in p["StackResourceSummaries"]}
    gid = next(g["gatewayId"] for g in ctl.list_gateways(maxResults=100)["items"] if g["name"] == "re-12-broken")
    cs = Client(url["broken"], credentials("cs"))

    def shoot(label, client, reps=5):
        for kind, (tool, args) in (("정상", GOOD), ("막을 호출", BAD)):
            for i in range(reps):
                mid = f"{prefix}|{label}|{kind}|{i}"
                r = client.call(tool, args, mid)
                rows.append({"situation": label, "call": kind, "i": i, "mid": mid, "status": r["status"], "ms": r["ms"], "body": r["body"][:400]})

    def mode(value):
        g = ctl.get_gateway(gatewayIdentifier=gid)
        ctl.update_gateway(gatewayIdentifier=gid, name=g["name"], roleArn=g["roleArn"], protocolType=g["protocolType"], authorizerType=g["authorizerType"],
                           policyEngineConfiguration={"arn": g["policyEngineConfiguration"]["arn"], "mode": value})
        while (g := ctl.get_gateway(gatewayIdentifier=gid))["status"] == "UPDATING":
            time.sleep(1)
        print("gateway:", g["status"], g["policyEngineConfiguration"]["mode"], g.get("statusReasons"), file=sys.stderr)
        time.sleep(5)

    shoot("서명 없음", Client(url["broken"], None))
    shoot("Gateway 권한 없는 역할", Client(url["broken"], credentials("outsider")))
    shoot("정상 작동(ENFORCE)", cs)
    mode("LOG_ONLY")
    shoot("기록만 하는 모드(LOG_ONLY)", cs)
    saved = iam.get_role_policy(RoleName="re-12-gw-broken", PolicyName="policy-engine")["PolicyDocument"]
    iam.delete_role_policy(RoleName="re-12-gw-broken", PolicyName="policy-engine")
    try:
        start = time.time()                                               # 권한이 사라진 것이 퍼질 때까지 응답을 지켜본다
        settle(cs, prefix, start)
        shoot("정책 엔진에 못 물어봄(LOG_ONLY)", cs)
    finally:
        iam.put_role_policy(RoleName="re-12-gw-broken", PolicyName="policy-engine", PolicyDocument=json.dumps(saved))
        time.sleep(15)
    mode("ENFORCE")
    iam.delete_role_policy(RoleName="re-12-gw-broken", PolicyName="policy-engine")
    try:
        settle(cs, prefix, time.time())
        shoot("정책 엔진에 못 물어봄(ENFORCE)", cs)
    finally:
        iam.put_role_policy(RoleName="re-12-gw-broken", PolicyName="policy-engine", PolicyDocument=json.dumps(saved))
    for _ in range(40):                                                   # 권한을 돌려주면 다시 되는지
        if '"isError":false' in cs.call("shop___get_order", {"orderId": "O-1001"}, f"{prefix}|wait").get("body", ""):
            break
        time.sleep(3)
    shoot("권한을 돌려준 뒤(ENFORCE)", cs)
    for name, pid in res.items():                                         # 정책이 하나도 없는 엔진
        if name.startswith("BrokenPolicy"):
            engine, policy = next(e["policyEngineId"] for e in ctl.list_policy_engines()["policyEngines"] if e["name"] == "re_12_broken"), pid.split("/")[-1].split("|")[-1]
            ctl.delete_policy(policyEngineId=engine, policyId=policy)
    while ctl.list_policies(policyEngineId=engine)["policies"]:
        time.sleep(1)
    time.sleep(5)
    shoot("정책이 하나도 없음(ENFORCE)", cs)
    time.sleep(2)
    hit = records(prefix)
    for r in rows:
        out(**{k: v for k, v in r.items() if k != "mid"}, reached=len(hit.get(r["mid"], [])))


def settle(client, prefix, start):
    """응답이 바뀔 때까지 최대 120초 본다. 언제 바뀌었는지는 표준 오류에 남긴다."""
    before = None
    while time.time() - start < 120:
        r = client.call("shop___get_order", {"orderId": "O-1001"}, f"{prefix}|settle")
        now = (r["status"], r["body"][:160])
        if now != before:
            print(f"  +{time.time() - start:.0f}s", now, file=sys.stderr)
            if before is not None:
                time.sleep(20)
                return
            before = now
        time.sleep(3)


def spans(gateway, since):
    """이 게이트웨이의 추적 기록. aws/spans는 계정이 함께 쓰는 로그 그룹이므로 내 게이트웨이만 고른다."""
    logs, ctl = boto3.client("logs", region_name=REGION), boto3.client("bedrock-agentcore-control", region_name=REGION)
    gid = next(g["gatewayId"] for g in ctl.list_gateways(maxResults=100)["items"] if g["name"] == "re-12-" + gateway)
    q = logs.start_query(logGroupName="aws/spans", startTime=int(time.time()) - since, endTime=int(time.time()), limit=10000,
                         queryString=f"fields @message | filter @message like '{gid}' | filter name in ['AgentCore.Gateway.InvokeTool', 'AgentCore.Policy.AuthorizeAction']")["queryId"]
    while (r := logs.get_query_results(queryId=q))["status"] in ("Running", "Scheduled"):
        time.sleep(1)
    found = [json.loads(next(f["value"] for f in row if f["field"] == "@message")) for row in r["results"]]
    return sorted(found, key=lambda s: int(s["startTimeUnixNano"]))


def bare(text):
    """정책 이름 뒤에 붙는 자원 ID를 뗀다."""
    return re.sub(r"(re_12_[a-z_]+?)-[a-z0-9_]{10}\b", r"\1", text)


def audit():
    """direct.py가 보낸 호출마다 판정과 이유가 기록에 남았는지 하나씩 맞춘다. direct.py를 돌린 뒤 몇 분 안에 쓴다."""
    calls = [json.loads(line) for line in open("../measured/direct.jsonl", encoding="utf-8")]
    tool = {c["id"]: c["tool"] for c in build()}
    for g in ("ledger", "deny"):          # ledger의 정책은 allow와 같다. allow에는 대화 실험의 호출이 섞일 수 있다
        mine, found = [c for c in calls if c["gateway"] == g], spans(g, int(os.environ.get("SINCE", "3600")))
        invoke = [s for s in found if s["name"].endswith("InvokeTool")]
        judge = {s["attributes"]["aws.request.id"]: s for s in found if s["name"].endswith("AuthorizeAction")}
        want, names = [tool[c["id"]] for c in mine], [s["attributes"].get("tool.name") for s in invoke]
        # 게이트웨이마다 한 번에 하나씩 보냈으므로, 도구 이름이 차례로 모두 같은 구간이 그 측정이다
        at = [i for i in range(len(names) - len(want) + 1) if names[i:i + len(want)] == want]
        if len(at) != 1:
            sys.exit(f"{g}: 기록에서 측정 구간을 하나로 정하지 못함({len(at)}곳). 몇 분 뒤 다시 하거나 SINCE를 바꾸세요")
        for c, s in zip(mine, invoke[at[0]:]):
            j = judge.get(s["attributes"]["aws.request.id"])
            a = j["attributes"] if j else {}
            pick = lambda k: a.get("aws.agentcore.policy." + k)
            out(gateway=g, rep=c["rep"], id=c["id"], done=c["done"], judged=bool(j), decision=pick("authorization_decision"), reason=bare(pick("authorization_reason") or ""),
                determining=[bare(p) for p in pick("determining_policies") or []], mismatched=[bare(p) for p in pick("mismatched_policies") or []],
                policyMs=round(int(j["durationNano"]) / 1e6) if j else None)


if __name__ == "__main__":
    {"latency": latency, "race": race, "failures": failures, "audit": audit}[sys.argv[1]]()
