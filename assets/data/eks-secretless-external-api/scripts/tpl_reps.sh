# rep 1 came from the first run (rep-1 Pod). A running Pod does not recover after the template is recreated, so every later rep uses a new Pod.
T=arn:aws:iam::$ACCT:workload-identity-template/ep07-rep
$AWS iam get-workload-identity-template --workload-identity-template-arn $T >/dev/null 2>&1 || bash setup.sh template rep; sleep 25
kubectl exec -n ep07 rep-1 -- sh -c 'cd /code; nohup python mintpoll.py 900 > /tmp/old.jsonl 2>&1 &'   # does the old session ever recover?
for r in 2 3 4 5; do
  sed -e "s|__NAME__|rep-$r|;s|__SA__|rep|;s|__AUD__|$AUD|" manifests/client.tmpl.yaml | kubectl apply -f - >/dev/null; kubectl wait --for=condition=Ready pod/rep-$r -n ep07 --timeout=90s >/dev/null
  kubectl exec -n ep07 rep-$r -- sh -c 'cd /code; python mintpoll.py 75' > out/tpl-$r.jsonl & sleep 12
  a=$(date +%s.%N); $AWS iam delete-workload-identity-template --workload-identity-template-arn $T >/dev/null; echo "{\"rep\":$r,\"act\":\"delete\",\"t0\":$a,\"t1\":$(date +%s.%N)}" >> out/tda2; wait
  bash setup.sh template rep >/dev/null; echo "{\"rep\":$r,\"act\":\"recreate\",\"t\":$(date +%s)}" >> out/tda3; sleep 30
done
# results/4-template-recreate-actions.jsonl = the "recreate" lines of out/tda1 (rep 1) and out/tda3 (reps 2-5), time field renamed to "done"
kubectl exec -n ep07 rep-1 -- cat /tmp/old.jsonl > results/4-template-recreated-old-pod.jsonl
