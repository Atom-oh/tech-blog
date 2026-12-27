#!/usr/bin/env bash
# Delete only what carries the lab's Project tag, then look each thing up until it is really gone. Safe to run again.
. "$(dirname "$0")/env.sh"; set +e; L=$OUT/teardown.txt; fail=0; F="Name=tag:Project,Values=$TAG"
say(){ echo "$(date -u +%FT%TZ) $*" | tee -a "$L"; }
gone(){ local l=$1 c=$2 o i; shift 2; for i in $(seq 180); do o=$("$@" 2>&1) || { grep -q "$c" <<<"$o" && { say "$l NOT_FOUND ($c)"; return; }; }; sleep 5; done; say "$l STILL PRESENT: ${o:0:200}"; fail=1; }
# Up to 30 minutes: RDS removed an automated snapshot about 20 minutes after its cluster was gone.
none(){ local l=$1 o i; shift; for i in $(seq 360); do o=$("$@" --output text 2>&1) && [ -z "$o" ] && { say "$l none"; return; }; sleep 5; done; say "$l REMAINING: ${o:0:200}"; fail=1; }
tagged(){ [ "$("$@" --output text 2>/dev/null)" = "$TAG" ]; }          # is this same-named thing really ours?
rdstag(){ tagged aws rds list-tags-for-resource --resource-name "arn:aws:rds:$AWS_REGION:$EXPECTED_ACCOUNT:$1" --query "TagList[?Key=='Project'].Value | [0]"; }
for c in $CLUSTERS; do
  for i in 1 2; do rdstag db:$P-$c-$i && say "delete instance $P-$c-$i: $(aws rds delete-db-instance --db-instance-identifier $P-$c-$i --skip-final-snapshot --query DBInstance.DBInstanceStatus --output text 2>&1 | tail -1)"; done
  rdstag cluster:$P-$c && say "delete cluster $P-$c: $(aws rds delete-db-cluster --db-cluster-identifier $P-$c --skip-final-snapshot --delete-automated-backups --query DBCluster.Status --output text 2>&1 | tail -1)"; done
ids=$(aws ec2 describe-instances --filters "$F" Name=instance-state-name,Values=pending,running,stopping,stopped --query 'Reservations[].Instances[].InstanceId' --output text)
[ -z "$ids" ] || { say "terminate $(wc -w <<<"$ids") load servers"; aws ec2 terminate-instances --instance-ids $ids >/dev/null; }
if [ -n "${BUCKET:-}" ] && tagged aws s3api get-bucket-tagging --bucket "$BUCKET" --query "TagSet[?Key=='Project'].Value | [0]"; then aws s3 rm --recursive --quiet "s3://$BUCKET"; aws s3api delete-bucket --bucket "$BUCKET"; fi
none "load servers (not terminated)" aws ec2 describe-instances --filters "$F" Name=instance-state-name,Values=pending,running,shutting-down,stopping,stopped --query 'Reservations[].Instances[].InstanceId'
for c in $CLUSTERS; do for i in 1 2; do gone "DB instance $P-$c-$i" DBInstanceNotFound aws rds describe-db-instances --db-instance-identifier $P-$c-$i; done
  gone "DB cluster $P-$c" DBClusterNotFoundFault aws rds describe-db-clusters --db-cluster-identifier $P-$c; done
# The schedules go last: until the databases are gone they are the safety net.
tagged aws scheduler list-tags-for-resource --resource-arn "arn:aws:scheduler:$AWS_REGION:$EXPECTED_ACCOUNT:schedule-group/$P" --query "Tags[?Key=='Project'].Value | [0]" && aws scheduler delete-schedule-group --name $P
for c in $CLUSTERS; do rdstag cluster-pg:$P-$c && aws rds delete-db-cluster-parameter-group --db-cluster-parameter-group-name $P-$c
  for i in 1 2; do rdstag pg:$P-$c-$i && aws rds delete-db-parameter-group --db-parameter-group-name $P-$c-$i; done; done
