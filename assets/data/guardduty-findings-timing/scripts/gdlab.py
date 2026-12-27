#!/usr/bin/env python3
"""GuardDuty timing lab: do harmless things to our own resources and record when a finding and an alert arrive.

  EXPECTED_ACCOUNT=... AWS_REGION=us-east-2 WORKDIR=... gdlab.py up | run | watch | sample | down
It uses the detector that is already there and never changes its settings. It only adds one threat entity list and removes it again.
"""
import concurrent.futures as cf, io, json, os, pathlib, secrets, sys, time, zipfile
from datetime import datetime, timezone
import boto3
from botocore.exceptions import ClientError

REGION, ACCOUNT, W = os.environ["AWS_REGION"], os.environ["EXPECTED_ACCOUNT"], pathlib.Path(os.environ["WORKDIR"])
TAG, P, ROUNDS, GAP, OBJECTS = "tech-blog-re-15-guardduty", "re-15-gd", 5, 12 * 60, 200
TEST_IP, TEST_DOMAIN = "192.0.2.77", "guarddutyc2activityb.com"            # reserved documentation address; AWS test domain
SAMPLES = ["Policy:S3/BucketBlockPublicAccessDisabled", "Stealth:S3/ServerAccessLoggingDisabled"]
KINDS = ["bpa", "logoff", "lognever", "scan", "noscan", "bulk"]
c = lambda n, s=boto3: s.client(n, region_name=REGION)
now = lambda: datetime.now(timezone.utc).isoformat(timespec="milliseconds")
TAGS = [{"Key": "Project", "Value": TAG}]
LAMBDA = '''import socket
def handler(event, context):
    out = {"dns": [], "connect": []}
    for _ in range(3):
        try: out["dns"].append(sorted({a[4][0] for a in socket.getaddrinfo(event["domain"], None)}))
        except OSError as e: out["dns"].append(type(e).__name__)
    for _ in range(10):
        s = socket.socket(); s.settimeout(2)
        try: s.connect((event["ip"], 443)); out["connect"].append("open")
        except OSError as e: out["connect"].append(type(e).__name__)
        finally: s.close()
    return out
'''


def eicar():      # the standard antivirus test string, put together only in memory
    return "".join(["X5O!P%@AP[4", "\\PZX54(P^)7CC)7}", "$EICAR-STANDARD-", "ANTIVIRUS-TEST-", "FILE!$H+H*"]).encode()


def load(): return json.loads((W / "state.json").read_text())
def save(s): (W / "state.json").write_text(json.dumps(s, indent=1))
def log(name, **kw):
    with (W / f"{name}.jsonl").open("a") as f: f.write(json.dumps({"at": now(), **kw}, default=str) + "\n")


def guard():
    if c("sts").get_caller_identity()["Account"] != ACCOUNT: sys.exit("wrong account")
    pab = c("s3control").get_public_access_block(AccountId=ACCOUNT)["PublicAccessBlockConfiguration"]
    if not all(pab.values()): sys.exit("account-level Block Public Access must stay on for this lab")


