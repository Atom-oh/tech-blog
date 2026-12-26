#!/usr/bin/env python3
"""Ask Inspector to export SBOMs for THIS LAB's servers or images only, wait, download them, and print how long each step took.
Usage: sbom-export.py <servers|images> <output dir>      Needs BUCKET, KEY (KMS key ARN), P, TAG, REPOS (set by env.sh)."""
import datetime, json, os, subprocess, sys, time

E = os.environ


def aws(*a):
    r = subprocess.run(["aws", *a, "--output", "json"], capture_output=True, text=True)
    if r.returncode: raise SystemExit(r.stderr.strip())
    return json.loads(r.stdout or "{}")


kind, out = sys.argv[1:3]; repos = E["REPOS"].split()
# A filter takes at most ten values, so eleven repositories need two reports.
filters = [{"ec2InstanceTags": [{"comparison": "EQUALS", "key": "Project", "value": E["TAG"]}]}] if kind == "servers" else \
          [{"ecrRepositoryName": [{"comparison": "EQUALS", "value": f"{E['P']}/{r}"} for r in repos[i:i + 10]]} for i in range(0, len(repos), 10)]
t0 = time.time(); start = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds"); states = []; os.makedirs(out, exist_ok=True)
for flt in filters:   # one report at a time
    rid = aws("inspector2", "create-sbom-export", "--report-format", "CYCLONEDX_1_4", "--resource-filter-criteria", json.dumps(flt),
              "--s3-destination", f"bucketName={E['BUCKET']},keyPrefix=sbom,kmsKeyArn={E['KEY']}")["reportId"]
    while (s := aws("inspector2", "get-sbom-export", "--report-id", rid))["status"] == "IN_PROGRESS": time.sleep(3)
    states.append([s["status"], s.get("errorMessage"), round(time.time() - t0, 1)])
    if s["status"] == "SUCCEEDED": subprocess.run(["aws", "s3", "cp", "--recursive", "--quiet", f"s3://{E['BUCKET']}/", out, "--exclude", "*", "--include", f"*{rid}*"], check=True)
n = sum(f.endswith(".json") for _, _, fs in os.walk(out) for f in fs)
print(json.dumps({"start": start, "kind": kind, "reports": states, "total_s": round(time.time() - t0, 1), "files": n}))
