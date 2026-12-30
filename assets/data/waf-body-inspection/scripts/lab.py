#!/usr/bin/env python3
"""WAF body inspection lab: CloudFront -> internal ALB (VPC origin) -> Lambda echo.

Usage: lab.py up | run GROUP... | s3 | athena | down | gone
Creates no VPC. State (resource ids, shared-secret header value) goes to ../results/state.json, which is
gitignored. Every request carries a harmless marker string only; point this at nothing but your own stack.
"""
import hashlib
import http.client
import io
import json
import os
import secrets
import sys
import time
import zipfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

LAB = Path(__file__).resolve().parents[1]
RESULTS = LAB / "results"
STATE = RESULTS / "state.json"
NAME = "blog-wafbody"
REGION, CF_REGION = "ap-northeast-2", "us-east-1"
VPC_NAME = os.environ.get("VPC_NAME")  # existing VPC, by Name tag
SUBNET_NAMES = os.environ.get("SUBNET_NAMES", "").split(",")  # two private subnets, by Name tag
MARKER = b"WAFLAB-HARMLESS-MARKER-7f3a"
TAGS = [{"Key": "project", "Value": NAME}]
HANDLINGS = {"cont": "CONTINUE", "match": "MATCH", "nomatch": "NO_MATCH"}
KB = 1024

ec2 = boto3.client("ec2", region_name=REGION)
elb = boto3.client("elbv2", region_name=REGION)
lam = boto3.client("lambda", region_name=REGION)
iam = boto3.client("iam")
cf = boto3.client("cloudfront")
waf = {"cf": boto3.client("wafv2", region_name=CF_REGION), "alb": boto3.client("wafv2", region_name=REGION)}
logs = {"cf": boto3.client("logs", region_name=CF_REGION), "alb": boto3.client("logs", region_name=REGION)}
SCOPE = {"cf": "CLOUDFRONT", "alb": "REGIONAL"}
ASSOC = {"cf": "CLOUDFRONT", "alb": "APPLICATION_LOAD_BALANCER"}
DEFAULT_KB = {"cf": 16, "alb": 8}

LAMBDA_SRC = '''
import base64, hashlib, json
MARKER = %r

def handler(event, context):
    body = event.get("body") or ""
    raw = base64.b64decode(body) if event.get("isBase64Encoded") else body.encode()
    headers = event.get("headers") or {}
    out = {"len": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "marker_at": raw.find(MARKER),
           "case": headers.get("x-lab-case"),
           "waf": {k[len("x-amzn-waf-"):]: v for k, v in headers.items() if k.startswith("x-amzn-waf-")}}
    print(json.dumps(out))
    return {"statusCode": 200, "statusDescription": "200 OK", "isBase64Encoded": False,
            "headers": {"content-type": "application/json"}, "body": json.dumps(out)}
''' % MARKER


def state():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save(**kw):
    s = state()
    s.update(kw)
    RESULTS.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(s, indent=1))
    STATE.chmod(0o600)
    return s


