#!/usr/bin/env bash
# 추가 측정: 상한을 넉넉히 풀고 60% 부하 10분, 이어서 가벼운 부하 15분. MAX_VCPU=32로 새로 올린 스택에서 돌린다.
# 사용법: ./followup.sh <출력 폴더>  (약 26분)
set -euo pipefail
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-ap-northeast-2}"; export AWS_REGION=$AWS_DEFAULT_REGION
cd "$(dirname "$0")"; out=$1; mkdir -p "$out"
./lab.sh watch "$out/fleet-uncapped.txt" & watcher=$!; trap 'kill $watcher' EXIT
./lab.sh scale 3 16
node load.mjs steady "$out/autoscale-uncapped.jsonl" 600 28.8
node load.mjs steady "$out/autoscale-quiet.jsonl" 900 4