def role(s, name, trust, policy):
    iam = c("iam"); s["roles"].append(name); save(s)
    arn = iam.create_role(RoleName=name, AssumeRolePolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": trust, "Action": "sts:AssumeRole"}]}), Tags=TAGS)["Role"]["Arn"]
    if policy: iam.put_role_policy(RoleName=name, PolicyName="lab", PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": policy}))
    return arn


def bucket(s, name):
    s3 = c("s3"); s["buckets"].append(name); save(s)
    s3.create_bucket(Bucket=name, CreateBucketConfiguration={"LocationConstraint": REGION}); s3.put_bucket_tagging(Bucket=name, Tagging={"TagSet": TAGS})


def allow(actions, res, **kw): return {"Effect": "Allow", "Action": actions, "Resource": res, **kw}


def up():
    if (W / "state.json").exists(): sys.exit("state.json exists; run down first")
    gd, s3, ev, sqs = c("guardduty"), c("s3"), c("events"), c("sqs")
    det = gd.list_detectors()["DetectorIds"]
    if not det: sys.exit("no detector in this Region")
    s = {"run": secrets.token_hex(3), "detector": det[0], "buckets": [], "roles": [], "plans": [], "queues": {}, "rules": []}; save(s)
    d = gd.get_detector(DetectorId=det[0]); d.pop("ResponseMetadata"); (W / "detector-before.json").write_text(json.dumps(d, default=str, indent=1))
    # alerts: one rule for every finding, one for severity 4 and up, one for scan results
    for q, pat in {"all": {"source": ["aws.guardduty"], "detail-type": ["GuardDuty Finding"]},
                   "sev4": {"source": ["aws.guardduty"], "detail-type": ["GuardDuty Finding"], "detail": {"severity": [{"numeric": [">=", 4]}]}},
                   "scan": {"source": ["aws.guardduty"], "detail-type": ["GuardDuty Malware Protection Object Scan Result"]}}.items():
        n = f"{P}-{q}"; rule = f"arn:aws:events:{REGION}:{ACCOUNT}:rule/{n}"; arn = f"arn:aws:sqs:{REGION}:{ACCOUNT}:{n}"
        s["queues"][q] = sqs.create_queue(QueueName=n, tags={"Project": TAG}, Attributes={"MessageRetentionPeriod": "86400", "Policy": json.dumps({"Version": "2012-10-17", "Statement": [
            {"Effect": "Allow", "Principal": {"Service": "events.amazonaws.com"}, "Action": "sqs:SendMessage", "Resource": arn, "Condition": {"ArnEquals": {"aws:SourceArn": rule}}}]})})["QueueUrl"]
        s["rules"].append(n); save(s); ev.put_rule(Name=n, EventPattern=json.dumps(pat), Tags=TAGS); ev.put_targets(Rule=n, Targets=[{"Id": "q", "Arn": arn}])
    name = lambda k, r: f"{P}-{s['run']}-{k}-{r}"; allb = [f"{P}-{s['run']}-logs"] + [name(k, r) for r in range(1, ROUNDS + 1) for k in KINDS]
    for b in allb: bucket(s, b)
    s3.put_bucket_policy(Bucket=allb[0], Policy=json.dumps({"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": "logging.s3.amazonaws.com"}, "Action": "s3:PutObject",
                         "Resource": f"arn:aws:s3:::{allb[0]}/*", "Condition": {"StringEquals": {"aws:SourceAccount": ACCOUNT}}}]}))
    me = c("iam").get_role(RoleName=c("sts").get_caller_identity()["Arn"].split("/")[1])["Role"]["Arn"]; arns = lambda k, x="": [f"arn:aws:s3:::{name(k, r)}{x}" for r in range(1, ROUNDS + 1)]
    s["actor"] = role(s, f"{P}-actor", {"AWS": me}, [allow("s3:PutBucketPublicAccessBlock", arns("bpa")), allow("s3:PutBucketLogging", arns("logoff")), allow("s3:PutObject", arns("scan", "/*") + arns("noscan", "/*"))])
    s["readers"] = [role(s, f"{P}-reader-{r}", {"AWS": me}, [allow("s3:ListBucket", f"arn:aws:s3:::{name('bulk', r)}"), allow(["s3:GetObject", "s3:DeleteObject"], f"arn:aws:s3:::{name('bulk', r)}/*")]) for r in range(1, ROUNDS + 1)]
    managed = f"arn:aws:events:{REGION}:{ACCOUNT}:rule/DO-NOT-DELETE-AmazonGuardDutyMalwareProtectionS3*"
    scan = role(s, f"{P}-scan", {"Service": "malware-protection-plan.guardduty.amazonaws.com"}, [
        allow(["events:PutRule", "events:DeleteRule", "events:PutTargets", "events:RemoveTargets"], managed, Condition={"StringLike": {"events:ManagedBy": "malware-protection-plan.guardduty.amazonaws.com"}}),
        allow(["events:DescribeRule", "events:ListTargetsByRule"], managed), allow(["s3:PutObjectTagging", "s3:GetObjectTagging", "s3:PutObjectVersionTagging", "s3:GetObjectVersionTagging", "s3:GetObject", "s3:GetObjectVersion"], arns("scan", "/*")),
        allow(["s3:PutBucketNotification", "s3:GetBucketNotification", "s3:ListBucket"], arns("scan")), allow("s3:PutObject", arns("scan", "/malware-protection-resource-validation-object"))])
    fn = role(s, f"{P}-fn", {"Service": "lambda.amazonaws.com"}, [])
    with cf.ThreadPoolExecutor(16) as ex:
        for r in range(1, ROUNDS + 1):
            s3.put_bucket_logging(Bucket=name("logoff", r), BucketLoggingStatus={"LoggingEnabled": {"TargetBucket": allb[0], "TargetPrefix": f"logoff-{r}/"}})
            list(ex.map(lambda i: s3.put_object(Bucket=name("bulk", r), Key=f"doc-{i:03}.txt", Body=b"synthetic test data\n" * 50), range(OBJECTS)))
            s3.put_object(Bucket=name("scan", r), Key="before/eicar.txt", Body=eicar()); log("actions", id="B3", round=r, resource=name("scan", r), key="before/eicar.txt")
            log("actions", id="B1", round=r, resource=name("lognever", r))      # nothing to do: logging was never on
    time.sleep(15)                                                                # new roles take a few seconds to work
    for r in range(1, ROUNDS + 1):
        s["plans"].append(retry(lambda: gd.create_malware_protection_plan(Role=scan, ProtectedResource={"S3Bucket": {"BucketName": name("scan", r)}}, Actions={"Tagging": {"Status": "ENABLED"}}, Tags={"Project": TAG}))["MalwareProtectionPlanId"]); save(s)
        log("setup", what="plan created", round=r)
    z = io.BytesIO(); zf = zipfile.ZipFile(z, "w"); zf.writestr("index.py", LAMBDA); zf.close()
    s["fn"] = f"{P}-fn"; save(s)
    retry(lambda: c("lambda").create_function(FunctionName=s["fn"], Runtime="python3.13", Handler="index.handler", Role=fn, Code={"ZipFile": z.getvalue()}, Timeout=60, Architectures=["arm64"], Tags={"Project": TAG}))
    s3.put_object(Bucket=allb[0], Key="threat-list.txt", Body=f"{TEST_IP}\n".encode())
    s["list"] = gd.create_threat_entity_set(DetectorId=s["detector"], Name=f"{P}-list", Format="TXT", Location=f"https://s3.{REGION}.amazonaws.com/{allb[0]}/threat-list.txt", ExpectedBucketOwner=ACCOUNT, Activate=True, Tags={"Project": TAG})["ThreatEntitySetId"]
    save(s); log("setup", what="threat list created"); print("up:", s["run"])


