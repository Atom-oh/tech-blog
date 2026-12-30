#!/usr/bin/env python3
"""Collect and mask WAF logs, run the article's queries, and summarize the measurements.

  analyze.py collect   CloudWatch Logs -> measured/waf-logs-{cf,alb}.jsonl.gz (identifiers masked)
  analyze.py insights  run queries/*.cwl on both log groups -> measured/insights.txt
  analyze.py athena    run queries/*.sql on the S3 logs -> measured/athena.txt
  analyze.py summary   measured/client/*.jsonl + masked logs -> measured/summary.json (no AWS call)
"""
import collections
import gzip
import json
import re
import sys
import time
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
MEASURED, QUERIES, RESULTS = LAB / "measured", LAB / "queries", LAB / "results"
REGIONS = {"cf": "us-east-1", "alb": "ap-northeast-2"}
KEEP_HEADERS = {"user-agent", "content-type", "content-length", "x-lab-case", "x-lab-key"}


def state():
    return json.loads((RESULTS / "state.json").read_text())


IP_ALIASES = {}


def ip_alias(ip):
    """A documentation address (RFC 5737) per distinct real address, so grouping survives masking."""
    if ip.startswith("203.0.113."):
        return ip
    return IP_ALIASES.setdefault(ip, f"203.0.113.{len(IP_ALIASES) % 254 + 1}")


def mask_text(text):
    """Last line of defence for query output and anything not masked field by field."""
    text = re.sub(r"arn:aws:[^\s\"'|]+", "arn:aws:MASKED", text)
    text = re.sub(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])", lambda m: ip_alias(m.group()), text)
    text = re.sub(r"[a-z0-9]+\.cloudfront\.net", "dEXAMPLE.cloudfront.net", text)
    return re.sub(r"(?<![\d.])\d{12}(?![\d])", "111122223333", text)


def mask_record(r, n):
    r = dict(r)
    acl = "cf" if r.get("httpSourceName") == "CF" else "alb"
    r["webaclId"] = f"MASKED/blog-wafbody-{acl}"
    r["httpSourceId"] = "MASKED"
    for key in ("ja3Fingerprint", "ja4Fingerprint"):
        if key in r:
            r[key] = "MASKED"
    req = dict(r["httpRequest"])
    req.update(clientIp=ip_alias(req["clientIp"]), requestId=f"MASKED-{n}")
    if "host" in req:
        req["host"] = "dEXAMPLE.cloudfront.net"
    req["headers"] = [{"name": h["name"], "value": h["value"] if h["name"].lower() in KEEP_HEADERS else "MASKED"}
                      for h in req["headers"]]
    r["httpRequest"] = req
    return r


def collect():
    import boto3
    MEASURED.mkdir(exist_ok=True)
    for acl, region in REGIONS.items():
        logs = boto3.client("logs", region_name=region)
        records = []
        for page in logs.get_paginator("filter_log_events").paginate(logGroupName=f"aws-waf-logs-blog-wafbody-{acl}"):
            records += [json.loads(e["message"]) for e in page["events"]]
        records.sort(key=lambda r: r["timestamp"])
        lines = [mask_text(json.dumps(mask_record(r, i))) for i, r in enumerate(records)
                 if header(r, "x-lab-case") not in (None, "probe", "smoke")]
        with gzip.GzipFile(MEASURED / f"waf-logs-{acl}.jsonl.gz", "wb", mtime=0) as f:
            f.write(("\n".join(lines) + "\n").encode())
        print(acl, len(records), "records,", len(lines), "kept")


def header(record, name):
    return next((h["value"] for h in record["httpRequest"]["headers"] if h["name"].lower() == name), None)


def table(columns, rows):
    widths = [max(len(c), *(len(r[i]) for r in rows)) if rows else len(c) for i, c in enumerate(columns)]
    fmt = lambda cells: "  ".join(c.ljust(w) for c, w in zip(cells, widths)).rstrip()
    return "\n".join([fmt(columns)] + [fmt(r) for r in rows] + [f"({len(rows)} rows)"])


