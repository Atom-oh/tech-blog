#!/usr/bin/env python3
"""measure_small.py의 단계마다 CloudWatch(AWS/S3/Files)의 바이트와 작업 수를 모은다. 사용법: collect_metrics.py <파일 시스템 ID> <small.jsonl>
단계가 시작한 분부터 3분을 더한다. S3와의 동기화가 한 일도 여기에 함께 잡힌다."""
import json, sys
from datetime import datetime, timedelta, timezone

import boto3

fs, cw = sys.argv[1], boto3.client("cloudwatch")
NAMES = ["DataReadBytes", "DataWriteBytes", "MetadataReadBytes", "MetadataWriteBytes"]
for r in map(json.loads, open(sys.argv[2])):
    t = datetime.fromtimestamp(r["start"] // 60 * 60, timezone.utc)
    row = {"phase": r["phase"], "sec": r["sec"]}
    for m in NAMES:
        p = cw.get_metric_statistics(Namespace="AWS/S3/Files", MetricName=m, Dimensions=[{"Name": "FileSystemId", "Value": fs}], StartTime=t, EndTime=t + timedelta(minutes=3), Period=60, Statistics=["Sum", "SampleCount", "Minimum"])["Datapoints"]
        row[m] = {"bytes": int(sum(x["Sum"] for x in p)), "ops": int(sum(x["SampleCount"] for x in p)), "min": min((x["Minimum"] for x in p), default=0)}
    print(json.dumps(row))