def retry(f, n=12):
    for i in range(n):
        try: return f()
        except ClientError as e:
            if i == n - 1: raise
            log("setup", what="retry", error=e.response["Error"]["Code"]); time.sleep(5)


def ready(s):
    gd = c("guardduty"); plans = [gd.get_malware_protection_plan(MalwareProtectionPlanId=p)["Status"] for p in s["plans"]]
    return plans, gd.get_threat_entity_set(DetectorId=s["detector"], ThreatEntitySetId=s["list"])["Status"], c("lambda").get_function(FunctionName=s["fn"])["Configuration"]["State"]


def session(arn):      # temporary credentials, kept in memory only
    k = c("sts").assume_role(RoleArn=arn, RoleSessionName="lab", DurationSeconds=3600)["Credentials"]
    return boto3.Session(k["AccessKeyId"], k["SecretAccessKey"], k["SessionToken"], REGION)


def run():
    s = load(); name = lambda k, r: f"{P}-{s['run']}-{k}-{r}"
    while True:
        st = ready(s); log("setup", what="ready?", plans=st[0], list=st[1], fn=st[2])
        if set(st[0]) == {"ACTIVE"} and st[1:] == ("ACTIVE", "Active"): break
        time.sleep(20)
    start = time.time()
    for r in range(1, ROUNDS + 1):
        time.sleep(max(0, start + (r - 1) * GAP - time.time())); a = c("s3", session(s["actor"])); act = lambda i, res, **kw: log("actions", id=i, round=r, resource=res, **kw)
        b = name("bpa", r); a.put_public_access_block(Bucket=b, PublicAccessBlockConfiguration=dict.fromkeys(["BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"], False)); act("A1", b)
        b = name("logoff", r); a.put_bucket_logging(Bucket=b, BucketLoggingStatus={}); act("A2", b)
        for i, k, key, body in (("A3", "scan", "after/eicar.txt", eicar()), ("B4", "scan", "after/clean.txt", b"hello\n"), ("B2", "noscan", "after/eicar.txt", eicar())): a.put_object(Bucket=name(k, r), Key=key, Body=body); act(i, name(k, r), key=key)
        b = name("bulk", r); x = c("s3", session(s["readers"][r - 1])); keys = [o["Key"] for o in x.list_objects_v2(Bucket=b)["Contents"]]
        with cf.ThreadPoolExecutor(8) as ex:
            n = sum(ex.map(lambda k: len(x.get_object(Bucket=b, Key=k)["Body"].read()) > 0, keys)); act("C1", b, objects=n, role=f"{P}-reader-{r}")
            list(ex.map(lambda k: x.delete_object(Bucket=b, Key=k), keys)); act("C2", b, objects=len(keys), role=f"{P}-reader-{r}")
        out = json.loads(c("lambda").invoke(FunctionName=s["fn"], Payload=json.dumps({"domain": TEST_DOMAIN, "ip": TEST_IP}))["Payload"].read()); act("C3", s["fn"], result=out["dns"]); act("C4", s["fn"], result=out["connect"])
        print("round", r, now(), flush=True)


