#!/usr/bin/env bash
# ./lab.sh up | guard <분> | scale <최소> <최대> | status | fleet | watch <출력> | down
set -euo pipefail
export AWS_PAGER="" AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-ap-northeast-2}"
cd "$(dirname "$0")"
LAB=re-24-lab GUARD=re-24-guard TAG=re-24
now() { date -u +%FT%TZ; }
say() { echo "$(now) $*"; }

guard() {   # 지금부터 N분 뒤 클라우드가 실험 스택을 지운다. 20분마다 두 시간 동안 다시 시도
  aws cloudformation deploy --stack-name $GUARD --template-file guard.yaml --capabilities CAPABILITY_NAMED_IAM --tags Project=$TAG \
    --no-fail-on-empty-changeset --parameter-overrides "StartAt=$(date -u -d "+$1 min" +%FT%T.000Z)" "EndAt=$(date -u -d "+$(($1 + 120)) min" +%FT%T.000Z)" >/dev/null
  say "자동 삭제 시각: $(aws scheduler get-schedule --name $GUARD --query StartDate --output text)"
}
fleet() {   # 관리형 인스턴스는 기본 조회에서 숨겨진다
  aws ec2 describe-instances --include-managed-resources --filters "Name=tag:Project,Values=$TAG" \
    --query 'Reservations[].Instances[].[InstanceId,InstanceType,State.Name,LaunchTime,Placement.AvailabilityZone,PublicIpAddress]' --output text
}
tagged() {  # 이름만 같은 남의 스택은 건드리지 않는다. 없으면 "없음"
  local out
  if out=$(aws cloudformation describe-stacks --stack-name "$1" --query "Stacks[0].Tags[?Key=='Project']|[0].Value" --output text 2>&1); then echo "$out"
  elif [[ $out == *"does not exist"* ]]; then echo 없음; else echo "$out" >&2; return 1; fi
}
ours() {    # 이름이 같은 남의 스택이 있으면 올리지도, 예약하지도 않는다
  local s t; for s in $LAB $GUARD; do t=$(tagged $s); [[ $t == 없음 || $t == "$TAG" ]] || { echo "$s: Project 태그가 $TAG가 아니라 멈춤" >&2; exit 1; }; done
}
case "${1:-}" in
up)
  ours
  : "${VPC_NAME:?VPC의 Name 태그}" "${SUBNET_NAMES:?서브넷의 Name 태그(쉼표로 구분)}"
  read -r vpc cidr <<<"$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$VPC_NAME" --query 'Vpcs[].[VpcId,CidrBlock]' --output text)"
  subnets=$(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$vpc" "Name=tag:Name,Values=$SUBNET_NAMES" --query 'Subnets[?MapPublicIpOnLaunch==`false`].SubnetId' --output text | tr '\t' ,)
  [[ $vpc == vpc-* && $subnets == subnet-* ]] || { echo "VPC나 서브넷을 찾지 못함" >&2; exit 1; }
  guard "${GUARD_MINUTES:-150}"             # 인스턴스보다 먼저 만든다
  python3 - <<'P' > .lab.rendered.yaml
import json
print(open("lab.yaml").read().replace("__CODE__", json.dumps(open("function/index.js").read(), ensure_ascii=False)))
P
  if [[ $(aws cloudformation describe-stacks --stack-name $LAB --query 'Stacks[0].StackStatus' --output text 2>/dev/null) == ROLLBACK_COMPLETE && $(tagged $LAB) == "$TAG" ]]; then
    aws cloudformation delete-stack --stack-name $LAB; aws cloudformation wait stack-delete-complete --stack-name $LAB; say "실패한 스택을 지움"
  fi
  say "배포 시작"
  aws cloudformation deploy --stack-name $LAB --template-file .lab.rendered.yaml --capabilities CAPABILITY_NAMED_IAM --tags Project=$TAG \
    --parameter-overrides "VpcId=$vpc" "VpcCidr=$cidr" "SubnetIds=$subnets" "InstanceType=${INSTANCE_TYPE:-m8g.large}" "MaxVCpu=${MAX_VCPU:-12}" "Slots=${SLOTS:-16}" >/dev/null
  say "배포 끝"; fleet ;;
guard) ours; guard "$2" ;;
scale)
  aws lambda put-function-scaling-config --function-name re-24-managed --qualifier '$LATEST.PUBLISHED' --function-scaling-config "MinExecutionEnvironments=$2,MaxExecutionEnvironments=$3" >/dev/null
  say "실행 환경 최소 $2, 최대 $3" ;;
fleet) fleet ;;
watch) while :; do   # 15초마다 떠 있는 대수를 적는다
    fleet | awk -v t="$(now)" '{n[$2" "$3]++} END {for (k in n) print t, k, n[k]}' >> "$2" || true; sleep 15; done ;;
status) for s in $LAB $GUARD; do echo "$s: $(tagged $s)"; done; fleet ;;
down)
  for s in $LAB $GUARD; do
    t=$(tagged $s)
    [[ $t == 없음 ]] && { say "$s 없음"; continue; }
    [[ $t == "$TAG" ]] || { echo "$s: Project 태그가 $TAG가 아니라 건드리지 않음" >&2; exit 1; }
    say "$s 삭제 시작"; aws cloudformation delete-stack --stack-name $s; aws cloudformation wait stack-delete-complete --stack-name $s; say "$s 삭제 끝"
  done
  # 스택이 지워져도 자동으로 생긴 것이 남을 수 있으니 하나씩 센다
  left=0; count() { local n; n=$("${@:2}" --output text | wc -w); echo "$1: $n"; left=$((left + n)); }
  count "인스턴스(종료됨 제외)" aws ec2 describe-instances --include-managed-resources --filters Name=tag:Project,Values=$TAG Name=instance-state-name,Values=pending,running,stopping,stopped,shutting-down --query 'Reservations[].Instances[].InstanceId'
  count 볼륨 aws ec2 describe-volumes --include-managed-resources --filters Name=tag:Project,Values=$TAG --query 'Volumes[].VolumeId'
  count "네트워크 인터페이스" aws ec2 describe-network-interfaces --include-managed-resources --filters Name=tag:Project,Values=$TAG --query 'NetworkInterfaces[].NetworkInterfaceId'
  count "보안 그룹" aws ec2 describe-security-groups --filters Name=group-name,Values=re-24-* --query 'SecurityGroups[].GroupId'
  count "용량 공급자" aws lambda list-capacity-providers --query "CapacityProviders[?contains(CapacityProviderArn,':re-24')].CapacityProviderArn"
  count 함수 aws lambda list-functions --query "Functions[?starts_with(FunctionName,'re-24-')].FunctionName"
  count "로그 그룹" aws logs describe-log-groups --query "logGroups[?contains(logGroupName,'re-24')].logGroupName"
  count 역할 aws iam list-roles --query "Roles[?starts_with(RoleName,'re-24-')].RoleName"
  count 일정 aws scheduler list-schedules --name-prefix re-24 --query 'Schedules[].Name'
  [[ $left == 0 ]] && say "남은 것 없음" || { say "남은 것 $left개"; exit 1; } ;;
*) sed -n 2p "$0"; exit 2 ;;
esac
