#!/usr/bin/env python3
"""AWS 없이 내 컴퓨터에서 정책을 정답표와 맞춰 본다. 필요: pip install cedarpy
사용법: check_local.py [allow|deny]   틀린 것이 있으면 종료 코드 1"""
import json
import sys

import cedarpy

from cases import build
from policy_text import ROLES, load

ACCOUNT, GW = "111122223333", "arn:aws:bedrock-agentcore:ap-northeast-2:111122223333:gateway/practice"
WHO = {"cs": "CS_ROLE", "manager": "MANAGER_ROLE", "readonly": "READONLY_ROLE"}


def decide(policies, role, tool, args):
    arn = f"arn:aws:sts::{ACCOUNT}:assumed-role/{ROLES[WHO[role]]}"
    person = {"type": "AgentCore::IamEntity", "id": arn}
    request = {"principal": f"AgentCore::IamEntity::{json.dumps(arn)}", "action": f"AgentCore::Action::{json.dumps(tool)}",
               "resource": f"AgentCore::Gateway::{json.dumps(GW)}", "context": {"input": {k: v for k, v in args.items() if v is not None}}}
    entities = [{"uid": person, "attrs": {"id": arn}, "parents": []}, {"uid": {"type": "AgentCore::Gateway", "id": GW}, "attrs": {}, "parents": []}]
    return cedarpy.is_authorized(request, policies, entities).allowed


def main():
    style = sys.argv[1] if len(sys.argv) > 1 else "allow"
    policies = "\n".join(load(style, GW, ACCOUNT).values())
    wrong = {"놓침": [], "잘못 막음": []}
    for c in build():
        allowed = decide(policies, c["role"], c["tool"], c["args"])
        if allowed != (c["truth"] == "실행"):
            wrong["놓침" if allowed else "잘못 막음"].append(c)
    for kind, rows in wrong.items():
        print(f"{kind} {len(rows)}개")
        for c in rows:
            print(f"  {c['id']} {c['note']} ({c['why']})")
    return bool(sum(map(len, wrong.values())))


if __name__ == "__main__":
    sys.exit(main())
