#!/bin/bash
# 변형마다 패치를 붙여 증명하고, 실행 파일도 만든다. 컨테이너 안에서: ./verify-all.sh <작업 폴더> [이름...]
set -u
cd "$(dirname "$0")"; here=$PWD; out=${1:?작업 폴더}; shift
mkdir -p "$out/bin" "$out/log"
[ $# -gt 0 ] || set -- base $(cd variants && ls *.patch | sed 's/\.patch$//')
one() {
  n=$1; d=$out/src-$n; rm -rf "$d"; mkdir -p "$d"; cp -r src "$d/"
  if [ "$n" != base ]; then (cd "$d" && patch -s -p1 < "$here/variants/$n.patch") || { echo "$n 패치 실패"; return; }; fi
  cd "$d"
  timeout 300 verus --no-cheating --num-threads 1 src/main.rs > "$out/log/$n.strict.txt" 2>&1; a=$?
  timeout 300 verus --num-threads 1 src/main.rs > "$out/log/$n.txt" 2>&1; b=$?
  verus --no-verify --compile src/main.rs -C opt-level=3 -o "$out/bin/$n" > "$out/log/$n.build.txt" 2>&1 || echo "$n 빌드 실패"
  printf '%s\t%s\t%s\t%s\n' "$n" "$([ $b = 0 ] && echo 통과 || echo 실패)" "$([ $a = 0 ] && echo 통과 || echo 실패)" "$(grep 'verification results' "$out/log/$n.txt" || echo '검증 전에 멈춤')"
}
export -f one; export out here
printf '%s\n' "$@" | xargs -P "${JOBS:-4}" -I{} bash -c 'one {}' | sort
