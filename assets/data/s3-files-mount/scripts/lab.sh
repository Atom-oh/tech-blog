#!/usr/bin/env bash
# S3 Files 실험 자원을 만들고, 명령을 보내고, 지운다. 모든 자원에 Project=<스택 이름> 태그가 붙는다.
#   VPC_NAME=<이름> SUBNET_A=<사설 서브넷 이름> SUBNET_B=<다른 AZ의 사설 서브넷 이름> ./lab.sh up
#   ./lab.sh code                       Lambda 코드를 올린다
#   ./lab.sh run writer|reader '<명령>'  scripts/host를 보내고 실행한다. 새 서버라면 폴더가 붙을 때까지 5분까지 기다리고, 그래도 안 붙으면 멈춘다. 끝까지 기다려 출력을 보여 준다
#   ./lab.sh down
set -euo pipefail
cd "$(dirname "$0")"
export AWS_REGION=${AWS_REGION:-ap-northeast-2} AWS_PAGER=
STACK=${STACK:-re-17-s3files}; TAG=${TAG:-$STACK}
out() { aws cloudformation describe-stacks --stack-name "$STACK" --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue | [0]" --output text; }
ids() { aws cloudformation describe-stack-resources --stack-name "$STACK" --query "StackResources[?$1].PhysicalResourceId" --output text; }
named() { aws ec2 describe-subnets --filters "Name=vpc-id,Values=$1" "Name=tag:Name,Values=$2" --query 'Subnets[0].SubnetId' --output text; }

up() {
  local vpc a b
  vpc=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$VPC_NAME" --query 'Vpcs[0].VpcId' --output text)
  a=$(named "$vpc" "$SUBNET_A") b=$(named "$vpc" "$SUBNET_B")
  [[ $vpc == vpc-* && $a == subnet-* && $b == subnet-* ]] || { echo "VPC나 서브넷을 찾지 못했습니다"; exit 1; }
  aws cloudformation deploy --stack-name "$STACK" --template-file ../template.yaml --capabilities CAPABILITY_IAM \
    --tags Project=$TAG --parameter-overrides VpcId="$vpc" SubnetA="$a" SubnetB="$b" ${PARAMS:-}
  code
}

code() {
  local z f; z=$(mktemp -d); python3 -c "import sys,zipfile; zipfile.ZipFile(sys.argv[1],'w').write('index.py')" "$z/c.zip"
  for f in $(ids "ResourceType=='AWS::Lambda::Function'"); do      # 이 스택이 만든 함수만
    aws lambda update-function-code --function-name "$f" --zip-file "fileb://$z/c.zip" --query FunctionName --output text
    aws lambda wait function-updated-v2 --function-name "$f"
  done
  rm -r "$z"
}

run() {
  local id cid st; id=$(out "$([ "$1" = writer ] && echo Writer || echo Reader)")
  local json; json=$(mktemp)
  tar cz -C host . | base64 | tr -d '\n' | python3 -c '
import json, sys
print(json.dumps({"commands": ["set -e; mkdir -p /opt/lab; cd /opt/lab; echo %s | base64 -d | tar xz; for i in $(seq 60); do mountpoint -q /mnt/s3files && [ -e /etc/lab.env ] && break; sleep 5; done; mountpoint -q /mnt/s3files && [ -e /etc/lab.env ] || { echo 5분을 기다려도 /mnt/s3files에 폴더가 붙지 않아 멈춥니다 >&2; exit 1; }; set -a; . /etc/lab.env; set +a" % sys.stdin.read(), sys.argv[1]], "executionTimeout": ["7200"]}))' "$2" > "$json"
  cid=$(aws ssm send-command --instance-ids "$id" --document-name AWS-RunShellScript --parameters "file://$json" --query Command.CommandId --output text); rm "$json"
  local miss=0 said
  while :; do
    sleep 2
    if said=$(aws ssm get-command-invocation --command-id "$cid" --instance-id "$id" --query Status --output text 2>&1); then st=$said miss=0
    else st=Pending miss=$((miss + 1)); [ $miss -lt 30 ] || { echo "명령의 상태를 조회하지 못해 멈춥니다: $said"; exit 1; }; fi
    case $st in Pending|InProgress|Delayed) ;; *) break ;; esac
  done
  aws ssm get-command-invocation --command-id "$cid" --instance-id "$id" --query '[StandardOutputContent,StandardErrorContent]' --output text
  [ "$st" = Success ]
}

