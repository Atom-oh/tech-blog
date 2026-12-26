#!/usr/bin/env bash
# 본 측정을 순서대로 돌린다. 한 자리를 나눠 쓰므로 겹쳐 돌리지 않는다. 사용법: ./run.sh <출력 폴더>  (약 50분)
set -euo pipefail
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-ap-northeast-2}"; export AWS_REGION=$AWS_DEFAULT_REGION
cd "$(dirname "$0")"; out=$1; mkdir -p "$out"
./lab.sh watch "$out/fleet.txt" & watcher=$!; trap 'kill $watcher' EXIT
node load.mjs shared "$out/shared.jsonl"
node load.mjs matrix "$out/matrix.jsonl" 60 3
node load.mjs cpu    "$out/cpu.jsonl" 60 2
node load.mjs burst  "$out/burst.jsonl" 60 3
./lab.sh scale 3 12
node load.mjs steady "$out/autoscale.jsonl" 600 28.8
./lab.sh scale 3 3
