#!/usr/bin/env python3
"""What Inspector says about each lab image: scan status, first scan time, tags. Read only. Usage: image-coverage.py <images.tsv> > image-coverage.jsonl   (run soon after the push: a rescan moves the time)"""
import json, os, subprocess, sys
for l in open(sys.argv[1]):
    t, ref, digest, pushed, _ = l.rstrip("\n").split("\t"); repo = ref.split(":")[0]
    f = {"ecrRepositoryName": [{"comparison": "EQUALS", "value": repo}], "resourceType": [{"comparison": "EQUALS", "value": "AWS_ECR_CONTAINER_IMAGE"}]}
    d = json.loads(subprocess.run(["aws", "inspector2", "list-coverage", "--filter-criteria", json.dumps(f), "--output", "json"], capture_output=True, text=True, check=True).stdout)
    c = next((x for x in d["coveredResources"] if x["resourceId"].endswith(digest)), {}); s = c.get("scanStatus", {})
    print(json.dumps({"target": t, "digest": digest, "pushed": pushed, "scanned": c.get("lastScannedAt"), "status": s.get("statusCode"), "reason": s.get("reason"), "image": (c.get("resourceMetadata") or {}).get("ecrImage")}))
