#!/usr/bin/env bash
# 연결, 앱 경유 호출, 접근 차단, mTLS 신원을 확인한다.
set -uo pipefail; source "$(dirname "$0")/env.sh"; export PATH="$HOME/bin:$PATH"   # [ops instance]
FAIL=0; ok() { echo "PASS  $1"; }; ng() { echo "FAIL  $1"; FAIL=1; }
POD=$(k c01 -n order-ns get pod -l app=order -o jsonpath='{.items[0].metadata.name}')
from_order() { k c01 -n order-ns exec "$POD" -c app -- curl -s -m 20 "$@"; }
for _ in $(seq 30); do [ "$(from_order -o /dev/null -w '%{http_code}' http://shop.shop-ns:8080/)" = 200 ] && break; sleep 5; done

for s in shop member; do
  R=$(from_order "http://$s.$s-ns:8080/")
  grep -q "\"message\": *\"$s-v" <<<"$R" && ok "order → $s 호출" || ng "order → $s 호출: $R"
done
# podinfo는 backend가 실패해도 200을 주므로 본문을 확인한다
R=$(from_order -X POST -d hello http://localhost:8080/echo)
[ "$(grep -o hello <<<"$R" | wc -l)" -eq 2 ] && ok "order 앱이 shop과 member를 함께 호출" || ng "order 앱 경유 호출: $R"

k c01 apply -f "$ROOT/samples/intruder.yaml" >/dev/null
k c01 -n order-ns wait --for=condition=Ready pod/intruder --timeout=120s >/dev/null
C=$(k c01 -n order-ns exec intruder -c app -- curl -s -m 20 -o /dev/null -w '%{http_code}' http://shop.shop-ns:8080/)
[ "$C" = 403 ] && ok "허용되지 않은 신원은 403" || ng "허용되지 않은 신원의 응답: $C (403이어야 함)"
k c01 -n order-ns delete pod/intruder --wait=false >/dev/null

# mTLS 신원 기록: 서버 앱이 받는 XFCC header (판정은 위의 403이 한다)
R=$(from_order http://shop.shop-ns:8080/headers)
echo "INFO  XFCC: $(grep -i -o '"X-Forwarded-Client-Cert": *\[[^]]*\]' <<<"$R" || grep -i -A2 forwarded-client <<<"$R")"
# 실제로 연결하는 주소: Lattice service network 연결이 주는 link-local 주소
for h in c02 c03; do
  E=$(istioctl proxy-config endpoints "$POD.order-ns" --context c01 | grep -F "gw-$h.lattice.internal" || true)
  echo "INFO  $h endpoint: $E"
done
echo "INFO  c01 pod IP: $(k c01 -n order-ns get pod "$POD" -o jsonpath='{.status.podIP}')"
for c in $SERVER_CLUSTERS; do
  echo "INFO  $c pod IP: $(k "$c" get pods -A -l 'app in (shop,member)' -o jsonpath='{.items[*].status.podIP}')"
done

T=$(aws vpc-lattice list-target-groups --region "$AWS_REGION" --query "items[?protocol=='TCP'].id" --output text)
for t in $T; do aws vpc-lattice list-targets --region "$AWS_REGION" --target-group-identifier "$t" --query 'items[].[id,port,status]' --output text; done
exit $FAIL
