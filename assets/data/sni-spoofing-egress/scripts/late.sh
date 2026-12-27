#!/usr/bin/env bash
# late.sh: 만료 관찰(hold)이 끝난 뒤의 순서.
#   켜기 전에 조회해 둔 주소 2, 3회차(검증을 껐다 켠다) → 다른 리졸버 나머지 25회 → 본문 명령
# 검증을 끄면 이름별 규칙(aws_route_53_resolved_domain)을 쓸 수 없어, 끄고 켜는 동안은 SNI만 보는 도메인 목록으로 바꿔 둔다
set -euo pipefail; HERE=$(cd "$(dirname "$0")" && pwd); Z=re-14.internal; . "$WORKDIR/lab.env"
until "$HERE/lab.sh" on a '[ -e /opt/re-14/hold-1.done ] && echo yes || echo no' | grep -q yes; do sleep 30; done; "$HERE/run.sh" get a hold-1
"$HERE/article-commands.sh" setup; . "$WORKDIR/lab.env"
for n in 2 3; do
  [ $n = 2 ] || RG_USE=$RG_ALLOW "$HERE/lab.sh" validate OFF
  "$HERE/run.sh" a pre-$n-ask ask pre$n-{1,2,3,4,5}.$Z; "$HERE/pre.sh" $n "끈 상태"
  RG_USE=$RG_ALLOW "$HERE/lab.sh" validate REJECT; "$HERE/pre.sh" $n; done
"$HERE/lab.sh" validate REJECT; "$HERE/steps.sh" otherdns 2 25
RG_USE=$RG_ALLOW "$HERE/lab.sh" validate OFF; "$HERE/article-commands.sh" run 2>&1 | tee "$WORKDIR/article-commands.txt"
echo "late 끝"