empty() {   # 옛 버전과 삭제 표시까지. 목록이 명령줄 한도를 넘을 수 있어 파일로 넘긴다
  local list said; list=$(mktemp)
  while aws s3api list-object-versions --bucket "$1" --max-items 500 --output json \
      --query '{Objects: [Versions, DeleteMarkers][][].{Key: Key, VersionId: VersionId} | [:1000], Quiet: `true`}' > "$list"; grep -q '"Key"' "$list"; do
    said=$(aws s3api delete-objects --bucket "$1" --delete "file://$list" --query 'Errors[0]' --output json)
    [ -z "$said" ] || [ "$said" = null ] || { echo "지우지 못한 파일이 있음: $said"; rm "$list"; return 1; }
  done
  rm "$list"
}

gone() {   # gone <이름> <없을 때 나오는 말> <조회 명령...>. 없으면 빈 목록이 오는 조회에는 어떤 오류와도 맞지 않는 a^를 준다
  local said name=$1 want=$2; shift 2
  if said=$("$@" 2>&1); then [ -z "$said" ] || [ "$said" = None ] || { echo "아직 있음: $name"; return 1; }; echo "없음 확인: $name"
  elif [[ $said =~ $want ]]; then echo "없음 확인: $name"; else echo "확인 못 함: $name: $said"; return 1; fi
}

fs_state() {   # gone, here, 그 밖에는 오류 내용
  local said
  if said=$(aws s3files get-file-system --file-system-id "$1" 2>&1); then echo here
  elif [[ $said =~ NotFound|not\ found|does\ not\ exist ]]; then echo gone; else echo "$said"; fi
}

