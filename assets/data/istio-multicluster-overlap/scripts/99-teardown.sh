#!/usr/bin/env bash
# Delete everything the lab created, then verify. Safe to run again after a partial failure.
source "$(dirname "$0")/env.sh"
# Delete nothing from another account, region or PREFIX than the one that made the state.
if recorded; then same_target; fi
set +e
H="$(dirname "$0")"
# Deletes can be refused for a while (API throttling, "update in progress"): try again.
retry() {
  local err
  for _ in $(seq 60); do
    err=$("$@" 2>&1 >/dev/null) && return 0
    [[ $err == *NotFound* || $err == *NoSuchEntity* ]] && return 0   # already deleted: safe to run again
    sleep 10
  done
  echo "$err" >&2; return 1
}
# gone NAME CHECK...: the check has to fail with a "not found" error. Any other error (throttling,
# expired credentials) says nothing about the resource, so it is checked again.
gone() {
  local d=$1 err; shift
  for _ in $(seq 90); do
    if ! err=$("$@" 2>&1 >/dev/null); then
      grep -qiE 'NotFound|NoSuchEntity|does not exist' <<<"$err" && { log "gone: $d"; return 0; }
      log "$d: check failed, retrying: $err"
    fi
    sleep 10
  done
  log "STILL PRESENT: $d"; return 1
}
endpoint_live() { # a deleted endpoint can still be described for a while
  local s
  s=$(aws ec2 describe-vpc-endpoints --vpc-endpoint-ids "$1" --query 'VpcEndpoints[0].State' --output text) || return
  [[ ${s,,} != deleted ]] || { echo "NotFound: $1 is deleted" >&2; return 1; }
}
union() { tr ' \t' '\n\n' <<<"$*" | grep -vxE '(None)?' | sort -u; }

# IAM role names are unique in the account: with the mark of $P-cluster-role, this state owns the PREFIX.
# Without it, only the IDs recorded in the state file are deleted (no tag or name lookups).
owner=0; made CLUSTER_ROLE "$P-cluster-role" && owner=1
((owner)) || log "no mark for $P-cluster-role in $STATE: deleting only what the state records"
mine=(); made C1 "$C1" && mine+=("$C1"); made C2 "$C2" && mine+=("$C2")
# Tag lookups are limited to the two lab VPCs (the Elastic IP lookup has no VPC to filter on).
# Without both VPC IDs, the VPC lookups are skipped.
V1=${V1:-$(vpc_id "$C1_VPC_NAME")}; V2=${V2:-$(vpc_id "$C2_VPC_NAME")}
vpcs=""
[[ $V1 == vpc-* && $V2 == vpc-* ]] && vpcs="$V1,$V2"
[[ -n $vpcs ]] || log "VPC IDs unknown: skipping VPC tag lookups"
look=""; ((owner)) && look=$vpcs
tag="Name=tag:$TAG_KEY,Values=$TAG_VALUE"

# 1. LoadBalancer Services first, so the controller removes its NLBs and security groups.
if [[ -n ${OPS:-} ]]; then
  "$H/ssh-ops.sh" run 'for c in c1 c2; do kubectl --context $c -n istio-system delete svc istio-eastwestgateway --timeout=300s; done'
fi
for c in "${mine[@]}"; do
  n="$c-eastwest"
  gone "NLB $n" aws elbv2 describe-load-balancers --names "$n" && continue
  # The controller did not remove it, and nothing will once the cluster is gone.
  arn=$(aws elbv2 describe-load-balancers --names "$n" --query 'LoadBalancers[0].LoadBalancerArn' --output text) &&
    retry aws elbv2 delete-load-balancer --load-balancer-arn "$arn"
  gone "NLB $n" aws elbv2 describe-load-balancers --names "$n" || { log "delete $n, then run this again"; exit 1; }
done

# 2. Resource endpoints -> resource configurations -> resource gateways.
ids="${VPCE_GW1:-} ${VPCE_GW2:-} ${VPCE_API1:-} ${VPCE_API2:-}"
[[ -n $look ]] && ids="$ids $(aws ec2 describe-vpc-endpoints --filters "Name=vpc-id,Values=$vpcs" "$tag" "Name=tag:Name,Values=$P-api1,$P-api2,$P-gw1,$P-gw2" \
  --query 'VpcEndpoints[?State!=`deleted`].VpcEndpointId' --output text)"
