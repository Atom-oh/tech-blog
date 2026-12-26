#!/usr/bin/env python3
"""CloudFormation 템플릿을 만든다. 게이트웨이 다섯 개가 같은 가짜 도구를 가리키고, 앞에 둔 정책만 다르다.
사용법: build_template.py <계정 번호> <리전> > template.json"""
import json
import sys
from pathlib import Path

from policy_text import ROLES, load
from shop import NEW_TOOLS, TOOLS

ACCOUNT, REGION = sys.argv[1], sys.argv[2]
HERE = Path(__file__).resolve().parent
# 게이트웨이: (정책 방식, 장부를 쓰는 도구인가)
GATEWAYS = {"none": (None, False), "allow": ("allow", False), "deny": ("deny", False), "ledger": ("allow", True), "broken": ("allow", False)}
TAGS = {"Project": "re-12"}
R = {}


def att(name, key):
    return {"Fn::GetAtt": [name, key]}


def role(name, principal, statements, condition=None):
    trust = {"Effect": "Allow", "Principal": principal, "Action": "sts:AssumeRole"}
    if condition:
        trust["Condition"] = condition
    policies = [{"PolicyName": n, "PolicyDocument": {"Version": "2012-10-17", "Statement": s}} for n, s in statements.items()]
    return {"Type": "AWS::IAM::Role", "Properties": {"RoleName": name, "AssumeRolePolicyDocument": {"Version": "2012-10-17", "Statement": [trust]},
                                                    "Policies": policies, "Tags": [{"Key": k, "Value": v} for k, v in TAGS.items()]}}


def allow(actions, resources):
    return {"Effect": "Allow", "Action": actions, "Resource": resources}


for name, key in (("Calls", "id"), ("Books", "orderId")):
    keys = [(key, "HASH")] + ([("at", "RANGE")] if name == "Calls" else [])
    R[name] = {"Type": "AWS::DynamoDB::Table", "Properties": {
        "TableName": f"re-12-{name.lower()}", "BillingMode": "PAY_PER_REQUEST",
        "AttributeDefinitions": [{"AttributeName": k, "AttributeType": "S"} for k, _ in keys],
        "KeySchema": [{"AttributeName": k, "KeyType": t} for k, t in keys], "Tags": [{"Key": "Project", "Value": "re-12"}]}}
R["ToolRole"] = role("re-12-tools", {"Service": "lambda.amazonaws.com"}, {"tools": [
    allow(["dynamodb:PutItem", "dynamodb:UpdateItem"], [att("Calls", "Arn"), att("Books", "Arn")]),
    allow(["logs:CreateLogStream", "logs:PutLogEvents"], f"arn:aws:logs:{REGION}:{ACCOUNT}:log-group:/aws/lambda/re-12-*")]})
for name, ledger in (("Tools", "off"), ("ToolsLedger", "on")):
    fn = "re-12-tools" + ("-ledger" if ledger == "on" else "")
    R[name + "Log"] = {"Type": "AWS::Logs::LogGroup", "Properties": {"LogGroupName": f"/aws/lambda/{fn}", "RetentionInDays": 1}}
    R[name] = {"Type": "AWS::Lambda::Function", "DependsOn": name + "Log", "Properties": {
        "FunctionName": fn, "Runtime": "python3.13", "Architectures": ["arm64"], "Handler": "tools.handler", "Timeout": 10, "MemorySize": 512,
        "Role": att("ToolRole", "Arn"), "Code": {"S3Bucket": {"Ref": "CodeBucket"}, "S3Key": {"Ref": "CodeKey"}},
        "Environment": {"Variables": {"CALLS": "re-12-calls", "BOOKS": "re-12-books", "LEDGER": ledger}}, "Tags": [{"Key": "Project", "Value": "re-12"}]}}

