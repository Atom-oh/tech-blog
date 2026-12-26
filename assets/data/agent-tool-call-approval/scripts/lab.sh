#!/usr/bin/env bash
# 실험 자원을 만들고 지운다. 사용법: lab.sh up | lab.sh down
# 스택 re-12 하나와 코드용 버킷 하나를 만든다. VPC, 공인 IP, 인증 없는 주소는 만들지 않는다.
set -euo pipefail
cd "$(dirname "$0")"
export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-ap-northeast-2} AWS_PAGER=
STACK=re-12
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET=re-12-code-$ACCOUNT-$AWS_DEFAULT_REGION
tag() { aws s3api get-bucket-tagging --bucket "$BUCKET" --expected-bucket-owner "$ACCOUNT" --query "TagSet[?Key=='Project'].Value | [0]" --output text 2>/dev/null || true; }

up() {
  # 같은 이름의 버킷을 남이 먼저 만들었으면 여기서 멈춘다(create-bucket이 실패한다)
  if ! aws s3api head-bucket --bucket "$BUCKET" --expected-bucket-owner "$ACCOUNT" >/dev/null 2>&1; then
    aws s3api create-bucket --bucket "$BUCKET" --create-bucket-configuration "LocationConstraint=$AWS_DEFAULT_REGION" >/dev/null
    aws s3api put-bucket-tagging --bucket "$BUCKET" --expected-bucket-owner "$ACCOUNT" --tagging 'TagSet=[{Key=Project,Value=re-12}]'
  fi
  local work; work=$(mktemp -d); trap 'rm -rf "$work"' RETURN
  python3 - "$work/code.zip" <<'PY'
import sys, zipfile
with zipfile.ZipFile(sys.argv[1], "w") as z:
    for name in ("tools.py", "shop.py"):
        info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
        info.external_attr = 0o644 << 16
        z.writestr(info, open(name, encoding="utf-8").read())
PY
  local key; key=code-$(sha256sum "$work/code.zip" | cut -c1-12).zip
  aws s3api put-object --bucket "$BUCKET" --expected-bucket-owner "$ACCOUNT" --key "$key" --body "$work/code.zip" >/dev/null
  python3 build_template.py "$ACCOUNT" "$AWS_DEFAULT_REGION" > "$work/template.json"
  # 처음에는 도구 네 개와 정책을 만들고, 그다음 정책은 그대로 둔 채 새 도구를 더한다
  for new in no yes; do
    aws cloudformation deploy --stack-name $STACK --template-file "$work/template.json" --s3-bucket "$BUCKET" --s3-prefix cfn \
      --capabilities CAPABILITY_NAMED_IAM --no-fail-on-empty-changeset --tags Project=re-12 \
      --parameter-overrides CodeBucket="$BUCKET" CodeKey="$key" NewTools=$new
  done
}

down() {
  # 이름이 같아도 이 실험의 태그가 없으면 지우지 않는다
  local owner
  if owner=$(aws cloudformation describe-stacks --stack-name $STACK --query "Stacks[0].Tags[?Key=='Project'].Value | [0]" --output text 2>&1); then
    [ "$owner" = re-12 ] || { echo "멈춤: 스택 $STACK 에 Project=re-12 태그가 없음"; return 1; }
    aws cloudformation delete-stack --stack-name $STACK
    aws cloudformation wait stack-delete-complete --stack-name $STACK || echo "스택 삭제가 끝나지 않음. 아래 확인을 보고 down을 다시 실행하세요"
  elif ! grep -q 'does not exist' <<< "$owner"; then
    echo "멈춤: 스택을 확인하지 못함: $owner"; return 1
  fi
  if [ "$(tag)" = re-12 ]; then aws s3 rb --force "s3://$BUCKET" >/dev/null; fi
  # 없어졌는지 하나씩 물어본다. 스택이 지워졌다는 말만 믿지 않는다
  local left=0
  check() { local out; out=$("${@:2}" 2>&1) || { echo "확인 실패: $1: $out"; left=1; return; }; if [ -n "$out" ] && [ "$out" != None ]; then echo "남음: $1: $out"; left=1; else echo "없음: $1"; fi; }
  check Gateway aws bedrock-agentcore-control list-gateways --query "items[?starts_with(name,'re-12-')].name" --output text
  check "정책 엔진" aws bedrock-agentcore-control list-policy-engines --query "policyEngines[?starts_with(name,'re_12_')].name" --output text
  check Lambda aws lambda list-functions --query "Functions[?starts_with(FunctionName,'re-12-')].FunctionName" --output text
  check DynamoDB aws dynamodb list-tables --query "TableNames[?starts_with(@,'re-12-')]" --output text
  check "IAM 역할" aws iam list-roles --query "Roles[?starts_with(RoleName,'re-12-')].RoleName" --output text
  check "로그 그룹" aws logs describe-log-groups --log-group-name-prefix /aws/lambda/re-12- --query 'logGroups[].logGroupName' --output text
  check 스택 aws cloudformation list-stacks --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE ROLLBACK_COMPLETE UPDATE_ROLLBACK_COMPLETE DELETE_IN_PROGRESS DELETE_FAILED --query "StackSummaries[?StackName=='$STACK'].StackStatus" --output text
  check "추적 연결" aws logs describe-deliveries --query "deliveries[?starts_with(deliverySourceName,'re-12-')].id" --output text
  check "추적 원본" aws logs describe-delivery-sources --query "deliverySources[?starts_with(name,'re-12-')].name" --output text
  check "추적 목적지" aws logs describe-delivery-destinations --query "deliveryDestinations[?starts_with(name,'re-12-')].name" --output text
  check S3 aws s3api list-buckets --query "Buckets[?starts_with(Name,'re-12-')].Name" --output text
  return $left
}

case "${1:-}" in up) up;; down) down;; *) echo "사용법: $0 up | down"; exit 2;; esac
