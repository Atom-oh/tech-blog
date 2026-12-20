#!/bin/bash
# Alternate plain / sandbox, one at a time, REPS rounds. Raw outputs kept per test.
set -u
export KUBECONFIG=$(dirname "$0")/kubeconfig
REPS=${REPS:-5}; OUT=$(dirname "$0")/results/${OUTDIR:-bench-open}; mkdir -p "$OUT"
SRV=$(kubectl get pod iperf-server -o jsonpath='{.status.podIP}')
ex() { timeout 120 kubectl exec "$1" -- sh -c "$2"; }
for r in $(seq ${START:-1} "$REPS"); do
  for p in ${PODS:-bench-plain bench-sandbox-open}; do
    tag=$OUT/$p-r$r
    ex $p "stress-ng --cpu 1 --cpu-method matrixprod -t 15 --metrics-brief 2>&1" > $tag-cpu.txt
    ex $p "stress-ng --get 1 -t 10 --metrics-brief 2>&1" > $tag-syscall.txt
    ex $p "stress-ng --stream 1 --stream-l3-size 8M -t 15 --metrics -v 2>&1" > $tag-stream.txt
    ex $p "fio --name=rw --filename=/scratch/f --size=512M --rw=randwrite --bs=4k --direct=1 --ioengine=libaio --iodepth=16 --runtime=15 --time_based --output-format=json 2>&1; rm -f /scratch/f" > $tag-fio-randwrite.json
    ex $p "fio --name=rr --filename=/scratch/f --size=512M --rw=randread --bs=4k --direct=1 --ioengine=libaio --iodepth=16 --runtime=15 --time_based --output-format=json 2>&1; rm -f /scratch/f" > $tag-fio-randread.json
    ex $p "iperf3 -c $SRV -t 10 -J 2>&1" > $tag-iperf.json
    ex $p "ping -c 50 -i 0.2 -q $SRV 2>&1" > $tag-ping.txt
    echo "$(date -u +%T) done $p round $r"
  done
done
