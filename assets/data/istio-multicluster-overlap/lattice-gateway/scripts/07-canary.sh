#!/usr/bin/env bash
# [ops instance] 사용법: 07-canary.sh good | bad | wait | reset
#   good  shop-v2를 배포. 정상 승격된다
#   bad   오류를 내는 버전을 배포. 분석이 실패해 자동 abort된다
#   wait  끝날 때까지(승격 또는 abort) 호출 측에서 본 버전 비율을 10초마다 출력. 최대 CANARY_TIMEOUT초
#   reset shop-v1으로 되돌리고 부하를 멈춘다
set -euo pipefail; source "$(dirname "$0")/env.sh"; export PATH="$HOME/bin:$PATH"; cd "$ROOT"
up() { helm upgrade shop charts/mesh-app --kube-context c02 -n shop-ns -f gitops/apps/shop/prd.yaml "$@"; }
ro() { k c02 -n shop-ns get rollout shop -o jsonpath="$1"; }
case "${1:-}" in
  good|bad)
    k c01 apply -f samples/loadgen.yaml; k c01 -n order-ns rollout status deploy/loadgen --timeout=180s
    echo "분석에 필요한 트래픽을 30초간 쌓습니다"; sleep 30
    ro '{.status.stableRS}' > "$WORK/stable-before"
    up -f "samples/shop-$1.yaml" ;;
  wait)
    before=$(cat "$WORK/stable-before"); end=$((SECONDS + ${CANARY_TIMEOUT:-900}))
    while ((SECONDS < end)); do
      read -r gen seen pod stable abort phase weight <<<"$(ro '{.metadata.generation} {.status.observedGeneration} {.status.currentPodHash} {.status.stableRS} {.status.abort}x {.status.phase} {.status.canary.weights.canary.weight}')"
      date +%T; k c01 -n order-ns logs deploy/loadgen -c app --since=10s | sort | uniq -c || true
      echo "phase=$phase weight=${weight:-0} abort=${abort%x} stable=$stable current=$pod"
      if [[ $gen == "$seen" && $pod != "$before" ]]; then
        [[ $abort == truex ]] && { echo "RESULT aborted"; k c02 -n shop-ns get analysisrun; exit 0; }
        [[ $stable == "$pod" && $phase == Healthy ]] && { echo "RESULT promoted"; k c02 -n shop-ns get analysisrun; exit 0; }
      fi
      sleep 10
    done
    echo "RESULT timeout"; k c02 -n shop-ns describe rollout shop; exit 1 ;;
  reset)
    # 되돌리기도 새 canary다. 분석에 트래픽이 필요하므로 Healthy가 될 때까지 부하를 유지한다
    k c01 apply -f samples/loadgen.yaml; up; sleep 10
    k c02 -n shop-ns wait --for=jsonpath='{.status.phase}'=Healthy rollout/shop --timeout=900s
    k c01 -n order-ns delete deploy/loadgen --ignore-not-found ;;
  *) sed -n 2,6p "$0"; exit 1 ;;
esac
