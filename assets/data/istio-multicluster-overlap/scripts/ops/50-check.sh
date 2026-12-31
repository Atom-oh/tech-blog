#!/usr/bin/env bash
# What cluster1 resolves for httpbin, and ten requests from cluster1.
source "$(dirname "$0")/common.sh"
echo "--- istiod cluster1 remote clusters";  istioctl --context c1 remote-clusters
echo "--- endpoints of httpbin seen by the client sidecar in cluster1"
istioctl --context c1 proxy-config endpoints deploy/curl -n sample --cluster 'outbound|8000||httpbin.sample.svc.cluster.local'
echo "--- east-west gateway Services"
for k in k1 k2; do $k -n istio-system get svc istio-eastwestgateway -o jsonpath='{.status.loadBalancer.ingress[0].hostname}{"\n"}'; done
echo "--- 10 requests from cluster1"
for _ in $(seq 10); do
  k1 -n sample exec deploy/curl -c curl -- curl -s -o /dev/null -w '%{http_code}\n' --max-time 8 http://httpbin:8000/status/200 || true
done | sort | uniq -c
