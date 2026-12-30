#!/usr/bin/env bash
# Read-only security audit of the lab: run after each create step from 30-clusters.sh on.
source "$(dirname "$0")/env.sh"
for c in "$C1" "$C2"; do aws eks describe-cluster --name "$c" --query 'cluster.[name,resourcesVpcConfig.endpointPublicAccess]' --output text; done
for v in "$V1" "$V2"; do
  echo "security groups with world ingress, created by this lab:"
  aws ec2 describe-security-groups --filters "Name=vpc-id,Values=$v" --output json |
    python3 -c 'import json,sys
for g in json.load(sys.stdin)["SecurityGroups"]:
    lab = any(x in g["GroupName"] for x in ("'"$P"'-","k8s-"))
    for r in g["IpPermissions"]:
        if lab and ([i for i in r.get("IpRanges",[]) if i["CidrIp"]=="0.0.0.0/0"] or [i for i in r.get("Ipv6Ranges",[]) if i["CidrIpv6"]=="::/0"]): print("  VIOLATION", g["GroupId"], g["GroupName"])'
done
echo "load balancer schemes:"; aws elbv2 describe-load-balancers --query "LoadBalancers[?starts_with(LoadBalancerName,'$P-')].[LoadBalancerName,Scheme]" --output text
echo "instances with a public IP:"; aws ec2 describe-instances --filters "Name=vpc-id,Values=$V1,$V2" "Name=tag:$TAG_KEY,Values=$TAG_VALUE" --query 'Reservations[].Instances[?PublicIpAddress!=null].InstanceId' --output text
echo "eks nodes with a public IP:"; aws ec2 describe-instances --filters "Name=tag:eks:cluster-name,Values=$C1,$C2" --query 'Reservations[].Instances[?PublicIpAddress!=null].InstanceId' --output text
