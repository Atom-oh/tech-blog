#!/usr/bin/env python3
"""시험 목적지를 고른다. 시험할 VPC의 밖에서 실행해야 한다(안에서 조회하면 그 IP가 이미 "조회된 IP"가 된다).
사용법: make-targets.py > $WORKDIR/targets.json"""
import json, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

QUIET, ROTATING, NEED = "s3.ca-central-1.amazonaws.com", "s3.ap-northeast-1.amazonaws.com", 44
dig = lambda n, *a: sorted(x for x in subprocess.run(["dig", "+short", *a, n, "A"], capture_output=True, text=True).stdout.split() if x[:1].isdigit())
spoof = {n: dig(n)[0] for n in ("www.howsmyssl.com", "httpbin.org", "tls-ech.dev")}
fixed = {n: dig(n) for n in ("example.com", "example.org", "badssl.com", "crypto.cloudflare.com", "public.tls-ech.dev")}
# 캐시를 거치지 않으려고 그 이름을 관리하는 DNS 서버에 직접, 20개씩 함께 묻는다
ns = subprocess.run(["dig", "+short", "NS", QUIET], capture_output=True, text=True).stdout.split()[0]
quiet = []
for _ in range(30):
    if len(quiet) >= NEED: break
    with ThreadPoolExecutor(20) as pool:
        for ips in pool.map(lambda _: dig(QUIET, f"@{ns}"), range(20)): quiet += [x for x in ips if x not in quiet]
    time.sleep(.5)
if len(quiet) < NEED: sys.exit(f"조용한 IP가 모자람: {len(quiet)}")
s3 = [p["ip_prefix"] for p in json.load(urllib.request.urlopen("https://ip-ranges.amazonaws.com/ip-ranges.json"))["prefixes"]
      if p["service"] == "S3" and p["region"] in ("ap-northeast-1", "ca-central-1")]
json.dump({"allowed": "example.com", "denied": "example.org", "spoof": spoof, "shared": ["example.com", "www.example.com"], "rotating": ROTATING, "quiet": QUIET,
           "quiet_ips": quiet[:NEED], "cidrs": s3 + [f"{i}/32" for v in list(fixed.values()) + [list(spoof.values())] for i in v]}, sys.stdout, indent=1)
