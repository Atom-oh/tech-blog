#!/usr/bin/env bash
# Identity, authorization and both directions. helloworld v1 runs in cluster1, v2 in cluster2.
source "$(dirname "$0")/common.sh"
S="$ISTIO_DIR/samples/helloworld/helloworld.yaml"
for k in k1 k2; do $k apply -n sample -l service=helloworld -f "$S"; done
k1 apply -n sample -l version=v1 -f "$S"
k2 apply -n sample -l version=v2 -f "$S"
k1 -n sample rollout status deploy/helloworld-v1 --timeout=300s
k2 -n sample rollout status deploy/helloworld-v2 --timeout=300s
sleep 20
for k in k1 k2; do
  echo "--- 20 requests from $k"
  for _ in $(seq 20); do $k -n sample exec deploy/curl -c curl -- curl -s --max-time 8 http://helloworld:5000/hello; done | awk '{print $3}' | sort | uniq -c
done
echo "--- identity as the server in cluster2 sees it (client in cluster1)"
k1 -n sample exec deploy/curl -c curl -- curl -s --max-time 8 http://httpbin:8000/headers | grep -i -A2 'x-forwarded-client-cert'
echo "--- AuthorizationPolicy in cluster2: only principal sample/curl"
k2 apply -n sample -f - <<'YAML'
apiVersion: security.istio.io/v1
kind: AuthorizationPolicy
metadata: {name: httpbin-curl-only}
spec:
  selector: {matchLabels: {app: httpbin}}
  action: ALLOW
  rules:
    - from: [{source: {principals: ["cluster.local/ns/sample/sa/curl"]}}]
YAML
# A second client in cluster1 with a different ServiceAccount.
k1 -n sample create serviceaccount other
k1 -n sample run other --image=curlimages/curl:8.16.0 --overrides='{"spec":{"serviceAccountName":"other"}}' --command -- sleep infinity
k1 -n sample wait --for=condition=Ready pod/other --timeout=120s
sleep 15
echo -n "sa/curl:  "; k1 -n sample exec deploy/curl -c curl -- curl -s -o /dev/null -w '%{http_code}\n' --max-time 8 http://httpbin:8000/status/200
echo -n "sa/other: "; k1 -n sample exec other -c other -- curl -s --max-time 8 -w ' %{http_code}\n' http://httpbin:8000/status/200
k2 -n sample delete authorizationpolicy httpbin-curl-only
k1 -n sample delete pod other --now; k1 -n sample delete serviceaccount other
