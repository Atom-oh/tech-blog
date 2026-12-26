#!/usr/bin/env bash
# How long until a new server really answers? A one-server Auto Scaling group (max 2) with a CPU target gets steady load above the target.
# Usage: scale-out.sh <instance type> <target cpu> <requests per second> <generator instance id> <round>
# RESOLUTION=10 uses the 10-second CPU metric (needs a recent AWS CLI; measured with 2.44.8). Default is the 1-minute metric.
. "$(dirname "$0")/env.sh"; network; t=$1 target=$2 rate=$3 gen=$4 r=$5; N=$P-asg-$r-$(date +%H%M); L=$OUT/scale-out-$r.txt; say(){ echo "$(now) $*" | tee -a "$L"; }
METRIC=ASGAverageCPUUtilization; CAT=
[ "${RESOLUTION:-60}" = 60 ] || { METRIC=ASGAverageCPUUtilizationHighResolution; CAT=$(aws ec2 create-metric-category --metrics CPUUtilization10Sec --tag-specifications "ResourceType=metric-category,$(tags "$N")" --output json | grep -o 'mc-[0-9a-f]*' | head -1); [ -n "$CAT" ]; }      # not instance.cpu.utilization: that is the OpenTelemetry copy, and the scaling alarm would wait for data forever
u=$(fill "$HERE/user-data-server.sh" MINUTES=40 BUCKET="$BUCKET" ROLE=asg PASSWORD=x NAME="$N"); case $t in *g.*) ami=$AMI_ARM;; *) ami=$AMI_X86;; esac
aws ec2 create-launch-template --launch-template-name "$N" --tag-specifications "ResourceType=launch-template,$(tags "$N")" --query LaunchTemplate.LaunchTemplateName --output text --launch-template-data "$(jq -n --arg a "$ami" --arg t "$t" --arg p "$P" --arg g "$SG_SRV" --arg u "$(base64 -w0 "$u")" --arg tag "$TAG" --arg n "$N" --arg c "$CAT" \
  '{ImageId:$a,InstanceType:$t,IamInstanceProfile:{Name:$p},NetworkInterfaces:[{DeviceIndex:0,Groups:[$g],AssociatePublicIpAddress:false}],UserData:$u,Monitoring:({Enabled:true}+(if $c=="" then {} else {MetricCategoryIds:[$c]} end)),InstanceInitiatedShutdownBehavior:"terminate",MetadataOptions:{HttpTokens:"required"},TagSpecifications:[("instance","volume")|{ResourceType:.,Tags:[{Key:"Project",Value:$tag},{Key:"Name",Value:$n}]}]}')"; rm -f "$u"
aws autoscaling create-auto-scaling-group --auto-scaling-group-name "$N" --launch-template "LaunchTemplateName=$N" --min-size 1 --max-size 2 --desired-capacity 1 --default-instance-warmup 60 --vpc-zone-identifier "${SUBNETS[0]}" --tags "Key=Project,Value=$TAG,PropagateAtLaunch=false"
trap 'aws autoscaling delete-auto-scaling-group --auto-scaling-group-name "$N" --force-delete || true' EXIT      # stopped halfway: without this the group would keep replacing servers that shut themselves down
members(){ aws ec2 describe-instances --filters "Name=tag:aws:autoscaling:groupName,Values=$N" Name=instance-state-name,Values=running,pending --query 'sort_by(Reservations[].Instances[],&LaunchTime)[].[InstanceId,PrivateIpAddress,LaunchTime]' --output text; }
until read -r A ip _ < <(members) && [ -n "${ip:-}" ]; do sleep 3; done
sleep 60   # let the first server settle before the policy exists
aws autoscaling put-scaling-policy --auto-scaling-group-name "$N" --policy-name cpu --policy-type TargetTrackingScaling --target-tracking-configuration "{\"PredefinedMetricSpecification\":{\"PredefinedMetricType\":\"$METRIC\"},\"TargetValue\":$target}" >/dev/null
aws cloudwatch describe-alarms --alarm-name-prefix "TargetTracking-$N" --query 'MetricAlarms[].[ComparisonOperator,Threshold,Period,EvaluationPeriods,DatapointsToAlarm]' --output text | tee -a "$L"
say "LOAD metric=$METRIC target=$target rate=$rate type=$t"; t0=$(date +%s.%N)
aws ssm send-command --instance-ids "$gen" --document-name AWS-RunShellScript --timeout-seconds 60 --parameters "{\"commands\":[\"/opt/lab/loadlab load -url http://$ip:8080 -rate $rate -warm 0s -t 480s > /tmp/asg-$r.json\"]}" --query Command.Status --output text >/dev/null
until [ "$(members | wc -l)" -ge 2 ]; do sleep 2; [ $(($(date +%s) - ${t0%.*})) -lt 900 ] || { say "no second server"; exit 1; }; done
read -r B ip2 lt < <(members | tail -1); say "SECOND_LAUNCH $lt"
cid=$(aws ssm send-command --instance-ids "$gen" --document-name AWS-RunShellScript --parameters "{\"commands\":[\"until curl -sf -m 1 http://$ip2:8080/healthz >/dev/null; do sleep 0.2; done; date -u +%FT%T.%3NZ\"]}" --query Command.CommandId --output text)
until o=$(aws ssm get-command-invocation --command-id "$cid" --instance-id "$gen" --query '[Status,StandardOutputContent]' --output text 2>/dev/null) && [[ $o == Success* ]]; do sleep 2; done
say "FIRST_ANSWER ${o#Success}"
aws autoscaling describe-scaling-activities --auto-scaling-group-name "$N" --query 'reverse(sort_by(Activities,&StartTime))[].[StartTime,EndTime,StatusCode,Cause]' --output text | tee -a "$L"
aws autoscaling delete-auto-scaling-group --auto-scaling-group-name "$N" --force-delete; trap - EXIT; aws ec2 delete-launch-template --launch-template-name "$N" --query LaunchTemplate.LaunchTemplateName --output text
[ -z "$CAT" ] || { sleep 60; aws ec2 delete-metric-category --metric-category-id "$CAT" --output text; }
