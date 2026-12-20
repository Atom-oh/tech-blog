#!/bin/bash
# 3편: Nitro Sandboxes on EKS (ap-northeast-2). Same node, same image; only runtimeClassName differs.
source "$(dirname "$0")/lib.sh"
export KUBECONFIG=<WORKDIR>/eks/kubeconfig
M=<WORKDIR>/eks/manifests
A=<WORKDIR>/eks/attest
ready() { local t0; t0=$(now); kubectl apply -f - >/dev/null; kubectl wait --for=condition=Ready "pod/$1" --timeout=120s >/dev/null; echo "$1: apply → Ready $(el "$t0" "$(now)")"; }
clear
c "EKS 1.37 Auto Mode 노드 한 대 (m7g.xlarge)"
p 'kubectl get nodes -L node.kubernetes.io/instance-type,eks.amazonaws.com/nitro-sandbox'
c "Auto Mode가 미리 만들어 둔 RuntimeClass: 오버헤드가 붙습니다"
p 'kubectl get runtimeclass -o custom-columns=NAME:.metadata.name,OVERHEAD:.overhead.podFixed'
c "두 Pod의 차이는 runtimeClassName 한 줄뿐입니다"
p 'diff $M/rec-plain.yaml $M/rec-sandbox.yaml'
c "같은 노드에 일반 Pod와 샌드박스 Pod 띄우기 (터널 경유 시간 포함)"
p 'ready rec-plain < $M/rec-plain.yaml; ready rec-sandbox < $M/rec-sandbox.yaml'
p 'kubectl get pod rec-plain rec-sandbox -o custom-columns=NAME:.metadata.name,NODE:.spec.nodeName,RUNTIME:.spec.runtimeClassName'
c "각 Pod 안에서 본 커널 빌드·부팅 ID·가동 시간·장치"
Q='echo "uname: $(uname -rv)"; echo "boot_id: $(cat /proc/sys/kernel/random/boot_id)"; echo "uptime: $(cut -d" " -f1 /proc/uptime)s"; echo "nproc: $(nproc)  disks: $(ls /sys/block | tr "\n" " ")"; ls /dev/nsm 2>&1'
p 'kubectl exec rec-plain -- sh -c "$Q"'
p 'kubectl exec rec-sandbox -- sh -c "$Q"'
c "기본 스로틀과 해제 후: 같은 노드 Pod 간 TCP·4k 랜덤 쓰기 (각 5회 중앙값)"
p 'cat <WORKDIR>/eks/results/bench-short.txt'
c "증명(attestation): KMS 키는 측정값이 맞는 confidential 샌드박스에만 열립니다"
p 'for p in attest-plain attest-isolated attest-confidential; do echo "== $p"; kubectl logs $p | grep -E "^(RUNTIME|NSM_DEVICE|DECRYPT)"; done'
c "정리"
p 'kubectl delete pod rec-plain rec-sandbox --wait=false'
