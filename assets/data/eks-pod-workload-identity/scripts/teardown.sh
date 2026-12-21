#!/usr/bin/env bash
# Tear down everything this measurement created, in dependency order.
# Each step logs a JSON line; the final section polls until every resource is not found.
# Usage: source env.sh; CA_ARN=... bash teardown.sh <step>
set -u
log(){ printf '{"t":"%s","step":"%s","msg":%s}\n' "$(date -u +%FT%TZ)" "$1" "$(printf '%s' "$2" | python3 -c 'import json,sys;print(json.dumps(sys.stdin.read()[:600]))')"; }
PROV_ARN=arn:aws:iam::$ACCT:workload-identity-provider/ep06-wid
CA_ID=${CA_ARN##*/}

step_k8s(){
  # bucket policy first so nothing keeps the Deny around; then associations
  log bucket-policy "$($AWS s3api delete-bucket-policy --bucket $BUCKET 2>&1)"
  for id in $($AWS eks list-pod-identity-associations --cluster-name $CLUSTER --query 'associations[].associationId' --output text); do
    log assoc-delete "$id $($AWS eks delete-pod-identity-association --cluster-name $CLUSTER --association-id $id --query association.associationId --output text 2>&1)"
  done
}

step_cluster(){
  log ng-delete "$($AWS eks delete-nodegroup --cluster-name $CLUSTER --nodegroup-name ep06-ng --query nodegroup.status --output text 2>&1)"
  $AWS eks wait nodegroup-deleted --cluster-name $CLUSTER --nodegroup-name ep06-ng; log ng-wait "rc=$?"
  log cluster-delete "$($AWS eks delete-cluster --name $CLUSTER --query cluster.status --output text 2>&1)"
  $AWS eks wait cluster-deleted --name $CLUSTER; log cluster-wait "rc=$?"
  log lt-delete "$($AWS ec2 delete-launch-template --launch-template-name ep06-wid-nodes --query LaunchTemplate.LaunchTemplateId --output text 2>&1)"
}

step_trail(){
  log trail-delete "$($AWS cloudtrail delete-trail --name ep06-wid-trail 2>&1)"
  for b in $BUCKET $TRAIL_BUCKET; do
    log bucket-empty "$b $($AWS s3 rm s3://$b --recursive --quiet 2>&1; echo rc=$?)"
    log bucket-delete "$b $($AWS s3api delete-bucket --bucket $b 2>&1; echo rc=$?)"
  done
}

step_signer(){
  log signer-disable "$($AWS iam disable-workload-identity-provider-outbound-signer --workload-identity-provider-arn $PROV_ARN --signer-type X509 2>&1)"
  for i in $(seq 1 120); do
    st=$($AWS iam list-workload-identity-provider-outbound-signers --workload-identity-provider-arn $PROV_ARN --output json | jq -r '.OutboundSigners[]|select(.SignerType=="X509")|.Status')
    # after disable the X.509 signer reports VALIDATING (trust bundle stays published until DiscoveryExpirationTime);
    # both VALIDATING and INACTIVE entries can be deleted
    case "$st" in INACTIVE|VALIDATING) break;; esac; sleep 10
  done
  log signer-status "$st after $((i*10))s"
  log signer-delete "$($AWS iam delete-workload-identity-provider-outbound-signer --workload-identity-provider-arn $PROV_ARN --outbound-signer "X509={CertificateAuthorityId=$CA_ID,AccountId=$ACCT}" 2>&1)"
  log ca-associations "$($AWS acm-pca list-certificate-authority-associations --region us-east-1 --certificate-authority-arn $CA_ARN --output json 2>&1)"
}

step_iam_wid(){
  for t in ep06-eks-sa ep06-eks-pod; do
    log template-delete "$t $($AWS iam delete-workload-identity-template --workload-identity-template-arn arn:aws:iam::$ACCT:workload-identity-template/$t 2>&1; echo rc=$?)"
  done
  out=$($AWS iam delete-workload-identity-provider --workload-identity-provider-arn $PROV_ARN --output json 2>&1); log provider-delete "$out"
  tid=$(printf '%s' "$out" | jq -r '.DeletionTaskId // empty')
  for i in $(seq 1 60); do
    st=$($AWS iam get-workload-identity-provider-deletion-status --deletion-task-id "$tid" --output json 2>&1); s=$(printf '%s' "$st" | jq -r '.Status // empty' 2>/dev/null)
    case "$s" in SUCCEEDED|FAILED) break;; esac; sleep 10
  done
  log provider-deletion-status "$st"
}

