#!/usr/bin/env bash
# [작업 host] state 파일에 기록한 자원만 지우고 없어졌는지 확인한다. state가 비어 있으면 아무것도 지우지 않는다.
# 다시 실행해도 안전하다. 실패하면 state가 남으므로 원인을 고치고 다시 실행한다.
set -euo pipefail; source "$(dirname "$0")/env.sh"; source "$(dirname "$0")/aws-lib.sh"
H="$(cd "$(dirname "$0")" && pwd)"
if ! grep -q = "$STATE"; then log "nothing recorded in $STATE; nothing deleted"; exit 0; fi

# 삭제 명령: 이미 없으면 통과, 의존성 때문에 실패하면 다시 시도한다
del() { local out i
  for i in $(seq 40); do
    out=$("$@" 2>&1) && return 0
    grep -qE 'NotFound|NoSuchEntity|ResourceNotFound|does not exist|does not belong' <<<"$out" && return 0
    grep -qE 'DependencyViolation|Conflict|in use|InUse|currently|Throttl|delete in progress' <<<"$out" || break
    sleep 15
  done; log "failed: $* : $out"; exit 1; }
# 조회가 NotFound로 실패할 때만 참. 다른 오류는 멈춘다.
gone() { local out
  if out=$("$@" 2>&1); then return 1; fi
  grep -qE 'NotFound|NoSuchEntity|ResourceNotFound|does not exist' <<<"$out" && return 0
  log "cannot check: $* : $out"; exit 1; }
until_gone() { local i; for i in $(seq 90); do gone "$@" && return 0; sleep 10; done; log "still there: $*"; exit 1; }

if [[ -n ${OPS:-} && -n ${SN:-} ]]; then
  "$H/ssh-ops.sh" run "AWS_REGION=$AWS_REGION bash ~/lg/scripts/90-uninstall.sh" || log "90-uninstall failed; sweeping Lattice resources after cluster deletion"
fi
# cluster Security Group을 참조하는 규칙이 남으면 EKS가 그 group을 지우지 못하므로 먼저 회수한다
rule_gone() { local i; local v="$1"
  [[ -n ${!v:-} ]] || return 0
  local sg
  sg=$(aws ec2 describe-security-group-rules --filters "Name=security-group-rule-id,Values=${!v}" --query 'SecurityGroupRules[0].GroupId' --output text)
  [[ $sg == None || -z $sg ]] && return 0
  del aws ec2 revoke-security-group-ingress --group-id "$sg" --security-group-rule-ids "${!v}"
  [[ $(aws ec2 describe-security-group-rules --filters "Name=security-group-rule-id,Values=${!v}" --query 'length(SecurityGroupRules)') == 0 ]] ||
    { log "rule ${!v} is still there"; exit 1; }; }
for v in $(compgen -v RULE_ || true); do rule_gone "$v"; done

for c in $CLUSTERS; do
  v="MADE_${c^^}"; [[ -n ${!v:-} ]] || continue; n=${!v}
  gone aws eks describe-nodegroup --cluster-name "$n" --nodegroup-name ng || del aws eks delete-nodegroup --cluster-name "$n" --nodegroup-name ng
done
for c in $CLUSTERS; do
  v="MADE_${c^^}"; [[ -n ${!v:-} ]] || continue; n=${!v}
  until_gone aws eks describe-nodegroup --cluster-name "$n" --nodegroup-name ng
  del aws eks delete-cluster --name "$n"
done
for c in $CLUSTERS; do v="MADE_${c^^}"; [[ -z ${!v:-} ]] || until_gone aws eks describe-cluster --name "${!v}"; done

if [[ -n ${SN:-} ]]; then
  for id in $(lattice_list services); do
    for a in $(aws vpc-lattice list-service-network-service-associations --service-identifier "$id" --query 'items[].id' --output text); do
      del aws vpc-lattice delete-service-network-service-association --service-network-service-association-identifier "$a"
      until_gone aws vpc-lattice get-service-network-service-association --service-network-service-association-identifier "$a"
    done
    del aws vpc-lattice delete-service --service-identifier "$id"
  done
  for id in $(lattice_list target-groups); do
    t=$(aws vpc-lattice list-targets --target-group-identifier "$id" --query 'items[].id' --output text)
    for ip in $t; do del aws vpc-lattice deregister-targets --target-group-identifier "$id" --targets "id=$ip"; done
    del aws vpc-lattice delete-target-group --target-group-identifier "$id"
  done
fi
if [[ -n ${SNVA:-} ]]; then
  del aws vpc-lattice delete-service-network-vpc-association --service-network-vpc-association-identifier "$SNVA"
  until_gone aws vpc-lattice get-service-network-vpc-association --service-network-vpc-association-identifier "$SNVA"
