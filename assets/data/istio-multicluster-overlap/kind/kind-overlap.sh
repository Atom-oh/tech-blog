#!/usr/bin/env bash
# Local reproduction: two kind clusters with IDENTICAL pod and Service CIDRs, Istio multi-primary multi-network.
# Needs docker, kind, kubectl, openssl and an unpacked Istio release in $ISTIO_DIR.
#   ./kind-overlap.sh up                 create both clusters, Istio, gateways, remote secrets, apps
#   ./kind-overlap.sh check              send requests from cluster1 and print the endpoints it uses
#   ./kind-overlap.sh down
set -euo pipefail
ISTIO_DIR="${ISTIO_DIR:?path of the unpacked istio release}"
METALLB_VERSION="${METALLB_VERSION:-v0.15.2}"
WORK="${WORK:-$HOME/.istio-mc/kind}"; mkdir -p "$WORK"
export KUBECONFIG="$WORK/kubeconfig"
I="$ISTIO_DIR/bin/istioctl"
NET1="${NET1:-network1}" NET2="${NET2:-network2}"

k1() { kubectl --context kind-cluster1 "$@"; }
k2() { kubectl --context kind-cluster2 "$@"; }

certs() { # one root CA shared by both clusters
  mkdir -p "$WORK/certs"
  ( cd "$WORK/certs"
    make -f "$ISTIO_DIR/tools/certs/Makefile.selfsigned.mk" root-ca >/dev/null
    make -f "$ISTIO_DIR/tools/certs/Makefile.selfsigned.mk" cluster1-cacerts cluster2-cacerts >/dev/null )
}

mesh() { # context cluster network lb-range
  local ctx=$1 name=$2 net=$3 range=$4 k="kubectl --context $1"
  $k create namespace istio-system
  $k -n istio-system create secret generic cacerts $(for f in ca-cert ca-key root-cert cert-chain; do echo "--from-file=$f.pem=$WORK/certs/$name/$f.pem"; done)
  $k label namespace istio-system "topology.istio.io/network=$net"
  $k apply -f "https://raw.githubusercontent.com/metallb/metallb/$METALLB_VERSION/config/manifests/metallb-native.yaml" >/dev/null
  $k -n metallb-system rollout status deploy/controller --timeout=300s
  $k -n metallb-system rollout status ds/speaker --timeout=300s
  until printf 'apiVersion: metallb.io/v1beta1\nkind: IPAddressPool\nmetadata: {name: lb, namespace: metallb-system}\nspec: {addresses: ["%s"]}\n---\napiVersion: metallb.io/v1beta1\nkind: L2Advertisement\nmetadata: {name: lb, namespace: metallb-system}\n' "$range" | $k apply -f -; do sleep 5; done
  "$I" install --context "$ctx" -y --set profile=minimal --set values.global.meshID=mesh1 \
    --set values.global.multiCluster.clusterName="$name" --set values.global.network="$net"
  "$ISTIO_DIR/samples/multicluster/gen-eastwest-gateway.sh" --network "$net" | "$I" install --context "$ctx" -y -f -
  $k apply -n istio-system -f "$ISTIO_DIR/samples/multicluster/expose-services.yaml"
}

up() {
  for c in cluster1 cluster2; do
    # Same CIDRs on purpose. The longer kubeadm timeouts only matter on a busy host.
    cat <<CFG | kind create cluster --name "$c" --config - --wait 300s
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
networking:
  podSubnet: 10.244.0.0/16
  serviceSubnet: 10.96.0.0/16
kubeadmConfigPatches:
  - |
    kind: InitConfiguration
    timeouts:
      controlPlaneComponentHealthCheck: 10m0s
      kubernetesAPICall: 3m0s
CFG
  done
  # Two LoadBalancer ranges taken from the END of the kind network (its mask is not always /16).
  local subnet r1 r2
  subnet=$(docker network inspect kind -f '{{range .IPAM.Config}}{{println .Subnet}}{{end}}' | grep -E '^[0-9]+\.' | head -1)
  read -r r1 r2 <<<"$(python3 -c 'import ipaddress,sys; b=ipaddress.ip_network(sys.argv[1]).broadcast_address; print(f"{b-60}-{b-41} {b-40}-{b-21}")' "$subnet")"
  certs
  mesh kind-cluster1 cluster1 "$NET1" "$r1"
  mesh kind-cluster2 cluster2 "$NET2" "$r2"
  for n in 1 2; do
    other=$((3-n))
    ip=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "cluster$n-control-plane")
    "$I" create-remote-secret --context "kind-cluster$n" --name "cluster$n" --server "https://$ip:6443" |
      kubectl --context "kind-cluster$other" apply -f -
  done
  apps
}

apps() {
  for k in k1 k2; do
    $k create namespace sample
    $k label namespace sample istio-injection=enabled
    $k apply -n sample -f "$ISTIO_DIR/samples/httpbin/httpbin.yaml"
  done
  k1 apply -n sample -f "$ISTIO_DIR/samples/curl/curl.yaml"
  k1 -n sample scale deploy/httpbin --replicas=0   # every request from cluster1 must cross clusters
  k2 -n sample rollout status deploy/httpbin --timeout=300s
  k1 -n sample rollout status deploy/curl --timeout=300s
}

check() {
  echo "--- endpoints of httpbin as cluster1 sees them"
  "$I" --context kind-cluster1 proxy-config endpoints deploy/curl -n sample --cluster 'outbound|8000||httpbin.sample.svc.cluster.local'
  echo "--- pod IPs (cluster1 / cluster2)"
  k1 get pods -A -o wide --no-headers | awk '$1=="sample"||$1=="istio-system"{print $1"/"$2, $7}'
  k2 get pods -A -o wide --no-headers | awk '$1=="sample"||$1=="istio-system"{print $1"/"$2, $7}'
  echo "--- 10 requests"
  for _ in $(seq 10); do
    k1 -n sample exec deploy/curl -c curl -- curl -s -o /dev/null -w '%{http_code}\n' --max-time 5 http://httpbin:8000/status/200 || true
  done | sort | uniq -c
}

down() { kind delete cluster --name cluster1; kind delete cluster --name cluster2; rm -rf "$WORK"; }
"${1:?up|check|down}"