def stamp(msg):
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}"
    print(line, flush=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    with open(RESULTS / "timeline.txt", "a") as f:
        f.write(line + "\n")


# ---------------------------------------------------------------- web ACL rules
def vis(name):
    return {"SampledRequestsEnabled": False, "CloudWatchMetricsEnabled": True, "MetricName": name}


def text(t="NONE"):
    return [{"Priority": 0, "Type": t}]


def body_field(handling):
    return {"Body": {"OversizeHandling": handling}}


def marker_stmt(handling):
    return {"ByteMatchStatement": {"SearchString": MARKER, "FieldToMatch": body_field(handling),
                                   "TextTransformations": text(), "PositionalConstraint": "CONTAINS"}}


def size_stmt(limit, handling):
    return {"SizeConstraintStatement": {"FieldToMatch": body_field(handling), "ComparisonOperator": "GT",
                                        "Size": limit, "TextTransformations": text()}}


def rule(name, prio, statement, action):
    return {"Name": name, "Priority": prio, "Statement": statement, "Action": action, "VisibilityConfig": vis(name)}


def count(header, value="1"):
    """Count, and tell the origin it matched by inserting x-amzn-waf-<header>."""
    return {"Count": {"CustomRequestHandling": {"InsertHeaders": [{"Name": header, "Value": value}]}}}


def block(name):
    return {"Block": {"CustomResponse": {"ResponseCode": 403,
                                        "ResponseHeaders": [{"Name": "x-lab-blocked-by", "Value": name}]}}}


def secret_rule(secret):
    header = {"ByteMatchStatement": {"SearchString": secret.encode(), "FieldToMatch": {"SingleHeader": {"Name": "x-lab-key"}},
                                     "TextTransformations": text(), "PositionalConstraint": "EXACTLY"}}
    return rule("lab-secret", 0, {"NotStatement": {"Statement": header}}, block("lab-secret"))


def stamp_rule(acl, phase):
    any_uri = {"ByteMatchStatement": {"SearchString": b"/", "FieldToMatch": {"UriPath": {}},
                                      "TextTransformations": text(), "PositionalConstraint": "STARTS_WITH"}}
    return rule("lab-stamp", 1, any_uri, count(f"{acl}-phase", phase))


def upload_exception(statement):
    """AND NOT (POST /upload)."""
    def exact(field, value):
        return {"ByteMatchStatement": {"SearchString": value, "FieldToMatch": field,
                                       "TextTransformations": text(), "PositionalConstraint": "EXACTLY"}}
    upload = {"AndStatement": {"Statements": [exact({"UriPath": {}}, b"/upload"), exact({"Method": {}}, b"POST")]}}
    return {"AndStatement": {"Statements": [statement, {"NotStatement": {"Statement": upload}}]}}


def body_rules(mode, limit_kb):
    limit = limit_kb * KB
    if mode == "nobody":
        return []
    if mode == "count":
        rules = []
        for i, (short, handling) in enumerate(HANDLINGS.items()):
            rules.append(rule(f"marker-{short}", 10 + i, marker_stmt(handling), count(f"marker-{short}")))
            rules.append(rule(f"size-{short}", 20 + i, size_stmt(limit, handling), count(f"size-{short}")))
        rules.append({"Name": "crs", "Priority": 50, "OverrideAction": {"Count": {}}, "VisibilityConfig": vis("crs"),
                      "Statement": {"ManagedRuleGroupStatement": {"VendorName": "AWS", "Name": "AWSManagedRulesCommonRuleSet"}}})
        return rules
    if mode.startswith("block-"):
        short = mode.split("-")[1]
        return [rule(f"marker-{short}", 10, marker_stmt(HANDLINGS[short]), block(f"marker-{short}"))]
    if mode == "sizeprobe":  # thresholds above the inspection limit
        rules = []
        for i, (short, handling) in enumerate(HANDLINGS.items()):
            rules.append(rule(f"gt-mid-{short}", 10 + i, size_stmt(limit + 4 * KB, handling), count(f"gt-mid-{short}")))
            rules.append(rule(f"gt-high-{short}", 20 + i, size_stmt(limit * 4, handling), count(f"gt-high-{short}")))
        return rules
    if mode in ("reco-count", "reco-block"):
        act = (lambda n: block(n)) if mode == "reco-block" else (lambda n: count(n))
        return [rule("body-over-limit", 10, upload_exception(size_stmt(limit, "MATCH")), act("body-over-limit")),
                rule("marker-cont", 11, marker_stmt("CONTINUE"), act("marker-cont"))]
    raise ValueError(mode)


def set_acl(acl, phase, mode, limit_kb):
    s = state()
    c = waf[acl]
    got = c.get_web_acl(Name=f"{NAME}-{acl}", Scope=SCOPE[acl], Id=s[f"acl_{acl}_id"])
    rules = [secret_rule(s["secret"]), stamp_rule(acl, phase)] + body_rules(mode, limit_kb)
    kw = dict(Name=f"{NAME}-{acl}", Scope=SCOPE[acl], Id=s[f"acl_{acl}_id"], DefaultAction={"Allow": {}},
              Rules=rules, VisibilityConfig=vis(f"{NAME}-{acl}"), LockToken=got["LockToken"])
    if limit_kb != DEFAULT_KB[acl]:
        kw["AssociationConfig"] = {"RequestBody": {ASSOC[acl]: {"DefaultSizeInspectionLimit": f"KB_{limit_kb}"}}}
    retry(lambda: c.update_web_acl(**kw), "WAFUnavailableEntityException")


def retry(fn, code, tries=30, wait=10):
    for i in range(tries):
        try:
            return fn()
        except ClientError as e:
            if e.response["Error"]["Code"] != code or i == tries - 1:
                raise
            time.sleep(wait)


# ---------------------------------------------------------------- requests
def send(body, case, path="/", ctype="text/plain", key=None):
    s = state()
    conn = http.client.HTTPSConnection(s["domain"], timeout=60)
    headers = {"user-agent": "waf-body-lab/1.0", "content-type": ctype, "x-lab-case": case, "content-length": str(len(body))}
    if key is not False:
        headers["x-lab-key"] = s["secret"]
    conn.request("POST", path, body=body, headers=headers)
    res = conn.getresponse()
    data = res.read()
    out = {"status": res.status, "blocked_by": res.getheader("x-lab-blocked-by"),
           "sent_len": len(body), "sent_sha256": hashlib.sha256(body).hexdigest()}
    if res.status == 200:
        out["origin"] = json.loads(data)
    conn.close()
    return out


def make_body(length, offset=None):
    body = bytearray(b"a" * length)
    if offset is not None:
        assert offset + len(MARKER) <= length
        body[offset:offset + len(MARKER)] = MARKER
    return bytes(body)


def cases(acl, limit_kb):
    """(name, body length, marker offset) around the configured limit."""
    lim, base, m, over = limit_kb * KB, DEFAULT_KB[acl] * KB, len(MARKER), 8 * KB
    out = [("small", 1024, 0),
           ("len-eq-limit", lim, lim - m),
           ("len-limit+1", lim + 1, lim - m),
           ("marker-ends-at-limit", lim + over, lim - m),
           ("marker-straddles-limit", lim + over, lim - m // 2),
           ("marker-starts-at-limit", lim + over, lim),
           ("marker-past-limit", lim + over, lim + 4 * KB),
           ("oversize-no-marker", lim + over, None)]
    if lim != base:
        out.append(("marker-past-default", base + over, base + 4 * KB))
    return out


def wait_for(phase, acl, want_alb):
    """Wait until new connections consistently show this phase's stamp header."""
    good = 0
    start = time.time()
    while good < 20:
        r = send(b"probe", "probe")
        seen = r.get("origin", {}).get("waf", {})
        ok = seen.get(f"{acl}-phase") == phase and (("alb-phase" in seen) == want_alb)
        good = good + 1 if ok else 0
        if time.time() - start > 900:
            raise SystemExit(f"{phase}: not propagated, last={r}")
        time.sleep(0.5 if ok else 3)
    time.sleep(45)


def run_phase(acl, mode, limit_kb, tag="", repeat=5):
    phase = f"{acl}{limit_kb}-{mode}{tag}"
    set_acl(acl, phase, mode, limit_kb)
    stamp(f"phase {phase} applied")
    wait_for(phase, acl, acl == "alb")
    stamp(f"phase {phase} stable")
    out = RESULTS / "raw"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / f"{phase}.jsonl", "w") as f:
        def record(name, i, offset, res):
            res.update(phase=phase, acl=acl, mode=mode, limit_kb=limit_kb, case=name, rep=i, marker_offset=offset)
            f.write(json.dumps(res) + "\n")

        if mode == "sizeprobe":
            lim = limit_kb * KB
            for i in range(repeat):
                for name, length in (("len-limit+1", lim + 1), ("len-limit+8k", lim + 8 * KB),
                                     ("len-limit*3", lim * 3), ("len-limit*8", lim * 8)):
                    record(name, i, None, send(make_body(length), f"{phase}.{name}.{i}"))
        elif mode.startswith("reco"):
            lim = limit_kb * KB
            boundary = "wafbody-lab"
            upload = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"report.txt\"\r\n"
                      f"Content-Type: text/plain\r\n\r\n").encode() + make_body(100 * KB, 80 * KB) + f"\r\n--{boundary}--\r\n".encode()
            mp = f"multipart/form-data; boundary={boundary}"
            for i in range(repeat):
                for name, path, ctype, body in (
                        ("api-small", "/api", "text/plain", make_body(1024)),
                        ("api-len-eq-limit", "/api", "text/plain", make_body(lim)),
                        ("api-len-limit+1", "/api", "text/plain", make_body(lim + 1)),
                        ("api-marker-past-limit", "/api", "text/plain", make_body(lim + 8 * KB, lim + 4 * KB)),
                        ("api-upload-100k", "/api", mp, upload),
                        ("upload-path-100k", "/upload", mp, upload)):
                    record(name, i, body.find(MARKER), send(body, f"{phase}.{name}.{i}", path, ctype))
        else:
            for i in range(repeat):
                for name, length, offset in cases(acl, limit_kb):
                    record(name, i, offset, send(make_body(length, offset), f"{phase}.{name}.{i}"))
    stamp(f"phase {phase} done")


