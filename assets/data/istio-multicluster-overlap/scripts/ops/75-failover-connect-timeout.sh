#!/usr/bin/env bash
# Why did outlierDetection alone not help, and what does? cluster2's east-west gateway is scaled to zero.
source "$(dirname "$0")/common.sh"
NLB2=$(k2 -n istio-system get svc istio-eastwestgateway -o jsonpath='{.status.loadBalancer.ingress[0].hostname}')
load() { # N requests with client timeout T: counts per "status version", and the slowest request
  k1 -n sample exec deploy/curl -c curl -- sh -c '
    for i in $(seq '"$1"'); do
      rm -f /tmp/r
      out=$(curl -s -o /tmp/r -w "%{http_code} %{time_total}" --max-time '"$2"' http://helloworld:5000/hello)
      ver=-; [ "${out% *}" = 200 ] && ver=$(cut -d" " -f3 /tmp/r | tr -d ,)
      echo "${out% *} $ver ${out#* }"
    done' | awk '{n[$1" "$2]++; if($3>max)max=$3} END{for(k in n)print n[k], k; print "slowest", max"s"}'
}
gw() { k2 -n istio-system scale deploy/istio-eastwestgateway --replicas="$1"; }
dr() { # extra trafficPolicy lines
  { cat <<'YAML'
apiVersion: networking.istio.io/v1
kind: DestinationRule
metadata: {name: helloworld}
spec:
  host: helloworld.sample.svc.cluster.local
  trafficPolicy:
    outlierDetection: {consecutive5xxErrors: 3, interval: 5s, baseEjectionTime: 60s}
YAML
    if [[ -n ${1:-} ]]; then printf '%s\n' "$1"; fi; } | k1 apply -n sample -f -
}
gw 0; k2 -n istio-system wait --for=delete pod -l istio=eastwestgateway --timeout=120s; sleep 30
echo "--- plain TCP connect from cluster1 to the peer gateway address while the gateway has no pod"
k1 -n sample exec deploy/curl -c curl -- curl -sv --max-time 5 "telnet://$NLB2:15443" </dev/null 2>&1 | grep -iE "trying|connected|established|timed out|refused" || true
echo "=== A. outlierDetection only, client timeout 15s"; dr; sleep 15; load 30 15
k1 -n sample delete destinationrule helloworld; sleep 90
echo "=== B. outlierDetection + connectTimeout 1s, client timeout 3s"
dr '    connectionPool: {tcp: {connectTimeout: 1s}}'; sleep 15; load 60 3
k1 -n sample delete destinationrule helloworld
gw 1; k2 -n istio-system rollout status deploy/istio-eastwestgateway --timeout=180s