step_ca(){
  RCA=${CA_ARN/us-east-1/ap-northeast-2}
  log replica-disable "$($AWS acm-pca update-certificate-authority --region ap-northeast-2 --certificate-authority-arn $RCA --status DISABLED 2>&1; echo rc=$?)"
  log replica-delete "$($AWS acm-pca delete-certificate-authority --region ap-northeast-2 --certificate-authority-arn $RCA 2>&1; echo rc=$?)"
  for i in $(seq 1 60); do
    r=$($AWS acm-pca list-certificate-authority-replicas --region us-east-1 --certificate-authority-arn $CA_ARN --output json 2>&1)
    n=$(printf '%s' "$r" | jq '[.Replicas[]? | select(.Status!="DELETED" and .Status!="FAILED")] | length' 2>/dev/null)
    [ "$n" = 0 ] && break; sleep 10
  done
  log replicas "$r"
  log primary-disable "$($AWS acm-pca update-certificate-authority --region us-east-1 --certificate-authority-arn $CA_ARN --status DISABLED 2>&1; echo rc=$?)"
  log primary-delete "$($AWS acm-pca delete-certificate-authority --region us-east-1 --certificate-authority-arn $CA_ARN --permanent-deletion-time-in-days 7 2>&1; echo rc=$?)"
  log primary-describe "$($AWS acm-pca describe-certificate-authority --region us-east-1 --certificate-authority-arn $CA_ARN --query 'CertificateAuthority.[Status,RestorableUntil]' --output text 2>&1)"
}

step_roles(){
  for r in ep06-wid-pod-role ep06-wid-node-role ep06-wid-cluster-role; do
    for p in $($AWS iam list-attached-role-policies --role-name $r --query 'AttachedPolicies[].PolicyArn' --output text); do
      $AWS iam detach-role-policy --role-name $r --policy-arn $p; log detach "$r $p rc=$?"
    done
    for p in $($AWS iam list-role-policies --role-name $r --query 'PolicyNames[]' --output text); do
      $AWS iam delete-role-policy --role-name $r --policy-name $p; log inline-delete "$r $p rc=$?"
    done
    for ip in $($AWS iam list-instance-profiles-for-role --role-name $r --query 'InstanceProfiles[].InstanceProfileName' --output text); do
      $AWS iam remove-role-from-instance-profile --instance-profile-name $ip --role-name $r; log ip-remove "$r $ip rc=$?"
    done
    log role-delete "$r $($AWS iam delete-role --role-name $r 2>&1; echo rc=$?)"
  done
}

step_verify(){
  chk(){ out=$("$@" 2>&1); printf '%s' "$out" | grep -q -E 'NotFound|Not Found|\(404\)|NoSuchEntity|NoSuchBucket|does not exist|not found|ResourceNotFound|InvalidLaunchTemplateName' && echo NOT_FOUND || echo "PRESENT: ${out:0:200}"; }
  log v-cluster "$(chk $AWS eks describe-cluster --name $CLUSTER)"
  log v-lt "$(chk $AWS ec2 describe-launch-templates --launch-template-names ep06-wid-nodes)"
  log v-trail "$(chk $AWS cloudtrail get-trail --name ep06-wid-trail)"
  log v-bucket-data "$(chk $AWS s3api head-bucket --bucket $BUCKET)"
  log v-bucket-trail "$(chk $AWS s3api head-bucket --bucket $TRAIL_BUCKET)"
  log v-provider "$(chk $AWS iam get-workload-identity-provider --workload-identity-provider-arn $PROV_ARN)"
  for t in ep06-eks-sa ep06-eks-pod; do log v-template "$t $(chk $AWS iam get-workload-identity-template --workload-identity-template-arn arn:aws:iam::$ACCT:workload-identity-template/$t)"; done
  for r in ep06-wid-pod-role ep06-wid-node-role ep06-wid-cluster-role; do log v-role "$r $(chk $AWS iam get-role --role-name $r)"; done
  log v-replica "$($AWS acm-pca describe-certificate-authority --region ap-northeast-2 --certificate-authority-arn ${CA_ARN/us-east-1/ap-northeast-2} --query CertificateAuthority.Status --output text 2>&1)"
  log v-primary "$($AWS acm-pca describe-certificate-authority --region us-east-1 --certificate-authority-arn $CA_ARN --query 'CertificateAuthority.[Status,RestorableUntil]' --output text 2>&1)"
  log v-eni "$($AWS ec2 describe-network-interfaces --filters Name=description,Values='*ep06-wid*' --query 'NetworkInterfaces[].NetworkInterfaceId' --output text 2>&1)"
  log v-ebs "$($AWS ec2 describe-volumes --filters Name=tag:eks:cluster-name,Values=$CLUSTER --query 'Volumes[].VolumeId' --output text 2>&1)"
  log v-instances "$($AWS ec2 describe-instances --filters Name=tag:eks:cluster-name,Values=$CLUSTER Name=instance-state-name,Values=pending,running,stopping,stopped,shutting-down --query 'Reservations[].Instances[].InstanceId' --output text 2>&1)"
  log v-sg "$($AWS ec2 describe-security-groups --filters Name=tag:aws:eks:cluster-name,Values=$CLUSTER --query 'SecurityGroups[].GroupId' --output text 2>&1)"
  log v-loggroup "$($AWS logs describe-log-groups --log-group-name-prefix /aws/eks/$CLUSTER --query 'logGroups[].logGroupName' --output text 2>&1)"
}

"step_$1"
