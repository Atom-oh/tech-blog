#!/usr/bin/env bash
# 가드레일과 권한 없는 역할을 만들고 지운다. 이름은 모두 re-34- 로 시작한다.
#   lab.sh up classic      서울, Classic 등급(한국어 미지원)
#   lab.sh up standard     도쿄, Standard 등급. APAC 교차 리전 프로필이 필수라 다른 APAC 리전에서 처리될 수 있음
#   lab.sh up denied       Bedrock 권한이 없는 IAM 역할(권한 오류 실험용)
#   lab.sh down            만든 것만 지우고 없어졌는지 확인
set -euo pipefail
cd "$(dirname "$0")"
ENV=lab.env
region() { [ "$1" = standard ] && echo ap-northeast-1 || echo ap-northeast-2; }
up_guardrail() {
  local tier=$1 r extra=()
  r=$(region "$tier")
  [ "$tier" = standard ] && extra=(--cross-region-config guardrailProfileIdentifier=apac.guardrail.v1:0)
  local id
  id=$(aws bedrock create-guardrail --region "$r" --name "re-34-$tier" --tags key=project,value=re-34 \
    --blocked-input-messaging "막음" --blocked-outputs-messaging "막음" "${extra[@]}" \
    --contextual-grounding-policy-config "{\"filtersConfig\":[{\"type\":\"GROUNDING\",\"threshold\":0.7},{\"type\":\"RELEVANCE\",\"threshold\":0.7}],\"tierConfig\":{\"tierName\":\"${tier^^}\"}}" \
    --query guardrailId --output text)
  echo "${tier^^}=$id" >> $ENV
  until [ "$(aws bedrock get-guardrail --region "$r" --guardrail-identifier "$id" --query status --output text)" = READY ]; do sleep 2; done
  echo "만듦: re-34-$tier ($r)"
}
up_denied() {
  local acct
  acct=$(aws sts get-caller-identity --query Account --output text)
  aws iam create-role --role-name re-34-denied --tags Key=project,Value=re-34 --assume-role-policy-document \
    "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"AWS\":\"arn:aws:iam::$acct:root\"},\"Action\":\"sts:AssumeRole\"}]}" >/dev/null
  echo "만듦: re-34-denied (정책 없음)"
}
gone() {  # 정말 없다는 답이 올 때까지 확인. 다른 오류는 성공으로 치지 않는다.
  local want=$1 out; shift
  for _ in $(seq 30); do
    if out=$("$@" 2>&1); then sleep 2; continue; fi
    grep -q "$want" <<<"$out" && return 0
    echo "$out" >&2; return 1
  done
  return 1
}
down() {
  local ok=0
  for tier in classic standard; do
    local id r
    id=$(sed -n "s/^${tier^^}=//p" $ENV 2>/dev/null | tail -1); r=$(region "$tier")
    [ -n "$id" ] || continue
    aws bedrock delete-guardrail --region "$r" --guardrail-identifier "$id" || true
    if gone ResourceNotFoundException aws bedrock get-guardrail --region "$r" --guardrail-identifier "$id"; then echo "없음 확인: re-34-$tier"; else echo "남음: re-34-$tier"; ok=1; fi
  done
  aws iam delete-role --role-name re-34-denied 2>/dev/null || true
  if gone NoSuchEntity aws iam get-role --role-name re-34-denied; then echo "없음 확인: re-34-denied"; else echo "남음: re-34-denied"; ok=1; fi
  [ $ok = 0 ] && rm -f $ENV
  return $ok
}
case "${1:-} ${2:-}" in
  "up classic"|"up standard") up_guardrail "$2" ;;
  "up denied") up_denied ;;
  "down ") down ;;
  *) sed -n 2,7p "$0"; exit 2 ;;
esac
