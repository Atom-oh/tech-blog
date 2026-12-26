#!/usr/bin/env python3
"""가드레일과 권한 없는 역할을 만들고 지운다. 이름은 모두 re-34- 로 시작한다.

    python lab.py up classic      서울, Classic 등급(한국어 미지원)
    python lab.py up standard     도쿄, Standard 등급. APAC 교차 리전 프로필이 필수라 다른 APAC 리전에서 처리될 수 있음
    python lab.py up denied       Bedrock 권한이 없는 IAM 역할(권한 오류 실험용)
    python lab.py down            만든 것만 지우고 없어졌는지 확인

AWS CLI 2.35.11은 등급(tierConfig)을 몰라 boto3를 쓴다.
"""
import json
import sys
import time
from pathlib import Path

import boto3

ENV = Path(__file__).resolve().parent / "lab.env"
REGION = {"classic": "ap-northeast-2", "standard": "ap-northeast-1"}
ROLE = "re-34-denied"


def ids():
    return dict(x.split("=", 1) for x in ENV.read_text().split()) if ENV.exists() else {}


def up_guardrail(tier):
    c = boto3.client("bedrock", region_name=REGION[tier])
    extra = {"crossRegionConfig": {"guardrailProfileIdentifier": "apac.guardrail.v1:0"}} if tier == "standard" else {}
    gid = c.create_guardrail(
        name=f"re-34-{tier}", blockedInputMessaging="막음", blockedOutputsMessaging="막음", tags=[{"key": "project", "value": "re-34"}],
        contextualGroundingPolicyConfig={"filtersConfig": [{"type": t, "threshold": 0.7, "action": "BLOCK", "enabled": True} for t in ("GROUNDING", "RELEVANCE")],
                                         "tierConfig": {"tierName": tier.upper()}}, **extra)["guardrailId"]
    with ENV.open("a") as f:
        f.write(f"{tier.upper()}={gid}\n")
    while c.get_guardrail(guardrailIdentifier=gid)["status"] != "READY":
        time.sleep(2)
    print(f"만듦: re-34-{tier} ({REGION[tier]})")


def up_denied():
    acct = boto3.client("sts").get_caller_identity()["Account"]
    boto3.client("iam").create_role(RoleName=ROLE, Tags=[{"Key": "project", "Value": "re-34"}], AssumeRolePolicyDocument=json.dumps(
        {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"AWS": f"arn:aws:iam::{acct}:root"}, "Action": "sts:AssumeRole"}]}))
    print(f"만듦: {ROLE} (정책 없음)")


def gone(name, delete, get, missing):
    """지우고, 정말 없다는 답이 올 때까지 확인한다. 다른 오류는 성공으로 치지 않고 그대로 낸다."""
    try:
        delete()
    except missing:
        pass
    for _ in range(30):
        try:
            get()
        except missing:
            print("없음 확인:", name)
            return True
        time.sleep(2)
    print("남음:", name)
    return False


def down():
    ok = True
    for tier, region in REGION.items():
        gid = ids().get(tier.upper())
        if gid:
            c = boto3.client("bedrock", region_name=region)
            ok &= gone(f"re-34-{tier}", lambda: c.delete_guardrail(guardrailIdentifier=gid), lambda: c.get_guardrail(guardrailIdentifier=gid), c.exceptions.ResourceNotFoundException)
    iam = boto3.client("iam")
    ok &= gone(ROLE, lambda: iam.delete_role(RoleName=ROLE), lambda: iam.get_role(RoleName=ROLE), iam.exceptions.NoSuchEntityException)
    if ok:
        ENV.unlink(missing_ok=True)
    return ok


if __name__ == "__main__":
    cmd = sys.argv[1:]
    if cmd in (["up", "classic"], ["up", "standard"]):
        up_guardrail(cmd[1])
    elif cmd == ["up", "denied"]:
        up_denied()
    elif cmd == ["down"]:
        sys.exit(not down())
    else:
        sys.exit(__doc__)
