#!/usr/bin/env bash
# Run after `kind-overlap.sh up`. Two experiments that show which setting matters:
#   meshnetworks  drop the gateway Service label in cluster2 and point cluster1 at an address with meshNetworks
#   same-network  give both clusters the same network name (what happens with a single-network install)
set -euo pipefail
H="$(cd "$(dirname "$0")" && pwd)"
ISTIO_DIR="${ISTIO_DIR:?}"; export KUBECONFIG="${WORK:-$HOME/.istio-mc/kind}/kubeconfig"
I="$ISTIO_DIR/bin/istioctl"
k1() { kubectl --context kind-cluster1 "$@"; }
k2() { kubectl --context kind-cluster2 "$@"; }
check() { "$H/kind-overlap.sh" check 2>&1 | sed -n '/--- endpoints/,/--- pod IPs/p;/--- 10 requests/,$p' | grep -v 'pod IPs'; }
ip() { k2 -n istio-system get svc "$1" -o jsonpath='{.status.loadBalancer.ingress[0].ip}'; }

meshnetworks() {
  # A second LoadBalancer in front of the same gateway Pods, without the network label.
  k2 -n istio-system create service loadbalancer eastwest-alt --tcp=15443:15443
  k2 -n istio-system set selector svc eastwest-alt istio=eastwestgateway
  sleep 10; local alt; alt=$(ip eastwest-alt)
  local patch="{\"data\":{\"meshNetworks\":\"networks:\\n  network2:\\n    endpoints:\\n    - fromRegistry: cluster2\\n    gateways:\\n    - address: $alt\\n      port: 15443\\n\"}}"
  k1 -n istio-system patch configmap istio --type merge -p "$patch"
  k1 -n istio-system rollout restart deploy/istiod; k1 -n istio-system rollout status deploy/istiod --timeout=180s
  sleep 20
  echo "=== labelled Service $(ip istio-eastwestgateway) + meshNetworks $alt"; check
  k2 -n istio-system label svc istio-eastwestgateway topology.istio.io/network-
  sleep 20
  echo "=== label removed: meshNetworks address only"; check
  # restore
  k2 -n istio-system label svc istio-eastwestgateway topology.istio.io/network=network2
  k1 -n istio-system patch configmap istio --type merge -p '{"data":{"meshNetworks":"networks: {}"}}'
  k1 -n istio-system rollout restart deploy/istiod; k1 -n istio-system rollout status deploy/istiod --timeout=180s
  k2 -n istio-system delete svc eastwest-alt
}

same-network() {
  for n in 1 2; do
    k="kubectl --context kind-cluster$n"
    $k label namespace istio-system topology.istio.io/network=network1 --overwrite
    "$I" install --context "kind-cluster$n" -y --set profile=minimal --set values.global.meshID=mesh1 \
      --set values.global.multiCluster.clusterName="cluster$n" --set values.global.network=network1 >/dev/null
    $k -n istio-system delete deploy,svc istio-eastwestgateway --ignore-not-found
    $k -n sample rollout restart deploy; 
  done
  k1 -n istio-system rollout restart deploy/istiod
  k1 -n sample rollout status deploy/curl --timeout=300s; k2 -n sample rollout status deploy/httpbin --timeout=300s
  sleep 20
  echo "=== both clusters on network1"; check
}
"${1:?meshnetworks|same-network}"