for gw, (style, ledger) in GATEWAYS.items():
    G, fn = gw.capitalize(), "ToolsLedger" if ledger else "Tools"
    statements = {"target": [allow("lambda:InvokeFunction", att(fn, "Arn"))]}
    if style:
        R[G + "Engine"] = {"Type": "AWS::BedrockAgentCore::PolicyEngine", "Properties": {"Name": f"re_12_{gw}", "Tags": [{"Key": "Project", "Value": "re-12"}]}}
        engine = att(G + "Engine", "PolicyEngineArn")
        # 이 권한이 없으면 Gateway가 정책 엔진에 물어볼 수 없다. probes.py failures가 broken에서 이것을 지운다
        statements["policy-engine"] = [allow("bedrock-agentcore:GetPolicyEngine", engine),
                                       allow(["bedrock-agentcore:AuthorizeAction", "bedrock-agentcore:PartiallyAuthorizeActions"],
                                             [engine, f"arn:aws:bedrock-agentcore:{REGION}:{ACCOUNT}:gateway/re-12-{gw}-*"])]
    R[G + "Role"] = role(f"re-12-gw-{gw}", {"Service": "bedrock-agentcore.amazonaws.com"}, statements,
                         {"StringEquals": {"aws:SourceAccount": ACCOUNT}, "ArnLike": {"aws:SourceArn": f"arn:aws:bedrock-agentcore:{REGION}:{ACCOUNT}:*"}})
    props = {"Name": f"re-12-{gw}", "RoleArn": att(G + "Role", "Arn"), "AuthorizerType": "AWS_IAM", "ProtocolType": "MCP", "Tags": TAGS}
    if style:
        props["PolicyEngineConfiguration"] = {"Arn": engine, "Mode": "ENFORCE"}
    R[G + "Gateway"] = {"Type": "AWS::BedrockAgentCore::Gateway", "Properties": props}
    for target, tools in (("shop", TOOLS), ("shop2", [t for t in TOOLS if "refund" in t["Name"]])):
        logical = G + target.capitalize()
        payload = tools if target == "shop2" else {"Fn::If": ["AddTools", tools + NEW_TOOLS, tools]}
        R[logical] = {"Type": "AWS::BedrockAgentCore::GatewayTarget", "Properties": {
            "GatewayIdentifier": att(G + "Gateway", "GatewayIdentifier"), "Name": target,
            "TargetConfiguration": {"Mcp": {"Lambda": {"LambdaArn": att(fn, "Arn"), "ToolSchema": {"InlinePayload": payload}}}},
            "CredentialProviderConfigurations": [{"CredentialProviderType": "GATEWAY_IAM_ROLE"}]}}
        if target == "shop2":
            R[logical].update(Condition="AddTools", DependsOn=G + "Shop")
    for name, text in load(style, "${Gw}", ACCOUNT).items() if style else ():
        R[f"{G}Policy{name.title().replace('_', '')}"] = {"Type": "AWS::BedrockAgentCore::Policy", "DependsOn": G + "Shop", "Properties": {
            "PolicyEngineId": att(G + "Engine", "PolicyEngineId"), "Name": f"re_12_{gw}_{name}",   # 이름은 계정과 리전 안에서 겹치면 안 된다
            # '모두 허용'처럼 넓은 정책은 기본 검증에서 거부되므로 비교용 방식에서만 경고를 넘긴다
            "ValidationMode": "IGNORE_ALL_FINDINGS" if style == "deny" else "FAIL_ON_ANY_FINDINGS",
            "Definition": {"Cedar": {"Statement": {"Fn::Sub": [text, {"Gw": att(G + "Gateway", "GatewayArn")}]}}}}}
    if style:  # 정책의 판정과 이유는 추적(span)에만 남는다
        R[G + "Source"] = {"Type": "AWS::Logs::DeliverySource", "DependsOn": G + "Shop",
                           "Properties": {"Name": f"re-12-{gw}", "LogType": "TRACES", "ResourceArn": att(G + "Gateway", "GatewayArn")}}
        R[G + "Delivery"] = {"Type": "AWS::Logs::Delivery", "DependsOn": G + "Source", "Properties": {
            "DeliverySourceName": f"re-12-{gw}", "DeliveryDestinationArn": att("Traces", "Arn")}}
R["Traces"] = {"Type": "AWS::Logs::DeliveryDestination", "Properties": {"Name": "re-12-traces", "DeliveryDestinationType": "XRAY"}}

# 에이전트가 쓰는 역할. outsider는 Gateway를 부를 권한이 없다
invoke = {"call": [allow("bedrock-agentcore:InvokeGateway", [att(g.capitalize() + "Gateway", "GatewayArn") for g in GATEWAYS])]}
for mark, name in {**ROLES, "OUTSIDER": "re-12-agent-outsider"}.items():
    R[mark.title().replace("_", "")] = role(name, {"AWS": f"arn:aws:iam::{ACCOUNT}:root"}, {} if mark == "OUTSIDER" else invoke)

json.dump({"AWSTemplateFormatVersion": "2010-09-09", "Description": "re-12: agent tool-call approval lab (fake tools only)",
           "Parameters": {"CodeBucket": {"Type": "String"}, "CodeKey": {"Type": "String"}, "NewTools": {"Type": "String", "Default": "no", "AllowedValues": ["yes", "no"]}},
           "Conditions": {"AddTools": {"Fn::Equals": [{"Ref": "NewTools"}, "yes"]}}, "Resources": R,
           "Outputs": {g.capitalize() + "Url": {"Value": att(g.capitalize() + "Gateway", "GatewayUrl")} for g in GATEWAYS}}, sys.stdout, ensure_ascii=False, indent=1)
