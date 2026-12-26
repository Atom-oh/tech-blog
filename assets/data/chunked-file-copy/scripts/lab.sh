#!/usr/bin/env bash
# ./lab.sh up    버킷 2개와 DynamoDB 표 1개를 만들고 lab.env에 이름을 적는다
# ./lab.sh down  Project=re-33 태그가 있는 것만 지우고, 없어졌는지 다시 조회한다
set -euo pipefail
cd "$(dirname "$0")"
export AWS_DEFAULT_REGION=${AWS_DEFAULT_REGION:-ap-northeast-2} AWS_PAGER=
TAG=re-33

up() {
  [ ! -e lab.env ] || { echo "lab.env가 이미 있습니다. 먼저 ./lab.sh down"; exit 1; }
  local id; id=$(od -An -N5 -tx1 /dev/urandom | tr -d ' \n')
  printf 'export AWS_DEFAULT_REGION=%s RE33_BUCKET=re-33-chunks-%s RE33_RACE_BUCKET=re-33-race-%s RE33_TABLE=re-33-names-%s\n' \
    "$AWS_DEFAULT_REGION" "$id" "$id" "$id" > lab.env
  . ./lab.env
  local b
  for b in "$RE33_BUCKET" "$RE33_RACE_BUCKET"; do
    aws s3api create-bucket --bucket "$b" --create-bucket-configuration "LocationConstraint=$AWS_DEFAULT_REGION" > /dev/null
    aws s3api put-bucket-tagging --bucket "$b" --tagging "TagSet=[{Key=Project,Value=$TAG}]"
    aws s3api put-public-access-block --bucket "$b" --public-access-block-configuration \
      BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
    aws s3api put-bucket-lifecycle-configuration --bucket "$b" --lifecycle-configuration \
      '{"Rules":[{"ID":"abort-unfinished","Status":"Enabled","Filter":{},"AbortIncompleteMultipartUpload":{"DaysAfterInitiation":1}}]}' > /dev/null
  done
  # 저장된 횟수를 버전 수로 세려고 경쟁 시험용 버킷만 버전을 켠다
  aws s3api put-bucket-versioning --bucket "$RE33_RACE_BUCKET" --versioning-configuration Status=Enabled
  aws dynamodb create-table --table-name "$RE33_TABLE" --billing-mode PAY_PER_REQUEST --tags "Key=Project,Value=$TAG" \
    --attribute-definitions AttributeName=name,AttributeType=S --key-schema AttributeName=name,KeyType=HASH > /dev/null
  aws dynamodb wait table-exists --table-name "$RE33_TABLE"
  echo "준비됨. 다음을 실행하세요: . ./lab.env"
}

gone() {    # gone <없을 때 나오는 말> <조회 명령...>. pipefail 때문에 파이프로 grep하지 않는다
  local said want=$1; shift
  said=$("$@" 2>&1) && return 1
  [[ $said == *"$want"* ]]
}

empty() {   # 객체, 옛 버전, 끝나지 않은 멀티파트 업로드까지 비운다
  aws s3 rm "s3://$1" --recursive --only-show-errors
  local list
  while list=$(aws s3api list-object-versions --bucket "$1" --max-items 1000 --output json \
      --query '{Objects: [Versions, DeleteMarkers][][].{Key: Key, VersionId: VersionId}, Quiet: `true`}'); echo "$list" | grep -q '"Key"'; do
    aws s3api delete-objects --bucket "$1" --delete "$list" > /dev/null
  done
  aws s3api list-multipart-uploads --bucket "$1" --query 'Uploads[].[Key,UploadId]' --output text | while read -r key id; do
    [ -z "${id:-}" ] || aws s3api abort-multipart-upload --bucket "$1" --key "$key" --upload-id "$id"
  done
}

down() {
  . ./lab.env
  local b arn tag left=0
  for b in "$RE33_BUCKET" "$RE33_RACE_BUCKET"; do
    tag=$(aws s3api get-bucket-tagging --bucket "$b" --query "TagSet[?Key=='Project'].Value | [0]" --output text 2>/dev/null || true)
    if [ "$tag" = "$TAG" ]; then empty "$b"; aws s3api delete-bucket --bucket "$b"; else echo "없거나 태그가 달라 건너뜀: $b"; fi
  done
  arn=$(aws dynamodb describe-table --table-name "$RE33_TABLE" --query Table.TableArn --output text 2>/dev/null || true)
  tag=$([ -z "$arn" ] || aws dynamodb list-tags-of-resource --resource-arn "$arn" --query "Tags[?Key=='Project'].Value | [0]" --output text)
  if [ "$tag" = "$TAG" ]; then
    aws dynamodb delete-table --table-name "$RE33_TABLE" > /dev/null; aws dynamodb wait table-not-exists --table-name "$RE33_TABLE"
  else echo "없거나 태그가 달라 건너뜀: $RE33_TABLE"; fi
  for b in "$RE33_BUCKET" "$RE33_RACE_BUCKET"; do
    if gone 404 aws s3api head-bucket --bucket "$b"; then echo "없음 확인: 버킷 ${b%-*}"; else echo "아직 있음: $b"; left=1; fi
  done
  if gone ResourceNotFound aws dynamodb describe-table --table-name "$RE33_TABLE"; then echo "없음 확인: 표 ${RE33_TABLE%-*}"; else echo "아직 있음: $RE33_TABLE"; left=1; fi
  [ $left = 0 ] && rm lab.env
  return $left
}

case "${1:-}" in up|down) "$1" ;; *) sed -n 2,3p "$0"; exit 2 ;; esac
