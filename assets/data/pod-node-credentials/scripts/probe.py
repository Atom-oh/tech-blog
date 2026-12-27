#!/usr/bin/env python3
"""파드 안에서 도는 탐침. 자격 증명 값은 메모리에만 두고 역할 이름, 발급 시각, 성공 여부만 출력한다.
  probe.py once <폴더>          메타데이터에 닿는지, 어느 역할이 되는지, 시험용 버킷의 폴더를 읽는지 한 번 본다
  probe.py watch <간격> <초>     처음 받은 자격 증명(old), 매번 새로 받은 것(new), SDK가 알아서 관리하는 것(sdk)으로 계속 부른다
  probe.py gap <초>             시작하자마자 0.1초 간격으로 메타데이터에 닿는지 본다
  probe.py flips <초>           0.1초 간격으로 보다가 닿음과 막힘이 바뀐 순간만 적는다"""
import datetime, json, os, sys, threading, time, urllib.error, urllib.request

START, IMDS, BUCKET = time.time(), "http://169.254.169.254/latest/", os.environ.get("BUCKET", "")
ROLES = "meta-data/iam/security-credentials/"


def say(**kw):
    print(json.dumps({"t": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds")[:-6] + "Z", **kw}, ensure_ascii=False), flush=True)


def call(path, method="GET", headers={}, timeout=2.0):
    try:
        with urllib.request.urlopen(urllib.request.Request(IMDS + path, method=method, headers=headers), timeout=timeout) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""
    except OSError:
        return "no-answer", ""


def token(timeout=2.0):
    return call("api/token", "PUT", {"X-aws-ec2-metadata-token-ttl-seconds": "60"}, timeout)


def client(name, session=None):
    import boto3
    from botocore.config import Config
    return (session or boto3.Session()).client(name, config=Config(connect_timeout=2, read_timeout=3, retries={"total_max_attempts": 1}))


def attempt(fn):
    try:
        fn(); return "ok"
    except Exception as e:
        return getattr(e, "response", {}).get("Error", {}).get("Code") or type(e).__name__


def once(folder):
    v2, tok = token()
    v1, _ = call(ROLES)
    who = {}
    def me():
        who["role"] = client("sts").get_caller_identity()["Arn"].split("/")[1]
    attempt(me)
    s3 = attempt(lambda: client("s3").get_object(Bucket=BUCKET, Key=folder + "/fake.txt")["Body"].read())
    say(imdsv2=v2, imdsv1=v1, role=who.get("role"), read=folder, s3=s3)


def from_imds():
    """지금 메타데이터가 주는 자격 증명으로 만든 세션과 그 발급·만료 시각"""
    import boto3
    s, tok = token()
    if s != 200: return None, None, None
    h = {"X-aws-ec2-metadata-token": tok}
    c = json.loads(call(ROLES + call(ROLES, headers=h)[1].split()[0], headers=h)[1])
    return boto3.Session(c["AccessKeyId"], c["SecretAccessKey"], c["Token"]), c["LastUpdated"], c["Expiration"]


def watch(every, seconds):
    old, issued, expires = from_imds()
    say(event="start", issued=issued, expires=expires)
    region = os.environ["AWS_DEFAULT_REGION"]
    calls = {"s3": lambda c: c.get_object(Bucket=BUCKET, Key="node/fake.txt")["Body"].read(),
             "ecr": lambda c: c.get_authorization_token() and None,
             "ec2": lambda c: c.describe_instances(MaxResults=5) and None}
    end = time.time() + seconds

    def loop(kind, service, get, extra=lambda: {}):
        n = 0
        while time.time() < end:
            begun = time.time()
            r = attempt(lambda: calls[service](get()))
            say(kind=kind, api=service, r=r, ms=round((time.time() - begun) * 1000), **extra())
            n += 1; time.sleep(max(0, every - (time.time() - begun)))
    jobs = []
    for s in calls:
        c = client(s, old); jobs.append(threading.Thread(target=loop, args=("old", s, lambda c=c: c)))
    sdk = client("s3"); jobs.append(threading.Thread(target=loop, args=("sdk", "s3", lambda: sdk)))
    seen = {}
    def fresh():
        s, seen["issued"], seen["expires"] = from_imds()
        if s is None: raise RuntimeError("no IMDS")
        return client("s3", s)
    jobs.append(threading.Thread(target=loop, args=("new", "s3", fresh, lambda: dict(seen))))
    for j in jobs: j.start()
    for j in jobs: j.join()


def gap(seconds):
    first = last = None; n = ok = 0
    while time.time() - START < seconds:
        at = time.time() - START
        s, _ = token(.4); n += 1
        if s == 200: ok += 1; first = at if first is None else first; last = at
        time.sleep(.1)
    say(event="gap", tries=n, ok=ok, first=first and round(first, 2), last=last and round(last, 2))


def flips(seconds):
    was = None
    while time.time() - START < seconds:
        at = time.time(); now = token(.4)[0] == 200
        if now != was: say(event="flip", reach=now, at=round(at, 3)); was = now
        time.sleep(.1)


mode, *a = sys.argv[1:]
{"once": once, "watch": lambda e, s: watch(float(e), float(s)), "gap": lambda s: gap(float(s)), "flips": lambda s: flips(float(s))}[mode](*a)
