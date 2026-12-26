# Shared settings. Required: EXPECTED_ACCOUNT, VPC_NAME, SUBNET_NAMES (existing private subnets, Name tags, one per AZ), WORKDIR.
# Nothing here creates a VPC, public IP, load balancer, or an open ingress rule, and nothing changes account-wide settings.
set -euo pipefail
: "${EXPECTED_ACCOUNT:?}" "${VPC_NAME:?}" "${SUBNET_NAMES:?}" "${WORKDIR:?}"
export AWS_REGION=${AWS_REGION:-ap-northeast-2} AWS_PAGER= AWS_RETRY_MODE=adaptive AWS_MAX_ATTEMPTS=8
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); P=re-25-lab; TAG=re-25-graviton5; ST=$WORKDIR/state.env; OUT=$WORKDIR/out
mkdir -p "$OUT"; touch "$ST"; . "$ST"
[ "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT" ] || { echo "wrong account" >&2; exit 1; }
put(){ echo "$1=$2" >> "$ST"; printf -v "$1" %s "$2"; }
now(){ date -u +%FT%T.%3NZ; }
tags(){ echo "Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$1}]"; }
network(){ # sets VPC and SUBNETS; stops if the VPC is missing or a subnet hands out public IPs
  VPC=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$VPC_NAME" --query 'Vpcs[].VpcId' --output text)
  [[ $VPC =~ ^vpc-[0-9a-f]+$ ]] || { echo "VPC lookup failed; not creating one" >&2; exit 1; }
  SUBNETS=(); local n id pub
  for n in $SUBNET_NAMES; do
    read -r id pub < <(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$VPC" "Name=tag:Name,Values=$n" --query 'Subnets[0].[SubnetId,MapPublicIpOnLaunch]' --output text)
    [[ $id == subnet-* && $pub == False ]] || { echo "subnet $n missing or public" >&2; exit 1; }; SUBNETS+=("$id"); done; }
fill(){ # fill <template> KEY=VALUE... -> file with __KEY__ replaced
  local f; f=$(mktemp -p "$WORKDIR"); cp "$1" "$f"; shift; local kv; for kv in "$@"; do sed -i "s|__${kv%%=*}__|${kv#*=}|g" "$f"; done; echo "$f"; }
launch(){ # launch <name> <type> <subnet> <sg> <user-data file> [extra args] -> instance id
  local n=$1 t=$2 s=$3 g=$4 u=$5 a; shift 5; case $t in *g.*) a=$AMI_ARM;; *) a=$AMI_X86;; esac
  aws ec2 run-instances --image-id "$a" --instance-type "$t" --subnet-id "$s" --security-group-ids "$g" --no-associate-public-ip-address --iam-instance-profile Name=$P --monitoring Enabled=true \
    --instance-initiated-shutdown-behavior terminate --metadata-options HttpTokens=required --user-data "file://$u" --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=20,VolumeType=gp3,DeleteOnTermination=true}' \
    --tag-specifications "ResourceType=instance,$(tags "$n")" "ResourceType=volume,$(tags "$n")" --query 'Instances[0].InstanceId' --output text "$@"; }
