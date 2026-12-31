# Shared settings. Source this from every script on the operator host.
set -euo pipefail
export AWS_REGION="${AWS_REGION:-ap-northeast-2}" AWS_PAGER=""

# Existing VPCs, looked up by Name tag. No script creates a VPC.
C1_VPC_NAME="${C1_VPC_NAME:?set the Name tag of VPC 1}"
C2_VPC_NAME="${C2_VPC_NAME:?set the Name tag of VPC 2 (same CIDR as VPC 1)}"
# Two existing private subnets (different AZs, with NAT egress) in VPC 1, by Name tag.
C1_SUBNET_NAMES="${C1_SUBNET_NAMES:?two subnet Name tags, space separated}"
# VPC 2: an existing public subnet for the lab NAT gateway, and two unused CIDRs for lab subnets.
C2_NAT_SUBNET_NAME="${C2_NAT_SUBNET_NAME:?Name tag of an existing public subnet in VPC 2}"
C2_SUBNET_CIDRS="${C2_SUBNET_CIDRS:-10.0.3.0/24 10.0.4.0/24}"
C2_SUBNET_AZS="${C2_SUBNET_AZS:-${AWS_REGION}a ${AWS_REGION}b}"

K8S_VERSION="${K8S_VERSION:-1.36}"
NODE_TYPE="${NODE_TYPE:-t4g.large}"
TAG_KEY=project TAG_VALUE="${TAG_VALUE:-istio-mc-overlap}"

STATE="${STATE:-$HOME/.istio-mc/state.env}"
mkdir -p "$(dirname "$STATE")"; touch "$STATE"
# These names come from the state file only: a value exported in the shell must not create or delete anything.
for _v in $(compgen -v | grep -E '^(LAB_|MADE_|CSG|EP[0-9]|NLB|SG_|S[12]_|RC_|VPCE|RGW)') V1 V2 EIP NAT RTB2 OPS; do unset "$_v"; done; unset _v
# shellcheck disable=SC1090
source "$STATE"
P="${PREFIX:-${LAB_PREFIX:-imc}}"
C1="$P-c1" C2="$P-c2"

log()  { printf '[%s] %s\n' "$(date -u +%H:%M:%S)" "$*" >&2; }
# save() refuses an empty or "None" value, so a failed AWS call cannot overwrite a recorded resource ID.
save() { [[ -n $2 && $2 != None ]] || { log "empty value for $1; stop"; exit 1; }
  sed -i "/^$1=/d" "$STATE"; printf '%s=%q\n' "$1" "$2" >> "$STATE"; printf -v "$1" '%s' "$2"; log "$1=$2"; }
# Create steps do not run twice: a second run would add resources and forget the IDs of the first ones.
fresh() { local v; for v in "$@"; do
  [[ -z ${!v:-} ]] || { log "$v is already in $STATE: run 99-teardown.sh before creating again"; exit 1; }; done; }
# MADE_* in the state file: names this state's own create calls made. 99-teardown.sh deletes a resource by name,
# or looks one up by tag, only with its mark, so another lab with the same PREFIX is left alone.
made()   { local v="MADE_$1"; [[ ${!v:-} == "$2" ]]; }   # key name
unmake() { sed -i "/^MADE_$1=/d" "$STATE"; unset "MADE_$1"; }
# ARNs of the target groups the load balancer controller made for the two lab clusters.
lbc_target_groups() { local arns a
  arns=$(aws elbv2 describe-target-groups --query "TargetGroups[?starts_with(TargetGroupName,'k8s-istiosys')].TargetGroupArn" --output text) || return
  for a in $arns; do [[ $a == None ]] || aws elbv2 describe-tags --resource-arns "$a" --output text \
    --query "TagDescriptions[?Tags[?Key=='elbv2.k8s.aws/cluster' && (Value=='$C1' || Value=='$C2')]].ResourceArn"; done; }

# Does the state record anything besides LAB_* (resource IDs, MADE_* marks)?
recorded() { grep -qvE '^(LAB_[A-Z]+=.*)?$' "$STATE"; }
# The recorded IDs mean something only in the account and region that made them: elsewhere every ID is NotFound,
# which the teardown reads as deleted.
same_target() {
  local a
  [[ -n ${LAB_REGION:-} && -n ${LAB_ACCOUNT:-} && -n ${LAB_PREFIX:-} ]] ||
    { log "$STATE has no LAB_REGION, LAB_ACCOUNT, LAB_PREFIX: add them for where its resources were made"; exit 1; }
  [[ $LAB_REGION == "$AWS_REGION" && $LAB_PREFIX == "$P" ]] ||
    { log "state was made in $LAB_REGION with PREFIX=$LAB_PREFIX, not $AWS_REGION with PREFIX=$P; nothing was changed"; exit 1; }
  a=$(aws sts get-caller-identity --query Account --output text) || { log "cannot read the account; nothing was changed"; exit 1; }
  [[ $a == "$LAB_ACCOUNT" ]] || { log "state belongs to another account; nothing was changed"; exit 1; }
}
# Called by every create step before it creates anything.
bind() {
  local a
  if recorded; then same_target; return; fi
  a=$(aws sts get-caller-identity --query Account --output text) || { log "cannot read the account"; exit 1; }
  save LAB_ACCOUNT "$a"; save LAB_REGION "$AWS_REGION"; save LAB_PREFIX "$P"
}

vpc_id()    { aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$1" --query 'Vpcs[0].VpcId' --output text; }
vpc_cidr()  { aws ec2 describe-vpcs --vpc-ids "$1" --query 'Vpcs[0].CidrBlock' --output text; }
subnet_id() { aws ec2 describe-subnets --filters "Name=vpc-id,Values=$1" "Name=tag:Name,Values=$2" --query 'Subnets[0].SubnetId' --output text; }
tagspec()   { echo "ResourceType=$1,Tags=[{Key=Name,Value=$2},{Key=$TAG_KEY,Value=$TAG_VALUE}]"; }
new_sg() { # vpc name description
  aws ec2 create-security-group --vpc-id "$1" --group-name "$2" --description "$3" \
    --tag-specifications "$(tagspec security-group "$2")" --query GroupId --output text
}
allow_from_sg() { # target-sg port source-sg
  aws ec2 authorize-security-group-ingress --group-id "$1" --protocol tcp --port "$2" --source-group "$3" >/dev/null
}
