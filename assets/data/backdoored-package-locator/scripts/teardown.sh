#!/usr/bin/env bash
# Delete only what carries the lab's Project tag, then look each thing up until it is really gone. Safe to run again.
. "$(dirname "$0")/env.sh"; set +e; L=$OUT/teardown.txt; fail=0; C=$P; F="Name=tag:Project,Values=$TAG"
say(){ echo "$(date -u +%FT%TZ) $*" | tee -a "$L"; }
gone(){ local l=$1 c=$2 o i; shift 2; for i in $(seq 120); do o=$("$@" 2>&1) || { grep -q "$c" <<<"$o" && { say "$l NOT_FOUND ($c)"; return; }; }; sleep 5; done; say "$l STILL PRESENT: ${o:0:200}"; fail=1; }
none(){ local l=$1 o i; shift; for i in $(seq 60); do o=$("$@" --output text 2>&1) && [ -z "$o" ] && { say "$l none"; return; }; sleep 5; done; say "$l REMAINING: ${o:0:200}"; fail=1; }
tagged(){ [ "$("$@" --output text 2>/dev/null)" = "$TAG" ]; }          # is this same-named thing really ours?
live(){ aws ec2 describe-instances --filters "$F" Name=instance-state-name,Values=pending,running,shutting-down,stopping,stopped --query 'Reservations[].Instances[].InstanceId' "$@"; }
if tagged aws eks describe-cluster --name $C --query cluster.tags.Project; then
  ngs=$(aws eks list-nodegroups --cluster-name $C --query 'nodegroups[]' --output text)
  for n in $ngs; do say "delete nodegroup $n: $(aws eks delete-nodegroup --cluster-name $C --nodegroup-name "$n" --query nodegroup.status --output text 2>&1)"; done
fi
ids=$(aws ec2 describe-instances --filters "$F" "Name=tag:Name,Values=$P-S*" Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text)
[ -z "$ids" ] || { say "terminate $(wc -w <<<"$ids") servers"; aws ec2 terminate-instances --instance-ids $ids >/dev/null; }
for r in $REPOS; do a=$(aws ecr describe-repositories --repository-names $P/$r --query 'repositories[0].repositoryArn' --output text 2>/dev/null) || continue
  tagged aws ecr list-tags-for-resource --resource-arn "$a" --query "tags[?Key=='Project'].Value | [0]" && aws ecr delete-repository --repository-name $P/$r --force >/dev/null; done
if tagged aws s3api get-bucket-tagging --bucket "$BUCKET" --query "TagSet[?Key=='Project'].Value | [0]"; then aws s3 rm --recursive --quiet "s3://$BUCKET"; aws s3api delete-bucket --bucket "$BUCKET"; fi
if [ -n "${KEY:-}" ] && tagged aws kms list-resource-tags --key-id "$KEY" --query "Tags[?TagKey=='Project'].TagValue | [0]"; then
  [ "$(aws kms describe-key --key-id "$KEY" --query KeyMetadata.KeyState --output text)" = PendingDeletion ] || aws kms schedule-key-deletion --key-id "$KEY" --pending-window-in-days 7 >/dev/null
  say "KMS key: $(aws kms describe-key --key-id "$KEY" --query 'KeyMetadata.[KeyState,DeletionDate]' --output text)"; fi
if tagged aws eks describe-cluster --name $C --query cluster.tags.Project; then
  for n in $ngs; do gone "nodegroup $n" ResourceNotFoundException aws eks describe-nodegroup --cluster-name $C --nodegroup-name "$n"; done
  # EKS answers ResourceInUseException for a short while after the last node group is gone, so ask again until it accepts.
  for i in $(seq 40); do o=$(aws eks delete-cluster --name $C --query cluster.status --output text 2>&1) && break; grep -q ResourceInUse <<<"$o" || break; sleep 15; done
  say "delete cluster: $(tr '\n' ' ' <<<"$o")"
fi
none "instances (not terminated)" live
gone cluster ResourceNotFoundException aws eks describe-cluster --name $C
tagged aws ec2 describe-launch-templates --launch-template-names $P-nodes --query "LaunchTemplates[0].Tags[?Key=='Project'].Value | [0]" && aws ec2 delete-launch-template --launch-template-name $P-nodes >/dev/null
i=$(aws ec2 describe-security-groups --filters "$F" "Name=group-name,Values=$P-server" --query 'SecurityGroups[0].GroupId' --output text); [[ $i == sg-* ]] && aws ec2 delete-security-group --group-id "$i" >/dev/null
if tagged aws iam list-instance-profile-tags --instance-profile-name $P-ec2 --query "Tags[?Key=='Project'].Value | [0]"; then
  aws iam remove-role-from-instance-profile --instance-profile-name $P-ec2 --role-name $P-ec2; aws iam delete-instance-profile --instance-profile-name $P-ec2; fi
for r in $P-cluster $P-node $P-ec2; do tagged aws iam list-role-tags --role-name $r --query "Tags[?Key=='Project'].Value | [0]" || continue
  # Detach whatever is attached: account automation may have added policies to the role meanwhile.
  for p in $(aws iam list-attached-role-policies --role-name $r --query 'AttachedPolicies[].PolicyArn' --output text); do aws iam detach-role-policy --role-name $r --policy-arn "$p"; done
  for p in $(aws iam list-role-policies --role-name $r --query 'PolicyNames[]' --output text); do aws iam delete-role-policy --role-name $r --policy-name "$p"; done
  o=$(aws iam delete-role --role-name $r 2>&1) || say "delete role $r: $o"; done
none volumes aws ec2 describe-volumes --filters "$F" --query 'Volumes[].VolumeId'
none snapshots aws ec2 describe-snapshots --owner-ids self --filters "$F" --query 'Snapshots[].SnapshotId'
none network-interfaces aws ec2 describe-network-interfaces --filters "$F" --query 'NetworkInterfaces[].NetworkInterfaceId'
none node-interfaces aws ec2 describe-network-interfaces --filters "Name=tag:cluster.k8s.amazonaws.com/name,Values=$C" --query 'NetworkInterfaces[].NetworkInterfaceId'
none cluster-interfaces aws ec2 describe-network-interfaces --filters "Name=description,Values=Amazon EKS $C" --query 'NetworkInterfaces[].NetworkInterfaceId'
none security-groups aws ec2 describe-security-groups --filters "$F" --query 'SecurityGroups[].GroupId'
none cluster-security-groups aws ec2 describe-security-groups --filters "Name=tag:aws:eks:cluster-name,Values=$C" --query 'SecurityGroups[].GroupId'
none repositories aws ecr describe-repositories --query "repositories[?starts_with(repositoryName,'$P/')].repositoryName"
none log-groups aws logs describe-log-groups --log-group-name-prefix "/aws/eks/$C/" --query 'logGroups[].logGroupName'
none ssm-associations aws ssm list-associations --query "Associations[?contains(to_string(@),'$P')].AssociationId"      # this lab creates none
gone bucket "Not Found" aws s3api head-bucket --bucket "$BUCKET"
gone launch-template InvalidLaunchTemplateName.NotFoundException aws ec2 describe-launch-templates --launch-template-names $P-nodes
for r in $P-cluster $P-node $P-ec2; do gone "role $r" NoSuchEntity aws iam get-role --role-name $r; done
gone instance-profile NoSuchEntity aws iam get-instance-profile --instance-profile-name $P-ec2
exit $fail
