#!/usr/bin/env bash
# Read-only: every line must be empty.
source "$(dirname "$0")/env.sh"
if recorded; then same_target; fi
log "checking region $AWS_REGION, PREFIX=$P"
f="Name=tag:$TAG_KEY,Values=$TAG_VALUE"
q() { echo "$1: $("${@:2}" 2>&1 | tr '\n' ' ')"; }
q "EKS clusters"            aws eks list-clusters --query "clusters[?starts_with(@,'$P-')]" --output text
q "instances"               aws ec2 describe-instances --filters "$f" Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text
q "volumes"                 aws ec2 describe-volumes --filters "$f" --query 'Volumes[].VolumeId' --output text
q "NAT gateways"            aws ec2 describe-nat-gateways --filter "$f" Name=state,Values=pending,available,deleting --query 'NatGateways[].NatGatewayId' --output text
q "Elastic IPs"             aws ec2 describe-addresses --filters "$f" --query 'Addresses[].AllocationId' --output text
q "VPC endpoints"           aws ec2 describe-vpc-endpoints --filters "$f" --query 'VpcEndpoints[?State!=`deleted`].VpcEndpointId' --output text
q "subnets"                 aws ec2 describe-subnets --filters "$f" --query 'Subnets[].SubnetId' --output text
q "route tables"            aws ec2 describe-route-tables --filters "$f" --query 'RouteTables[].RouteTableId' --output text
q "security groups"         aws ec2 describe-security-groups --filters "$f" --query 'SecurityGroups[].GroupId' --output text
q "controller SGs"          aws ec2 describe-security-groups --filters "Name=tag:elbv2.k8s.aws/cluster,Values=$C1,$C2" --query 'SecurityGroups[].GroupId' --output text
q "EKS cluster SGs"         aws ec2 describe-security-groups --filters "Name=tag:aws:eks:cluster-name,Values=$C1,$C2" --query 'SecurityGroups[].GroupId' --output text
q "network interfaces"      aws ec2 describe-network-interfaces --query "NetworkInterfaces[?contains(Description,'$P-')].NetworkInterfaceId" --output text
q "load balancers"          aws elbv2 describe-load-balancers --query "LoadBalancers[?starts_with(LoadBalancerName,'$P-')].LoadBalancerName" --output text
q "target groups"           lbc_target_groups
q "resource gateways"       aws vpc-lattice list-resource-gateways --query "items[?starts_with(name,'$P-')].id" --output text
q "resource configurations" aws vpc-lattice list-resource-configurations --query "items[?starts_with(name,'$P-')].id" --output text
q "IAM roles"               aws iam list-roles --query "Roles[?starts_with(RoleName,'$P-')].RoleName" --output text
q "instance profiles"       aws iam list-instance-profiles --query "InstanceProfiles[?starts_with(InstanceProfileName,'$P-')].InstanceProfileName" --output text
q "IAM policies"            aws iam list-policies --scope Local --query "Policies[?starts_with(PolicyName,'$P-')].PolicyName" --output text
q "log groups"              aws logs describe-log-groups --log-group-name-prefix "/aws/eks/$P-" --query 'logGroups[].logGroupName' --output text