def sample():
    s = load(); c("guardduty").create_sample_findings(DetectorId=s["detector"], FindingTypes=SAMPLES); log("actions", id="S", round=1, resource="sample", types=SAMPLES)


def watch():
    """Every 20 s: list findings and drain the queues. Stops when WORKDIR/stop exists."""
    s = load(); gd, sqs = c("guardduty"), c("sqs"); seen = {}
    while not (W / "stop").exists():
        try:
            ids = [i for p in gd.get_paginator("list_findings").paginate(DetectorId=s["detector"]) for i in p["FindingIds"]]
            for i in range(0, len(ids), 50):
                for f in gd.get_findings(DetectorId=s["detector"], FindingIds=ids[i:i + 50])["Findings"]:
                    if seen.get(f["Id"]) != f["UpdatedAt"]: seen[f["Id"]] = f["UpdatedAt"]; log("findings", finding=f)
            for q, url in s["queues"].items():
                while True:
                    m = sqs.receive_message(QueueUrl=url, MaxNumberOfMessages=10, AttributeNames=["SentTimestamp"]).get("Messages", [])
                    for x in m: log("alerts", queue=q, sent_ms=int(x["Attributes"]["SentTimestamp"]), event=json.loads(x["Body"])); sqs.delete_message(QueueUrl=url, ReceiptHandle=x["ReceiptHandle"])
                    if not m: break
            log("polls", n=len(ids))
        except Exception as e: log("polls", error=repr(e)[:300])
        time.sleep(20)


def mine(f, s):
    """Is this finding about something this run made (or one of the two samples it asked for)?"""
    t = json.dumps(f, default=str)
    return f"{P}-{s['run']}-" in t or f'"{s.get("fn")}"' in t or any(f'"{n}"' in t for n in s["roles"]) or (f["Title"].startswith("[SAMPLE]") or '"sample": true' in t or '\\"sample\\":true' in t) and f["Type"] in SAMPLES


def gone(f, codes):
    for _ in range(60):
        try: f()
        except ClientError as e:
            if e.response["Error"]["Code"] in codes: return True
            raise
        time.sleep(5)
    return False


