#!/usr/bin/env bash
# Run the lab images as Pods, then move two tags so that running Pods and tags no longer agree. Needs eks-tunnel.sh running.
. "$(dirname "$0")/env.sh"; export KUBECONFIG=$WORKDIR/kubeconfig
nodes=($(kubectl get nodes -o jsonpath='{.items[*].metadata.name}')); [ ${#nodes[@]} = 2 ] || { echo "need two nodes" >&2; exit 1; }
kubectl create namespace pkgfind --dry-run=client -o yaml | kubectl apply -f -
pod(){ # pod <name> <repo:tag> <node index>    Host network: no Pod IP is used and nothing listens.
  kubectl apply -f - <<Y
apiVersion: v1
kind: Pod
metadata: {name: $1, namespace: pkgfind}
spec:
  nodeName: ${nodes[$3]}
  hostNetwork: true
  automountServiceAccountToken: false
  terminationGracePeriodSeconds: 1
  containers:
  - name: app
    image: $REG/$P/$2
    imagePullPolicy: IfNotPresent
    command: [sleep, "86400"]
    securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
    resources: {requests: {cpu: 5m, memory: 8Mi}, limits: {memory: 32Mi}}
Y
}
ready(){ kubectl -n pkgfind wait --for=condition=Ready pod "$@" --timeout=120s; }
pod i1 i1:1.0 0; pod i2 i2:1.0 0; pod i3 i3:1.0 0; pod i4 i4:1.0 0; pod i5 i5:1.0 1; pod i10 i10:1.0 1; pod i11 i11:1.0 1; pod i13 i13:1.0 1
pod i6 moved:stable 1; pod i8 sametag:1.0 0; ready --all
"$HERE/2-images.sh" I7; "$HERE/2-images.sh" I9      # both tags now point at different, clean images
pod i9 sametag:1.0 1; ready i9                       # same tag as i8, pulled later on the other node
kubectl -n pkgfind get pods -o json | python3 -c 'import json,sys
for p in json.load(sys.stdin)["items"]: s=p["status"]["containerStatuses"][0]; print(p["metadata"]["name"], s["image"], s["imageID"], sep="\t")' | tee "$OUT/pods.tsv"