endpoints=$(union "$ids")
for id in $endpoints; do retry aws ec2 delete-vpc-endpoints --vpc-endpoint-ids "$id"; done
for id in $endpoints; do gone "$id" endpoint_live "$id"; done
for v in RC_GW1 RC_GW2 RC_API1 RC_API2; do
  [[ -n ${!v:-} ]] && retry aws vpc-lattice delete-resource-configuration --resource-configuration-identifier "${!v}"
done
for v in RC_GW1 RC_GW2 RC_API1 RC_API2; do
  [[ -n ${!v:-} ]] && gone "${!v}" aws vpc-lattice get-resource-configuration --resource-configuration-identifier "${!v}"
done
for v in RGW1 RGW2; do
  [[ -n ${!v:-} ]] && retry aws vpc-lattice delete-resource-gateway --resource-gateway-identifier "${!v}"
done
for v in RGW1 RGW2; do
  [[ -n ${!v:-} ]] && gone "${!v}" aws vpc-lattice get-resource-gateway --resource-gateway-identifier "${!v}"
done

# 3. Node groups, clusters, the controller's target groups, instance.
for c in "${mine[@]}"; do retry aws eks delete-nodegroup --cluster-name "$c" --nodegroup-name ng; done
for c in "${mine[@]}"; do aws eks wait nodegroup-deleted --cluster-name "$c" --nodegroup-name ng; retry aws eks delete-cluster --name "$c"; done
deleted=()   # marks to clear once the steps that still use the cluster names are done
for k in C1 C2; do
  c=${!k}
  made "$k" "$c" || continue
  aws eks wait cluster-deleted --name "$c"; gone "$c" aws eks describe-cluster --name "$c" && deleted+=("$k")
