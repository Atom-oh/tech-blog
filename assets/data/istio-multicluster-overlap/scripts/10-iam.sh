#!/usr/bin/env bash
# IAM roles: EKS cluster, node, ops instance, and AWS Load Balancer Controller (EKS Pod Identity).
source "$(dirname "$0")/env.sh"
LBC_VERSION="${LBC_VERSION:-v3.8.0}"
bind

trust() { printf '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"%s"},"Action":[%s]}]}' "$1" "$2"; }
role() { # mark name service actions policy-arn...
  local key=$1 name=$2 svc=$3 act=$4; shift 4
  aws iam create-role --role-name "$name" --tags "Key=$TAG_KEY,Value=$TAG_VALUE" \
    --assume-role-policy-document "$(trust "$svc" "$act")" >/dev/null
  save "MADE_$key" "$name"
  for p in "$@"; do aws iam attach-role-policy --role-name "$name" --policy-arn "$p"; done
  log "role $name"
}
M=arn:aws:iam::aws:policy
role CLUSTER_ROLE "$P-cluster-role" eks.amazonaws.com '"sts:AssumeRole"' $M/AmazonEKSClusterPolicy
role NODE_ROLE "$P-node-role" ec2.amazonaws.com '"sts:AssumeRole"' \
  $M/AmazonEKSWorkerNodePolicy $M/AmazonEKS_CNI_Policy $M/AmazonEC2ContainerRegistryReadOnly
role OPS_ROLE "$P-ops-role" ec2.amazonaws.com '"sts:AssumeRole"' $M/AmazonSSMManagedInstanceCore
ACCT=$(aws sts get-caller-identity --query Account --output text)
aws iam put-role-policy --role-name "$P-ops-role" --policy-name eks-describe --policy-document \
  "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"eks:DescribeCluster\",\"Resource\":\"arn:aws:eks:$AWS_REGION:$ACCT:cluster/$P-*\"}]}"
aws iam create-instance-profile --instance-profile-name "$P-ops" >/dev/null
save MADE_PROFILE "$P-ops"
aws iam add-role-to-instance-profile --instance-profile-name "$P-ops" --role-name "$P-ops-role"

POLICY=$(mktemp); trap 'rm -f "$POLICY"' EXIT
curl -fsSL "https://raw.githubusercontent.com/kubernetes-sigs/aws-load-balancer-controller/$LBC_VERSION/docs/install/iam_policy.json" -o "$POLICY"
ARN=$(aws iam create-policy --policy-name "$P-lbc-policy" --tags "Key=$TAG_KEY,Value=$TAG_VALUE" \
  --policy-document "file://$POLICY" --query Policy.Arn --output text)
save MADE_LBC_POLICY "$P-lbc-policy"
role LBC_ROLE "$P-lbc-role" pods.eks.amazonaws.com '"sts:AssumeRole","sts:TagSession"' "$ARN"
