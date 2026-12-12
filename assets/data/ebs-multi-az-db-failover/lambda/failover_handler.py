"""Managed backup path: EC2 state-change (or alarm) event → FailoverVolumes → SSM take-over on the standby."""
import json, os, time
import boto3

ec2 = boto3.client("ec2"); ssm = boto3.client("ssm")


def primary_from_event(ev: dict) -> str | None:
    d = ev.get("detail", {})
    if ev.get("detail-type") == "EC2 Instance State-change Notification":
        return d.get("instance-id") if d.get("state") in ("stopping", "shutting-down", "stopped") else None
    if ev.get("detail-type") == "CloudWatch Alarm State Change" and d.get("state", {}).get("value") == "ALARM":
        for m in d.get("configuration", {}).get("metrics", []):
            dims = m.get("metricStat", {}).get("metric", {}).get("dimensions", {})
            if "InstanceId" in dims:
                return dims["InstanceId"]
    return None


def handler(ev, _ctx):
    t_recv = time.time()
    iid = primary_from_event(ev)
    out = {"received": t_recv, "event_time": ev.get("time"), "primary": iid}
    if not iid or iid != os.environ["PRIMARY_INSTANCE_ID"] or os.environ.get("ENABLED") != "true":
        out["action"] = "ignored"; print(json.dumps(out)); return out
    try:
        ec2.failover_volumes(InstanceId=iid, SourceActiveAvailabilityZone=os.environ["SOURCE_AZ"])
        out["failover"] = "done"
    except ec2.exceptions.ClientError as e:
        out["failover"] = "already" if e.response["Error"]["Code"] == "IncorrectState" else e.response["Error"]["Code"]
    out["failover_returned"] = time.time()
    if out["failover"] in ("done", "already"):
        ssm.send_command(InstanceIds=[os.environ["STANDBY_INSTANCE_ID"]], DocumentName="AWS-RunShellScript",
                         Parameters={"commands": ["cd /opt/bench && PYTHONPATH=/opt/bench BENCH_CFG=/etc/bench/watchdog.env /opt/bench/venv/bin/python -m ctl.takeover --after-failover"]})
    print(json.dumps(out)); return out
