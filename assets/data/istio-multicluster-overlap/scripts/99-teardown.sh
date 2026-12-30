#!/usr/bin/env bash
# Delete everything the lab created, then verify. Safe to run again after a partial failure.
source "$(dirname "$0")/env.sh"
set +e
H="$(dirname "$0")"
# Deletes can be refused for a while (API throttling, "update in progress"): try again.
retry() {
  local err
  for _ in $(seq 60); do
    err=$("$@" 2>&1 >/dev/null) && return 0
    [[ $err == *NotFound* ]] && return 0   # already deleted: safe to run again
    sleep 10
  done
  echo "$err" >&2; return 1
}

gone() { local d=$1; shift; for _ in $(seq 90); do "$@" >/dev/null 2>&1 || { log "gone: $d"; return 0; }; sleep 10; done; log "STILL PRESENT: $d"; return 1; }

# 1. LoadBalancer Services first, so the controller removes its NLBs and security groups.
if [[ -n ${OPS:-} ]]; then
  "$H/ssh-ops.sh" run 'for c in c1 c2; do kubectl --context $c -n istio-system delete svc istio-eastwestgateway --timeout=300s; done'
fi
for i in 1 2; do gone "NLB $P-c$i-eastwest" aws elbv2 describe-load-balancers --names "$P-c$i-eastwest"; done

# 2. Resource endpoints -> resource configurations -> resource gateways.
for v in VPCE_GW1 VPCE_GW2 VPCE_API1 VPCE_API2; do
  [[ -n ${!v:-} ]] && aws ec2 delete-vpc-endpoints --vpc-endpoint-ids "${!v}" >/dev/null
done
for v in VPCE_GW1 VPCE_GW2 VPCE_API1 VPCE_API2; do
  id=${!v:-}; [[ -n $id ]] || continue
  gone "$id" bash -c "s=\$(aws ec2 describe-vpc-endpoints --vpc-endpoint-ids $id --query 'VpcEndpoints[0].State' --output text) && [[ \$s != deleted ]]"
done
for v in RC_GW1 RC_GW2 RC_API1 RC_API2; do
  [[ -n ${!v:-} ]] && retry aws vpc-lattice delete-resource-configuration --resource-configuration-identifier "${!v}"
done
for v in RC_GW1 RC_GW2 RC_API1 RC_API2; do
  [[ -n ${!v:-} ]] && gone "${!v}" aws vpc-lattice get-resource-configuration --resource-configuration-identifier "${!v}"
done
for v in RGW1 RGW2; do
  [[ -n ${!v:-} ]] && aws vpc-lattice delete-resource-gateway --resource-gateway-identifier "${!v}" >/dev/null
done
for v in RGW1 RGW2; do
  [[ -n ${!v:-} ]] && gone "${!v}" aws vpc-lattice get-resource-gateway --resource-gateway-identifier "${!v}"
done

# 3. Node groups, clusters, instance.
for c in "$C1" "$C2"; do aws eks delete-nodegroup --cluster-name "$c" --nodegroup-name ng >/dev/null; done
for c in "$C1" "$C2"; do aws eks wait nodegroup-deleted --cluster-name "$c" --nodegroup-name ng; retry aws eks delete-cluster --name "$c"; done
for c in "$C1" "$C2"; do aws eks wait cluster-deleted --name "$c"; gone "$c" aws eks describe-cluster --name "$c"; done
if [[ -n ${OPS:-} ]]; then
  aws ec2 terminate-instances --instance-ids "$OPS" >/dev/null; aws ec2 wait instance-terminated --instance-ids "$OPS"
fi

# 4. NAT gateway and EIP (billed per hour, delete before the slow leftovers).
if [[ -n ${NAT:-} ]]; then
  aws ec2 delete-nat-gateway --nat-gateway-id "$NAT" >/dev/null
  aws ec2 wait nat-gateway-deleted --nat-gateway-ids "$NAT"
fi
[[ -n ${EIP:-} ]] && aws ec2 release-address --allocation-id "$EIP"

# 5. Security groups (lab ones and the controller's), subnets, route table. ENIs take a while to disappear.
sgs=$(aws ec2 describe-security-groups --filters "Name=tag:$TAG_KEY,Values=$TAG_VALUE" --query 'SecurityGroups[].GroupId' --output text)
sgs="$sgs $(aws ec2 describe-security-groups --filters "Name=tag:elbv2.k8s.aws/cluster,Values=$C1,$C2" --query 'SecurityGroups[].GroupId' --output text)"
# EKS cannot delete a cluster security group that our rules still reference, so it can be left behind.
for c in "$C1" "$C2"; do
  sgs="$sgs $(aws ec2 describe-security-groups --filters "Name=group-name,Values=eks-cluster-sg-$c-*" --query 'SecurityGroups[].GroupId' --output text)"
done
for g in $sgs; do # break cross-references first
  rules=$(aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$g" --query 'SecurityGroupRules[?!IsEgress].SecurityGroupRuleId' --output text)
  [[ -n $rules && $rules != None ]] && aws ec2 revoke-security-group-ingress --group-id "$g" --security-group-rule-ids $rules >/dev/null
done
for g in $sgs; do
  for _ in $(seq 60); do aws ec2 delete-security-group --group-id "$g" >/dev/null 2>&1 && break
    aws ec2 describe-security-groups --group-ids "$g" >/dev/null 2>&1 || break; sleep 10; done
  gone "$g" aws ec2 describe-security-groups --group-ids "$g"
done
for v in S2_1 S2_2; do
  id=${!v:-}; [[ -n $id ]] || continue
  for _ in $(seq 60); do aws ec2 delete-subnet --subnet-id "$id" 2>/dev/null && break
    aws ec2 describe-subnets --subnet-ids "$id" >/dev/null 2>&1 || break; sleep 10; done
  gone "$id" aws ec2 describe-subnets --subnet-ids "$id"
done
[[ -n ${RTB2:-} ]] && aws ec2 delete-route-table --route-table-id "$RTB2" && gone "$RTB2" aws ec2 describe-route-tables --route-table-ids "$RTB2"

# 6. IAM.
ACCT=$(aws sts get-caller-identity --query Account --output text)
aws iam remove-role-from-instance-profile --instance-profile-name "$P-ops" --role-name "$P-ops-role"
aws iam delete-instance-profile --instance-profile-name "$P-ops"
aws iam delete-role-policy --role-name "$P-ops-role" --policy-name eks-describe
for r in "$P-cluster-role" "$P-node-role" "$P-ops-role" "$P-lbc-role"; do
  for a in $(aws iam list-attached-role-policies --role-name "$r" --query 'AttachedPolicies[].PolicyArn' --output text); do
    aws iam detach-role-policy --role-name "$r" --policy-arn "$a"
  done
  aws iam delete-role --role-name "$r"; gone "$r" aws iam get-role --role-name "$r"
done
aws iam delete-policy --policy-arn "arn:aws:iam::$ACCT:policy/$P-lbc-policy"
rm -f "$(dirname "$STATE")/ops_key" "$(dirname "$STATE")/ops_key.pub" "$(dirname "$STATE")/known_hosts" "$(dirname "$STATE")/ops.env"
"$H/98-verify-gone.sh"
