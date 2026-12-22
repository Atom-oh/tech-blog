g=$1; id=$(awk -v s=$g '$1==s{print $2}' out/associations.txt)
kubectl exec -n ep07 $g-1 -- sh -c 'rm -f /tmp/held-ok; touch /tmp/rehold; until [ -e /tmp/held-ok ]; do sleep .2; done'
a=$(date +%s.%N); T=arn:aws:iam::$ACCT:workload-identity-template/ep07-$g
case $g in
 tpl) $AWS iam delete-workload-identity-template --workload-identity-template-arn $T;;
 assoc) $AWS eks update-pod-identity-association --cluster-name $CLUSTER --association-id $id --workload-identity-config "{\"enabled\":false,\"templateArn\":\"$T\",\"providerArn\":\"$PROV\"}" >/dev/null;;
 attest) sed "s/__ACCT__/$ACCT/g; s/ep07-jwt\"/no-such-cluster\"/" policies/attest.tmpl.json > out/attest-deny.json; $AWS iam put-workload-identity-template-attestation-policy --workload-identity-template-arn $T --attestation-policy file://out/attest-deny.json >/dev/null;;
 role) $AWS iam put-role-policy --role-name ep07-jwt-pod-b-role --policy-name stop-jwt --policy-document file://policies/deny-jwt.json;;
esac; echo "{\"group\":\"$g\",\"rc\":$?,\"t0\":$a,\"t1\":$(date +%s.%N)}" >> results/4-long-actions.jsonl
