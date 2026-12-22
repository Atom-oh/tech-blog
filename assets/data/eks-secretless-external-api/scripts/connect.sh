#!/usr/bin/env bash
# kubectl path to the private endpoint: SSM port forward through one node (no inbound rule needed)
EP=$($AWS eks describe-cluster --name $CLUSTER --query cluster.endpoint --output text); H=${EP#https://}
I=$($AWS ec2 describe-instances --filters Name=tag:eks:cluster-name,Values=$CLUSTER Name=instance-state-name,Values=running --query 'Reservations[0].Instances[0].InstanceId' --output text)
nohup $AWS ssm start-session --target $I --document-name AWS-StartPortForwardingSessionToRemoteHost --parameters "{\"host\":[\"$H\"],\"portNumber\":[\"443\"],\"localPortNumber\":[\"18447\"]}" > out/ssm-pf.log 2>&1 &
echo $! > out/ssm-pf.pid
$AWS eks update-kubeconfig --name $CLUSTER --kubeconfig $KUBECONFIG >/dev/null
sed -i "s|server: .*|server: https://127.0.0.1:18447\n    tls-server-name: $H|" $KUBECONFIG
sed -i "s|command: aws$|command: $AWS|" $KUBECONFIG
for i in $(seq 30); do kubectl get nodes 2>/dev/null && exit 0; sleep 2; done; exit 1
