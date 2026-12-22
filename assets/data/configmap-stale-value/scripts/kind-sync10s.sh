#!/usr/bin/env bash
# Causality check: same kind cluster, but one worker's kubelet gets syncFrequency 10s. The gap between changes is shortened to 2-17 s to match.
# In the published run this overlapped the main kind latency run, which was on the other worker.
# Usage: KUBECONFIG=... OUT=<dir> kind-sync10s.sh
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); NODE=${NODE:-cmstale-worker2}
docker exec "$NODE" sh -c 'sed -i "s/^syncFrequency:.*/syncFrequency: 10s/" /var/lib/kubelet/config.yaml && grep syncFrequency /var/lib/kubelet/config.yaml && systemctl restart kubelet'
kubectl cordon "${NODE%2}" >/dev/null; sleep 15
NS=cmstale10 GAP_MIN=2 GAP_MAX=17 bash "$HERE/run.sh" setup nodeinfo latency
kubectl uncordon "${NODE%2}" >/dev/null
