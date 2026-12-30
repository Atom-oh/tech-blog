#!/usr/bin/env bash
# One side fails: cluster2's east-west gateway is scaled to zero while helloworld runs in both clusters.
source "$(dirname "$0")/common.sh"
load() { # 60 requests from cluster1 in one exec; counts per "status version" (000 = timeout/no connection)
  k1 -n sample exec deploy/curl -c curl -- sh -c '
    for i in $(seq 60); do
      rm -f /tmp/r
      code=$(curl -s -o /tmp/r -w "%{http_code}" --max-time 3 http://helloworld:5000/hello)
      ver=""; [ "$code" = 200 ] && ver=$(cut -d" " -f3 /tmp/r | tr -d ,)
      echo "$code $ver"
    done' | sort | uniq -c
}
gw() { k2 -n istio-system scale deploy/istio-eastwestgateway --replicas="$1"; }
scenario() {
  echo "=== $1"; echo "-- healthy"; load
  gw 0; k2 -n istio-system wait --for=delete pod -l istio=eastwestgateway --timeout=120s; sleep 30
  echo "-- cluster2 gateway down"; load
  gw 1; k2 -n istio-system rollout status deploy/istio-eastwestgateway --timeout=180s; sleep 60
  echo "-- recovered"; load
}
scenario "no DestinationRule"
k1 apply -n sample -f - <<'YAML'
apiVersion: networking.istio.io/v1
kind: DestinationRule
metadata: {name: helloworld}
spec:
  host: helloworld.sample.svc.cluster.local
  trafficPolicy:
    outlierDetection: {consecutive5xxErrors: 3, interval: 5s, baseEjectionTime: 60s}
YAML
sleep 10
scenario "outlierDetection (locality-aware failover)"
k1 -n sample delete destinationrule helloworld
