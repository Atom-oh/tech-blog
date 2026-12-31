#!/usr/bin/env bash
# 모든 cluster에 Gateway API CRD, Istio, Argo Rollouts, Prometheus를 설치한다.
set -euo pipefail; source "$(dirname "$0")/env.sh"; export PATH="$HOME/bin:$PATH"   # [ops instance]
have=$(istioctl version --remote=false --short 2>/dev/null || istioctl version --remote=false)
case "$have" in *"$ISTIO_VERSION"*) ;; *) echo "istioctl $ISTIO_VERSION 이 필요합니다 (현재: $have)" >&2; exit 1;; esac
for c in $CLUSTERS; do
  log "$c: Gateway API CRD"
  k "$c" apply --server-side -f "https://github.com/kubernetes-sigs/gateway-api/releases/download/$GATEWAY_API_VERSION/standard-install.yaml"
  log "$c: Istio (trust domain $c.mesh.example)"
  istioctl install --context "$c" -y --set profile=minimal \
    --set meshConfig.trustDomain="$c.mesh.example" --set values.global.meshID="$c" --set values.global.multiCluster.clusterName="$c"
  log "$c: Argo Rollouts, Prometheus"
  k "$c" create namespace argo-rollouts --dry-run=client -o yaml | k "$c" apply -f -
  k "$c" -n argo-rollouts apply --server-side -f "https://github.com/argoproj/argo-rollouts/releases/download/$ROLLOUTS_VERSION/install.yaml"
  k "$c" apply -f "https://raw.githubusercontent.com/istio/istio/$ISTIO_VERSION/samples/addons/prometheus.yaml"
  k "$c" -n argo-rollouts rollout status deploy/argo-rollouts --timeout=180s
  k "$c" -n istio-system rollout status deploy/prometheus --timeout=180s
done
