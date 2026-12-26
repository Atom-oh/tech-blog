#!/usr/bin/env bash
# Security group without ingress, instance role with SSM only, and the servers. Everything carries the Project tag.
# A1-A5 AL2023 (planted later), C1 AL2023 (never touched, the "normal server"), B1-B5 Bottlerocket (EKS variant, no cluster), E1 AL2023 EKS node image (no cluster)
. "$(dirname "$0")/env.sh"; network; put SUBNET "${SUBNETS[0]}"; echo "free IPs before: $(free_ips "${SUBNETS[@]}")" | tee "$OUT/free-ips.txt"
SG=$(aws ec2 create-security-group --group-name $P-server --description 'autostart lab servers, no ingress' --vpc-id "$VPC" --tag-specifications "ResourceType=security-group,Tags=[{Key=Project,Value=$TAG},{Key=Name,Value=$P-server}]" --query GroupId --output text); put SG "$SG"
role $P-ec2 ec2.amazonaws.com AmazonSSMManagedInstanceCore AmazonEC2ContainerRegistryPullOnly   # the second one lets Bottlerocket pull its own admin and control containers
aws iam create-instance-profile --instance-profile-name $P-ec2 --tags Key=Project,Value=$TAG --query InstanceProfile.InstanceProfileName --output text
aws iam add-role-to-instance-profile --instance-profile-name $P-ec2 --role-name $P-ec2
sleep 12   # IAM propagation
"$HERE/servers.sh" A1 A2 A3 A4 A5 C1 B1 B2 B3 B4 B5 E1
