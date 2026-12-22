#!/usr/bin/env bash
# Delete everything eks-up.sh created, then poll until each lookup is a genuine not-found.
# Usage: EXPECTED_ACCOUNT=<id> OUT=<file> teardown.sh
set -uo pipefail
export AWS_REGION=${AWS_REGION:-ap-northeast-2} AWS_PAGER=
C=${CLUSTER:-cmstale-lab}; TAG=${TAG:-tech-blog-configmap-stale-value}; OUT=${OUT:-/dev/stdout}
[ -n "${EXPECTED_ACCOUNT:-}" ] || { echo "EXPECTED_ACCOUNT is required" >&2; exit 1; }
acct=$(aws sts get-caller-identity --query Account --output text) || { echo "identity lookup failed" >&2; exit 1; }
[ "$acct" = "$EXPECTED_ACCOUNT" ] || { echo "wrong account" >&2; exit 1; }
say(){ echo "$(date -u +%FT%TZ) $*" | tee -a "$OUT"; }
gone(){ # label, expected error code, command...
  local l=$1 code=$2 o; shift 2
  for _ in $(seq 90); do o=$("$@" 2>&1) || { grep -q "$code" <<<"$o" && { say "$l NOT_FOUND ($code)"; return; }; }; sleep 10; done
  say "$l STILL PRESENT: ${o:0:200}"; fail=1; }
empty(){ local l=$1 o; shift
  for _ in $(seq 30); do o=$("$@" --output text 2>&1) && [ -z "$o" ] && { say "$l none"; return; }; sleep 10; done
  say "$l REMAINING: $o"; fail=1; }
fail=0
say "delete nodegroup: $(aws eks delete-nodegroup --cluster-name "$C" --nodegroup-name "$C-ng" --query nodegroup.status --output text 2>&1)"
gone nodegroup ResourceNotFoundException aws eks describe-nodegroup --cluster-name "$C" --nodegroup-name "$C-ng"
say "delete cluster: $(aws eks delete-cluster --name "$C" --query cluster.status --output text 2>&1)"
gone cluster ResourceNotFoundException aws eks describe-cluster --name "$C"
say "delete launch template: $(aws ec2 delete-launch-template --launch-template-name "$C-nodes" --query LaunchTemplate.LaunchTemplateName --output text 2>&1)"
gone launch-template InvalidLaunchTemplateName.NotFoundException aws ec2 describe-launch-templates --launch-template-names "$C-nodes"
for r in "$C-cluster" "$C-node"; do
  for p in $(aws iam list-attached-role-policies --role-name "$r" --query 'AttachedPolicies[].PolicyArn' --output text); do aws iam detach-role-policy --role-name "$r" --policy-arn "$p"; done
  for p in $(aws iam list-role-policies --role-name "$r" --query 'PolicyNames[]' --output text); do aws iam delete-role-policy --role-name "$r" --policy-name "$p"; done
  for p in $(aws iam list-instance-profiles-for-role --role-name "$r" --query 'InstanceProfiles[].InstanceProfileName' --output text); do say "instance profile still attached: $p"; done
  aws iam delete-role --role-name "$r" 2>&1; gone "role $r" NoSuchEntity aws iam get-role --role-name "$r"
done
empty instances aws ec2 describe-instances --filters "Name=tag:Project,Values=$TAG" Name=instance-state-name,Values=pending,running,shutting-down,stopping,stopped --query 'Reservations[].Instances[].InstanceId'
empty volumes aws ec2 describe-volumes --filters "Name=tag:Project,Values=$TAG" --query 'Volumes[].VolumeId'
empty security-groups aws ec2 describe-security-groups --filters "Name=tag:aws:eks:cluster-name,Values=$C" --query 'SecurityGroups[].GroupId'
empty cluster-enis aws ec2 describe-network-interfaces --filters "Name=description,Values=Amazon EKS $C" --query 'NetworkInterfaces[].NetworkInterfaceId'
empty node-enis aws ec2 describe-network-interfaces --filters "Name=tag:cluster.k8s.amazonaws.com/name,Values=$C" --query 'NetworkInterfaces[].NetworkInterfaceId'
empty log-groups aws logs describe-log-groups --log-group-name-prefix "/aws/eks/$C/" --query 'logGroups[].logGroupName'
exit $fail