def group(name):
    if name == "cf":
        for mode, kb in (("nobody", 16), ("count", 16), ("sizeprobe", 16), ("block-cont", 16), ("block-match", 16), ("block-nomatch", 16),
                         ("count", 64), ("block-cont", 64), ("reco-count", 16), ("reco-block", 16)):
            run_phase("cf", mode, kb)
    elif name == "alb":
        set_acl("cf", "idle", "nobody", 16)
        s = state()
        retry(lambda: waf["alb"].associate_web_acl(WebACLArn=s["acl_alb_arn"], ResourceArn=s["alb_arn"]),
              "WAFUnavailableEntityException")
        stamp("alb web ACL associated")
        for mode, kb in (("nobody", 8), ("count", 8), ("sizeprobe", 8), ("block-cont", 8), ("block-match", 8), ("block-nomatch", 8),
                         ("count", 64), ("block-cont", 64), ("reco-count", 8), ("reco-block", 8)):
            run_phase("alb", mode, kb)
    else:
        sys.exit("group: cf | alb")


# ---------------------------------------------------------------- setup
def lookup_network():
    if not VPC_NAME or len(SUBNET_NAMES) != 2:
        sys.exit("set VPC_NAME and SUBNET_NAMES (two private subnet Name tags, comma separated)")
    vpc = ec2.describe_vpcs(Filters=[{"Name": "tag:Name", "Values": [VPC_NAME]}])["Vpcs"]
    if len(vpc) != 1:
        sys.exit(f"VPC {VPC_NAME} not found; this lab never creates one")
    vpc_id = vpc[0]["VpcId"]
    subnets = ec2.describe_subnets(Filters=[{"Name": "vpc-id", "Values": [vpc_id]},
                                            {"Name": "tag:Name", "Values": SUBNET_NAMES}])["Subnets"]
    if len(subnets) != 2 or any(s["MapPublicIpOnLaunch"] for s in subnets):
        sys.exit("need two private subnets")
    return vpc_id, [s["SubnetId"] for s in subnets]


