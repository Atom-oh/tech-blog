#!/usr/bin/env bash
# 최근 3시간 동안 거부된 호출을 이유별로 센다. 사용법: reasons.sh <게이트웨이>   예: reasons.sh deny
# 기록은 계정이 함께 쓰는 aws/spans에 있다. 호출한 뒤 1~2분 지나야 보일 수 있다
set -euo pipefail
export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-ap-northeast-2} AWS_PAGER=
ID=$(aws logs start-query --log-group-name aws/spans --start-time $(($(date +%s) - 10800)) --end-time "$(date +%s)" --query queryId --output text --query-string '
filter name = "AgentCore.Policy.AuthorizeAction"
| filter attributes.aws.agentcore.policy.target_resource.id like "re-12-'"${1:?게이트웨이 이름}"'-"
| filter attributes.aws.agentcore.policy.authorization_decision = "DENY"
| stats count(*) as n by attributes.aws.agentcore.policy.authorization_reason')
while state=$(aws logs get-query-results --query-id "$ID" --query status --output text); [ "$state" = Running ] || [ "$state" = Scheduled ]; do sleep 1; done
[ "$state" = Complete ] || { echo "질의 실패: $state"; exit 1; }
aws logs get-query-results --query-id "$ID" --query 'results[*][*].value' --output text
