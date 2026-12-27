#!/usr/bin/env bash
# Delete only what 1-setup.sh and the checks made, then ask AWS again whether it is gone.
. "$(dirname "$0")/env.sh"
if aws iam get-role --role-name $ROLE >/dev/null 2>&1; then
  [ "$(aws iam list-role-tags --role-name $ROLE --query "Tags[?Key=='Project'].Value" --output text)" = $TAG ] || { echo "$ROLE is not ours" >&2; exit 1; }
  for p in $(aws iam list-attached-role-policies --role-name $ROLE --query 'AttachedPolicies[].PolicyArn' --output text); do aws iam detach-role-policy --role-name $ROLE --policy-arn "$p"; done
  aws iam delete-role --role-name $ROLE
fi
if [ ! -e "$WORKDIR/slr-existed" ] && aws iam get-role --role-name $SLR >/dev/null 2>&1; then
  id=$(aws iam delete-service-linked-role --role-name $SLR --query DeletionTaskId --output text)
  until s=$(aws iam get-service-linked-role-deletion-status --deletion-task-id "$id" --query Status --output text); [[ $s == SUCCEEDED || $s == FAILED ]]; do sleep 3; done; echo "service-linked role: $s"
fi
docker image rm $IMAGE >/dev/null 2>&1 || true
gone(){ local e; if e=$(aws iam get-role --role-name "$1" 2>&1 >/dev/null); then echo "$1 is still there"; return 1; elif [[ $e == *NoSuchEntity* ]]; then echo "$1 is gone"; else echo "$1: could not check: $e"; return 1; fi; }
r=0; gone $ROLE || r=1; [ -e "$WORKDIR/slr-existed" ] || gone $SLR || r=1; exit $r
