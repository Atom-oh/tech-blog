#!/bin/bash
# 무작위 시험. verify-all.sh가 만든 실행 파일을 쓴다. ./fuzz-all.sh <작업 폴더> <동작 수> <시드 수> [이름...]
set -u
out=${1:?작업 폴더}; ops=${2:?동작 수}; seeds=${3:?시드 수}; shift 3
for n in "$@"; do for k in uniform edge; do for s in $(seq "$seeds"); do echo "$n $k $s"; done; done; done |
  xargs -P "${JOBS:-4}" -L1 bash -c 'r=$('"$out"'/bin/$0 $1 $2 '"$ops"' 2>&1 | tail -1); printf "%s\t%s\n" "$0" "$r"' | sort
