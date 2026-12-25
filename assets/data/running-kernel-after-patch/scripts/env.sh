# Shared settings. Required: EXPECTED_ACCOUNT, VPC_NAME, SUBNET_NAMES (two existing private subnets, Name tags), WORKDIR.
# Nothing here creates a VPC, public IP, load balancer, or an ingress rule open to a CIDR range.
set -euo pipefail
: "${EXPECTED_ACCOUNT:?}" "${VPC_NAME:?}" "${SUBNET_NAMES:?}" "${WORKDIR:?}"
export AWS_REGION=${AWS_REGION:-ap-northeast-2} AWS_PAGER=
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); P=kernelpatch-lab; TAG=tech-blog-kernelpatch; ST=$WORKDIR/state.env; OUT=$WORKDIR/out
CVE=CVE-2026-145930 ALAS=ALAS2023-2026-3658
OLD_AMI_NAME='al2023-ami-2023.12.20261217.0-kernel-6.1-arm64'   # last AMI before the fix; repositories locked to 20261217
LP_AMI_NAME='al2023-ami-2023.12.20261029.0-kernel-6.1-arm64'    # its kernel has a live patch, for a DIFFERENT CVE
FIXED_RELEASE=2023.12.20261219                                  # 20261218 was recalled (kernel6.18 issue), so use the next one
EKS_VERSION=1.35 NG_OLD=1.35.11-20261216 NG_NEW=1.35.12-20261220
mkdir -p "$OUT"; touch "$ST"; . "$ST"
[ "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT" ] || { echo "wrong account" >&2; exit 1; }
put(){ echo "$1=$2" >> "$ST"; export "$1=$2"; echo "$1 saved"; }
tags(){ local o="" n=$1 t; shift; for t in "$@"; do o="$o ResourceType=$t,Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$n}]"; done; echo $o; }
network(){ # sets VPC and SUBNETS (array); stops if the VPC is missing or a subnet hands out public IPs
  VPC=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$VPC_NAME" --query 'Vpcs[].VpcId' --output text)
  [[ $VPC =~ ^vpc-[0-9a-f]+$ ]] || { echo "VPC lookup failed; not creating one" >&2; exit 1; }
  SUBNETS=(); local n id pub
  for n in $SUBNET_NAMES; do
    read -r id pub < <(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$VPC" "Name=tag:Name,Values=$n" --query 'Subnets[0].[SubnetId,MapPublicIpOnLaunch]' --output text)
    [[ $id == subnet-* && $pub == False ]] || { echo "subnet $n missing or public" >&2; exit 1; }; SUBNETS+=("$id"); done; }
free_ips(){ aws ec2 describe-subnets --subnet-ids "$@" --query 'Subnets[].AvailableIpAddressCount' --output text; }
role(){ # role <name> <service> <managed policy>...
  local r=$1 s=$2 p; shift 2
  aws iam create-role --role-name "$r" --tags Key=Project,Value=$TAG --query Role.RoleName --output text --assume-role-policy-document \
    "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"$s\"},\"Action\":\"sts:AssumeRole\"}]}"
  for p in "$@"; do aws iam attach-role-policy --role-name "$r" --policy-arn "arn:aws:iam::aws:policy/$p"; done; }
# Run a local script on an instance through Session Manager's Run Command and print its output. Exit status follows the remote script.
on(){ # on <instance-id> <file> [args...]
  local i=$1 f=$2 b id s; shift 2; b=$(gzip -c "$f" | base64 -w0)
  id=$(aws ssm send-command --instance-ids "$i" --document-name AWS-RunShellScript --timeout-seconds 600 \
    --parameters "$(python3 -c 'import json,sys;print(json.dumps({"commands":["J=$(mktemp /root/job.XXXX); echo %s | base64 -d | gunzip > $J; bash $J %s; e=$?; rm -f $J; exit $e"%(sys.argv[1]," ".join(sys.argv[2:]))]}))' "$b" "$@")" --query Command.CommandId --output text) || return 1
  while :; do s=$(aws ssm get-command-invocation --command-id "$id" --instance-id "$i" --query Status --output text 2>/dev/null || echo Pending)
    case $s in Pending|InProgress|Delayed) sleep 1;; *) break;; esac; done
  aws ssm get-command-invocation --command-id "$id" --instance-id "$i" --query '[StandardOutputContent,StandardErrorContent]' --output text
  [ "$s" = Success ]; }
online(){ until [ "$(aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$1" --query 'InstanceInformationList[0].PingStatus' --output text)" = Online ]; do sleep 3; done; }