fi
if [[ -n ${SN:-} ]]; then
  del aws vpc-lattice delete-service-network --service-network-identifier "$SN"
  until_gone aws vpc-lattice get-service-network --service-network-identifier "$SN"
fi

# c01 API 경로
if [[ -n ${VPCE:-} ]]; then
  del aws ec2 delete-vpc-endpoints --vpc-endpoint-ids "$VPCE"
  for _ in $(seq 60); do
    if gone aws ec2 describe-vpc-endpoints --vpc-endpoint-ids "$VPCE"; then break; fi
    s=$(aws ec2 describe-vpc-endpoints --vpc-endpoint-ids "$VPCE" --query 'VpcEndpoints[0].State' --output text)
    [[ ${s,,} == deleted ]] && break; sleep 10
  done
fi
if [[ -n ${RC:-} ]]; then
  del aws vpc-lattice delete-resource-configuration --resource-configuration-identifier "$RC"
  until_gone aws vpc-lattice get-resource-configuration --resource-configuration-identifier "$RC"
fi
if [[ -n ${RGW:-} ]]; then
  del aws vpc-lattice delete-resource-gateway --resource-gateway-identifier "$RGW"
  until_gone aws vpc-lattice get-resource-gateway --resource-gateway-identifier "$RGW"
fi

if [[ -n ${OPS:-} ]]; then
  del aws ec2 terminate-instances --instance-ids "$OPS"
  gone aws ec2 describe-instances --instance-ids "$OPS" || aws ec2 wait instance-terminated --instance-ids "$OPS"
fi
if [[ -n ${NAT:-} ]]; then
  del aws ec2 delete-nat-gateway --nat-gateway-id "$NAT"
  gone aws ec2 describe-nat-gateways --nat-gateway-ids "$NAT" || aws ec2 wait nat-gateway-deleted --nat-gateway-ids "$NAT"
fi
[[ -z ${EIP:-} ]] || { del aws ec2 release-address --allocation-id "$EIP"; until_gone aws ec2 describe-addresses --allocation-ids "$EIP"; }
for v in SG_SNVA SG_RGW SG_EP SG_OPS; do
  [[ -n ${!v:-} ]] || continue
  del aws ec2 delete-security-group --group-id "${!v}"; until_gone aws ec2 describe-security-groups --group-ids "${!v}"
done
for v in S1_1 S1_2; do
  [[ -n ${!v:-} ]] || continue
  del aws ec2 delete-subnet --subnet-id "${!v}"; until_gone aws ec2 describe-subnets --subnet-ids "${!v}"
done
[[ -z ${RTB1:-} ]] || { del aws ec2 delete-route-table --route-table-id "$RTB1"; until_gone aws ec2 describe-route-tables --route-table-ids "$RTB1"; }
# EKS cluster Security Group
for c in $CLUSTERS; do v="CSG_$c"; [[ -z ${!v:-} ]] || until_gone aws ec2 describe-security-groups --group-ids "${!v}"; done

# IAM: 이 lab prefix로 만든 것만
drop_role() { local p
  gone aws iam get-role --role-name "$1" && return 0
  for p in $(aws iam list-attached-role-policies --role-name "$1" --query 'AttachedPolicies[].PolicyArn' --output text); do
    del aws iam detach-role-policy --role-name "$1" --policy-arn "$p"; done
  for p in $(aws iam list-role-policies --role-name "$1" --query 'PolicyNames[]' --output text); do
    del aws iam delete-role-policy --role-name "$1" --policy-name "$p"; done
  del aws iam delete-role --role-name "$1"; until_gone aws iam get-role --role-name "$1"; }
if [[ -n ${MADE_PROFILE:-} ]]; then
  del aws iam remove-role-from-instance-profile --instance-profile-name "$MADE_PROFILE" --role-name "$P-ops-role"
  del aws iam delete-instance-profile --instance-profile-name "$MADE_PROFILE"
  until_gone aws iam get-instance-profile --instance-profile-name "$MADE_PROFILE"
fi
for v in MADE_LATTICE_ROLE MADE_OPS_ROLE MADE_NODE_ROLE MADE_CLUSTER_ROLE; do [[ -z ${!v:-} ]] || drop_role "${!v}"; done
[[ -z ${LATTICE_POLICY:-} ]] || { del aws iam delete-policy --policy-arn "$LATTICE_POLICY"; until_gone aws iam get-policy --policy-arn "$LATTICE_POLICY"; }

mv "$STATE" "$STATE.done-$(date -u +%Y%m%dT%H%M%SZ)"
rm -f "$(dirname "$STATE")"/{kubeconfig,ops_key,ops_key.pub,known_hosts}; rm -rf "$WORK"
log "deleted"
