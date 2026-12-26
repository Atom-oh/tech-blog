#!/usr/bin/env bash
# CPUUtilization as Auto Scaling sees it (1-minute detailed monitoring), one JSON line per server and minute.
. "$(dirname "$0")/env.sh"; : > "$OUT/cloudwatch.jsonl"
while read -r _ n _ _ s _; do i=${s#server=}; [[ $i == i-* ]] || continue
  aws cloudwatch get-metric-statistics --namespace AWS/EC2 --metric-name CPUUtilization --dimensions "Name=InstanceId,Value=$i" --start-time "$(date -u -d '-8 hours' +%FT%TZ)" --end-time "$(date -u +%FT%TZ)" --period 60 --statistics Average --output json |
    jq -c --arg n "$n" '.Datapoints[] | {server: $n, minute: (.Timestamp | sub("\\+00:00$"; "Z") | fromdateiso8601), cpu: .Average}' >> "$OUT/cloudwatch.jsonl"
done < <(grep -v FAILED "$OUT/launch.txt")
wc -l < "$OUT/cloudwatch.jsonl"