def create_log_group(acl):
    name = f"aws-waf-logs-{NAME}-{acl}"
    logs[acl].create_log_group(logGroupName=name, tags={"project": NAME})
    logs[acl].put_retention_policy(logGroupName=name, retentionInDays=1)
    g = logs[acl].describe_log_groups(logGroupNamePrefix=name)["logGroups"][0]
    return g["arn"].removesuffix(":*")


def put_logging(acl, destination):
    s = state()
    retry(lambda: waf[acl].put_logging_configuration(LoggingConfiguration={
        "ResourceArn": s[f"acl_{acl}_arn"], "LogDestinationConfigs": [destination],
        "RedactedFields": [{"SingleHeader": {"Name": "x-lab-key"}}]}), "WAFUnavailableEntityException")


def up():
    stamp("up start")
    vpc_id, subnets = lookup_network()
    service_sg = ec2.describe_security_groups(Filters=[{"Name": "vpc-id", "Values": [vpc_id]},
                                                       {"Name": "group-name", "Values": ["CloudFront-VPCOrigins-Service-SG"]}])["SecurityGroups"]
    prefix = ec2.describe_managed_prefix_lists(Filters=[{"Name": "prefix-list-name",
                                                         "Values": ["com.amazonaws.global.cloudfront.origin-facing"]}])["PrefixLists"][0]["PrefixListId"]
    save(secret=state().get("secret") or secrets.token_hex(24), vpc_id=vpc_id, subnets=subnets)

    sg = ec2.create_security_group(GroupName=f"{NAME}-alb", Description="WAF body lab: CloudFront VPC origin only",
                                   VpcId=vpc_id, TagSpecifications=[{"ResourceType": "security-group", "Tags": TAGS}])["GroupId"]
    save(sg=sg)
    source = ({"UserIdGroupPairs": [{"GroupId": service_sg[0]["GroupId"]}]} if service_sg
              else {"PrefixListIds": [{"PrefixListId": prefix}]})
    ec2.authorize_security_group_ingress(GroupId=sg, IpPermissions=[{"IpProtocol": "tcp", "FromPort": 80, "ToPort": 80, **source}])
    ec2.revoke_security_group_egress(GroupId=sg, IpPermissions=[{"IpProtocol": "-1", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}])

    role = iam.create_role(RoleName=f"{NAME}-echo", Tags=TAGS, AssumeRolePolicyDocument=json.dumps({
        "Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"},
                                                "Action": "sts:AssumeRole"}]}))["Role"]["Arn"]
    save(role=f"{NAME}-echo")
    iam.attach_role_policy(RoleName=f"{NAME}-echo",
                           PolicyArn="arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole")
    time.sleep(12)
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, "w") as z:
        z.writestr("index.py", LAMBDA_SRC)
    fn = retry(lambda: lam.create_function(FunctionName=f"{NAME}-echo", Runtime="python3.13", Handler="index.handler",
                                           Role=role, Code={"ZipFile": zbuf.getvalue()}, Timeout=10, MemorySize=256,
                                           Architectures=["arm64"], Tags={"project": NAME}),
               "InvalidParameterValueException")["FunctionArn"]
    save(function=f"{NAME}-echo")

    tg = elb.create_target_group(Name=f"{NAME}-tg", TargetType="lambda", Tags=TAGS)["TargetGroups"][0]["TargetGroupArn"]
    save(tg_arn=tg)
    lam.add_permission(FunctionName=f"{NAME}-echo", StatementId="alb", Action="lambda:InvokeFunction",
                       Principal="elasticloadbalancing.amazonaws.com", SourceArn=tg)
    lam.get_waiter("function_active_v2").wait(FunctionName=f"{NAME}-echo")
    elb.register_targets(TargetGroupArn=tg, Targets=[{"Id": fn}])
    alb = elb.create_load_balancer(Name=f"{NAME}-int", Scheme="internal", Type="application", Subnets=subnets,
                                   SecurityGroups=[sg], Tags=TAGS)["LoadBalancers"][0]
    assert alb["Scheme"] == "internal"
    save(alb_arn=alb["LoadBalancerArn"], alb_dns=alb["DNSName"])
    listener = elb.create_listener(LoadBalancerArn=alb["LoadBalancerArn"], Protocol="HTTP", Port=80,
                                   DefaultActions=[{"Type": "forward", "TargetGroupArn": tg}])
    save(listener_arn=listener["Listeners"][0]["ListenerArn"])
    elb.get_waiter("load_balancer_available").wait(LoadBalancerArns=[alb["LoadBalancerArn"]])
    stamp("alb active")

    secret = state()["secret"]
    for acl in ("cf", "alb"):
        a = waf[acl].create_web_acl(Name=f"{NAME}-{acl}", Scope=SCOPE[acl], DefaultAction={"Allow": {}},
                                    Rules=[secret_rule(secret), stamp_rule(acl, "init")],
                                    VisibilityConfig=vis(f"{NAME}-{acl}"), Tags=TAGS)["Summary"]
        save(**{f"acl_{acl}_id": a["Id"], f"acl_{acl}_arn": a["ARN"]})

    vo = cf.create_vpc_origin(VpcOriginEndpointConfig={
        "Name": f"{NAME}-alb", "Arn": alb["LoadBalancerArn"], "HTTPPort": 80, "HTTPSPort": 443,
        "OriginProtocolPolicy": "http-only", "OriginSslProtocols": {"Quantity": 1, "Items": ["TLSv1.2"]}},
        Tags={"Items": TAGS})["VpcOrigin"]["Id"]
    save(vpc_origin=vo)
    while cf.get_vpc_origin(Id=vo)["VpcOrigin"]["Status"] != "Deployed":
        time.sleep(30)
    stamp("vpc origin deployed")

    methods = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    dist = cf.create_distribution(DistributionConfig={
        "CallerReference": f"{NAME}-{int(time.time())}", "Comment": NAME, "Enabled": True,
        "WebACLId": state()["acl_cf_arn"], "PriceClass": "PriceClass_200",
        "Origins": {"Quantity": 1, "Items": [{"Id": "alb", "DomainName": alb["DNSName"],
                                              "VpcOriginConfig": {"VpcOriginId": vo}}]},
        "DefaultCacheBehavior": {
            "TargetOriginId": "alb", "ViewerProtocolPolicy": "https-only",
            "AllowedMethods": {"Quantity": 7, "Items": methods,
                               "CachedMethods": {"Quantity": 2, "Items": ["GET", "HEAD"]}},
            "CachePolicyId": "4135ea2d-6df8-44a3-9df3-4b5a84be39ad",          # CachingDisabled
            "OriginRequestPolicyId": "216adef6-5c7f-47e4-b989-5492eafa07d3"}  # AllViewer
    })["Distribution"]
    save(dist=dist["Id"], domain=dist["DomainName"])
    for acl in ("cf", "alb"):
        arn = create_log_group(acl)
        save(**{f"loggroup_{acl}": f"aws-waf-logs-{NAME}-{acl}"})
        put_logging(acl, arn)
    cf.get_waiter("distribution_deployed").wait(Id=dist["Id"], WaiterConfig={"Delay": 30, "MaxAttempts": 60})
    stamp("distribution deployed; up done")


