#!/bin/bash
# Run the article's section 9 topic, rule and target commands under another name, request the two sample types through gdlab.py, check that a sample finding reaches the topic, then delete what was made here.
# AWS_REGION, EXPECTED_ACCOUNT and WORKDIR as for gdlab.py. The e-mail subscription is replaced by a queue so that delivery can be read back.
set -euo pipefail; export AWS_DEFAULT_REGION=$AWS_REGION AWS_PAGER=""
[ "$(aws sts get-caller-identity --query Account --output text)" = "$EXPECTED_ACCOUNT" ] || { echo "wrong account" >&2; exit 1; }
N=re-15-gd-article; Q=""; TOPIC=""
cleanup() {
  set +e +o pipefail
  aws events remove-targets --rule $N --ids sns >/dev/null 2>&1 || true; aws events delete-rule --name $N 2>/dev/null || true
  [ -z "$TOPIC" ] || aws sns delete-topic --topic-arn "$TOPIC"; [ -z "$Q" ] || aws sqs delete-queue --queue-url "$Q"
  aws events describe-rule --name $N 2>&1 | grep -o ResourceNotFoundException; [ -z "$TOPIC" ] || aws sns get-topic-attributes --topic-arn "$TOPIC" 2>&1 | grep -o NotFound | head -1
}
trap cleanup EXIT
# --- article: topic, rule, target
TOPIC=$(aws sns create-topic --name $N --tags Key=Project,Value=tech-blog-re-15-guardduty --query TopicArn --output text)
RULE=$(aws events put-rule --name $N --event-pattern '{"source":["aws.guardduty"],"detail-type":["GuardDuty Finding"]}' --query RuleArn --output text)
aws sns set-topic-attributes --topic-arn "$TOPIC" --attribute-name Policy --attribute-value '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"events.amazonaws.com"},"Action":"sns:Publish","Resource":"'"$TOPIC"'","Condition":{"ArnEquals":{"aws:SourceArn":"'"$RULE"'"}}}]}'
aws events put-targets --rule $N --targets '[{"Id":"sns","Arn":"'"$TOPIC"'","InputTransformer":{"InputPathsMap":{"type":"$.detail.type","sev":"$.detail.severity","n":"$.detail.service.count","title":"$.detail.title","region":"$.region"},"InputTemplate":"\"[<region>] <type> / severity <sev> / count <n> / <title>\""}}]' --query FailedEntryCount
# --- stand-in for the e-mail address
Q=$(aws sqs create-queue --queue-name $N --query QueueUrl --output text); QARN=$(aws sqs get-queue-attributes --queue-url "$Q" --attribute-names QueueArn --query Attributes.QueueArn --output text)
POL='{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"sns.amazonaws.com"},"Action":"sqs:SendMessage","Resource":"'"$QARN"'","Condition":{"ArnEquals":{"aws:SourceArn":"'"$TOPIC"'"}}}]}'
aws sqs set-queue-attributes --queue-url "$Q" --attributes "$(jq -n --arg p "$POL" '{Policy:$p}')"
aws sns subscribe --topic-arn "$TOPIC" --protocol sqs --notification-endpoint "$QARN" --attributes RawMessageDelivery=true --query SubscriptionArn --output text >/dev/null; sleep 20
# --- article: send one sample finding through the whole path
date -u +"sample requested %H:%M:%S"; python3 "$(dirname "$0")/gdlab.py" sample
M=""      # the rule passes every finding in the Region, so keep only the sample asked for. The event has no [SAMPLE] in its title, unlike the console
for i in $(seq 8); do
  M=$(aws sqs receive-message --queue-url "$Q" --wait-time-seconds 10 --max-number-of-messages 10 --query 'Messages[].Body' --output json | jq -r '.[]? | select(contains("GeneratedFindingS3Bucket") and contains("Policy:S3/BucketBlockPublicAccessDisabled"))')
  [ -z "$M" ] || { date -u +"received %H:%M:%S"; echo "$M"; break; }
done
[ -n "$M" ] || { echo "nothing arrived in 80 seconds" >&2; exit 1; }
