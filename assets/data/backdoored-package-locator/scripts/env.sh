# Shared settings. Required: EXPECTED_ACCOUNT, VPC_NAME, SUBNET_NAMES (two existing private subnets, Name tags), WORKDIR.
# Nothing here creates a VPC, public IP, load balancer, or an ingress rule, and nothing changes account-wide settings.
set -euo pipefail
: "${EXPECTED_ACCOUNT:?}" "${VPC_NAME:?}" "${SUBNET_NAMES:?}" "${WORKDIR:?}"
export AWS_REGION=${AWS_REGION:-ap-northeast-2} AWS_PAGER= AWS_RETRY_MODE=adaptive AWS_MAX_ATTEMPTS=8
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); P=pkgfind-lab; TAG=tech-blog-pkgfind; ST=$WORKDIR/state.env; OUT=$WORKDIR/out
EKS_VERSION=${EKS_VERSION:-1.37}; REG=$EXPECTED_ACCOUNT.dkr.ecr.$AWS_REGION.amazonaws.com; BUCKET=$P-sbom-$EXPECTED_ACCOUNT
export P TAG BUCKET REG; export REPOS="i1 i2 i3 i4 i5 moved sametag i10 i11 i12 i13"
mkdir -p "$OUT" "$WORKDIR/docker"; chmod 700 "$WORKDIR/docker"; export DOCKER_CONFIG=$WORKDIR/docker; touch "$ST"; set -a; . "$ST"; set +a
[ "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT" ] || { echo "wrong account" >&2; exit 1; }
put(){ echo "$1=$2" >> "$ST"; export "$1=$2"; echo "$1 saved"; }
now(){ date -u +%FT%T.%3NZ; }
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
# Run a local script on ONE instance of this lab through Run Command and print its output. Exit status follows the remote script.
on(){ # on <instance-id> <file> [args...]
  local i=$1 f=$2 b id s; shift 2; b=$(gzip -c "$f" | base64 -w0)
  id=$(aws ssm send-command --instance-ids "$i" --document-name AWS-RunShellScript --timeout-seconds 600 \
    --parameters "$(python3 -c 'import json,sys;print(json.dumps({"commands":["J=$(mktemp /root/job.XXXX); echo %s | base64 -d | gunzip > $J; bash $J %s; e=$?; rm -f $J; exit $e"%(sys.argv[1]," ".join(sys.argv[2:]))]}))' "$b" "$@")" --query Command.CommandId --output text) || return 1
  while :; do s=$(aws ssm get-command-invocation --command-id "$id" --instance-id "$i" --query Status --output text 2>/dev/null || echo Pending)
    case $s in Pending|InProgress|Delayed) sleep 1;; *) break;; esac; done
  aws ssm get-command-invocation --command-id "$id" --instance-id "$i" --query '[StandardOutputContent,StandardErrorContent]' --output text
  [ "$s" = Success ]; }
online(){ until [ "$(aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$1" --query 'InstanceInformationList[0].PingStatus' --output text)" = Online ]; do sleep 5; done; }
