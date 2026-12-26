#!/usr/bin/env bash
# Rounds of the main run. Usage: main-run.sh <round>... ; one fresh server per type and round, all at once.
. "$(dirname "$0")/env.sh"
for r in "$@"; do z=$(((r + 1) % 2)); k=0
  for t in m7g m8g m9g m7i m7i2x; do k=$((k + 1)); seed=$((r * 10 + k)); x=()
    case $t in m7i2x) [ "$r" -le 3 ] || continue; "$HERE/pair.sh" "r$r-m7i-htoff" m7i.2xlarge $z $seed ht-off & continue;; m9g|m7i) [ "$r" -le 3 ] && x=(-- --ramp 50 70 85 --ramp-min 5);; esac
    "$HERE/pair.sh" "r$r-$t" $t.xlarge $z $seed "${x[@]}" & sleep 1; done; done; wait
