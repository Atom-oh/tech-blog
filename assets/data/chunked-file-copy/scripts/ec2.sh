#!/usr/bin/env bash
# 시간을 잴 때만 쓰는 작은 서버. 사설 서브넷, 공인 IP 없음, 인바운드 규칙 없음, Session Manager로만 접속.
#   VPC_NAME=<이름> SUBNET_NAME=<사설 서브넷 이름> ./ec2.sh up <대수>
#   ./ec2.sh run <번호> '<명령>'     scripts 폴더를 올리고 백그라운드로 실행한다. 출력은 S3의 bench/ 아래
#   ./ec2.sh down
set -euo pipefail
cd "$(dirname "$0")"
. ./lab.env
export AWS_PAGER=
TAG=re-33 ROLE=re-33-bench
mine() { aws ec2 describe-instances --filters "Name=tag:Project,Values=$TAG" Name=instance-state-name,Values=pending,running,stopping,stopped --query 'sort_by(Reservations[].Instances[],&LaunchTime)[].InstanceId' --output text; }
group() { aws ec2 describe-security-groups --filters "Name=tag:Project,Values=$TAG" --query 'SecurityGroups[].GroupId' --output text; }

up() {
  local vpc subnet sg ami
  vpc=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$VPC_NAME" --query 'Vpcs[0].VpcId' --output text)
  subnet=$(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$vpc" "Name=tag:Name,Values=$SUBNET_NAME" --query 'Subnets[0].SubnetId' --output text)
  [ "$vpc" != None ] && [ "$subnet" != None ] || { echo "VPC나 서브넷을 찾지 못했습니다"; exit 1; }
  aws iam create-role --role-name $ROLE --tags "Key=Project,Value=$TAG" --assume-role-policy-document \
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}' > /dev/null
  aws iam attach-role-policy --role-name $ROLE --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
  aws iam put-role-policy --role-name $ROLE --policy-name lab --policy-document '{"Version":"2012-10-17","Statement":[
    {"Effect":"Allow","Action":"s3:*","Resource":["arn:aws:s3:::re-33-*"]},
    {"Effect":"Allow","Action":["dynamodb:GetItem","dynamodb:PutItem","dynamodb:UpdateItem","dynamodb:DeleteItem","dynamodb:ConditionCheckItem","dynamodb:Scan"],"Resource":"arn:aws:dynamodb:*:*:table/re-33-*"}]}'
  aws iam create-instance-profile --instance-profile-name $ROLE --tags "Key=Project,Value=$TAG" > /dev/null
  aws iam add-role-to-instance-profile --instance-profile-name $ROLE --role-name $ROLE
  sg=$(aws ec2 create-security-group --group-name $ROLE --description "re-33 bench, no ingress" --vpc-id "$vpc" \
    --tag-specifications "ResourceType=security-group,Tags=[{Key=Project,Value=$TAG}]" --query GroupId --output text)
  ami=$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64 --query Parameter.Value --output text)
  sleep 12
  aws ec2 run-instances --image-id "$ami" --instance-type "${TYPE:-c8gn.2xlarge}" --count "$1" --iam-instance-profile Name=$ROLE \
    --network-interfaces "DeviceIndex=0,SubnetId=$subnet,Groups=$sg,AssociatePublicIpAddress=false" --metadata-options HttpTokens=required \
    --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=30,VolumeType=gp3,Encrypted=true}' \
    --tag-specifications "ResourceType=instance,Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$ROLE}]" "ResourceType=volume,Tags=[{Key=Project,Value=$TAG}]" > /dev/null
  for i in $(mine); do
    until [ "$(aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$i" --query 'InstanceInformationList[0].PingStatus' --output text)" = Online ]; do sleep 5; done
  done
  echo "준비됨"
}

run() {
  local id; id=$(mine | cut -f"$1"); shift
  tar cz --exclude='*.env' --exclude=__pycache__ . | aws s3 cp - "s3://$RE33_BUCKET/bench/scripts.tgz" --only-show-errors
  local job; job=$(date -u +%H%M%S)-$RANDOM
  python3 - "$job" "$RE33_BUCKET" "$(sed 's/^export/export HOME=\/root/' lab.env)" "$*" > ${TMPDIR:-/tmp}/re33-$job.json <<'P'
import json, sys
job, bucket, env, cmd = sys.argv[1:]
print(json.dumps({"commands": [f"""set -e
{env}
mkdir -p /opt/re33/{job}; cd /opt/re33/{job}; aws s3 cp s3://{bucket}/bench/scripts.tgz - | tar xz
[ -e /opt/venv/ok ] || {{ python3 -m venv /opt/venv; /opt/venv/bin/pip -q install boto3 numpy; touch /opt/venv/ok; }}
. /opt/venv/bin/activate; export PYTHONWARNINGS=ignore PYTHONDONTWRITEBYTECODE=1
( {cmd} ) > out.txt 2> err.txt || echo "실패 $?" >> err.txt
aws s3 cp out.txt s3://{bucket}/bench/{job}.out --only-show-errors; aws s3 cp err.txt s3://{bucket}/bench/{job}.err --only-show-errors"""], "executionTimeout": ["10800"]}))
P
  aws ssm send-command --instance-ids "$id" --document-name AWS-RunShellScript --parameters "file://${TMPDIR:-/tmp}/re33-$job.json" --query Command.CommandId --output text > /dev/null
  rm ${TMPDIR:-/tmp}/re33-$job.json; echo "$job"
}

down() {
  local ids sg; ids=$(mine); sg=$(group)
  if [ -n "$ids" ]; then aws ec2 terminate-instances --instance-ids $ids > /dev/null; aws ec2 wait instance-terminated --instance-ids $ids; fi
  [ -z "$sg" ] || aws ec2 delete-security-group --group-id "$sg" > /dev/null
  if [ "$(aws iam list-role-tags --role-name $ROLE --query "Tags[?Key=='Project'].Value | [0]" --output text 2>/dev/null)" = "$TAG" ]; then
    aws iam remove-role-from-instance-profile --instance-profile-name $ROLE --role-name $ROLE
    aws iam delete-instance-profile --instance-profile-name $ROLE
    aws iam delete-role-policy --role-name $ROLE --policy-name lab
    aws iam detach-role-policy --role-name $ROLE --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
    aws iam delete-role --role-name $ROLE
  fi
  [ -z "$(mine)" ] && echo "없음 확인: 서버"
  [ -z "$(group)" ] && echo "없음 확인: 보안 그룹"
  [ -z "$(aws ec2 describe-volumes --filters "Name=tag:Project,Values=$TAG" --query 'Volumes[].VolumeId' --output text)" ] && echo "없음 확인: 볼륨"
  if aws iam get-role --role-name $ROLE 2>&1 | grep -q NoSuchEntity; then echo "없음 확인: 역할"; else return 1; fi
}
case "${1:-}" in up|run|down) c=$1; shift; "$c" "$@" ;; *) sed -n 2,5p "$0"; exit 2 ;; esac
