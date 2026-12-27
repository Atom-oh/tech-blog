#!/bin/bash
# 정리에 걸린 시간만 보고 비밀 1비트 맞히기. 두 코드를 번갈아 잰다. ./timing.sh <작업 폴더> <시드 수>
b=${1:?작업 폴더}/bin
for s in $(seq "${2:-5}"); do for v in C-skip-clean base; do printf '%s\t%s\n' "$v" "$("$b/$v" timing "$s")"; done; done
