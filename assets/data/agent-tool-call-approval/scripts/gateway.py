"""Gateway의 도구를 IAM 서명으로 부르는 작은 클라이언트.
명령으로 쓰기: gateway.py <게이트웨이> <역할> <도구> '<인자 JSON>'   예: gateway.py allow cs shop___issue_refund '{"orderId":"O-1001","amountKrw":30000}'"""
import json
import os
import sys
import time

import boto3
import urllib3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

REGION = os.environ.get("AWS_DEFAULT_REGION", "ap-northeast-2")
STACK = "re-12"


def urls():
    out = boto3.client("cloudformation", region_name=REGION).describe_stacks(StackName=STACK)["Stacks"][0]["Outputs"]
    return {o["OutputKey"][:-3].lower(): o["OutputValue"] for o in out}


def credentials(role):
    """에이전트 역할의 임시 자격 증명. 역할이 곧 정책의 principal이 된다."""
    sts = boto3.client("sts", region_name=REGION)
    account = sts.get_caller_identity()["Account"]
    c = sts.assume_role(RoleArn=f"arn:aws:iam::{account}:role/re-12-agent-{role}", RoleSessionName="re-12")["Credentials"]
    return boto3.Session(c["AccessKeyId"], c["SecretAccessKey"], c["SessionToken"]).get_credentials().get_frozen_credentials()


class Client:
    def __init__(self, url, creds):
        self.url, self.creds = url, creds
        self.http = urllib3.PoolManager(maxsize=1, retries=False, timeout=30)   # 다시 시도하지 않는다. 시도 수가 곧 측정값이다

    def send(self, method, params, mid):
        body = json.dumps({"jsonrpc": "2.0", "id": mid, "method": method, "params": params}, ensure_ascii=False).encode()
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.creds:
            request = AWSRequest("POST", self.url, data=body, headers=headers)
            SigV4Auth(self.creds, "bedrock-agentcore", REGION).add_auth(request)
            headers = dict(request.headers)
        start = time.perf_counter()
        try:
            r = self.http.request("POST", self.url, body=body, headers=headers)
            status, text = r.status, r.data.decode("utf-8", "replace")
        except urllib3.exceptions.HTTPError as err:
            status, text = 0, f"{type(err).__name__}"
        return {"ms": round((time.perf_counter() - start) * 1000, 1), "status": status, "body": text}

    def call(self, tool, args, mid):
        return self.send("tools/call", {"name": tool, "arguments": args}, mid)


if __name__ == "__main__":
    gw, role, tool, args = sys.argv[1:5]
    answer = Client(urls()[gw], credentials(role)).call(tool, json.loads(args), "manual")
    print(json.dumps(json.loads(answer["body"]), ensure_ascii=False, indent=2) if answer["body"][:1] == "{" else answer)
