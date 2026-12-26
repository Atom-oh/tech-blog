#!/usr/bin/env bash
# 지금 쓰는 일반 Lambda가 얼마나 바쁜지 CloudWatch에서 읽는다. 읽기만 한다. jq와 GNU date 필요(macOS라면 CloudShell에서 실행).
# 사용법: ./my-function.sh <함수 이름> [며칠, 기본 14, 최대 60]
set -euo pipefail
fn=${1:?함수 이름} days=${2:-14}
to=$(date -u +%FT%H:00:00Z) from=$(date -u -d "$(date -u +%FT%H:00:00Z) -$days days" +%FT%TZ)   # 정시에 맞춰야 한 시간 합계가 흔들리지 않는다
q() { aws cloudwatch get-metric-statistics --namespace AWS/Lambda --metric-name "$1" --statistics "$2" --dimensions "Name=FunctionName,Value=$fn" \
        --period 3600 --start-time "$from" --end-time "$to" --output json | jq "[.Datapoints[].$2] | $3 // 0"; }
calls=$(q Invocations Sum add) ms=$(q Duration Sum add) hour=$(q Duration Sum max) spike=$(q ConcurrentExecutions Maximum max)
memory=$(aws lambda get-function-configuration --function-name "$fn" --query MemorySize --output text)
[[ $calls != 0 ]] || { echo "$days일 동안 호출이 없습니다" >&2; exit 1; }
jq -rn --argjson c "$calls" --argjson ms "$ms" --argjson h "$hour" --argjson s "$spike" --argjson d "$days" --arg m "$memory" '
  ($ms / 1000 / ($d * 86400)) as $avg | ($h / 1000 / 3600) as $busy | def r2: . * 100 | round / 100;
  "평균 동시 실행      \($avg | r2)개",
  "가장 바쁜 한 시간   평균 \($busy | r2)개",
  "가장 몰린 순간      \($s)개",
  "",
  "python3 breakeven.py \\",
  "  --calls \($c / $d * 730 / 24 | round) --ms \($ms / $c | round) \\",
  "  --memory \($m) --peak \([$busy / $avg, 1] | max | . * 10 | round / 10) --ebs-gb 42"'