def insights():
    import boto3
    out = []
    for path in sorted(QUERIES.glob("*.cwl")):
        query = path.read_text()
        for acl, region in REGIONS.items():
            logs = boto3.client("logs", region_name=region)
            qid = logs.start_query(logGroupName=f"aws-waf-logs-blog-wafbody-{acl}", startTime=int(time.time()) - 86400,
                                   endTime=int(time.time()), queryString=query)["queryId"]
            while True:
                got = logs.get_query_results(queryId=qid)
                if got["status"] not in ("Scheduled", "Running"):
                    break
                time.sleep(2)
            assert got["status"] == "Complete", (path.name, acl, got["status"])
            rows = [{f["field"]: f["value"] for f in row if f["field"] != "@ptr"} for row in got["results"]]
            columns = list(dict.fromkeys(k for r in rows for k in r))
            out.append(f"== {path.name} [{acl}]\n" + table(columns, [[r.get(c, "") for c in columns] for r in rows[:15]])
                       + ("\n(first 15 shown)" if len(rows) > 15 else ""))
            print(out[-1], flush=True)
    (MEASURED / "insights.txt").write_text(mask_text("\n\n".join(out)) + "\n")


def athena():
    import boto3
    s = state()
    client = boto3.client("athena", region_name="us-east-1")

    def run(sql):
        qid = client.start_query_execution(QueryString=sql, ResultConfiguration={
            "OutputLocation": f"s3://{s['bucket']}/athena-results/"})["QueryExecutionId"]
        while True:
            q = client.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]
            if q["State"] not in ("QUEUED", "RUNNING"):
                break
            time.sleep(2)
        if q["State"] != "SUCCEEDED":
            raise SystemExit(f"{q['State']}: {q.get('StateChangeReason')}\n{sql}")
        rows = client.get_query_results(QueryExecutionId=qid)["ResultSet"]["Rows"]
        return [[c.get("VarCharValue", "") for c in row["Data"]] for row in rows]

    out = []
    for path in sorted(QUERIES.glob("*.sql")):
        sql = path.read_text().replace("<LOG_BUCKET>", s["bucket"]).replace("<ACCOUNT_ID>", s["account"])
        for statement in [x.strip() for x in sql.split(";") if x.strip()]:
            rows = run(statement)
            if not statement.lstrip("-\n ").upper().startswith("CREATE") and rows:
                out.append(f"== {path.name}\n" + table(rows[0], rows[1:16]))
                print(out[-1], flush=True)
    (MEASURED / "athena.txt").write_text(mask_text("\n\n".join(out)) + "\n")


def summarize(measured=MEASURED):
    records = {}
    for acl in REGIONS:
        with gzip.open(measured / f"waf-logs-{acl}.jsonl.gz", "rt") as f:
            for line in f:
                r = json.loads(line)
                records[(acl, header(r, "x-lab-case"))] = r
    out = {}
    for path in sorted((measured / "client").glob("*.jsonl")):
        cases = collections.OrderedDict()
        for line in path.read_text().splitlines():
            row = json.loads(line)
            phase, acl = row["phase"], row["acl"]
            case_id = f"{phase}.{row['case']}.{row['rep']}"
            origin = row.get("origin")
            entry = {"sent_len": row["sent_len"], "status": row["status"], "blocked_by": row["blocked_by"],
                     "origin_len": origin["len"] if origin else None,
                     "origin_same_bytes": origin["sha256"] == row["sent_sha256"] if origin else None}
            log = records.get((acl, case_id))
            if log:
                entry.update(matched=sorted(x["ruleId"] for x in log["nonTerminatingMatchingRules"]
                                            if x["ruleId"] not in ("lab-stamp", "crs")),
                             oversize_fields=log.get("oversizeFields", []),
                             body_size=log.get("requestBodySize"),
                             inspected=log.get("requestBodySizeInspectedByWAF"),
                             crs=sorted(x["name"].split(":")[-1] for x in log.get("labels", [])
                                        if "core-rule-set" in x["name"]))
                if entry["blocked_by"] is None and log["action"] != "ALLOW" or entry["blocked_by"] and log["action"] != "BLOCK":
                    entry["mismatch"] = log["action"]
            key = json.dumps(entry, sort_keys=True)
            cases.setdefault(row["case"], collections.Counter())[key] += 1
        out[path.stem] = {name: [dict(json.loads(k), n=n) for k, n in c.items()] for name, c in cases.items()}
    return out


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "summary":
        text = json.dumps(summarize(), indent=1, sort_keys=True)
        (MEASURED / "summary.json").write_text(text + "\n")
        print(len(text))
    elif command in ("collect", "insights", "athena"):
        {"collect": collect, "insights": insights, "athena": athena}[command]()
    else:
        sys.exit(__doc__)