# ---------------------------------------------------------------- S3 logs and Athena
def s3_phase():
    """Point both web ACLs at S3 and repeat a few phases so the Athena queries run on real records."""
    s = state()
    account = boto3.client("sts").get_caller_identity()["Account"]
    bucket = f"aws-waf-logs-{NAME}-{secrets.token_hex(4)}"
    s3 = boto3.client("s3", region_name=CF_REGION)
    s3.create_bucket(Bucket=bucket)
    save(bucket=bucket, account=account)
    s3.put_public_access_block(Bucket=bucket, PublicAccessBlockConfiguration=dict.fromkeys(
        ["BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"], True))
    s3.put_bucket_tagging(Bucket=bucket, Tagging={"TagSet": TAGS})
    for acl in ("cf", "alb"):
        waf[acl].delete_logging_configuration(ResourceArn=s[f"acl_{acl}_arn"])
        put_logging(acl, f"arn:aws:s3:::{bucket}")
    stamp("logging switched to S3")
    time.sleep(60)
    # The CloudFront web ACL must not judge the body while the ALB is measured, or it blocks first.
    set_acl("cf", "idle", "nobody", 16)
    retry(lambda: waf["alb"].associate_web_acl(WebACLArn=s["acl_alb_arn"], ResourceArn=s["alb_arn"]),
          "WAFUnavailableEntityException")
    run_phase("alb", "count", 8, tag="-s3")
    run_phase("alb", "block-match", 8, tag="-s3")
    retry(lambda: waf["alb"].disassociate_web_acl(ResourceArn=s["alb_arn"]), "WAFUnavailableEntityException")
    run_phase("cf", "count", 16, tag="-s3")
    run_phase("cf", "block-match", 16, tag="-s3")


