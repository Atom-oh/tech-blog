# shellcheck shell=bash
# 모든 script가 읽는다. 작업 host와 ops instance가 같은 파일을 쓴다.
export AWS_REGION="${AWS_REGION:-ap-northeast-2}" AWS_PAGER=""
TAG_KEY=project TAG_VALUE="${TAG_VALUE:-istio-lattice-gw}"

STATE="${STATE:-$HOME/.imlg/state.env}"
mkdir -p "$(dirname "$STATE")"; touch "$STATE"
# 아래 이름은 state 파일에서만 온다. shell에 export된 같은 이름의 값으로 자원을 만들거나 지우지 않는다.
for _v in $(compgen -v | grep -E '^(LAB_|MADE_|RULE_|CSG_|EP_|S[12]_|SG_)') V1 V2 VPC_COUNT EIP NAT RTB1 OPS RGW RC VPCE SN SNVA LATTICE_POLICY; do unset "$_v"; done; unset _v
# shellcheck disable=SC1090
source "$STATE"
P="${PREFIX:-${LAB_PREFIX:-imlg}}"          # 자원 이름 prefix. state에 저장해 ops instance도 같은 값을 쓴다
export KUBECONFIG="$(dirname "$STATE")/kubeconfig"   # 평소 kubeconfig는 건드리지 않는다

export SERVICE_NETWORK="$P-sn"
export CLUSTERS="c01 c02 c03"               # kubectl context 이름
export CLIENT_CLUSTERS="c01"                # 호출하는 cluster. 이 VPC만 service network에 연결한다
export SERVER_CLUSTERS="c02 c03"            # 호출을 받는 cluster
eks_name() { echo "$P-$1"; }

export K8S_VERSION="${K8S_VERSION:-1.36}" NODE_TYPE="${NODE_TYPE:-t4g.large}"
export GATEWAY_API_VERSION=v1.5.0           # TLSRoute v1. controller v2.5.0도 이 version을 쓴다
export LATTICE_CONTROLLER_VERSION=v2.5.0
export ISTIO_VERSION=1.32.2
export ROLLOUTS_VERSION=v1.8.3
export MESH_NS=mesh-system
export KUBECTL_VERSION=v1.36.2 HELM_VERSION=v3.21.3   # ops instance에 설치
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd); export ROOT
export WORK="$ROOT/.work"; mkdir -p "$WORK"; chmod 700 "$WORK"

k()   { local c=$1; shift; kubectl --context "$c" "$@"; }
log() { printf '[%s] %s\n' "$(date -u +%H:%M:%S)" "$*" >&2; }
# 빈 값이나 None은 저장하지 않는다. 실패한 AWS 호출이 기록된 ID를 덮어쓰지 않게 한다.
save() { [[ -n $2 && $2 != None ]] || { log "empty value for $1; stop"; exit 1; }
  sed -i "/^$1=/d" "$STATE"; printf '%s=%q\n' "$1" "$2" >> "$STATE"; printf -v "$1" '%s' "$2"; log "$1=$2"; }
# 만드는 단계는 두 번 실행하지 않는다. 두 번째 실행은 자원을 더 만들고 앞의 ID를 잊는다.
fresh() { local v; for v in "$@"; do
  [[ -z ${!v:-} ]] || { log "$v is already in $STATE: run 99-cleanup.sh before creating again"; exit 1; }; done; }

# state에 LAB_* 말고 다른 줄(자원 ID, 만든 표시)이 있는가
recorded() { grep -qvE '^(LAB_[A-Z]+=.*)?$' "$STATE"; }
# state의 ID는 만든 account와 region에서만 뜻이 있다. 다른 곳에서는 모두 NotFound여서 삭제 완료로 보인다.
same_target() {
  local a
  [[ -n ${LAB_REGION:-} && -n ${LAB_ACCOUNT:-} && -n ${LAB_PREFIX:-} ]] ||
    { log "$STATE has no LAB_REGION, LAB_ACCOUNT, LAB_PREFIX: add them for where its resources were made"; exit 1; }
  [[ $LAB_REGION == "$AWS_REGION" && $LAB_PREFIX == "$P" ]] ||
    { log "state was made in $LAB_REGION with PREFIX=$LAB_PREFIX, not $AWS_REGION with PREFIX=$P; nothing was changed"; exit 1; }
  a=$(aws sts get-caller-identity --query Account --output text) || { log "cannot read the account; nothing was changed"; exit 1; }
  [[ $a == "$LAB_ACCOUNT" ]] || { log "state belongs to another account; nothing was changed"; exit 1; }
}
# 만드는 script가 자원을 만들기 전에 부른다
bind() {
  local a
  if recorded; then same_target; return; fi
  a=$(aws sts get-caller-identity --query Account --output text) || { log "cannot read the account"; exit 1; }
  save LAB_ACCOUNT "$a"; save LAB_REGION "$AWS_REGION"; save LAB_PREFIX "$P"
}

vpc_id()    { aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$1" --query 'Vpcs[0].VpcId' --output text; }
subnet_id() { aws ec2 describe-subnets --filters "Name=vpc-id,Values=$1" "Name=tag:Name,Values=$2" --query 'Subnets[0].SubnetId' --output text; }
tagspec()   { echo "ResourceType=$1,Tags=[{Key=Name,Value=$2},{Key=$TAG_KEY,Value=$TAG_VALUE}]"; }
new_sg() { # vpc name description
  aws ec2 create-security-group --vpc-id "$1" --group-name "$2" --description "$3" \
    --tag-specifications "$(tagspec security-group "$2")" --query GroupId --output text
}
# 규칙 ID를 state에 남겨 삭제를 확인한다. source는 security group 또는 prefix list뿐이다.
allow() { # mark target-sg port "sg-..."|"pl-..."
  local src
  if [[ $4 == pl-* ]]; then src="PrefixListIds=[{PrefixListId=$4}]"; else src="UserIdGroupPairs=[{GroupId=$4}]"; fi
  save "RULE_$1" "$(aws ec2 authorize-security-group-ingress --group-id "$2" \
    --ip-permissions "IpProtocol=tcp,FromPort=$3,ToPort=$3,$src" --query 'SecurityGroupRules[0].SecurityGroupRuleId' --output text)"
}
