#!/usr/bin/env bash
# Runs the same measurements on whatever cluster KUBECONFIG points at.
# Usage: KUBECONFIG=... OUT=<dir> run.sh <setup|nodeinfo|snapshot|latency|annotate|restart|load>...
set -euo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd); NS=${NS:-cmstale}; : "${OUT:?}"; mkdir -p "$OUT"
N=${N:-30}; GAP_MIN=${GAP_MIN:-5}; GAP_MAX=${GAP_MAX:-95}; SEED=${SEED:-1}; RPS=${RPS:-200}; REPS=${REPS:-5}
k(){ kubectl -n "$NS" "$@"; }
reader(){ sed -e "s/__NAME__/$1/g" -e "s/__CM__/$2/g" "$HERE/manifests/readers.tmpl.yaml" | k apply -f - >/dev/null; k wait --for=condition=Ready "pod/$1" --timeout=180s >/dev/null; sleep 3; }
# Start a driver detached inside the Pod and poll for its .done file, so a dropped connection cannot end a run.
bg(){ local pod=$1 c=$2 out=$3; shift 3
  k exec "$pod" -c "$c" -- sh -c "rm -f $out $out.done; nohup python3 $* $out >$out.log 2>&1 &"
  until k exec "$pod" -c "$c" -- sh -c "[ -e $out.done ]" 2>/dev/null; do sleep 5; done; }
fetch(){ k exec "$1" -c "$2" -- cat "$3" > "$OUT/$4"; }

setup(){
  kubectl create namespace "$NS" --dry-run=client -o yaml | kubectl apply -f - >/dev/null
  k create configmap scripts --from-file="$HERE/scripts/pod" --dry-run=client -o yaml | k apply -f - >/dev/null
  k apply -f "$HERE/manifests/base.yaml" >/dev/null; k wait --for=condition=Ready pod/load --timeout=180s
  reader readers readers-config; }
nodeinfo(){
  kubectl version -o json > "$OUT/version.json"
  kubectl get nodes -o json | jq '[.items[]|{name:.metadata.name}+(.status.nodeInfo|{kubeletVersion,kernelVersion,osImage,containerRuntimeVersion,architecture})]' > "$OUT/nodes.json"
  for n in $(kubectl get nodes -o name | cut -d/ -f2); do kubectl get --raw "/api/v1/nodes/$n/proxy/configz" | jq --arg n "$n" '{node:$n}+(.kubeletconfig|{syncFrequency,configMapAndSecretChangeDetectionStrategy,nodeStatusUpdateFrequency})'; done > "$OUT/kubelet-configz.json"
  kubectl -n kube-system get cm -o yaml 2>/dev/null | grep -m1 -E '^\s+mode:' > "$OUT/kube-proxy-mode.txt" || true
  k get pods -o wide --no-headers | awk '{print $1,$7}' > "$OUT/placement.txt"; }
snapshot(){ bg readers driver /shared/snapshot.jsonl /scripts/driver.py snapshot; fetch readers driver /shared/snapshot.jsonl snapshot.jsonl; }
latency(){ bg readers driver /shared/latency.jsonl /scripts/driver.py latency "$N" "$GAP_MIN" "$GAP_MAX" "$SEED"
  fetch readers driver /shared/latency.jsonl latency.jsonl; fetch readers driver /shared/app.jsonl app.jsonl; fetch readers driver /shared/watch.jsonl watch.jsonl; fetch readers driver /shared/events.jsonl events.jsonl; }
annotate(){ bg readers driver /shared/annotate.jsonl /scripts/driver.py annotate 10 5 60 "$SEED"; fetch readers driver /shared/annotate.jsonl annotate.jsonl; }
restart(){ : > "$OUT/restart.jsonl"
  for when in wait now; do for i in 1 2 3; do
    k create configmap restart-config --from-literal=log_level=INFO --dry-run=client -o yaml | k apply -f - >/dev/null
    reader restart restart-config
    bg restart driver /shared/restart.jsonl /scripts/driver.py restart "$when"
    k exec restart -c driver -- cat /shared/restart.jsonl | jq -c --argjson rep $i '{rep:$rep}+.' >> "$OUT/restart.jsonl"
    k get pod restart -o json | jq -c --argjson rep $i --arg when $when '{rep:$rep,when:$when,phase:"podstatus",uid_same:true,restarts:[.status.containerStatuses[]|{(.name):.restartCount}]|add}' >> "$OUT/restart.jsonl"
    k delete pod restart --wait >/dev/null; k delete configmap restart-config >/dev/null
  done; done; }
web(){ sed -e "s/__RELOAD__/$1/" -e "s/__ON_TERM__/$2/" -e "s/__LIFECYCLE__/$3/" "$HERE/manifests/web.tmpl.yaml" | k apply -f - >/dev/null; k rollout status deploy/web --timeout=180s >/dev/null
  until [ "$(k get pods -l app=web --no-headers | wc -l)" = 2 ]; do sleep 2; done; sleep 5; }
load(){ : > "$OUT/load.jsonl"; local seq=0
  one(){ seq=$((seq+1)); bg load load /shared/load.jsonl /scripts/load.py "$2" "$1-$seq" "$RPS"
    k exec load -- cat /shared/load.jsonl | jq -c --arg s "$1" --argjson rep "$3" '{scenario:$s,rep:$rep}+.' >> "$OUT/load.jsonl"
    k rollout status deploy/web --timeout=180s >/dev/null; until [ "$(k get pods -l app=web --no-headers | wc -l)" = 2 ]; do sleep 2; done; }
  web none exit '{}';                                         one baseline none 1; for i in $(seq "$REPS"); do one rollout-abrupt rollout $i; done
  web none drain '{preStop: {sleep: {seconds: 10}}}';         for i in $(seq "$REPS"); do one rollout-graceful rollout $i; done
  web watch drain '{preStop: {sleep: {seconds: 10}}}';        for i in $(seq "$REPS"); do one reload reload $i; done; }
for step in "$@"; do echo "== $step $(date -u +%T)"; "$step"; done
