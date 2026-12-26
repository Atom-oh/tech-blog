#!/usr/bin/env bash
# GuardDuty findings for this lab's own instances only. Usage: findings.sh <name>...
. "$(dirname "$0")/env.sh"; D=$(aws guardduty list-detectors --query 'DetectorIds[0]' --output text); ids=$(for s in "$@"; do echo "${!s}"; done | python3 -c 'import sys,json;print(json.dumps(sys.stdin.read().split()))')
f=$(aws guardduty list-findings --detector-id "$D" --finding-criteria "{\"Criterion\":{\"resource.instanceDetails.instanceId\":{\"Eq\":$ids}}}" --query 'FindingIds' --output json); echo "$(now) servers=$# findings=$(jq length <<<"$f")"
[ "$(jq length <<<"$f")" = 0 ] || aws guardduty get-findings --detector-id "$D" --finding-ids "$f" --output json | jq -c '.Findings[] | {type:.Type, severity:.Severity, instance:.Resource.InstanceDetails.InstanceId, first:.Service.EventFirstSeen, last:.Service.EventLastSeen, count:.Service.Count, process:.Service.RuntimeDetails.Process.ExecutablePath, context:.Service.RuntimeDetails.Context}'
