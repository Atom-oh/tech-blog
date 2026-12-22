# 5 key rotations: the Secret and the API change together; then the Secret is deleted
for p in 2 3; do kubectl exec -n ep07 bench-$p -- sh -c 'cd /tmp/c; python keypoll.py 760' > results/5-key-bench-$p.jsonl & done
sleep 8; : > results/5-key-actions.jsonl; D=$(mktemp -d -p "$TMPDIR")
for r in 1 2 3 4 5; do
  printf 'ep07key_%s' "$(openssl rand -hex 24)" > $D/k; h=$(sha256sum < $D/k | cut -d' ' -f1); a=$(date +%s.%N)
  kubectl create secret generic partner-api-key -n ep07 --from-file=api-key=$D/k --dry-run=client -o yaml | kubectl replace -f - >/dev/null; b=$(date +%s.%N)
  t=$(bash admin.sh "{\"key_sha256\":[\"$h\"]}" | jq .t); echo "{\"rep\":$r,\"act\":\"rotate\",\"secret_replaced\":$b,\"api_switched\":$t,\"key_id\":\"${h:0:8}\"}" >> results/5-key-actions.jsonl
  sleep $((105 + r * 7)); done
kubectl delete secret partner-api-key -n ep07 >/dev/null; echo "{\"act\":\"secret_deleted\",\"t\":$(date +%s.%N)}" >> results/5-key-actions.jsonl
rm -rf $D; wait
