#!/usr/bin/env bash
# 토큰용 키를 만들고, 앱을 zip으로 묶어 버전 관리가 켜진 비공개 버킷에 올린다.
. "$(dirname "$0")/env.sh"
[ -f "$WORKDIR/key.pem" ] || (umask 077; node -e '
  const {generateKeyPairSync}=require("node:crypto"),fs=require("node:fs");const k=generateKeyPairSync("ed25519");
  fs.writeFileSync(process.argv[1]+"/key.pem",k.privateKey.export({type:"pkcs8",format:"pem"}));
  fs.writeFileSync(process.argv[1]+"/key.pub",k.publicKey.export({type:"spki",format:"der"}).toString("base64"))' "$WORKDIR")
if ! $AWS s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  $AWS s3api create-bucket --bucket "$BUCKET" --create-bucket-configuration LocationConstraint="$AWS_REGION" >/dev/null
  $AWS s3api put-bucket-tagging --bucket "$BUCKET" --tagging "TagSet=[{Key=Project,Value=$TAG}]"
fi
$AWS s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
$AWS s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
# 리비전은 코드를 버킷에서 직접 읽는다. 이 실험의 함수만 읽게 한다.
$AWS s3api put-bucket-policy --bucket "$BUCKET" --policy "$(cat <<J
{"Version":"2012-10-17","Statement":[
 {"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":["s3:GetObject","s3:GetObjectVersion"],"Resource":"arn:aws:s3:::$BUCKET/*",
  "Condition":{"StringEquals":{"aws:SourceAccount":"$EXPECTED_ACCOUNT"},"ArnLike":{"aws:SourceArn":"arn:aws:lambda:$AWS_REGION:$EXPECTED_ACCOUNT:web-function/re-23-*/revision/*"}}},
 {"Effect":"Deny","Principal":"*","Action":"s3:*","Resource":["arn:aws:s3:::$BUCKET","arn:aws:s3:::$BUCKET/*"],"Condition":{"Bool":{"aws:SecureTransport":"false"}}}]}
J
)"
B=$WORKDIR/build; rm -rf "$B" "$WORKDIR/app.zip"; cp -r "$HERE/../app" "$B"; rm -rf "$B/node_modules"
(cd "$B" && npm ci --omit=dev --no-audit --no-fund --silent && zip -qr "$WORKDIR/app.zip" .)
$AWS s3api put-object --bucket "$BUCKET" --key app.zip --body "$WORKDIR/app.zip" --query VersionId --output text > "$WORKDIR/code-version"
echo "bucket=$BUCKET version=$(cat "$WORKDIR/code-version") size=$(stat -c %s "$WORKDIR/app.zip")"
