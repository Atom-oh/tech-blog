#!/usr/bin/env bash
# pre.sh <회차>: 켜기 전에 조회해 둔 주소(raw/pre-<회차>-ask.jsonl)로, 다시 조회하지 않고 연결한 뒤 / 다시 조회하고 연결한다
set -euo pipefail; HERE=$(cd "$(dirname "$0")" && pwd); n=$1; Q=s3.ca-central-1.amazonaws.com; Z=${ZONE:-re-14.internal}
old=$(python3 -c 'import json,sys; print(*[json.loads(l)["ips"][0] for l in open(sys.argv[1])])' "$WORKDIR/raw/pre-$n-ask.jsonl")
c="cd /opt/re-14 && rm -f pre-$n.done && { for ip in $old; do python3 probe.py config.json conn '${2:-조회 없이}' 1 open,policy \$ip $Q; done; "
[ "${2:-}" != "끈 상태" ] && c+="for i in 1 2 3 4 5; do python3 probe.py config.json conn '다시 조회한 뒤' 1 open,policy pre$n-\$i.$Z $Q; done; "
"$HERE/lab.sh" on a "$c } > pre-$n${2:+-off}.jsonl; touch pre-$n${2:+-off}.done"; "$HERE/run.sh" get a "pre-$n${2:+-off}"
