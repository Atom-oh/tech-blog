#!/usr/bin/env python3
"""Build and remove the inventory lab. Everything carries Project=tech-blog-agent-inventory, and only that is ever deleted.
Usage: EXPECTED_ACCOUNT=... WORKDIR=... lab.py up [ids...] | call | down [ids...]     (needs boto3 1.45 or newer, and uv for the arm64 bundle)"""
import csv, datetime, io, json, os, pathlib, subprocess, sys, time, zipfile
import boto3
from botocore.exceptions import ClientError

HERE = pathlib.Path(__file__).resolve().parent
REGION, PROJECT, TABLE = "ap-northeast-1", "tech-blog-agent-inventory", "re-09-heartbeat"
MODES = {"L5": "mantle", "L6": "translate", "X1": "outside"}
PROFILE, BASE = "jp.amazon.nova-2-lite-v1:0", "amazon.nova-2-lite-v1:0"
TARGETS = {r["id"]: r for r in csv.DictReader(open(HERE.parent / "targets.tsv"), delimiter="\t")}
now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")


class Lab:
    def __init__(self):
        self.s = boto3.Session(region_name=REGION); me = self.s.client("sts").get_caller_identity()
        if me["Account"] != os.environ["EXPECTED_ACCOUNT"]: sys.exit("wrong account")
        self.acct, self.work = me["Account"], pathlib.Path(os.environ["WORKDIR"]); self.work.mkdir(parents=True, exist_ok=True)
        self.bucket, self.caller = f"re-09-code-{self.acct}-apne1", me["Arn"]
        for n in ("iam", "s3", "lambda", "dynamodb", "logs", "sts"): setattr(self, n if n != "lambda" else "fn", self.s.client(n))
        self.ac = self.s.client("bedrock-agentcore-control")
        self.tags = {"Project": PROJECT}; self.taglist = [{"Key": "Project", "Value": PROJECT}]

    def log(self, **k):
        k = {"at": now(), **k}; print(json.dumps(k, ensure_ascii=False), flush=True)
        with open(self.work / "lab.jsonl", "a") as f: f.write(json.dumps(k, ensure_ascii=False) + "\n")

    # ---- create
    def role(self, name, service, statements, trust=None):
        trust = trust or {"Effect": "Allow", "Principal": {"Service": service}, "Action": "sts:AssumeRole", "Condition": {"StringEquals": {"aws:SourceAccount": self.acct}}}
        try: self.iam.create_role(RoleName=name, AssumeRolePolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": [trust]}), Tags=self.taglist, MaxSessionDuration=3600)
        except self.iam.exceptions.EntityAlreadyExistsException: self.check_role(name)
        self.iam.put_role_policy(RoleName=name, PolicyName="lab", PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": statements}))
        return f"arn:aws:iam::{self.acct}:role/{name}"

    def check_role(self, name):
        if {t["Key"]: t["Value"] for t in self.iam.list_role_tags(RoleName=name)["Tags"]}.get("Project") != PROJECT: sys.exit(f"{name} is not ours")

    def statements(self, t):
        A = lambda actions, *res: {"Effect": "Allow", "Action": actions, "Resource": list(res)}
        s = [A(["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"], f"arn:aws:logs:{REGION}:{self.acct}:log-group:/aws/lambda/re-09-*", f"arn:aws:logs:{REGION}:{self.acct}:log-group:/aws/bedrock-agentcore/runtimes/re_09_*")]
        if t["model_path"] == "bedrock-runtime" or t["id"] == "A3":
            s.append(A(["bedrock:InvokeModel"], f"arn:aws:bedrock:{REGION}:{self.acct}:inference-profile/{PROFILE}", f"arn:aws:bedrock:*::foundation-model/{BASE}"))
        if t["model_path"] == "bedrock-mantle": s.append(A(["bedrock-mantle:CreateInference"], f"arn:aws:bedrock-mantle:{REGION}:{self.acct}:project/*"))
        if t["kind"].startswith("AgentCore Runtime"):
            s += [A(["dynamodb:PutItem"], f"arn:aws:dynamodb:{REGION}:{self.acct}:table/{TABLE}"), A(["s3:GetObject"], f"arn:aws:s3:::{self.bucket}/*")]
        return s

    def bundle(self):
        pkg = self.work / "pkg"
        if not pkg.exists(): subprocess.run(["uv", "pip", "install", "-q", "--target", str(pkg), "--python-platform", "aarch64-manylinux2014", "--python-version", "3.13", "boto3"], check=True)
        def make(with_deps):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
                for root in [HERE / "agent"] + ([pkg] if with_deps else []):
                    for p in sorted(root.rglob("*")):
                        if p.is_file() and "__pycache__" not in p.parts: i = zipfile.ZipInfo(str(p.relative_to(root))); i.external_attr = 0o644 << 16; i.compress_type = zipfile.ZIP_DEFLATED; z.writestr(i, p.read_bytes())
            return b.getvalue()
        return make

    def base(self):
        try: self.s3.create_bucket(Bucket=self.bucket, CreateBucketConfiguration={"LocationConstraint": REGION}); self.s3.put_bucket_tagging(Bucket=self.bucket, Tagging={"TagSet": self.taglist})
        except self.s3.exceptions.BucketAlreadyOwnedByYou: pass
        self.s3.put_public_access_block(Bucket=self.bucket, PublicAccessBlockConfiguration=dict.fromkeys(["BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"], True))
        make = self.bundle(); self.s3.put_object(Bucket=self.bucket, Key="agent.zip", Body=make(True)); self.small = make(False)
        try: self.dynamodb.create_table(TableName=TABLE, BillingMode="PAY_PER_REQUEST", AttributeDefinitions=[{"AttributeName": "run", "AttributeType": "S"}, {"AttributeName": "n", "AttributeType": "N"}], KeySchema=[{"AttributeName": "run", "KeyType": "HASH"}, {"AttributeName": "n", "KeyType": "RANGE"}], Tags=self.taglist)
        except self.dynamodb.exceptions.ResourceInUseException: pass
        principal = self.iam.get_role(RoleName=self.caller.split("/")[1])["Role"]["Arn"]
        trust = {"Effect": "Allow", "Principal": {"AWS": principal}, "Action": "sts:AssumeRole"}
        r = f"arn:aws:iam::{self.acct}:role/re-09-"
        self.role("re-09-deploy", None, [{"Effect": "Allow", "Action": ["iam:PassRole"], "Resource": [r + "rt-*", r + "gw", r + "fn-*"]},
            {"Effect": "Allow", "Action": ["lambda:CreateFunction", "lambda:TagResource", "lambda:GetFunction"], "Resource": f"arn:aws:lambda:{REGION}:{self.acct}:function:re-09-*"},
            {"Effect": "Allow", "Action": ["s3:GetObject"], "Resource": f"arn:aws:s3:::{self.bucket}/*"},
            {"Effect": "Allow", "Action": ["bedrock-agentcore:Create*", "bedrock-agentcore:Get*", "bedrock-agentcore:TagResource"], "Resource": f"arn:aws:bedrock-agentcore:{REGION}:{self.acct}:*"}], trust)
        self.role("re-09-cron", None, self.statements(TARGETS["S1"]), trust)

    def as_person(self, person):          # deploys carry the person's name, the way SSO session names do
        for i in range(12):
            try: c = self.sts.assume_role(RoleArn=f"arn:aws:iam::{self.acct}:role/re-09-deploy", RoleSessionName=person)["Credentials"]; break
            except ClientError:
                if i == 11: raise
                time.sleep(5)
        return boto3.Session(c["AccessKeyId"], c["SecretAccessKey"], c["SessionToken"], region_name=REGION)

    def owner(self, t): return {"Owner": t["owner_planted"][4:]} if t["owner_planted"].startswith("tag:") else {}

    def runtime(self, session, name, role, tags, description="", mcp=False):
        kw = {"description": description} if description else {}
        r = session.client("bedrock-agentcore-control").create_agent_runtime(agentRuntimeName=name, roleArn=role, networkConfiguration={"networkMode": "PUBLIC"},
            agentRuntimeArtifact={"codeConfiguration": {"code": {"s3": {"bucket": self.bucket, "prefix": "agent.zip"}}, "runtime": "PYTHON_3_13", "entryPoint": ["server.py"]}},
            protocolConfiguration={"serverProtocol": "MCP" if mcp else "HTTP"}, lifecycleConfiguration={"idleRuntimeSessionTimeout": 120, "maxLifetime": 3600},
            environmentVariables={"HEARTBEAT_TABLE": TABLE, **({"PROTOCOL": "MCP"} if mcp else {})}, tags={**self.tags, **tags}, **kw)
        self.remember(r["agentRuntimeId"]); return r["agentRuntimeArn"]

    def remember(self, i=None):          # runtime IDs we made, so that teardown deletes exactly their log groups
        f = self.work / "runtime-ids.txt"; ids = set(f.read_text().split()) if f.exists() else set()
        if i: ids.add(i); f.write_text("\n".join(sorted(ids)) + "\n")
        return ids

    def up(self, ids):
        self.base(); todo = [TARGETS[i] for i in (ids or TARGETS) if i != "S1"]
        for t in todo: t["arn"] = self.role(t["role"], "lambda.amazonaws.com" if t["kind"] == "Lambda" else "bedrock-agentcore.amazonaws.com", self.statements(t))
        time.sleep(15)          # new IAM roles need a moment before a service can assume them
        have = {**self.runtimes(), **self.gateways()}
        for t in todo:
            if t["name"] in have: self.log(event="exists", id=t["id"]); continue
            p = self.as_person(t["creator"]); tags = self.owner(t)
            for i in range(10):
                try:
                    if t["kind"] == "Lambda":
                        p.client("lambda").create_function(FunctionName=t["name"], Runtime="python3.13", Architectures=["arm64"], Role=t["arn"], Handler="loop.handler", Code={"ZipFile": self.small}, Timeout=60, MemorySize=256, Environment={"Variables": {"MODE": MODES.get(t["id"], "agent")}}, Tags={**self.tags, **tags})
                    elif t["kind"] == "AgentCore Gateway":
                        p.client("bedrock-agentcore-control").create_gateway(name=t["name"], roleArn=t["arn"], protocolType="MCP", authorizerType="AWS_IAM", tags={**self.tags, **tags})
                    else:
                        d = "분기 감사 도우미. 담당: audit-team" if t["owner_planted"].startswith("description:") else ""
                        self.runtime(p, t["name"], t["arn"], tags, d, "MCP" in t["kind"])
                    self.log(event="created", id=t["id"], by=t["creator"]); break
                except ClientError as e:
                    if "ResourceConflict" in str(e): self.log(event="exists", id=t["id"]); break
                    if i == 9: raise
                    self.log(event="retry", id=t["id"], error=str(e)[:160]); time.sleep(10)
        for i in range(90):
            st = {n: self.ac.get_agent_runtime(agentRuntimeId=r["agentRuntimeId"])["status"] for n, r in self.runtimes().items()}
            if all(v not in ("CREATING", "UPDATING") for v in st.values()): break
            time.sleep(5)
        self.log(event="runtimes", status=st)

    # ---- look up only our own names
    def pages(self, op, key): return [x for p in self.ac.get_paginator(op).paginate() for x in p[key]]
    def runtimes(self): return {r["agentRuntimeName"]: r for r in self.pages("list_agent_runtimes", "agentRuntimes") if r["agentRuntimeName"].startswith("re_09_")}
    def gateways(self): return {g["name"]: g for g in self.pages("list_gateways", "items") if g["name"].startswith("re-09-")}

    # ---- one round of calls
    def call_one(self, t, rts):
        if t["kind"] == "Lambda":
            r = self.fn.invoke(FunctionName=t["name"]); out = json.load(r["Payload"])
            if r.get("FunctionError"): raise RuntimeError(out)
        elif t["id"] == "S1":
            sys.path.insert(0, str(HERE / "agent")); import loop
            c = self.sts.assume_role(RoleArn=f"arn:aws:iam::{self.acct}:role/re-09-cron", RoleSessionName="nightly-report")["Credentials"]
            out = loop.converse_agent(boto3.Session(c["AccessKeyId"], c["SecretAccessKey"], c["SessionToken"], region_name=REGION))
        else:
            mcp = "MCP" in t["kind"]; body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"} if mcp else {"mode": "ask"}
            r = self.s.client("bedrock-agentcore").invoke_agent_runtime(agentRuntimeArn=rts[t["name"]]["agentRuntimeArn"], runtimeSessionId=f"round-{time.time_ns()}-{'x' * 20}", payload=json.dumps(body).encode(), contentType="application/json", accept="application/json, text/event-stream")
            out = json.loads(r["response"].read())
        return out

    def call(self, ids):
        rts = self.runtimes(); start = now()
        for t in TARGETS.values():
            if t["invoked"] != "yes" or (ids and t["id"] not in ids) or (t["kind"].startswith("AgentCore R") and t["name"] not in rts): continue
            a = now(); out = self.call_one(t, rts); self.log(event="called", id=t["id"], started=a, ended=now(), out=out)
        self.log(event="round", start=start, end=now())

    # ---- delete, then look each thing up until it is really gone
    def gone(self, label, f, codes=("ResourceNotFoundException", "NoSuchEntity", "404", "NoSuchBucket")):
        for i in range(120):
            try: f()
            except ClientError as e:
                if e.response["Error"]["Code"] in codes: return self.log(event="gone", what=label, code=e.response["Error"]["Code"])
                raise
            time.sleep(5)
        self.log(event="STILL PRESENT", what=label); self.bad = True

    def ours(self, tags): return tags.get("Project") == PROJECT

    def down(self, ids):
        self.bad = False; every = not ids; names = {TARGETS[i]["name"] for i in ids}
        rts = {n: r for n, r in self.runtimes().items() if every or n in names}
        for n, r in rts.items():
            if self.ours(self.ac.list_tags_for_resource(resourceArn=r["agentRuntimeArn"])["tags"]): self.remember(r["agentRuntimeId"]); self.ac.delete_agent_runtime(agentRuntimeId=r["agentRuntimeId"])
        gws = {n: g for n, g in self.gateways().items() if every or n in names}
        for n, g in gws.items():
            arn = self.ac.get_gateway(gatewayIdentifier=g["gatewayId"])["gatewayArn"]
            if self.ours(self.ac.list_tags_for_resource(resourceArn=arn)["tags"]): self.ac.delete_gateway(gatewayIdentifier=g["gatewayId"])
        for n, r in rts.items(): self.gone(f"runtime {n}", lambda: self.ac.get_agent_runtime(agentRuntimeId=r["agentRuntimeId"]))
        for n, g in gws.items(): self.gone(f"gateway {n}", lambda: self.ac.get_gateway(gatewayIdentifier=g["gatewayId"]))
        if not every: return
        for t in TARGETS.values():
            if t["kind"] != "Lambda": continue
            arn = f"arn:aws:lambda:{REGION}:{self.acct}:function:{t['name']}"
            try:
                if self.ours(self.fn.list_tags(Resource=arn)["Tags"]): self.fn.delete_function(FunctionName=t["name"])
                else: sys.exit(f"{t['name']} is not ours")
            except self.fn.exceptions.ResourceNotFoundException: pass
            self.gone(f"function {t['name']}", lambda: self.fn.get_function(FunctionName=t["name"]))
        # Log groups carry no lab tag. Delete only the exact names of functions in targets.tsv and runtimes this lab created.
        for g in [f"/aws/lambda/{t['name']}" for t in TARGETS.values() if t["kind"] == "Lambda"] + [f"/aws/bedrock-agentcore/runtimes/{i}-DEFAULT" for i in sorted(self.remember())]:
            try: self.logs.delete_log_group(logGroupName=g)
            except self.logs.exceptions.ResourceNotFoundException: pass
            if any(x["logGroupName"] == g for x in self.logs.describe_log_groups(logGroupNamePrefix=g)["logGroups"]): self.log(event="STILL PRESENT", what=g); self.bad = True
        for name in ["re-09-deploy", "re-09-cron", *sorted({t["role"] for t in TARGETS.values()})]:
            try: self.check_role(name)
            except self.iam.exceptions.NoSuchEntityException: continue
            for p in self.iam.list_attached_role_policies(RoleName=name)["AttachedPolicies"]: self.iam.detach_role_policy(RoleName=name, PolicyArn=p["PolicyArn"])
            for p in self.iam.list_role_policies(RoleName=name)["PolicyNames"]: self.iam.delete_role_policy(RoleName=name, PolicyName=p)
            self.iam.delete_role(RoleName=name); self.gone(f"role {name}", lambda: self.iam.get_role(RoleName=name))
        try:
            arn = self.dynamodb.describe_table(TableName=TABLE)["Table"]["TableArn"]
            if self.ours({x["Key"]: x["Value"] for x in self.dynamodb.list_tags_of_resource(ResourceArn=arn)["Tags"]}): self.dynamodb.delete_table(TableName=TABLE)
        except self.dynamodb.exceptions.ResourceNotFoundException: pass
        self.gone("table", lambda: self.dynamodb.describe_table(TableName=TABLE))
        try:
            if self.ours({x["Key"]: x["Value"] for x in self.s3.get_bucket_tagging(Bucket=self.bucket)["TagSet"]}):
                self.s3.delete_object(Bucket=self.bucket, Key="agent.zip"); self.s3.delete_bucket(Bucket=self.bucket)
        except ClientError as e:
            if e.response["Error"]["Code"] not in ("NoSuchBucket", "NoSuchTagSet"): raise
        self.gone("bucket", lambda: self.s3.head_bucket(Bucket=self.bucket))
        if self.bad: sys.exit("something is left, see the log")


if __name__ == "__main__":
    cmd, *ids = sys.argv[1:]; getattr(Lab(), {"up": "up", "call": "call", "down": "down"}[cmd])(ids)
