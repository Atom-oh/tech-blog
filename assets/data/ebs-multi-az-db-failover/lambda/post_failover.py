"""EBS Failover Notification → record arrival delay and notify. Not on the recovery path (delivery can take minutes)."""
import json, os, time
from datetime import datetime
import boto3

sns = boto3.client("sns")


def delay_s(ev: dict, now: float) -> float | None:
    end = ev.get("detail", {}).get("endTime")
    if not end:
        return None
    return round(now - datetime.fromisoformat(end.replace("Z", "+00:00")).timestamp(), 1)


def handler(ev, _ctx):
    now = time.time()
    rec = {"status": ev.get("detail", {}).get("status"), "endTime": ev.get("detail", {}).get("endTime"), "arrival_delay_s": delay_s(ev, now), "received": now}
    print(json.dumps(rec))
    sns.publish(TopicArn=os.environ["TOPIC_ARN"], Subject="EBS failover " + str(rec["status"]), Message=json.dumps(ev.get("detail", {}), default=str)[:200000])
    return rec
