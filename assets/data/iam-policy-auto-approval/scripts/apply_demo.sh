#!/usr/bin/env bash
# 역할 하나(re-08-orders)를 만들어 읽기 → 검사 → 승인된 파일만 붙이기를 해 보고 지운다.
# 역할은 Lambda만 맡을 수 있고, 정책은 AWS 문서용 예시 버킷 이름만 가리킨다.
set -euo pipefail
cd "$(dirname "$0")/.."; export AWS_PAGER="" PYTHONWARNINGS=ignore
ROLE=re-08-orders; W=$(mktemp -d); MADE=
clean() {
  if [ -n "$MADE" ]; then
    aws iam delete-role-policy --role-name $ROLE --policy-name app || true
    aws iam delete-role --role-name $ROLE
    if aws iam get-role --role-name $ROLE > "$W/left" 2>&1 || ! grep -q NoSuchEntity "$W/left"; then
      echo "지워졌는지 확인하지 못했습니다: $ROLE"
    else
      echo "역할 삭제 확인: NoSuchEntity"
    fi
  fi
  rm -rf "$W"
}
trap clean EXIT
jq .current cases/A13.json > "$W/trust.json"; jq .current cases/A01.json > "$W/first.json"
aws iam create-role --role-name $ROLE --assume-role-policy-document "file://$W/trust.json" --tags Key=Project,Value=re-08 --query Role.RoleName --output text
MADE=1
aws iam put-role-policy --role-name $ROLE --policy-name app --policy-document "file://$W/first.json"
can() { aws iam simulate-principal-policy --policy-source-arn "$(aws iam get-role --role-name $ROLE --query Role.Arn --output text)" \
  --action-names s3:GetObject --resource-arns arn:aws:s3:::amzn-s3-demo-reports/w1.csv --query 'EvaluationResults[0].EvalDecision' --output text; }
for i in 1 2 3 4 5 6 7 8 9 10; do aws iam get-role-policy --role-name $ROLE --policy-name app >/dev/null 2>&1 && break; sleep 2; done
echo "붙이기 전: $(can)"

# ---- 본문에 실은 부분
aws iam get-role-policy --role-name $ROLE --policy-name app --query PolicyDocument --output json > "$W/current.json"
python3 scripts/make_policy.py intents/A01.json --current "$W/current.json" > "$W/proposed.json"
if python3 scripts/check_policy.py --type identity --current "$W/current.json" --proposed "$W/proposed.json"; then
  aws iam put-role-policy --role-name $ROLE --policy-name app --policy-document "file://$W/proposed.json"
else
  echo "자동으로 붙이지 않음 (종료 코드 $?)"
fi
# ----
for i in 1 2 3 4 5 6 7 8 9 10; do R=$(can); [ "$R" = allowed ] && break; sleep 2; done
echo "붙인 뒤: $R"
