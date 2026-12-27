#!/usr/bin/env bash
# 실제 카드 거래 자료(약 151MB)를 받고 지문을 확인한다. 계정이나 로그인이 필요 없다.
# 사용법: ./get-data.sh <저장할 폴더>
set -euo pipefail
dir=${1:?저장할 폴더를 적으세요}
url=https://storage.googleapis.com/download.tensorflow.org/data/creditcard.csv
sum=76274b691b16a6c49d3f159c883398e03ccd6d1ee12d9d8ee38f4b4b98551a89
mkdir -p "$dir"
[ -f "$dir/creditcard.csv" ] || curl --fail --silent --show-error -o "$dir/creditcard.csv" "$url"
got=$( (sha256sum "$dir/creditcard.csv" 2>/dev/null || shasum -a 256 "$dir/creditcard.csv") | cut -d' ' -f1)
[ "$got" = "$sum" ] || { echo "지문이 다릅니다. 측정에 쓴 파일이 아닙니다: $got" >&2; exit 1; }
echo "확인: $dir/creditcard.csv"
