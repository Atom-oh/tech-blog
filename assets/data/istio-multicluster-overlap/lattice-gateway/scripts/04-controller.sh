#!/usr/bin/env bash
# [ops instance] 04-lattice.sh가 부른다. AWS Gateway API Controller를 server cluster에 설치한다.
set -euo pipefail; source "$(dirname "$0")/env.sh"; export PATH="$HOME/bin:$PATH"
ACCT=$1
RAW=https://raw.githubusercontent.com/aws/aws-application-networking-k8s/$LATTICE_CONTROLLER_VERSION/files/controller-installation
for c in $SERVER_CLUSTERS; do
  k "$c" create namespace aws-application-networking-system --dry-run=client -o yaml | k "$c" apply -f -
  helm upgrade --install gateway-api-controller oci://public.ecr.aws/aws-application-networking-k8s/aws-gateway-controller-chart \
    --kube-context "$c" --version "$LATTICE_CONTROLLER_VERSION" -n aws-application-networking-system \
    --set awsRegion="$AWS_REGION" --set-string awsAccountId="$ACCT" --set clusterVpcId="$V2" --set clusterName="$(eks_name "$c")" --wait --timeout 5m
  k "$c" apply -f "$RAW/gatewayclass.yaml"
done
