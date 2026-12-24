#!/usr/bin/env python3
"""Does Amazon Linux 2023 announce a live patch for a CVE? Reads the public repository metadata; needs no AWS account and changes nothing.
usage: livepatch-feed.py CVE-2026-145930 [region]"""
import gzip, sys, time, urllib.request
import xml.etree.ElementTree as ET

CVE, REGION = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "ap-northeast-2"
BASE = f"https://al2023-repos-{REGION}-de612dc2.s3.dualstack.{REGION}.amazonaws.com/kernel-livepatch/mirrors/al2023"
R = "{http://linux.duke.edu/metadata/repo}"


def get(url):
    with urllib.request.urlopen(url, timeout=30) as r: return r.read()


print(time.strftime("checked at %FT%TZ", time.gmtime()), REGION)
for arch in ("aarch64", "x86_64"):
    repo = get(f"{BASE}/{arch}/mirror.list").decode().split()[0].rstrip("/")
    md = ET.fromstring(get(f"{repo}/repodata/repomd.xml"))
    href = next(d.find(R + "location").get("href") for d in md.iter(R + "data") if d.get("type") == "updateinfo")
    updates = list(ET.fromstring(gzip.decompress(get(f"{repo}/{href}"))).iter("update"))
    hits = [u.findtext("id") for u in updates if any(x.get("id") == CVE for x in u.iter("reference"))]
    newest = max(updates, key=lambda u: u.find("issued").get("date"))
    print(f"{arch}: {len(updates)} live patch advisories, newest issued {newest.find('issued').get('date')}; {CVE}: {', '.join(hits) or 'none'}")
