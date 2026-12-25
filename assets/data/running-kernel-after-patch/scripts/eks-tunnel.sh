#!/usr/bin/env bash
# Reach the private API endpoint through the tools node (Session Manager port forwarding; no ingress rule). Keeps running.
. "$(dirname "$0")/env.sh"; export KUBECONFIG=$WORKDIR/kubeconfig; L=${1:-18453}
host=$(aws eks describe-cluster --name $P --query cluster.endpoint --output text | sed 's#https://##')
node=$(aws ec2 describe-instances --filters "Name=tag:eks:nodegroup-name,Values=$P-tools" "Name=tag:eks:cluster-name,Values=$P" Name=instance-state-name,Values=running --query 'Reservations[0].Instances[0].InstanceId' --output text)
aws eks update-kubeconfig --name $P --kubeconfig "$KUBECONFIG" >/dev/null; chmod 600 "$KUBECONFIG"
kubectl config set-cluster "$(kubectl config view -o jsonpath='{.clusters[0].name}')" --server="https://127.0.0.1:$L" --tls-server-name="$host" >/dev/null
while true; do aws ssm start-session --target "$node" --document-name AWS-StartPortForwardingSessionToRemoteHost \
  --parameters "{\"host\":[\"$host\"],\"portNumber\":[\"443\"],\"localPortNumber\":[\"$L\"]}" || true; sleep 2; done
