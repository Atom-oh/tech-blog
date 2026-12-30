#!/usr/bin/env bash
# AWS Load Balancer Controller on both clusters (IAM through EKS Pod Identity).
source "$(dirname "$0")/common.sh"
helm repo add eks https://aws.github.io/eks-charts >/dev/null; helm repo update eks >/dev/null
for i in 1 2; do
  c="C$i" v="V$i"
  helm upgrade --install aws-load-balancer-controller eks/aws-load-balancer-controller --version 3.8.0 \
    --kube-context "c$i" -n kube-system --set clusterName="${!c}" --set region="$AWS_REGION" --set vpcId="${!v}" \
    --set replicaCount=1 >/dev/null
  kubectl --context "c$i" -n kube-system rollout status deploy/aws-load-balancer-controller --timeout=300s
done
