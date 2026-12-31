#!/usr/bin/env bash
# 서버 cluster → 서버 앱 → 호출 cluster 순서로 Helm 배포한다.
set -euo pipefail; source "$(dirname "$0")/env.sh"; export PATH="$HOME/bin:$PATH"   # [ops instance]
cd "$ROOT"; python3 tools/lint.py
ADDR=$WORK/link-addresses.yaml; echo "linkAddresses:" > "$ADDR"
for c in $SERVER_CLUSTERS; do
  log "$c: mesh-cluster"
  helm upgrade --install mesh-cluster charts/mesh-cluster --kube-context "$c" -n "$MESH_NS" --create-namespace -f "gitops/clusters/$c.yaml" --set lattice.serviceNetwork="$SERVICE_NETWORK" --wait --timeout 5m
  D=
  for _ in $(seq 60); do
    D=$(k "$c" -n "$MESH_NS" get tlsroute "gateway-$c" -o jsonpath='{.metadata.annotations.application-networking\.k8s\.aws/lattice-assigned-domain-name}')
    [ -n "$D" ] && break; sleep 5
  done
  [ -n "$D" ] || { k "$c" -n "$MESH_NS" describe tlsroute "gateway-$c"; echo "Lattice 도메인이 발급되지 않았습니다" >&2; exit 1; }
  echo "  $c: $D" | tee -a "$ADDR"
done
deploy_app() {
  log "$2: $1"
  helm upgrade --install "$1" charts/mesh-app --kube-context "$2" -n "$1-ns" --create-namespace -f "gitops/apps/$1/prd.yaml"
  k "$2" -n "$1-ns" wait --for=jsonpath='{.status.phase}'=Healthy "rollout/$1" --timeout=300s
}
deploy_app shop c02; deploy_app member c03
log "c01: mesh-cluster (links, imports)"
helm upgrade --install mesh-cluster charts/mesh-cluster --kube-context c01 -n "$MESH_NS" --create-namespace -f gitops/clusters/c01.yaml -f "$ADDR" --set lattice.serviceNetwork="$SERVICE_NETWORK"
deploy_app order c01
