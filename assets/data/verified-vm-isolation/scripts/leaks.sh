#!/bin/bash
# 재현 순서와, 증명을 통과했는데 새는 경우. verify-all.sh가 만든 실행 파일을 쓴다. ./leaks.sh <작업 폴더>
b=${1:?작업 폴더}/bin
for i in 1 2 3 4 5 6 7 8 9 10; do
  n=$(printf %02d "$i")
  for v in "$n-bug" "$n-fixed" base; do [ -x "$b/$v" ] && printf '%s\t%s\n' "$v" "$("$b/$v" witness "$i")"; done
done
for v in base A-spec-gap B-wrong-trust C-skip-clean; do echo "== $v peek"; "$b/$v" peek; done
echo "== base stock KEY"; "$b/base" stock KEY
for v in base E-lost-page; do echo "== $v reuse"; "$b/$v" reuse; done
