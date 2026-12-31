#!/usr/bin/env bash
# [작업 host] 읽기 전용. private EKS, public IP 없음, world ingress 없음, load balancer 없음, VPC 수 변화 없음.
set -euo pipefail; source "$(dirname "$0")/env.sh"
if recorded; then same_target; fi
bad=0; check() { if [[ $2 == "$3" ]]; then echo "OK    $1: $2"; else echo "FAIL  $1: $2 (expected $3)"; bad=1; fi; }
sgs=()
for c in $CLUSTERS; do
  read -r pub prv sg <<<"$(aws eks describe-cluster --name "$(eks_name "$c")" --query 'cluster.resourcesVpcConfig.[endpointPublicAccess,endpointPrivateAccess,clusterSecurityGroupId]' --output text)"
  check "$c endpoint public/private" "${pub,,}/${prv,,}" false/true; sgs+=("$sg")
  ips=$(aws ec2 describe-instances --filters "Name=tag:eks:cluster-name,Values=$(eks_name "$c")" Name=instance-state-name,Values=running \
    --query 'length(Reservations[].Instances[].PublicIpAddress)')
  check "$c node public IPs" "$ips" 0
  lb=$(aws resourcegroupstaggingapi get-resources --resource-type-filters elasticloadbalancing:loadbalancer \
    --tag-filters "Key=kubernetes.io/cluster/$(eks_name "$c")" --query 'length(ResourceTagMappingList)')
  check "$c load balancers" "$lb" 0
done
check "ops public IP" "$(aws ec2 describe-instances --instance-ids "$OPS" --query 'length(Reservations[].Instances[].PublicIpAddress)')" 0
for v in SG_OPS SG_RGW SG_EP SG_SNVA; do [[ -z ${!v:-} ]] || sgs+=("${!v}"); done
world=$(aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$(IFS=,; echo "${sgs[*]}")" \
  --query "length(SecurityGroupRules[?!IsEgress && (CidrIpv4=='0.0.0.0/0' || CidrIpv6=='::/0')])")
check "world ingress rules in ${#sgs[@]} groups" "$world" 0
check "VPC count" "$(aws ec2 describe-vpcs --query 'length(Vpcs)')" "$VPC_COUNT"
exit $bad
