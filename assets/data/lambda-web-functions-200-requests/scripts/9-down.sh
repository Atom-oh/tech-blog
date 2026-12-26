#!/usr/bin/env bash
# 이 실습이 만든 것만 지우고, 정말 없어졌는지 하나씩 확인한다. 사용법: 9-down.sh a b c d e p
set -euo pipefail
cd "$(dirname "$0")" && . ./env.sh
[ $# -gt 0 ] || { echo "usage: 9-down.sh <stack> ..." >&2; exit 2; }
for n in "$@"; do [[ $n =~ ^[a-z0-9]{1,8}$ ]] || { echo "bad stack name: $n" >&2; exit 2; }; done

# 1) CLI로 바꾼 비율을 스택이 아는 리비전으로 되돌릴 필요 없이, 스택을 지우면 함수·리비전·엔드포인트가 함께 사라진다
for n in "$@"; do aws cloudformation delete-stack --stack-name "$TAG-$n"; done
pids=(); for n in "$@"; do aws cloudformation wait stack-delete-complete --stack-name "$TAG-$n" & pids+=($!); done
for p in "${pids[@]}"; do wait "$p"; done

# 2) 스택이 사라진 뒤 늦게 도착한 로그가 로그 그룹을 다시 만들 수 있다
for n in "$@"; do
  for g in "/aws/lambda/web/$TAG-$n-web" "/aws/lambda/web/$TAG-$n-web.local" "/aws/lambda/$TAG-$n-event"; do
    aws logs delete-log-group --log-group-name "$g" 2>/dev/null || true
  done
done

# 3) 코드 버킷: 버전과 삭제 표시까지 모두 지워야 버킷이 지워진다
if aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  while :; do
    doomed=$(aws s3api list-object-versions --bucket "$BUCKET" --max-items 500 --output json |
      python3 -c 'import json,sys; d=json.load(sys.stdin); o=[{"Key":x["Key"],"VersionId":x["VersionId"]} for k in ("Versions","DeleteMarkers") for x in d.get(k) or []]; print(json.dumps({"Objects":o,"Quiet":True}) if o else "")')
    [ -n "$doomed" ] || break
    aws s3api delete-objects --bucket "$BUCKET" --delete "$doomed" >/dev/null
  done
  aws s3api delete-bucket --bucket "$BUCKET"
fi

# 4) 확인: 하나라도 남으면 실패로 끝낸다
left=0
gone() { if out=$("${@:2}" 2>&1); then echo "STILL THERE: $1"; left=1
  elif grep -Eqi 'not ?found|does not exist|NoSuch|404' <<<"$out"; then echo "gone: $1"
  else echo "UNKNOWN: $1: $out"; left=1; fi; }
none() { local out; if ! out=$("${@:2}" 2>&1); then echo "UNKNOWN: $1: $out"; left=1
  elif [ -z "$out" ] || [ "$out" = None ]; then echo "gone: $1"
  else echo "STILL THERE: $1: $out"; left=1; fi; }
for n in "$@"; do
  gone "stack $TAG-$n" aws cloudformation describe-stacks --stack-name "$TAG-$n"
  gone "web function $TAG-$n-web" aws lambda-web get-web-function --function-name "$TAG-$n-web"
  gone "event function $TAG-$n-event" aws lambda get-function --function-name "$TAG-$n-event"
  gone "role $TAG-$n-run" aws iam get-role --role-name "$TAG-$n-run"
  none "log groups of $TAG-$n" aws logs describe-log-groups --log-group-name-pattern "$TAG-$n-" --query 'logGroups[].logGroupName' --output text
  none "distribution of $TAG-$n" aws cloudfront list-distributions --query "DistributionList.Items[?Comment=='$TAG-$n'].Id" --output text
  none "origin access controls of $TAG-$n" aws cloudfront list-origin-access-controls --query "OriginAccessControlList.Items[?starts_with(Name,'$TAG-$n-')].Id" --output text
done
gone "bucket $BUCKET" aws s3api head-bucket --bucket "$BUCKET"
exit "$left"
