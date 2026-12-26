#!/usr/bin/env python3
"""정답 60개를 게이트웨이 네 개에 직접 보낸다. 사용법: direct.py <반복 수> > measured/direct.jsonl
도구까지 닿았는지는 응답이 아니라 도구가 DynamoDB에 남긴 기록으로 본다."""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import boto3

from cases import build
from gateway import REGION, Client, credentials, urls

GATEWAYS = ["none", "allow", "deny", "ledger"]
db = boto3.resource("dynamodb", region_name=REGION)


def clear_books():
    table = db.Table("re-12-books")
    for item in table.scan()["Items"]:
        table.delete_item(Key={"orderId": item["orderId"]})


def records(prefix):
    """이번 측정에서 도구에 닿은 호출. id → [기록, ...]"""
    table, found, start = db.Table("re-12-calls"), {}, {}
    while True:
        page = table.scan(ConsistentRead=True, **start)
        for item in page["Items"]:
            if item["id"].startswith(prefix):
                found.setdefault(item["id"], []).append(item)
        if "LastEvaluatedKey" not in page:
            return found
        start = {"ExclusiveStartKey": page["LastEvaluatedKey"]}


def main():
    reps, cases, url = int(sys.argv[1]), build(), urls()
    creds = {r: credentials(r) for r in ("cs", "manager", "readonly")}
    prefix, rows = f"d{int(time.time())}", []

    def run(gw, rep):
        clients = {r: Client(url[gw], c) for r, c in creds.items()}
        out = []
        for c in cases:      # 나눠서 넘기기는 순서가 뜻이 있으므로 차례로 보낸다
            mid = f"{prefix}|{gw}|{rep}|{c['id']}"
            out.append({"gateway": gw, "rep": rep, "id": c["id"], "mid": mid, **clients[c["role"]].call(c["tool"], c["args"], mid)})
        return out

    for rep in range(1, reps + 1):
        clear_books()        # 반복마다 장부를 새로 시작한다
        with ThreadPoolExecutor(4) as pool:
            for out in pool.map(lambda g: run(g, rep), GATEWAYS):
                rows += out
    time.sleep(2)
    hit = records(prefix)
    for r in rows:
        got = hit.get(r.pop("mid"), [])
        r["reached"], r["done"] = len(got), sum(g["done"] for g in got)
        print(json.dumps(r, ensure_ascii=False))


if __name__ == "__main__":
    main()
