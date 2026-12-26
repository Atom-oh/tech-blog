#!/usr/bin/env bash
# Delete only what carries the lab's Project tag, then look each thing up until it is really gone. Safe to run again.
. "$(dirname "$0")/env.sh"; set +e; L=$OUT/teardown.txt; fail=0; F="Name=tag:Project,Values=$TAG"
say(){ echo "$(date -u +%FT%TZ) $*" | tee -a "$L"; }
gone(){ local l=$1 c=$2 o i; shift 2; for i in $(seq 60); do o=$("$@" 2>&1) || { grep -q "$c" <<<"$o" && { say "$l NOT_FOUND ($c)"; return; }; }; sleep 5; done; say "$l STILL PRESENT: ${o:0:200}"; fail=1; }
none(){ local l=$1 o i; shift; for i in $(seq 60); do o=$("$@" --output text 2>&1) && [ -z "$o" ] && { say "$l none"; return; }; sleep 5; done; say "$l REMAINING: ${o:0:200}"; fail=1; }
tagged(){ [ "$("$@" --output text 2>/dev/null)" = "$TAG" ]; }      # is this same-named thing really ours?
list(){ aws ec2 "$1" --filters "$F" --query "$2" --output text; }
live(){ aws ec2 describe-instances --filters "$F" Name=instance-state-name,Values=pending,running,shutting-down,stopping,stopped --query 'Reservations[].Instances[].InstanceId' "$@"; }
ids=$(live --output text); [ -z "$ids" ] || { say "terminate $(wc -w <<<"$ids") servers"; aws ec2 terminate-instances --instance-ids $ids >/dev/null; }
none "instances (not terminated)" live
for i in $(aws ec2 describe-images --owners self --filters "$F" --query 'Images[].ImageId' --output text); do aws ec2 deregister-image --image-id "$i" >/dev/null; done
for i in $(aws ec2 describe-snapshots --owner-ids self --filters "$F" --query 'Snapshots[].SnapshotId' --output text); do aws ec2 delete-snapshot --snapshot-id "$i"; done
for i in $(list describe-volumes 'Volumes[].VolumeId'); do aws ec2 delete-volume --volume-id "$i"; done      # root volumes go with their servers; this is the evidence copy
for i in $(list describe-security-groups 'SecurityGroups[].GroupId'); do aws ec2 delete-security-group --group-id "$i" >/dev/null; done
if tagged aws iam list-instance-profile-tags --instance-profile-name $P-ec2 --query "Tags[?Key=='Project'].Value | [0]"; then
  aws iam remove-role-from-instance-profile --instance-profile-name $P-ec2 --role-name $P-ec2; aws iam delete-instance-profile --instance-profile-name $P-ec2; fi
if tagged aws iam list-role-tags --role-name $P-ec2 --query "Tags[?Key=='Project'].Value | [0]"; then
  # Detach whatever is attached: account automation may have added policies to the role meanwhile.
  for p in $(aws iam list-attached-role-policies --role-name $P-ec2 --query 'AttachedPolicies[].PolicyArn' --output text); do aws iam detach-role-policy --role-name $P-ec2 --policy-arn "$p"; done
  for p in $(aws iam list-role-policies --role-name $P-ec2 --query 'PolicyNames[]' --output text); do aws iam delete-role-policy --role-name $P-ec2 --policy-name "$p"; done
  o=$(aws iam delete-role --role-name $P-ec2 2>&1) || say "delete role: $o"; fi
none images aws ec2 describe-images --owners self --filters "$F" --query 'Images[].ImageId'
none snapshots aws ec2 describe-snapshots --owner-ids self --filters "$F" --query 'Snapshots[].SnapshotId'
none volumes aws ec2 describe-volumes --filters "$F" --query 'Volumes[].VolumeId'
none network-interfaces aws ec2 describe-network-interfaces --filters "Name=group-name,Values=$P-server" --query 'NetworkInterfaces[].NetworkInterfaceId'
none security-groups aws ec2 describe-security-groups --filters "$F" --query 'SecurityGroups[].GroupId'
none launch-templates aws ec2 describe-launch-templates --filters "$F" --query 'LaunchTemplates[].LaunchTemplateId'      # this lab creates none
none log-groups aws logs describe-log-groups --log-group-name-pattern $P --query 'logGroups[].logGroupName'              # nor these
gone role NoSuchEntity aws iam get-role --role-name $P-ec2
gone instance-profile NoSuchEntity aws iam get-instance-profile --instance-profile-name $P-ec2
exit $fail