# ---------------------------------------------------------------- teardown
def quiet(fn, *codes):
    try:
        return fn()
    except ClientError as e:
        if e.response["Error"]["Code"] not in codes:
            raise


def down():
    s = state()
    stamp("down start")
    missing = ("WAFNonexistentItemException", "ResourceNotFoundException")
    if "alb_arn" in s:
        quiet(lambda: waf["alb"].disassociate_web_acl(ResourceArn=s["alb_arn"]), *missing)
    if "dist" in s:
        try:
            got = cf.get_distribution_config(Id=s["dist"])
            conf, etag = got["DistributionConfig"], got["ETag"]
            if conf["Enabled"]:
                conf["Enabled"] = False
                cf.update_distribution(Id=s["dist"], IfMatch=etag, DistributionConfig=conf)
            cf.get_waiter("distribution_deployed").wait(Id=s["dist"], WaiterConfig={"Delay": 30, "MaxAttempts": 80})
            etag = cf.get_distribution_config(Id=s["dist"])["ETag"]
            retry(lambda: cf.delete_distribution(Id=s["dist"], IfMatch=etag), "DistributionNotDisabled")
            stamp("distribution deleted")
        except ClientError as e:
            if e.response["Error"]["Code"] != "NoSuchDistribution":
                raise
    if "vpc_origin" in s:
        try:
            etag = cf.get_vpc_origin(Id=s["vpc_origin"])["ETag"]
            retry(lambda: cf.delete_vpc_origin(Id=s["vpc_origin"], IfMatch=etag), "CannotDeleteEntityWhileInUse")
            while True:  # still present while Deploying
                cf.get_vpc_origin(Id=s["vpc_origin"])
                time.sleep(30)
        except ClientError as e:
            if e.response["Error"]["Code"] not in ("EntityNotFound", "NoSuchResource"):
                raise
        stamp("vpc origin deleted")
    for acl in ("cf", "alb"):
        if f"acl_{acl}_arn" in s:
            quiet(lambda: waf[acl].delete_logging_configuration(ResourceArn=s[f"acl_{acl}_arn"]), *missing)
            try:
                token = waf[acl].get_web_acl(Name=f"{NAME}-{acl}", Scope=SCOPE[acl], Id=s[f"acl_{acl}_id"])["LockToken"]
                retry(lambda: waf[acl].delete_web_acl(Name=f"{NAME}-{acl}", Scope=SCOPE[acl], Id=s[f"acl_{acl}_id"],
                                                      LockToken=token), "WAFAssociatedItemException")
            except ClientError as e:
                if e.response["Error"]["Code"] not in missing:
                    raise
        if f"loggroup_{acl}" in s:
            quiet(lambda: logs[acl].delete_log_group(logGroupName=s[f"loggroup_{acl}"]), *missing)
    if "listener_arn" in s:
        quiet(lambda: elb.delete_listener(ListenerArn=s["listener_arn"]), "ListenerNotFound")
    if "alb_arn" in s:
        quiet(lambda: elb.delete_load_balancer(LoadBalancerArn=s["alb_arn"]), "LoadBalancerNotFound")
        quiet(lambda: elb.get_waiter("load_balancers_deleted").wait(LoadBalancerArns=[s["alb_arn"]]), "LoadBalancerNotFound")
    if "tg_arn" in s:
        retry(lambda: elb.delete_target_group(TargetGroupArn=s["tg_arn"]), "ResourceInUse")
    if "sg" in s:  # ALB network interfaces take a few minutes to disappear
        quiet(lambda: retry(lambda: ec2.delete_security_group(GroupId=s["sg"]), "DependencyViolation", 60, 20),
              "InvalidGroup.NotFound")
    if "function" in s:
        quiet(lambda: lam.delete_function(FunctionName=s["function"]), "ResourceNotFoundException")
        quiet(lambda: logs["alb"].delete_log_group(logGroupName=f"/aws/lambda/{s['function']}"), "ResourceNotFoundException")
    if "role" in s:
        quiet(lambda: iam.detach_role_policy(RoleName=s["role"],
                                             PolicyArn="arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"), "NoSuchEntity")
        quiet(lambda: iam.delete_role(RoleName=s["role"]), "NoSuchEntity")
    glue = boto3.client("glue", region_name=CF_REGION)
    quiet(lambda: glue.delete_database(Name="blog_wafbody"), "EntityNotFoundException")
    if "bucket" in s:
        s3 = boto3.client("s3", region_name=CF_REGION)
        try:
            for page in s3.get_paginator("list_objects_v2").paginate(Bucket=s["bucket"]):
                for o in page.get("Contents", []):
                    s3.delete_object(Bucket=s["bucket"], Key=o["Key"])
            s3.delete_bucket(Bucket=s["bucket"])
        except ClientError as e:
            if e.response["Error"]["Code"] != "NoSuchBucket":
                raise
    stamp("down done")
    gone()


