#!/bin/bash
# Run the main measurement: usage batch.sh OUT_DIR CASES_DIR MODEL REPEATS [PARALLEL]
# Each repeat starts direct, spec, review in turn; docs-only starts when its spec run has ended.
set -uo pipefail
out=$1; cases=$2; model=$3; n=$4; par=${5:-4}; here=$(cd "$(dirname "$0")" && pwd); mkdir -p "$out"
export out cases model here
one() {
  m=$1; i=$2; r=$out/$m-$i; docs=()
  [ "$m" = docs-only ] && docs=(--docs "$out/spec-$i/ws/docs")
  python3 "$here/run-agent.py" "$m" "$r" "$cases/sample" --model "$model" "${docs[@]}" >"$r.log" 2>&1
  python3 "$here/score.py" "$r/ws/src" "$cases" "$r/score.json" >>"$r.log" 2>&1
  python3 "$here/audit.py" "$r" >>"$r.log" 2>&1
  [ "$m" = spec ] && one docs-only "$i"
  return 0
}
export -f one
for i in $(seq -w 1 "$n"); do for m in direct spec review; do echo "$m $i"; done; done |
  xargs -P "$par" -L 1 bash -c 'one "$0" "$1"'