rdstag subgrp:$P && aws rds delete-db-subnet-group --db-subnet-group-name $P
for n in db load; do i=$(aws ec2 describe-security-groups --filters "$F" "Name=group-name,Values=$P-$n" --query 'SecurityGroups[0].GroupId' --output text); [[ $i == sg-* ]] || continue
  [ $n = db ] && l=$(aws ec2 describe-security-groups --filters "$F" "Name=group-name,Values=$P-load" --query 'SecurityGroups[0].GroupId' --output text) && [[ $l == sg-* ]] && \
    aws ec2 revoke-security-group-egress --group-id "$l" --ip-permissions "IpProtocol=tcp,FromPort=5432,ToPort=5432,UserIdGroupPairs=[{GroupId=$i}]" >/dev/null   # break the mutual reference
  aws ec2 delete-security-group --group-id "$i" >/dev/null; done
if tagged aws iam list-instance-profile-tags --instance-profile-name $P-load --query "Tags[?Key=='Project'].Value | [0]"; then
  aws iam remove-role-from-instance-profile --instance-profile-name $P-load --role-name $P-load; aws iam delete-instance-profile --instance-profile-name $P-load; fi
for r in $P-load $P-reaper; do tagged aws iam list-role-tags --role-name $r --query "Tags[?Key=='Project'].Value | [0]" || continue
  # Detach whatever is attached: account automation may have added policies to the role meanwhile.
  for p in $(aws iam list-attached-role-policies --role-name $r --query 'AttachedPolicies[].PolicyArn' --output text); do aws iam detach-role-policy --role-name $r --policy-arn "$p"; done
  for p in $(aws iam list-role-policies --role-name $r --query 'PolicyNames[]' --output text); do aws iam delete-role-policy --role-name $r --policy-name "$p"; done
  o=$(aws iam delete-role --role-name $r 2>&1) || say "delete role $r: $o"; done
for c in $CLUSTERS; do
  gone "parameter group $P-$c" DBParameterGroupNotFound aws rds describe-db-cluster-parameter-groups --db-cluster-parameter-group-name $P-$c
  for i in 1 2; do gone "parameter group $P-$c-$i" DBParameterGroupNotFound aws rds describe-db-parameter-groups --db-parameter-group-name $P-$c-$i; done
  none "cluster snapshots $P-$c" aws rds describe-db-cluster-snapshots --db-cluster-identifier $P-$c --query 'DBClusterSnapshots[].DBClusterSnapshotIdentifier'
  none "automated backups $P-$c" aws rds describe-db-cluster-automated-backups --query "DBClusterAutomatedBackups[?DBClusterIdentifier=='$P-$c'].DBClusterIdentifier"
  none "log groups $P-$c" aws logs describe-log-groups --log-group-name-prefix "/aws/rds/cluster/$P-$c" --query 'logGroups[].logGroupName'; done
gone "subnet group" DBSubnetGroupNotFoundFault aws rds describe-db-subnet-groups --db-subnet-group-name $P
none "managed secrets" aws secretsmanager list-secrets --query "SecretList[?Tags[?starts_with(Value,'arn:aws:rds:$AWS_REGION:$EXPECTED_ACCOUNT:cluster:$P-')]].Name"
none "security groups" aws ec2 describe-security-groups --filters "$F" --query 'SecurityGroups[].GroupId'
none volumes aws ec2 describe-volumes --filters "$F" --query 'Volumes[].VolumeId'
[ -z "${BUCKET:-}" ] || gone bucket "Not Found" aws s3api head-bucket --bucket "$BUCKET"
gone "schedule group" ResourceNotFoundException aws scheduler get-schedule-group --name $P
for r in $P-load $P-reaper; do gone "role $r" NoSuchEntity aws iam get-role --role-name $r; done
gone "instance profile" NoSuchEntity aws iam get-instance-profile --instance-profile-name $P-load
exit $fail