done
if ((${#mine[@]})); then
  for a in $(C1=${mine[0]} C2=${mine[1]:-${mine[0]}} lbc_target_groups); do retry aws elbv2 delete-target-group --target-group-arn "$a"; done
fi
if [[ -n ${OPS:-} ]]; then
  retry aws ec2 terminate-instances --instance-ids "$OPS"; aws ec2 wait instance-terminated --instance-ids "$OPS"
fi

# 4. NAT gateway and EIP (billed per hour, delete before the slow leftovers).
ids="${NAT:-}"
[[ -n $look ]] && ids="$ids $(aws ec2 describe-nat-gateways --filter "Name=vpc-id,Values=$V2" "$tag" "Name=tag:Name,Values=$P-nat" \
  Name=state,Values=pending,available,failed --query 'NatGateways[].NatGatewayId' --output text)"
for id in $(union "$ids"); do
  retry aws ec2 delete-nat-gateway --nat-gateway-id "$id"
  aws ec2 wait nat-gateway-deleted --nat-gateway-ids "$id"
done
ids="${EIP:-}"
((owner)) && ids="$ids $(aws ec2 describe-addresses --filters "$tag" "Name=tag:Name,Values=$P-nat" --query 'Addresses[].AllocationId' --output text)"
for id in $(union "$ids"); do retry aws ec2 release-address --allocation-id "$id"; done

# 5. Security groups (lab ones, the controller's and EKS's), subnets, route tables. ENIs take a while to disappear.
ids="${SG_OPS:-} ${SG_GW1:-} ${SG_GW2:-} ${SG_RGW1:-} ${SG_RGW2:-} ${SG_EP1:-} ${SG_EP2:-} ${CSG1:-} ${CSG2:-}"
if [[ -n $look ]]; then
  ids="$ids $(aws ec2 describe-security-groups --filters "Name=vpc-id,Values=$look" "$tag" "Name=group-name,Values=$P-ops,$P-gw1,$P-gw2,$P-rgw1,$P-rgw2,$P-ep1,$P-ep2" --query 'SecurityGroups[].GroupId' --output text)"
fi
if [[ -n $vpcs ]]; then
  for c in "${mine[@]}"; do
    for key in elbv2.k8s.aws/cluster aws:eks:cluster-name; do
      # EKS cannot delete a cluster security group that our rules still reference, so it can be left behind.
      ids="$ids $(aws ec2 describe-security-groups --filters "Name=vpc-id,Values=$vpcs" "Name=tag:$key,Values=$c" --query 'SecurityGroups[].GroupId' --output text)"
    done
  done
fi
sgs=$(union "$ids")
for g in $sgs; do # show every target before touching its rules
  log "security group to delete: $(aws ec2 describe-security-groups --group-ids "$g" --query 'SecurityGroups[0].[GroupId,GroupName,VpcId]' --output text 2>/dev/null || echo "$g (already gone)")"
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
# A deleted cluster's name is free again: without this, a later run would delete a new cluster of that name.
for k in "${deleted[@]}"; do unmake "$k"; done
ids="${S2_1:-} ${S2_2:-}"
[[ -n $look ]] && ids="$ids $(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$V2" "$tag" "Name=tag:Name,Values=$P-private-1,$P-private-2" --query 'Subnets[].SubnetId' --output text)"
for id in $(union "$ids"); do
  for _ in $(seq 60); do aws ec2 delete-subnet --subnet-id "$id" 2>/dev/null && break
    aws ec2 describe-subnets --subnet-ids "$id" >/dev/null 2>&1 || break; sleep 10; done
  gone "$id" aws ec2 describe-subnets --subnet-ids "$id"
done
ids="${RTB2:-}"
[[ -n $look ]] && ids="$ids $(aws ec2 describe-route-tables --filters "Name=vpc-id,Values=$V2" "$tag" "Name=tag:Name,Values=$P-private" --query 'RouteTables[].RouteTableId' --output text)"
for id in $(union "$ids"); do
  retry aws ec2 delete-route-table --route-table-id "$id" && gone "$id" aws ec2 describe-route-tables --route-table-ids "$id"
done

# 6. IAM, only what this state made. $P-cluster-role is the last to go (below).
ACCT=$(aws sts get-caller-identity --query Account --output text)
if made PROFILE "$P-ops"; then
  retry aws iam remove-role-from-instance-profile --instance-profile-name "$P-ops" --role-name "$P-ops-role"
  retry aws iam delete-instance-profile --instance-profile-name "$P-ops" && unmake PROFILE
fi
made OPS_ROLE "$P-ops-role" && retry aws iam delete-role-policy --role-name "$P-ops-role" --policy-name eks-describe
drop_role() { # mark name
  local a
  made "$1" "$2" || return 0
  for a in $(aws iam list-attached-role-policies --role-name "$2" --query 'AttachedPolicies[].PolicyArn' --output text); do
    retry aws iam detach-role-policy --role-name "$2" --policy-arn "$a"
  done
  retry aws iam delete-role --role-name "$2"; gone "$2" aws iam get-role --role-name "$2" && unmake "$1"
}
drop_role NODE_ROLE "$P-node-role"; drop_role OPS_ROLE "$P-ops-role"; drop_role LBC_ROLE "$P-lbc-role"
made LBC_POLICY "$P-lbc-policy" &&
  retry aws iam delete-policy --policy-arn "arn:aws:iam::$ACCT:policy/$P-lbc-policy" && unmake LBC_POLICY
rm -f "$(dirname "$STATE")/ops_key" "$(dirname "$STATE")/ops_key.pub" "$(dirname "$STATE")/known_hosts" "$(dirname "$STATE")/ops.env"
# Set the state file aside only when every line of the check is empty, so the create steps can run again.
left=$("$H/98-verify-gone.sh"); rc=$?
# $P-cluster-role marks this state as the owner of the PREFIX, so it stays while anything else is left:
# the next run then still finds the leftovers by tag.
if ((!rc)) && made CLUSTER_ROLE "$P-cluster-role" &&
  ! grep -vxE "IAM roles: $P-cluster-role *" <<<"$left" | grep -qvE ': *$'; then
  drop_role CLUSTER_ROLE "$P-cluster-role"
  left=$("$H/98-verify-gone.sh"); rc=$?
fi
echo "$left"
if ((rc)) || grep -qvE ': *$' <<<"$left"; then log "resources remain (or the check failed): $STATE is kept. Run this again; what this state did not create is not deleted"; exit 1; fi
mv "$STATE" "$STATE.deleted-$(date -u +%Y%m%dT%H%M%SZ)"
