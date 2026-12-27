# BUCKET과 KUBECONFIG가 있어야 한다. 시험용 노드 역할에만 실행한다
# 글의 명령을 그대로 실행한다. 출력은 계정 ID와 ID를 가린다
B=$BUCKET; ROLE=re-28-node
mask() { sed -E 's/[0-9]{12}/111122223333/g; s/i-[0-9a-f]{8,}/i-EXAMPLE/g; s#re-28-[a-z-]*bucket[^/ ]*|re-28-[0-9a-z-]*/node#&#g'; }
kubectl run revoke-check -n lab --restart=Never --image=public.ecr.aws/aws-cli/aws-cli:2.35.11 --command -- sleep 900 >/dev/null
kubectl wait -n lab --for=condition=Ready pod/revoke-check --timeout=90s >/dev/null
look() { kubectl exec -n lab revoke-check -- aws s3api head-object --bucket $B --key node/fake.txt --query ContentLength 2>&1 | grep -v '^command term'; 
         kubectl exec -n lab revoke-check -- aws ecr get-authorization-token --region ap-northeast-2 --query 'length(authorizationData)' 2>&1 | grep -v '^command term'; }
echo "## before $(date -u +%FT%TZ)"; look | mask
echo "## put"
cutoff=$(date -u +%Y-%m-%dT%H:%M:%SZ)
aws iam put-role-policy --role-name $ROLE --policy-name RevokeOlderSessions \
  --policy-document '{"Version":"2012-10-17","Statement":[{"Effect":"Deny","Action":"*","Resource":"*",
    "Condition":{"DateLessThan":{"aws:TokenIssueTime":"'$cutoff'"}}}]}'
echo "exit $? cutoff $cutoff"; sleep 120
echo "## after 120s"; look | mask
echo "## delete"; aws iam delete-role-policy --role-name $ROLE --policy-name RevokeOlderSessions; echo "exit $?"
aws iam list-role-policies --role-name $ROLE --query PolicyNames --output text
kubectl delete pod -n lab revoke-check --wait=false >/dev/null
sleep 150