down() {
  local bucket logs fs sgs roles left=0 r p b
  ids "LogicalResourceId=='DataBucket'" > /dev/null || { echo "스택 $STACK을 찾지 못했습니다"; exit 1; }
  bucket=$(ids "LogicalResourceId=='DataBucket'") logs=$(ids "LogicalResourceId=='LogBucket'") fs=$(ids "LogicalResourceId=='FileSystem'")
  fs=${fs##*/}        # 자원 이름이 ARN이면 끝의 fs-…만
  roles=$(ids "ResourceType=='AWS::IAM::Role'") sgs=$(ids "ResourceType=='AWS::EC2::SecurityGroup'" | tr '\t' ',')
  # 지우기 전에, 파일 시스템의 상태를 물어볼 수 있는지부터 본다(오래된 AWS CLI에는 s3files 명령이 없다)
  local state=gone tries=0 bad=0
  [[ $fs != fs-* ]] || state=$(fs_state "$fs")
  [[ $state == here || $state == gone ]] || { echo "파일 시스템을 조회하지 못해 멈춥니다. 아무것도 지우지 않았습니다: $state"; exit 1; }
  # 계정의 자동화가 서버 역할에 정책을 더 붙여 두면 역할이 지워지지 않는다
  for r in $roles; do for p in $(aws iam list-attached-role-policies --role-name "$r" --query 'AttachedPolicies[].PolicyArn' --output text); do
    case $p in */AmazonSSMManagedInstanceCore|*/AWSLambdaVPCAccessExecutionRole) ;; *) echo "덧붙은 정책을 뗌: ${p##*/}"; aws iam detach-role-policy --role-name "$r" --policy-arn "$p" ;; esac
  done; done
  # 1) 파일 시스템부터 없앤다. 버킷을 먼저 비우면 남은 내보내기가 다시 채울 수 있다
  aws cloudformation delete-stack --stack-name "$STACK"
  while [[ $state != gone ]]; do
    tries=$((tries + 1)); [ $tries -le 540 ] || { echo "90분이 지나도 파일 시스템이 남아 있어 멈춥니다"; exit 1; }
    # S3로 아직 내보내지 못한 파일이 있으면 삭제가 거절된다. 시험 데이터이므로 내보내지 않고 강제로 지운다
    if [ "$(aws cloudformation describe-stacks --stack-name "$STACK" --query 'Stacks[0].StackStatus' --output text 2>/dev/null)" = DELETE_FAILED ]; then
      echo "내보내지 못한 파일이 남아 파일 시스템을 강제로 지움"
      aws s3files delete-file-system --file-system-id "$fs" --force-delete || bad=$((bad + 1))
    fi
    sleep 10
    state=$(fs_state "$fs")
    [[ $state == here || $state == gone ]] || { bad=$((bad + 1)); echo "조회 실패: $state"; }
    [ $bad -lt 5 ] || { echo "오류가 되풀이돼 멈춥니다. 남은 자원은 콘솔에서 확인하세요"; exit 1; }
  done
  # 2) 버킷은 비어야 지워진다. 비우는 동안에도 접근 로그가 늦게 도착해 로그 버킷이 다시 찰 수 있으므로 다섯 번까지 되풀이한다
  local try
  for try in 1 2 3 4 5; do
    for b in $bucket $logs; do if aws s3api head-bucket --bucket "$b" > /dev/null 2>&1; then empty "$b"; fi; done
    aws cloudformation delete-stack --stack-name "$STACK" 2>/dev/null || true     # 이미 지우는 중이면 아무 일도 하지 않는다
    if aws cloudformation wait stack-delete-complete --stack-name "$STACK" 2>/dev/null; then break; fi
    echo "버킷을 다시 비우고 한 번 더 지움($try)"
  done
  # 3) 정말 없어졌는지 하나씩 다시 묻는다
  gone 스택 "does not exist" aws cloudformation describe-stacks --stack-name "$STACK" || left=1
  if [[ $fs == fs-* ]]; then
    gone "파일 시스템" "NotFound|not found" aws s3files get-file-system --file-system-id "$fs" || left=1
    gone "마운트 대상" "NotFound|not found|does not exist" aws s3files list-mount-targets --file-system-id "$fs" --query 'mountTargets[].mountTargetId' --output text || left=1
  fi
  gone "네트워크 인터페이스" "InvalidGroup.NotFound" aws ec2 describe-network-interfaces --filters "Name=group-id,Values=$sgs" --query 'NetworkInterfaces[].NetworkInterfaceId' --output text || left=1
  gone "보안 그룹" "InvalidGroup.NotFound" aws ec2 describe-security-groups --filters "Name=group-id,Values=$sgs" --query 'SecurityGroups[].GroupId' --output text || left=1
  gone "서버" 'a^' aws ec2 describe-instances --filters "Name=tag:Project,Values=$TAG" Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text || left=1
  gone "볼륨" 'a^' aws ec2 describe-volumes --filters "Name=tag:Project,Values=$TAG" --query 'Volumes[].VolumeId' --output text || left=1
  gone "Lambda 함수" 'a^' aws lambda list-functions --query "Functions[?starts_with(FunctionName,'$STACK-')].FunctionName" --output text || left=1
  gone "로그 그룹" 'a^' aws logs describe-log-groups --log-group-name-prefix "/aws/lambda/$STACK-" --query 'logGroups[].logGroupName' --output text || left=1
  for r in $roles; do gone "역할 ${r%-*}" NoSuchEntity aws iam get-role --role-name "$r" || left=1; done
  for b in $bucket $logs; do gone "버킷 ${b%-*}" "404|Not Found" aws s3api head-bucket --bucket "$b" || left=1; done
  gone "이 버킷을 보던 EventBridge 규칙" 'a^' aws events list-rules --name-prefix DO-NOT-DELETE-S3-Files --query "Rules[?contains(EventPattern||'','$bucket')].Name" --output text || left=1
  return $left
}
case "${1:-}" in up|code|run|down) c=$1; shift; "$c" "$@" ;; *) sed -n 2,6p "$0"; exit 2 ;; esac
