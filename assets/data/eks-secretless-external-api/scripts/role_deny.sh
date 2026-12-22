# 3 x (deny 300 s, undo 300 s), two pods polling every 0.5 s with a new SDK session each time
for p in 1 2; do kubectl exec -n ep07 denyrep-$p -- sh -c 'cd /code; nohup python mintpoll.py 1860 > /tmp/poll.jsonl 2>&1 &'; done
sleep 30; : > results/4-role-deny-actions.jsonl
act(){ a=$(date +%s.%N); $AWS iam $2-role-policy --role-name ep07-jwt-pod-c-role --policy-name stop-jwt $3 $4; echo "{\"rep\":$1,\"act\":\"$2\",\"t0\":$a,\"t1\":$(date +%s.%N)}" >> results/4-role-deny-actions.jsonl; }
for r in 1 2 3; do act $r put --policy-document file://policies/deny-jwt-any.json; sleep 300; act $r delete; sleep 300; done
for p in 1 2; do kubectl exec -n ep07 denyrep-$p -- cat /tmp/poll.jsonl > results/4-role-deny-poll-$p.jsonl; done
