#!/usr/bin/env bash
# Reach the private API endpoint through one of the lab's own nodes (SSM port forwarding, no ingress rule needed).
# Usage: KUBECONFIG=<new file> eks-tunnel.sh <local-port>   keeps running; stop it with Ctrl-C or kill
set -euo pipefail
export AWS_REGION=${AWS_REGION:-ap-northeast-2} AWS_PAGER=; C=${CLUSTER:-cmstale-lab}; P=${1:-18443}
host=$(aws eks describe-cluster --name "$C" --query cluster.endpoint --output text | sed 's#https://##')
node=$(aws ec2 describe-instances --filters "Name=tag:eks:cluster-name,Values=$C" Name=instance-state-name,Values=running --query 'Reservations[0].Instances[0].InstanceId' --output text)
aws eks update-kubeconfig --name "$C" --kubeconfig "$KUBECONFIG" >/dev/null
cl=$(kubectl config view -o jsonpath='{.clusters[0].name}')
kubectl config set-cluster "$cl" --server="https://127.0.0.1:$P" --tls-server-name="$host" >/dev/null
while true; do
  aws ssm start-session --target "$node" --document-name AWS-StartPortForwardingSessionToRemoteHost \
    --parameters "{\"host\":[\"$host\"],\"portNumber\":[\"443\"],\"localPortNumber\":[\"$P\"]}" || true
  sleep 2
done
