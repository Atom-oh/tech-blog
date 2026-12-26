#!/usr/bin/env bash
# 실험 자료를 받는다. 사용: ./fetch.sh <자료 폴더>
# 받는 양은 약 3GB이고 저장하는 것은 약 150MB다. GitHub tarball은 저장하지 않고 필요한 칸만 뽑는다.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); out=${1:?자료 폴더를 적으세요}
mkdir -p "$out/epss" "$out/snap"
curl -sSL --fail -o "$out/kev.json" https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json
grep -v '^#' "$here/../snapshots.tsv" | while IFS=$'\t' read -r day sha _; do
  [ "$day" = 2026-12-26 ] || curl -sSL --fail --retry 3 -o "$out/epss/$day.csv.gz" "https://epss.empiricalsecurity.com/epss_scores-$day.csv.gz"
done
# 동시에 6개까지만 받는다
grep -v '^#' "$here/../snapshots.tsv" | HERE=$here OUT=$out xargs -P 6 -L1 bash -c 'set -o pipefail
  curl -sSL --fail --retry 3 "https://codeload.github.com/fkie-cad/nvd-json-data-feeds/tar.gz/$1" | gzip -dc | python3 -I "$HERE/snap.py" "$OUT/snap/$0.tsv.gz"'
