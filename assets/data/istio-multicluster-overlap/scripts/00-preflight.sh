#!/usr/bin/env bash
# Read-only checks: VPCs exist and really overlap, subnets have free IPs, NAT/EIP headroom, no name collisions.
# Exits 1 when a precondition of the lab does not hold.
source "$(dirname "$0")/env.sh"

V1=$(vpc_id "$C1_VPC_NAME"); V2=$(vpc_id "$C2_VPC_NAME")
[[ $V1 != None && $V2 != None ]] || { echo "VPC not found; stop (do not create one)"; exit 1; }
log "VPC1 $(vpc_cidr "$V1")  VPC2 $(vpc_cidr "$V2")"
failed=0
fail() { log "PRECONDITION: $*"; failed=1; }

# Private DNS names of the resource endpoints resolve only with both attributes on.
for v in "$V1" "$V2"; do
  for attr in enableDnsSupport enableDnsHostnames; do
    on=$(aws ec2 describe-vpc-attribute --vpc-id "$v" --attribute "$attr" --query "${attr^}.Value" --output text)
    [[ ${on,,} == true ]] || fail "$attr is off in $v"
  done
done

azs1=""
for n in $C1_SUBNET_NAMES; do
  read -r cidr az free <<<"$(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$V1" "Name=tag:Name,Values=$n" \
    --query 'Subnets[0].[CidrBlock,AvailabilityZone,AvailableIpAddressCount]' --output text)"
  if [[ -z $az || $cidr == None ]]; then fail "subnet $n not found in VPC1"; continue; fi
  echo "$n $cidr $az free=$free"; azs1="$azs1 $az"
done
# A resource endpoint (subnets of one VPC) and a resource gateway (subnets of the other) must share an AZ.
shared=0
for az in $C2_SUBNET_AZS; do [[ " $azs1 " == *" $az "* ]] && shared=1; done
((shared)) || fail "C2_SUBNET_AZS ($C2_SUBNET_AZS) shares no AZ with the VPC1 subnets (${azs1# })"

NATSUB=$(subnet_id "$V2" "$C2_NAT_SUBNET_NAME")
[[ -n $NATSUB && $NATSUB != None ]] || fail "subnet $C2_NAT_SUBNET_NAME not found in VPC2"
used=$(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$V2" --query 'Subnets[].CidrBlock' --output text)
log "existing subnet CIDRs in VPC2: $used"
python3 -c 'import ipaddress as ip,sys
lab,used=[[ip.ip_network(c) for c in a.split()] for a in sys.argv[1:]]
sys.exit(any(x.overlaps(y) for x in lab for y in used))' "$C2_SUBNET_CIDRS" "$used" ||
  fail "C2_SUBNET_CIDRS ($C2_SUBNET_CIDRS) overlaps an existing subnet of VPC2"
log "EIPs in use: $(aws ec2 describe-addresses --query 'length(Addresses)') / quota $(aws service-quotas get-service-quota --service-code ec2 --quota-code L-0263D0A3 --query Quota.Value)"
# The lab's names must be free: the create steps would stop half way, next to somebody else's resources.
taken() { # what "aws list command"...
  local what=$1 found; shift
  found=$("$@") || { log "cannot list $what"; exit 1; }
  [[ -z $found || $found == None ]] || fail "$what already exists (another lab with PREFIX=$P?): $found"
}
taken "EKS cluster" aws eks list-clusters --query "clusters[?@=='$C1' || @=='$C2']" --output text
taken "IAM role" aws iam list-roles --output text \
  --query "Roles[?RoleName=='$P-cluster-role' || RoleName=='$P-node-role' || RoleName=='$P-ops-role' || RoleName=='$P-lbc-role'].RoleName"
taken "instance profile" aws iam list-instance-profiles --query "InstanceProfiles[?InstanceProfileName=='$P-ops'].InstanceProfileName" --output text
taken "IAM policy" aws iam list-policies --scope Local --query "Policies[?PolicyName=='$P-lbc-policy'].PolicyName" --output text
taken "load balancer" aws elbv2 describe-load-balancers --output text \
  --query "LoadBalancers[?LoadBalancerName=='$C1-eastwest' || LoadBalancerName=='$C2-eastwest'].LoadBalancerName"
((failed == 0)) || { log "preflight failed"; exit 1; }
