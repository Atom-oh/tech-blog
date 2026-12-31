#!/usr/bin/env bash
# [작업 host] 읽기 전용. state와 무관하게 이 lab의 이름과 tag로 남은 자원을 센다. 하나라도 있으면 exit 1.
set -euo pipefail; source "$(dirname "$0")/env.sh"; source "$(dirname "$0")/aws-lib.sh"
if recorded; then same_target; fi
log "checking region $AWS_REGION, PREFIX=$P"
left=0
check() { local what=$1 found; shift; found=$("$@") || { log "cannot check $what"; exit 1; }
  found=$(tr '\n\t' '  ' <<<"$found"); found=${found%% }
  if [[ -z ${found// /} || $found == None ]]; then echo "none  $what"; else echo "LEFT  $what: $found"; left=1; fi; }
# project tag는 모든 PREFIX가 같으므로 이 lab의 script가 붙이는 Name tag만 센다.
# 자원 이름을 새로 만들면 여기에 추가한다. "$P-*"는 "$P-b" 같은 다른 PREFIX도 잡으므로 쓰지 않는다.
names="$P-nat,$P-private,$P-private-1,$P-private-2,$P-ops,$P-rgw,$P-ep,$P-snva,$P-api"
T=("Name=tag:$TAG_KEY,Values=$TAG_VALUE" "Name=tag:Name,Values=$names")
check "EKS cluster" aws eks list-clusters --query "clusters[?starts_with(@,'$P-')]" --output text
check "EC2 instance" aws ec2 describe-instances --filters "${T[@]}" Name=instance-state-name,Values=pending,running,stopping,stopped,shutting-down --query 'Reservations[].Instances[].InstanceId' --output text
for c in $CLUSTERS; do
  check "node instance $c" aws ec2 describe-instances --filters "Name=tag:eks:cluster-name,Values=$(eks_name "$c")" Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text
  check "cluster SG $c" aws ec2 describe-security-groups --filters "Name=tag:aws:eks:cluster-name,Values=$(eks_name "$c")" --query 'SecurityGroups[].GroupId' --output text
  check "ENI $c" aws ec2 describe-network-interfaces --filters "Name=tag:cluster.k8s.amazonaws.com/name,Values=$(eks_name "$c")" --query 'NetworkInterfaces[].NetworkInterfaceId' --output text
done
check "NAT gateway" aws ec2 describe-nat-gateways --filter "${T[@]}" Name=state,Values=pending,available,deleting --query 'NatGateways[].NatGatewayId' --output text
check "EIP" aws ec2 describe-addresses --filters "${T[@]}" --query 'Addresses[].AllocationId' --output text
check "subnet" aws ec2 describe-subnets --filters "${T[@]}" --query 'Subnets[].SubnetId' --output text
check "route table" aws ec2 describe-route-tables --filters "${T[@]}" --query 'RouteTables[].RouteTableId' --output text
check "security group" aws ec2 describe-security-groups --filters "${T[@]}" --query 'SecurityGroups[].GroupId' --output text
check "volume" aws ec2 describe-volumes --filters "${T[@]}" --query 'Volumes[].VolumeId' --output text
check "VPC endpoint" aws ec2 describe-vpc-endpoints --filters "${T[@]}" --query "VpcEndpoints[?State!='deleted'].VpcEndpointId" --output text
check "service network" aws vpc-lattice list-service-networks --query "items[?name=='$SERVICE_NETWORK'].id" --output text
check "Lattice service" lattice_list services
check "target group" lattice_list target-groups
check "resource gateway" aws vpc-lattice list-resource-gateways --query "items[?starts_with(name,'$P-')].id" --output text
check "resource configuration" aws vpc-lattice list-resource-configurations --query "items[?starts_with(name,'$P-')].id" --output text
check "IAM role" aws iam list-roles --query "Roles[?starts_with(RoleName,'$P-')].RoleName" --output text
check "IAM policy" aws iam list-policies --scope Local --query "Policies[?starts_with(PolicyName,'$P-')].PolicyName" --output text
check "instance profile" aws iam list-instance-profiles --query "InstanceProfiles[?starts_with(InstanceProfileName,'$P-')].InstanceProfileName" --output text
exit $left