def down():
    s = load(); gd, s3, iam, ev, sqs, lam = (c(x) for x in ("guardduty", "s3", "iam", "events", "sqs", "lambda")); say = lambda *a: print(now()[:19], *a, flush=True)
    ids = [i for p in gd.get_paginator("list_findings").paginate(DetectorId=s["detector"], FindingCriteria={"Criterion": {"service.archived": {"Equals": ["false"]}}}) for i in p["FindingIds"]]
    own = [f["Id"] for i in range(0, len(ids), 50) for f in gd.get_findings(DetectorId=s["detector"], FindingIds=ids[i:i + 50])["Findings"] if mine(f, s)]
    for i in range(0, len(own), 50): gd.archive_findings(DetectorId=s["detector"], FindingIds=own[i:i + 50])
    say(f"archived {len(own)} of {len(ids)} open findings (only ours)")
    def tagged(tags): return tags.get("Project") == TAG
    if s.get("list"):
        ref = dict(DetectorId=s["detector"], ThreatEntitySetId=s["list"])
        try:
            if tagged(gd.get_threat_entity_set(**ref).get("Tags", {})): gd.delete_threat_entity_set(**ref)
        except ClientError as e: say("threat list:", e.response["Error"]["Code"])
        left = 1
        for _ in range(120):
            left = s["list"] in gd.list_threat_entity_sets(DetectorId=s["detector"])["ThreatEntitySetIds"]
            if not left: break
            time.sleep(10)
        say("threat list gone:", not left)
    for p in s["plans"]:
        try:
            if tagged(gd.get_malware_protection_plan(MalwareProtectionPlanId=p).get("Tags", {})): gd.delete_malware_protection_plan(MalwareProtectionPlanId=p)
        except ClientError as e: say("plan:", e.response["Error"]["Code"])
    say("plans left:", sum(p in [x["MalwareProtectionPlanId"] for x in gd.list_malware_protection_plans().get("MalwareProtectionPlans", [])] for p in s["plans"]))
    for n in s["rules"]:
        try:
            if tagged({t["Key"]: t["Value"] for t in ev.list_tags_for_resource(ResourceARN=f"arn:aws:events:{REGION}:{ACCOUNT}:rule/{n}")["Tags"]}): ev.remove_targets(Rule=n, Ids=["q"]); ev.delete_rule(Name=n)
        except ClientError as e: say("rule", n, e.response["Error"]["Code"])
        say("rule gone", n, gone(lambda: ev.describe_rule(Name=n), {"ResourceNotFoundException"}))
    for q, url in s["queues"].items():
        try:
            if tagged(sqs.list_queue_tags(QueueUrl=url).get("Tags", {})): sqs.delete_queue(QueueUrl=url)
        except ClientError as e: say("queue", q, e.response["Error"]["Code"])
        say("queue gone", q, gone(lambda: sqs.get_queue_attributes(QueueUrl=url), {"AWS.SimpleQueueService.NonExistentQueue", "QueueDoesNotExist"}))
    if s.get("fn"):
        try:
            if tagged(lam.get_function(FunctionName=s["fn"]).get("Tags", {})): lam.delete_function(FunctionName=s["fn"])
        except ClientError as e: say("function:", e.response["Error"]["Code"])
        say("function gone", gone(lambda: lam.get_function(FunctionName=s["fn"]), {"ResourceNotFoundException"}))
    for n in s["roles"]:
        try:
            if tagged({t["Key"]: t["Value"] for t in iam.list_role_tags(RoleName=n)["Tags"]}):
                for p in iam.list_role_policies(RoleName=n)["PolicyNames"]: iam.delete_role_policy(RoleName=n, PolicyName=p)
                iam.delete_role(RoleName=n)
        except ClientError as e: say("role", n, e.response["Error"]["Code"])
        say("role gone", n, gone(lambda: iam.get_role(RoleName=n), {"NoSuchEntity"}))
    for b in s["buckets"]:
        try:
            if tagged({t["Key"]: t["Value"] for t in s3.get_bucket_tagging(Bucket=b)["TagSet"]}):
                for p in s3.get_paginator("list_objects_v2").paginate(Bucket=b):
                    if p.get("Contents"): s3.delete_objects(Bucket=b, Delete={"Objects": [{"Key": o["Key"]} for o in p["Contents"]]})
                s3.delete_bucket(Bucket=b)
        except ClientError as e: say("bucket", e.response["Error"]["Code"])
    left = [b for b in s["buckets"] if not gone(lambda: s3.head_bucket(Bucket=b), {"404", "NoSuchBucket"})]; say(f"buckets gone: {len(s['buckets']) - len(left)}/{len(s['buckets'])}")
    d = gd.get_detector(DetectorId=s["detector"]); d.pop("ResponseMetadata"); old = json.loads((W / "detector-before.json").read_text()); d = json.loads(json.dumps(d, default=str))
    def settings(x):      # some features report "now" as UpdatedAt, so compare everything else
        if isinstance(x, dict): return {k: settings(v) for k, v in x.items() if k != "UpdatedAt"}
        return [settings(v) for v in x] if isinstance(x, list) else x
    say("detector settings unchanged:", settings(d) == settings(old))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) == 2 else ""
    if cmd not in ("up", "run", "watch", "sample", "down"): sys.exit(__doc__)
    W.mkdir(parents=True, exist_ok=True); guard(); globals()[cmd]()
