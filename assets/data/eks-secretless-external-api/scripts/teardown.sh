#!/usr/bin/env bash
# Delete everything setup.sh made, in dependency order, then poll until each lookup says not found.
# Usage: source env.sh; EXPECTED_ACCOUNT=... bash teardown.sh <assoc|cluster|wid|roles|verify>
set -u
[ "$ACCT" = "${EXPECTED_ACCOUNT:?set EXPECTED_ACCOUNT}" ] || { echo "wrong account"; exit 1; }
log(){ jq -nc --arg t "$(date -u +%FT%TZ)" --arg s "$1" --arg m "${2:0:500}" '{t:$t,step:$s,msg:$m}'; }
TPL="main role tpl assoc attest rep"; ROLES="pod-a pod-b pod-c node cluster"
step_assoc(){ for i in $($AWS eks list-pod-identity-associations --cluster-name $CLUSTER --query 'associations[].associationId' --output text); do
  log assoc-delete "$($AWS eks delete-pod-identity-association --cluster-name $CLUSTER --association-id $i --query association.serviceAccount --output text 2>&1)"; done; }
step_cluster(){
  log ng-delete "$($AWS eks delete-nodegroup --cluster-name $CLUSTER --nodegroup-name ep07-ng --query nodegroup.status --output text 2>&1)"
  $AWS eks wait nodegroup-deleted --cluster-name $CLUSTER --nodegroup-name ep07-ng; log ng-wait "rc=$?"
  log cluster-delete "$($AWS eks delete-cluster --name $CLUSTER --query cluster.status --output text 2>&1)"
  $AWS eks wait cluster-deleted --name $CLUSTER; log cluster-wait "rc=$?"
  log lt-delete "$($AWS ec2 delete-launch-template --launch-template-name ep07-jwt-nodes --query LaunchTemplate.LaunchTemplateName --output text 2>&1)"; }
step_wid(){
  for t in $TPL; do log template-delete "$t $($AWS iam delete-workload-identity-template --workload-identity-template-arn arn:aws:iam::$ACCT:workload-identity-template/ep07-$t 2>&1; echo rc=$?)"; done
  o=$($AWS iam delete-workload-identity-provider --workload-identity-provider-arn $PROV --output json 2>&1); log provider-delete "$o"; id=$(jq -r '.DeletionTaskId // empty' <<<"$o")
  for i in $(seq 60); do s=$($AWS iam get-workload-identity-provider-deletion-status --deletion-task-id "$id" --query Status --output text 2>&1); case $s in SUCCEEDED|FAILED) break;; esac; sleep 5; done; log provider-deletion "$s"; }
step_roles(){ for r in $ROLES; do r=ep07-jwt-$r-role
  for p in $($AWS iam list-attached-role-policies --role-name $r --query 'AttachedPolicies[].PolicyArn' --output text); do $AWS iam detach-role-policy --role-name $r --policy-arn $p; done
  for p in $($AWS iam list-role-policies --role-name $r --query PolicyNames --output text); do $AWS iam delete-role-policy --role-name $r --policy-name $p; done
  for p in $($AWS iam list-instance-profiles-for-role --role-name $r --query 'InstanceProfiles[].InstanceProfileName' --output text); do $AWS iam remove-role-from-instance-profile --instance-profile-name $p --role-name $r; done
  log role-delete "$r $($AWS iam delete-role --role-name $r 2>&1; echo rc=$?)"; done; }
step_verify(){
  gone(){ o=$("$@" 2>&1); grep -qE 'NotFound|NoSuchEntity|does not exist' <<<"$o" && echo NOT_FOUND || echo "PRESENT ${o:0:200}"; }
  none(){ o=$("$@" --output text 2>&1); [ -z "$o" ] || [ "$o" = None ] && echo NONE || echo "PRESENT ${o:0:200}"; }
  log cluster "$(gone $AWS eks describe-cluster --name $CLUSTER)"; log launch-template "$(gone $AWS ec2 describe-launch-templates --launch-template-names ep07-jwt-nodes)"
  log provider "$(gone $AWS iam get-workload-identity-provider --workload-identity-provider-arn $PROV)"
  for t in $TPL; do log "template ep07-$t" "$(gone $AWS iam get-workload-identity-template --workload-identity-template-arn arn:aws:iam::$ACCT:workload-identity-template/ep07-$t)"; done
  for r in $ROLES; do log "role ep07-jwt-$r-role" "$(gone $AWS iam get-role --role-name ep07-jwt-$r-role)"; done
  log instances "$(none $AWS ec2 describe-instances --filters Name=tag:eks:cluster-name,Values=$CLUSTER Name=instance-state-name,Values=pending,running,stopping,stopped,shutting-down --query 'Reservations[].Instances[].InstanceId')"
  log volumes "$(none $AWS ec2 describe-volumes --filters Name=tag:Project,Values=$PROJECT --query 'Volumes[].VolumeId')"
  log enis "$(none $AWS ec2 describe-network-interfaces --filters "Name=description,Values=*$CLUSTER*" --query 'NetworkInterfaces[].NetworkInterfaceId')"
  log security-groups "$(none $AWS ec2 describe-security-groups --filters Name=tag:aws:eks:cluster-name,Values=$CLUSTER --query 'SecurityGroups[].GroupId')"
  log log-groups "$(none $AWS logs describe-log-groups --log-group-name-prefix /aws/eks/$CLUSTER --query 'logGroups[].logGroupName')"
  log ssm-sessions "$(none $AWS ssm describe-sessions --state Active --query "Sessions[?contains('${NODES:?ids of the two deleted nodes}', Target)].SessionId")"; }
"step_$1"
