#!/usr/bin/env python3
"""fetch.py <label>: read OUR lookups of one round from the query log and join them with the answer key. The filter runs inside CloudWatch Logs
(our server's instance ID and the exact names of the round), so lookups made by anyone else in the VPC are never downloaded."""
import json, os, pathlib, sys, time, warnings
warnings.filterwarnings("ignore")
import boto3

out = pathlib.Path(os.environ["WORKDIR"], "out/rounds"); l = sys.argv[1]
key = [json.loads(x) for x in open(out / f"{l}.key.jsonl")]; sent = json.loads((out / f"{l}.sent.json").read_text().split("\n")[0])
logs = boto3.client("logs", region_name=os.environ.get("AWS_REGION", "ap-northeast-2")); want = {(q["name"].lower() + ".", q["type"]): q for q in key}
pat = '{ $.srcids.instance = "%s" }' % os.environ["CLOSED"]; seen = {}
deadline = time.time() + int(os.environ.get("WAIT", 240))
while True:
    for p in logs.get_paginator("filter_log_events").paginate(logGroupName=f"/{os.environ['P']}/dns", startTime=(sent["start"] - 5) * 1000, endTime=(sent["end"] + 30) * 1000, filterPattern=pat):
        for e in p["events"]:
            m = json.loads(e["message"]); k = (m["query_name"].lower(), m["query_type"])
            if k in want: seen[k] = m
    if len(seen) == len(want) or time.time() > deadline: break
    time.sleep(8)
groups = {os.environ[k]: k[3:] for k in os.environ if k.startswith("RG_")}
with open(out / f"{l}.joined.jsonl", "w") as f:
    for k, q in want.items():
        m = seen.get(k); r = {**q, "code": sent["codes"][q["i"]], "logged": m is not None}
        if m: r.update({x: m[x] for x in m if x.startswith("firewall") and x != "firewall_rule_group_id"}, group=groups.get(m.get("firewall_rule_group_id"), "OTHER" if m.get("firewall_rule_group_id") else None), rcode=m["rcode"])
        f.write(json.dumps(r) + "\n")
print(l, "unique", len(want), "logged", len(seen))
