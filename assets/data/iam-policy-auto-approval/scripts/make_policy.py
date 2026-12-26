#!/usr/bin/env python3
"""짧은 의도 파일을 IAM 정책 JSON으로 바꾼다. AWS를 부르지 않는다.

    python3 make_policy.py intents/A01.json --current current.json > proposed.json

표에 없는 요청은 추측하지 않고 종료 코드 2로 멈춘다.
"""
import argparse
import json
import re
import sys

BUCKET = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
PREFIX = re.compile(r"[A-Za-z0-9!_.'()/-]*")          # *와 ?와 ${...}는 받지 않는다
QUEUE = re.compile(r"arn:aws:sqs:[a-z0-9-]+:\d{12}:[A-Za-z0-9_-]{1,80}(\.fifo)?")


def allow(action, resource, **extra):
    return {"Effect": "Allow", "Action": action, "Resource": resource, **extra}


def statements(item):
    level = item.get("level")
    if "queue" in item and set(item) == {"queue", "level"} and level == "send" and QUEUE.fullmatch(item["queue"]):
        return [allow("sqs:SendMessage", item["queue"])]
    if "bucket" in item and set(item) <= {"bucket", "prefix", "level"} and BUCKET.fullmatch(item["bucket"]):
        arn, prefix = f"arn:aws:s3:::{item['bucket']}", item.get("prefix", "")
        if PREFIX.fullmatch(prefix):
            if level == "read":
                where = {"Condition": {"StringLike": {"s3:prefix": f"{prefix}*"}}} if prefix else {}
                return [allow("s3:GetObject", f"{arn}/{prefix}*"), allow("s3:ListBucket", arn, **where)]
            if level == "write" and prefix:           # 버킷 전체 쓰기는 만들지 않는다
                return [allow("s3:PutObject", f"{arn}/{prefix}*")]
    raise ValueError(f"표에 없는 요청입니다: {json.dumps(item, ensure_ascii=False)}")


def build(intent, current=None):
    if not intent.get("app") or not intent.get("reason") or not intent.get("access"):
        raise ValueError("app, reason, access를 모두 적어야 합니다")
    old = (current or {}).get("Statement", [])
    old = old if isinstance(old, list) else [old]
    new = [s for item in intent["access"] for s in statements(item)]
    return {"Version": "2012-10-17", "Statement": old + [s for s in new if s not in old]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("intent")
    ap.add_argument("--current", help="지금 붙어 있는 정책. 새 문장을 그 뒤에 더한다")
    a = ap.parse_args()
    try:
        current = json.load(open(a.current)) if a.current else None
        print(json.dumps(build(json.load(open(a.intent)), current), indent=2, ensure_ascii=False))
    except (ValueError, TypeError, AttributeError) as e:
        print(f"정책을 만들지 않았습니다. {e}", file=sys.stderr)
        sys.exit(2)
