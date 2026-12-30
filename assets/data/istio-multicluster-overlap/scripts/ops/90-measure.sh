#!/usr/bin/env bash
# Same load from cluster1 (crosses VPCs) and from cluster2 (stays in cluster2), alternating, same server.
source "$(dirname "$0")/common.sh"
IMG=fortio/fortio:1.76.0
for k in k1 k2; do
  $k apply -n sample -f - <<YAML
apiVersion: v1
kind: Service
metadata: {name: fortio-server}
spec:
  selector: {app: fortio-server}
  ports: [{name: http, port: 8080}]
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: fortio-client}
spec:
  selector: {matchLabels: {app: fortio-client}}
  template:
    metadata: {labels: {app: fortio-client}}
    spec: {containers: [{name: fortio, image: $IMG, args: [server]}]}
YAML
done
k2 apply -n sample -f - <<YAML
apiVersion: apps/v1
kind: Deployment
metadata: {name: fortio-server}
spec:
  selector: {matchLabels: {app: fortio-server}}
  template:
    metadata: {labels: {app: fortio-server}}
    spec: {containers: [{name: fortio, image: $IMG, args: [server]}]}
YAML
k1 -n sample rollout status deploy/fortio-client --timeout=180s
k2 -n sample rollout status deploy/fortio-client --timeout=180s
k2 -n sample rollout status deploy/fortio-server --timeout=180s
sleep 20
mkdir -p ~/results
run() { # context qps connections payload label
  kubectl --context "$1" -n sample exec deploy/fortio-client -c fortio -- \
    fortio load -quiet -qps "$2" -c "$3" -t 60s -payload-size "$4" -uniform -json - http://fortio-server:8080/echo \
    > ~/results/"$5".json 2>/dev/null
  jq -r --arg l "$5" '[$l, .ActualQPS, .DurationHistogram.Avg, (.DurationHistogram.Percentiles[]|.Value), (.RetCodes|tostring)] | @tsv' ~/results/"$5".json
}
for n in 1 2 3; do
  run c2 200 8 0 in-cluster-qps200-$n
  run c1 200 8 0 cross-qps200-$n
done
for n in 1 2 3; do
  run c2 50 4 65536 in-cluster-64k-$n
  run c1 50 4 65536 cross-64k-$n
done
