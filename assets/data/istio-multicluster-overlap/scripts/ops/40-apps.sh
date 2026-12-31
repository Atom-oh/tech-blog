#!/usr/bin/env bash
# httpbin in both clusters' API (same Service), pods only in cluster2 at first; curl client in cluster1.
source "$(dirname "$0")/common.sh"
for k in k1 k2; do
  $k create namespace sample
  $k label namespace sample istio-injection=enabled
  $k apply -n sample -f "$ISTIO_DIR/samples/httpbin/httpbin.yaml"
  $k apply -n sample -f "$ISTIO_DIR/samples/curl/curl.yaml"
  $k apply -n sample -f - <<'YAML'
apiVersion: security.istio.io/v1
kind: PeerAuthentication
metadata: {name: default}
spec: {mtls: {mode: STRICT}}
YAML
done
k1 -n sample scale deploy/httpbin --replicas=0
k2 -n sample rollout status deploy/httpbin --timeout=300s
k1 -n sample rollout status deploy/curl --timeout=300s
k2 -n sample rollout status deploy/curl --timeout=300s
