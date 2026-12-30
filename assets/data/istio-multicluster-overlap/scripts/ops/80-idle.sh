#!/usr/bin/env bash
# Leave the mesh idle, then change something in cluster2 and time how long cluster1 takes to see it.
source "$(dirname "$0")/common.sh"
IDLE="${IDLE:-900}"
since=$(date -u +%FT%TZ); log "idle ${IDLE}s"; sleep "$IDLE"
remote() { istioctl --context c1 proxy-config endpoints deploy/curl -n sample --cluster 'outbound|5000||helloworld.sample.svc.cluster.local' | grep -c ':15443' || true; }
echo "--- remote-clusters after idle"; istioctl --context c1 remote-clusters; echo "remote endpoints before change: $(remote)"
start=$(date +%s); k2 -n sample scale deploy/helloworld-v2 --replicas=0
until [[ $(remote) == 0 ]]; do sleep 1; (( $(date +%s)-start > 600 )) && break; done
echo "removal seen by cluster1 after $(( $(date +%s)-start ))s"
start=$(date +%s); k2 -n sample scale deploy/helloworld-v2 --replicas=1
until [[ $(remote) != 0 ]]; do sleep 1; (( $(date +%s)-start > 600 )) && break; done
echo "re-add seen by cluster1 after $(( $(date +%s)-start ))s"
echo "--- istiod warnings/errors about the remote cluster since $since"
for k in k1 k2; do $k -n istio-system logs deploy/istiod --since-time="$since" | grep -E $'\t(warn|error)\t' | grep -viE 'does not support mTLS or double-HBONE' | cut -c1-220 | tail -10 || true; done
