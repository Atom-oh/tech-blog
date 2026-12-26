#!/usr/bin/env bash
# 스택을 이름마다 하나씩 동시에 만든다. 사용법: 2-up.sh a [b c d e]
. "$(dirname "$0")/env.sh"
for n in "$@"; do
  $AWS cloudformation deploy --stack-name "re-23-$n" --template-file "$HERE/../template.yaml" --capabilities CAPABILITY_NAMED_IAM --tags Project=$TAG --no-fail-on-empty-changeset \
    --parameter-overrides Name="re-23-$n" CodeBucket="$BUCKET" CodeKey=app.zip CodeVersion="$(cat "$WORKDIR/code-version")" AppPublicKey="$(cat "$WORKDIR/key.pub")" ColdMarker="${COLD:-0}" &
done; wait
for n in "$@"; do
  $AWS cloudformation describe-stacks --stack-name "re-23-$n" --query 'Stacks[0].Outputs[].[OutputKey,OutputValue]' --output text > "$WORKDIR/stack-$n.txt"
  echo "$n $(awk '$1=="Site"{print $2}' "$WORKDIR/stack-$n.txt") $($AWS lambda-web get-web-function-endpoint --function-name "re-23-$n-web" --endpoint-name prod --query '[authType,state]' --output text)"
done
