#!/usr/bin/env bash
# eks-2-run.sh <round>   One fresh node group (2 nodes, AMI before the fix), then E: new container image only, then D: update the node group.
# Needs eks-tunnel.sh running in another terminal.
. "$(dirname "$0")/env.sh"; network; export KUBECONFIG=$WORKDIR/kubeconfig; R=$1; NG=$P-app-$R; O=$OUT/eks-$R; mkdir -p "$O"
ev(){ echo "{\"t\": $(date +%s.%N), \"event\": \"$1\"}" | tee -a "$O/events.jsonl"; }
N8="$WORKDIR/node.sh"; { echo "echo $(base64 -w0 < "$HERE/kernel-check.py") | base64 -d > /opt/kernel-check.py"; cat "$HERE/host/node.sh"; } > "$N8"
nodes(){ kubectl get nodes -l role=app -o custom-columns=NAME:.metadata.name,KERNEL:.status.nodeInfo.kernelVersion,OS:.status.nodeInfo.osImage,AMI:'.metadata.labels.eks\.amazonaws\.com/nodegroup-image'; }
judge(){ local i; for i in $(kubectl get nodes -l role=app -o jsonpath='{range .items[*]}{.spec.providerID}{"\n"}{end}' | sed 's#.*/##'); do on "$i" "$N8" $CVE > "$O/node-$1-$i.txt" & done; wait; }
state(){ { date -u +%FT%TZ; nodes; echo; kubectl get pods -l 'app in (web,single)' -o custom-columns=POD:.metadata.name,NODE:.spec.nodeName,IMAGE:.spec.containers[0].image,READY:.status.containerStatuses[0].ready
  for p in $(kubectl get pods -l 'app in (web,single)' --field-selector status.phase=Running -o name); do echo "$p: $(kubectl exec "$p" -- sh -c 'uname -r; cat /proc/sys/kernel/random/boot_id; python3 -V' | tr '\n' ' ')"; done; } > "$O/state-$1.txt"; }
ev nodegroup_create
aws eks create-nodegroup --cluster-name $P --nodegroup-name "$NG" --node-role "arn:aws:iam::$EXPECTED_ACCOUNT:role/$P-node" --subnets "${SUBNETS[1]}" \
  --ami-type AL2023_ARM_64_STANDARD --release-version $NG_OLD --instance-types t4g.small --scaling-config minSize=2,maxSize=2,desiredSize=2 \
  --update-config maxUnavailable=1 --labels role=app --launch-template name=$P-nodes --tags Project=$TAG --query nodegroup.status --output text
aws eks wait nodegroup-active --cluster-name $P --nodegroup-name "$NG"; ev nodegroup_active
kubectl create configmap scripts --from-file="$HERE/pod" --dry-run=client -o yaml | kubectl apply -f -; kubectl delete pod load --ignore-not-found --now
kubectl apply -f "$HERE/../manifests/apps.yaml"; for d in web single; do kubectl rollout status deploy/$d --timeout=180s; done; state before; judge before
ev image_update   # E: only the container image changes
kubectl set image deploy/web app=public.ecr.aws/docker/library/python:3.14-alpine; kubectl set image deploy/single app=public.ecr.aws/docker/library/python:3.14-alpine
kubectl rollout status deploy/web --timeout=180s; kubectl rollout status deploy/single --timeout=180s; ev image_updated; sleep 8; state after-image; judge after-image
pod=$(kubectl get pods -l app=web -o name | head -1); { echo "# kernel-check.py inside an application container"; kubectl exec -i "$pod" -- python3 - $CVE < "$HERE/kernel-check.py"; echo "exit=$?"; } > "$O/check-in-container.txt" 2>&1 || true
kubectl apply -f "$HERE/../manifests/load.yaml"; kubectl wait --for=condition=Ready pod/load --timeout=90s; sleep 15
echo "free IPs during: $(free_ips "${SUBNETS[1]}")" >> "$OUT/eks-free-ips.txt"
ev nodegroup_update   # D: replace the nodes
up=$(aws eks update-nodegroup-version --cluster-name $P --nodegroup-name "$NG" --release-version $NG_NEW --query update.id --output text)
"$HERE/eks-watch.py" $P "$NG" "$up" "$O/watch.jsonl"; ev nodegroup_updated; sleep 10
echo "free IPs after: $(free_ips "${SUBNETS[1]}")" >> "$OUT/eks-free-ips.txt"
kubectl exec load -- touch /tmp/stop; until kubectl exec load -- test -f /tmp/load.jsonl.done; do sleep 1; done; kubectl exec load -- cat /tmp/load.jsonl > "$O/load.jsonl"
state after-nodes; judge after-nodes
kubectl delete pod load --now; kubectl delete -f "$HERE/../manifests/apps.yaml" --wait=false
aws eks delete-nodegroup --cluster-name $P --nodegroup-name "$NG" --query nodegroup.status --output text; aws eks wait nodegroup-deleted --cluster-name $P --nodegroup-name "$NG"; ev nodegroup_deleted