def gone():
    """Ask every service for each resource; print one line per resource."""
    s = state()
    s3 = boto3.client("s3", region_name=CF_REGION)
    glue = boto3.client("glue", region_name=CF_REGION)
    left = []

    def check(label, fn, *codes):
        try:
            found = fn()
        except ClientError as e:
            if e.response["Error"]["Code"] not in codes:
                raise
            found = False
        print(f"{label}: {'STILL PRESENT' if found else 'gone'}")
        if found:
            left.append(label)

    check("cloudfront distribution", lambda: cf.get_distribution(Id=s["dist"]), "NoSuchDistribution")
    check("cloudfront vpc origin", lambda: cf.get_vpc_origin(Id=s["vpc_origin"]), "EntityNotFound", "NoSuchResource")
    check("internal alb", lambda: elb.describe_load_balancers(LoadBalancerArns=[s["alb_arn"]]), "LoadBalancerNotFound")
    check("target group", lambda: elb.describe_target_groups(TargetGroupArns=[s["tg_arn"]]), "TargetGroupNotFound")
    check("security group", lambda: ec2.describe_security_groups(GroupIds=[s["sg"]]), "InvalidGroup.NotFound")
    check("network interfaces", lambda: ec2.describe_network_interfaces(
        Filters=[{"Name": "group-id", "Values": [s["sg"]]}])["NetworkInterfaces"])
    check("lambda function", lambda: lam.get_function(FunctionName=s["function"]), "ResourceNotFoundException")
    check("iam role", lambda: iam.get_role(RoleName=s["role"]), "NoSuchEntity")
    check("lambda log group", lambda: logs["alb"].describe_log_groups(
        logGroupNamePrefix=f"/aws/lambda/{s['function']}")["logGroups"])
    for acl in ("cf", "alb"):
        check(f"web acl {acl}", lambda: [a for a in waf[acl].list_web_acls(Scope=SCOPE[acl], Limit=100)["WebACLs"]
                                         if a["Name"].startswith(NAME)])
        check(f"waf log group {acl}", lambda: logs[acl].describe_log_groups(
            logGroupNamePrefix=f"aws-waf-logs-{NAME}")["logGroups"])
    if "bucket" in s:
        check("log bucket", lambda: s3.head_bucket(Bucket=s["bucket"]), "404", "NoSuchBucket")
    check("glue database", lambda: glue.get_database(Name="blog_wafbody"), "EntityNotFoundException")
    print("remaining:", len(left))


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "up":
        up()
    elif cmd == "run":
        for g in argv[2:]:
            group(g)
    elif cmd == "s3":
        s3_phase()
    elif cmd == "down":
        down()
    elif cmd == "gone":
        gone()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv)
