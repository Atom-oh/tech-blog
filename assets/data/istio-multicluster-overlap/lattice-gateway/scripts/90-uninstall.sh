#!/usr/bin/env bash
# [ops instance] controller가 만든 Lattice service와 target group을 controller 스스로 지우게 한 뒤 controller를 제거한다.
set -uo pipefail; source "$(dirname "$0")/env.sh"; export PATH="$HOME/bin:$PATH"
k c01 -n order-ns delete deploy/loadgen pod/intruder --ignore-not-found --timeout=120s
for a in order:c01 shop:c02 member:c03; do helm uninstall "${a%:*}" --kube-context "${a#*:}" -n "${a%:*}-ns" --wait --timeout 3m; done
rc=0
for c in $SERVER_CLUSTERS; do
  helm uninstall mesh-cluster --kube-context "$c" -n "$MESH_NS" --wait --timeout 5m
  k "$c" -n "$MESH_NS" wait --for=delete "tlsroute/gateway-$c" --timeout=300s || rc=1
done
sleep 60   # controller가 target group을 지울 시간
for c in $SERVER_CLUSTERS; do
  helm uninstall gateway-api-controller --kube-context "$c" -n aws-application-networking-system --wait --timeout 3m
done
exit $rc
