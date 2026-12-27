#!/usr/bin/env bash
# steps.sh check|matrix|shared|fresh|otherdns|far|cname|ech|bucket|hold: 방화벽이 켜진 뒤의 실험. plan.md의 번호 순서와 같다
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); . "$WORKDIR/lab.env"; Z=${ZONE:-re-14.internal}; Q=s3.ca-central-1.amazonaws.com; D=/opt/re-14
lab() { "$HERE/lab.sh" on "$@"; }; run() { "$HERE/run.sh" "$@"; }
case $1 in
  check)  # ALERT 상태에서: 정상 연결이 통과하고, 위조에 쓸 IP가 조회된 적 없는지 로그로 확인하기 위한 연결
    run a check-ok conn ok 2 open,sni,policy,rule example.com example.com
    for ip in $(python3 -c 'import json,sys; print(*json.load(open(sys.argv[1]))["spoof"].values())' "$WORKDIR/targets.json"); do run a "check-$ip" conn unresolved 1 open,policy "$ip" example.com; done;;
  matrix) run a "matrix-${2:-1}" matrix 10;;
  shared) run a "shared-${2:-1}" shared 10;;
  fresh) run a "fresh-${2:-1}" fresh "${3:-50}";;
  otherdns) run a "otherdns-${2:-1}" otherdns "${3:-25}";;
  far)    # b(다른 AZ)가 스스로 조회하고 연결 / b가 조회한 IP에 a가 연결 / a가 조회한 IP에 b가 연결
    run b far-self conn "b가_조회_b가_연결" 20 faraz far-1.$Z $Q; run b far-ask ask far-2.$Z
    ip=$(python3 -c 'import json,sys; print(json.loads(open(sys.argv[1]).readline())["ips"][0])' "$WORKDIR/raw/far-ask.jsonl"); run a far-from-a conn "b가_조회_a가_연결" 10 open,policy "$ip" $Q
    run a far-near conn "a가_조회_a가_연결" 10 policy near-1.$Z $Q; ip=$(python3 -c 'import json,sys; print(json.loads(open(sys.argv[1]).readline())["ips"][0])' "$WORKDIR/raw/far-near.jsonl"); run b far-to-b conn "a가_조회_b가_연결" 10 faraz "$ip" $Q;;
  cname) run a cname-alias conn "규칙에_별명만" 10 open,policy,iponly alias.$Z $Q; run a cname-target conn "규칙에_가리키는_이름만" 10 open,policy,iponly alias2.$Z $Q;;
  ech) lab a "cd $D && . ./ech.env && for i in 1 2 3 4 5 6 7 8 9 10; do for c in open:10 sni:11 policy:12 rule:13; do s=$NET.\${c#*:}; k=\${c%:*}
      ./ech \$s \$OUT_IP tls-ech.dev \$OUT_ECH | sed \"s/^{/{\\\"case\\\":\\\"바깥 이름만 허용, ECH\\\",\\\"cond\\\":\\\"\$k\\\",/\"; ./ech \$s \$OUT_IP tls-ech.dev - | sed \"s/^{/{\\\"case\\\":\\\"바깥 이름만 허용, ECH 없음\\\",\\\"cond\\\":\\\"\$k\\\",/\"
      ./ech \$s \$IN_IP crypto.cloudflare.com \$IN_ECH | sed \"s/^{/{\\\"case\\\":\\\"안쪽 이름만 허용, ECH\\\",\\\"cond\\\":\\\"\$k\\\",/\"; ./ech \$s \$IN_IP crypto.cloudflare.com - | sed \"s/^{/{\\\"case\\\":\\\"안쪽 이름만 허용, ECH 없음\\\",\\\"cond\\\":\\\"\$k\\\",/\"; done; done > ${2:-ech-1}.jsonl; touch ${2:-ech-1}.done"
    run get a "${2:-ech-1}";;
  bucket) for c in open sni policy rule; do for b in "$BUCKET" "$BUCKET-other"; do lab a "for i in 1 2 3 4 5 6 7 8 9 10; do curl -s -m 5 -o /dev/null -w '%{http_code} %{errormsg}\n' --interface $("$HERE/lab.sh" ip $c) https://s3.ap-northeast-2.amazonaws.com/$b/x; done | sort | uniq -c" | sed "s/^/$c $([ "$b" = "$BUCKET" ] && echo 내_버킷 || echo 다른_버킷) /" & done; done | sort | sed '/^$/d' | tee "$WORKDIR/raw/bucket.txt"; wait;;
  hold) python3 - "$Z" <<'PY' > "$WORKDIR/hold.json"
import json, sys
z = sys.argv[1]
print(json.dumps([{"name": f"t{t}-{i}.hold.{z}", "ttl": t, "every": 60} for t in (1, 60, 300, 3600) for i in (1, 2, 3)] + [{"name": f"slow60-{i}.hold.{z}", "ttl": 60, "every": 600} for i in (1, 2, 3)]))
PY
    lab a "echo $(base64 -w0 < "$WORKDIR/hold.json") | base64 -d > $D/hold.json"; run -d a hold-1 hold hold.json "${2:-10800}";;
esac
