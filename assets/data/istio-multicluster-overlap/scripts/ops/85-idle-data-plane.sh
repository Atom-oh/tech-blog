#!/usr/bin/env bash
# VPC Lattice closes a resource connection after 350s without traffic. Three clients idle, then send again:
#   no-keepalive  cluster1 -> cluster2, mesh defaults
#   keepalive     cluster1 -> cluster2, DestinationRule tcpKeepalive (applies to this client only)
#   in-cluster    cluster2 -> cluster2, control that does not cross the resource endpoint
source "$(dirname "$0")/common.sh"
IDLE="${IDLE:-420}"

# The connect-timeout test leaves a DestinationRule behind. Start from mesh defaults.
k1 -n sample delete destinationrule --all --ignore-not-found
k2 -n sample delete destinationrule --all --ignore-not-found

k1 -n sample apply -f - <<'YAML'
apiVersion: apps/v1
kind: Deployment
metadata: {name: curl-ka}
spec:
  selector: {matchLabels: {app: curl-ka}}
  template:
    metadata: {labels: {app: curl-ka}}
    spec:
      serviceAccountName: curl
      containers:
        - name: curl
          image: curlimages/curl:8.11.1
          command: ["sleep", "infinity"]
---
apiVersion: networking.istio.io/v1
kind: DestinationRule
metadata: {name: httpbin-keepalive}
spec:
  workloadSelector: {matchLabels: {app: curl-ka}}
  host: httpbin.sample.svc.cluster.local
  trafficPolicy:
    connectionPool:
      tcp:
        tcpKeepalive: {time: 200s, interval: 30s, probes: 3}
YAML
k1 -n sample rollout status deploy/curl-ka --timeout=180s
k1 -n sample rollout status deploy/curl --timeout=180s
k2 -n sample rollout status deploy/curl --timeout=180s
sleep 10

send() { $1 -n sample exec deploy/$2 -c curl -- sh -c '
  for i in 1 2 3 4 5; do curl -s -o /dev/null -w "%{http_code} %{time_total}s\n" --max-time 15 http://httpbin.sample:8000/get; done' 2>&1; }
arms() { echo "-- no-keepalive"; send k1 curl; echo "-- keepalive"; send k1 curl-ka; echo "-- in-cluster"; send k2 curl; }
stats() { for d in curl curl-ka; do echo "-- $d"; k1 -n sample exec deploy/$d -c istio-proxy -- pilot-agent request GET stats 2>/dev/null |
  grep -E 'httpbin.*upstream_cx_(total|active|destroy|connect_timeout):|httpbin.*upstream_rq_(total|timeout):' || echo "(no matching stats)"; done; }

log "warm requests"; arms
log "idle ${IDLE}s"; sleep "$IDLE"
log "requests after idle"
for a in "k1 curl no-keepalive" "k1 curl-ka keepalive" "k2 curl in-cluster"; do
  set -- $a; send $1 $2 > /tmp/idle-$3.txt &
done; wait
for n in no-keepalive keepalive in-cluster; do echo "-- $n"; cat /tmp/idle-$n.txt; done
log "client sidecar upstream stats"; stats
