#!/usr/bin/env bash
# Delete only what carries the lab's Project tag (key pairs, role and instance profile included), then look each thing up until it is really gone.
set -uo pipefail; . "$(dirname "$0")/env.sh"; set +e; L=$OUT/teardown.txt; fail=0; F="Name=tag:Project,Values=$TAG"
say(){ echo "$(date -u +%FT%TZ) $*" | tee -a "$L"; }
gone(){ local l=$1 c=$2 o i; shift 2; for i in $(seq 40); do o=$("$@" 2>&1) || { grep -q "$c" <<<"$o" && { say "$l NOT_FOUND ($c)"; return; }; }; sleep 5; done; say "$l STILL PRESENT"; fail=1; }
none(){ local l=$1 o i; shift; for i in $(seq 40); do o=$("$@" --output text 2>&1) && [ -z "$o" ] && { say "$l none"; return; }; sleep 5; done; say "$l REMAINING: $o"; fail=1; }
live(){ aws ec2 describe-instances --filters "$F" Name=instance-state-name,Values=pending,running,shutting-down,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text; }
ids=$(live); [ -z "$ids" ] || { say "terminate $(wc -w <<<"$ids") instances"; aws ec2 terminate-instances --instance-ids $ids >/dev/null; }
for a in $(aws ec2 describe-images --owners self --filters "$F" --query 'Images[].ImageId' --output text); do aws ec2 deregister-image --image-id "$a" >/dev/null; done
for s in $(aws ec2 describe-snapshots --owner-ids self --filters "$F" --query 'Snapshots[].SnapshotId' --output text); do aws ec2 delete-snapshot --snapshot-id "$s" >/dev/null; done
for k in $(aws ec2 describe-key-pairs --filters "$F" --query 'KeyPairs[].KeyPairId' --output text); do aws ec2 delete-key-pair --key-pair-id "$k" >/dev/null; done
[ -z "$ids" ] || aws ec2 wait instance-terminated --instance-ids $ids
for g in $P-server $P-client; do i=$(aws ec2 describe-security-groups --filters "$F" "Name=group-name,Values=$g" --query 'SecurityGroups[0].GroupId' --output text); [[ $i == sg-* ]] && aws ec2 delete-security-group --group-id "$i" >/dev/null; done
# IAM names are fixed, so a same-named role that is not ours must survive: check the tag first.
ours(){ [ "$("$@" --query "Tags[?Key=='Project'].Value | [0]" --output text 2>/dev/null)" = "$TAG" ]; }
prof=0 role=0; ours aws iam list-instance-profile-tags --instance-profile-name $P-client && prof=1; ours aws iam list-role-tags --role-name $P-client && role=1
if [ $prof = 1 ]; then
aws iam remove-role-from-instance-profile --instance-profile-name $P-client --role-name $P-client 2>/dev/null
aws iam delete-instance-profile --instance-profile-name $P-client 2>/dev/null
fi
if [ $role = 1 ]; then
# Detach whatever is attached: account automation may have added policies to the role meanwhile.
for p in $(aws iam list-attached-role-policies --role-name $P-client --query 'AttachedPolicies[].PolicyArn' --output text 2>/dev/null); do aws iam detach-role-policy --role-name $P-client --policy-arn "$p"; done
o=$(aws iam delete-role --role-name $P-client 2>&1) || grep -q NoSuchEntity <<<"$o" || say "delete role: $o"
fi
none "instances (not terminated)" live
none volumes aws ec2 describe-volumes --filters "$F" --query 'Volumes[].VolumeId'
none network-interfaces aws ec2 describe-network-interfaces --filters "$F" --query 'NetworkInterfaces[].NetworkInterfaceId'
none images aws ec2 describe-images --owners self --filters "$F" --query 'Images[].ImageId'
none snapshots aws ec2 describe-snapshots --owner-ids self --filters "$F" --query 'Snapshots[].SnapshotId'
none security-groups aws ec2 describe-security-groups --filters "$F" --query 'SecurityGroups[].GroupId'
none key-pairs aws ec2 describe-key-pairs --filters "$F" --query 'KeyPairs[].KeyName'
gone role NoSuchEntity aws iam get-role --role-name $P-client
gone instance-profile NoSuchEntity aws iam get-instance-profile --instance-profile-name $P-client
exit $fail
