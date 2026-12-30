#!/usr/bin/env bash
# Read-only checks: VPCs exist and really overlap, subnets have free IPs, NAT/EIP headroom, no name collisions.
source "$(dirname "$0")/env.sh"

V1=$(vpc_id "$C1_VPC_NAME"); V2=$(vpc_id "$C2_VPC_NAME")
[[ $V1 != None && $V2 != None ]] || { echo "VPC not found; stop (do not create one)"; exit 1; }
log "VPC1 $(vpc_cidr "$V1")  VPC2 $(vpc_cidr "$V2")"

for n in $C1_SUBNET_NAMES; do
  aws ec2 describe-subnets --filters "Name=vpc-id,Values=$V1" "Name=tag:Name,Values=$n" \
    --query 'Subnets[0].[CidrBlock,AvailabilityZone,AvailableIpAddressCount]' --output text
done
log "existing subnet CIDRs in VPC2 (the lab CIDRs must not be in this list): $(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$V2" --query 'Subnets[].CidrBlock' --output text)"
log "EIPs in use: $(aws ec2 describe-addresses --query 'length(Addresses)') / quota $(aws service-quotas get-service-quota --service-code ec2 --quota-code L-0263D0A3 --query Quota.Value)"
log "EKS name collisions: $(aws eks list-clusters --query "clusters[?starts_with(@, '$P-')]" --output text)"
log "IAM name collisions: $(aws iam list-roles --query "Roles[?starts_with(RoleName, '$P-')].RoleName" --output text)"
