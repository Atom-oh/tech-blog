#!/usr/bin/env bash
# Small private-only EKS cluster inside an EXISTING VPC. Creates no VPC, NAT, public IP, load balancer or ingress rule.
# Usage: EXPECTED_ACCOUNT=<id> VPC_NAME=<Name tag> SUBNET_NAMES="<Name tag> <Name tag>" eks-up.sh
set -euo pipefail
export AWS_REGION=${AWS_REGION:-ap-northeast-2} AWS_PAGER=
C=${CLUSTER:-cmstale-lab}; TAG=${TAG:-tech-blog-configmap-stale-value}; VER=${VER:-1.37}
[ -n "${EXPECTED_ACCOUNT:-}" ] || { echo "EXPECTED_ACCOUNT is required" >&2; exit 1; }
acct=$(aws sts get-caller-identity --query Account --output text)
[ "$acct" = "$EXPECTED_ACCOUNT" ] || { echo "wrong account" >&2; exit 1; }
vpc=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=$VPC_NAME" --query 'Vpcs[].VpcId' --output text)
[ -n "$vpc" ] && [ "$vpc" != None ] && [ "$(wc -w <<<"$vpc")" = 1 ] || { echo "VPC lookup failed; not creating one" >&2; exit 1; }
subnets=()
for n in $SUBNET_NAMES; do
  read -r id pub < <(aws ec2 describe-subnets --filters "Name=vpc-id,Values=$vpc" "Name=tag:Name,Values=$n" --query 'Subnets[0].[SubnetId,MapPublicIpOnLaunch]' --output text)
  [ "$pub" = False ] || { echo "subnet $n missing or public" >&2; exit 1; }; subnets+=("$id"); done
role(){ # name service policies...
  local r=$1 s=$2; shift 2
  aws iam create-role --role-name "$r" --tags Key=Project,Value="$TAG" --assume-role-policy-document "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"$s\"},\"Action\":\"sts:AssumeRole\"}]}" --query Role.RoleName --output text
  for p in "$@"; do aws iam attach-role-policy --role-name "$r" --policy-arn "arn:aws:iam::aws:policy/$p"; done; }
role "$C-cluster" eks.amazonaws.com AmazonEKSClusterPolicy
role "$C-node" ec2.amazonaws.com AmazonEKSWorkerNodePolicy AmazonEKS_CNI_Policy AmazonEC2ContainerRegistryReadOnly AmazonSSMManagedInstanceCore
sleep 12   # IAM propagation
aws eks create-cluster --name "$C" --kubernetes-version "$VER" --role-arn "arn:aws:iam::$acct:role/$C-cluster" --tags Project="$TAG" \
  --access-config authenticationMode=API,bootstrapClusterCreatorAdminPermissions=true \
  --resources-vpc-config "subnetIds=$(IFS=,; echo "${subnets[*]}"),endpointPublicAccess=false,endpointPrivateAccess=true" --query cluster.status --output text
aws ec2 create-launch-template --launch-template-name "$C-nodes" --tag-specifications "ResourceType=launch-template,Tags=[{Key=Project,Value=$TAG}]" --query LaunchTemplate.LaunchTemplateName --output text --launch-template-data "{
  \"MetadataOptions\":{\"HttpTokens\":\"required\",\"HttpPutResponseHopLimit\":1},
  \"TagSpecifications\":[{\"ResourceType\":\"instance\",\"Tags\":[{\"Key\":\"Project\",\"Value\":\"$TAG\"},{\"Key\":\"Name\",\"Value\":\"$C-node\"}]},{\"ResourceType\":\"volume\",\"Tags\":[{\"Key\":\"Project\",\"Value\":\"$TAG\"}]}]}"
aws eks wait cluster-active --name "$C"
aws eks create-nodegroup --cluster-name "$C" --nodegroup-name "$C-ng" --node-role "arn:aws:iam::$acct:role/$C-node" --subnets "${subnets[@]}" \
  --ami-type AL2023_ARM_64_STANDARD --instance-types t4g.medium --scaling-config minSize=2,maxSize=2,desiredSize=2 \
  --launch-template "name=$C-nodes" --tags Project="$TAG" --query nodegroup.status --output text
aws eks wait nodegroup-active --cluster-name "$C" --nodegroup-name "$C-ng"
aws eks describe-cluster --name "$C" --query 'cluster.[status,version,platformVersion,resourcesVpcConfig.endpointPublicAccess]' --output text
