#!/usr/bin/env bash
# Delete only what carries the lab's Project tag, then look each thing up until it is really gone. Safe to run again.
. "$(dirname "$0")/env.sh"; set +e; L=$OUT/teardown.txt; fail=0; F="Name=tag:Project,Values=$TAG"
say(){ echo "$(date -u +%FT%TZ) $*" | tee -a "$L"; }
gone(){ local l=$1 c=$2 o i; shift 2; for i in $(seq 60); do o=$("$@" 2>&1) || { grep -q "$c" <<<"$o" && { say "$l NOT_FOUND ($c)"; return; }; }; sleep 5; done; say "$l STILL PRESENT: ${o:0:200}"; fail=1; }
none(){ local l=$1 o i; shift; for i in $(seq 60); do o=$("$@" --output text 2>&1) && [ -z "$o" ] && { say "$l none"; return; }; sleep 5; done; say "$l REMAINING: ${o:0:200}"; fail=1; }
tagged(){ [ "$("$@" --output text 2>/dev/null)" = "$TAG" ]; }      # is this same-named thing really ours?
for i in $(aws ec2 describe-metric-categories --output json 2>/dev/null | grep -o 'mc-[0-9a-f]*' | sort -u); do      # no tag filter here, so ask for each one's tag; an older AWS CLI does not know this command, and then none was created either
  tagged aws ec2 describe-tags --filters "Name=resource-id,Values=$i" --query "Tags[?Key=='Project'].Value | [0]" && aws ec2 delete-metric-category --metric-category-id "$i" >/dev/null; done
asgs(){ aws autoscaling describe-auto-scaling-groups --filters "$F" --query 'AutoScalingGroups[].AutoScalingGroupName' "$@"; }
for g in $(asgs --output text); do aws autoscaling delete-auto-scaling-group --auto-scaling-group-name "$g" --force-delete; done
live(){ aws ec2 describe-instances --filters "$F" Name=instance-state-name,Values=pending,running,shutting-down,stopping,stopped --query 'Reservations[].Instances[].InstanceId' "$@"; }
ids=$(live --output text); [ -z "$ids" ] || { say "terminate $(wc -w <<<"$ids") servers"; aws ec2 terminate-instances --instance-ids $ids >/dev/null; }
none "auto-scaling-groups" asgs; none "instances (not terminated)" live
for i in $(aws ec2 describe-launch-templates --filters "$F" --query 'LaunchTemplates[].LaunchTemplateId' --output text); do aws ec2 delete-launch-template --launch-template-id "$i" >/dev/null; done
for i in $(aws ec2 describe-placement-groups --filters "$F" --query 'PlacementGroups[].GroupName' --output text); do aws ec2 delete-placement-group --group-name "$i"; done
sgs(){ aws ec2 describe-security-groups --filters "$F" --query "$1" --output text; }
srv=$(sgs "SecurityGroups[?GroupName=='$P-server'].GroupId"); gen=$(sgs "SecurityGroups[?GroupName=='$P-generator'].GroupId")
for i in $srv $gen; do aws ec2 delete-security-group --group-id "$i" >/dev/null; done      # the server group refers to the generator group, so it goes first
for b in ${BUCKET:-}; do if tagged aws s3api get-bucket-tagging --bucket "$b" --query "TagSet[?Key=='Project'].Value | [0]"; then aws s3 rm --recursive --quiet "s3://$b"; aws s3api delete-bucket --bucket "$b"; fi; done
if tagged aws iam list-instance-profile-tags --instance-profile-name $P --query "Tags[?Key=='Project'].Value | [0]"; then
  aws iam remove-role-from-instance-profile --instance-profile-name $P --role-name $P; aws iam delete-instance-profile --instance-profile-name $P; fi
if tagged aws iam list-role-tags --role-name $P --query "Tags[?Key=='Project'].Value | [0]"; then
  # Detach whatever is attached: account automation may have added policies to the role meanwhile.
  for p in $(aws iam list-attached-role-policies --role-name $P --query 'AttachedPolicies[].PolicyArn' --output text); do aws iam detach-role-policy --role-name $P --policy-arn "$p"; done
  for p in $(aws iam list-role-policies --role-name $P --query 'PolicyNames[]' --output text); do aws iam delete-role-policy --role-name $P --policy-name "$p"; done
  o=$(aws iam delete-role --role-name $P 2>&1) || say "delete role: $o"; fi
none volumes aws ec2 describe-volumes --filters "$F" --query 'Volumes[].VolumeId'
none launch-templates aws ec2 describe-launch-templates --filters "$F" --query 'LaunchTemplates[].LaunchTemplateId'
none placement-groups aws ec2 describe-placement-groups --filters "$F" --query 'PlacementGroups[].GroupName'
none security-groups aws ec2 describe-security-groups --filters "$F" --query 'SecurityGroups[].GroupId'
none alarms aws cloudwatch describe-alarms --alarm-name-prefix "TargetTracking-$P" --query 'MetricAlarms[].AlarmName'      # Auto Scaling removes these with the group
[ -z "${BUCKET:-}" ] || gone bucket '404\|NoSuchBucket\|Not Found' aws s3api head-bucket --bucket "$BUCKET"
gone role NoSuchEntity aws iam get-role --role-name $P
gone instance-profile NoSuchEntity aws iam get-instance-profile --instance-profile-name $P
exit $fail
