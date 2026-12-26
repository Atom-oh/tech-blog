#!/usr/bin/env bash
# The final state is ready (S7 and S8 stopped, Pods running, tags moved): run every method N times (default 5). SBOM export takes about 5 minutes per repetition.
. "$(dirname "$0")/env.sh"; N=${1:-5}; export KUBECONFIG=$WORKDIR/kubeconfig; M=$OUT/m; mkdir -p "$M"
for m in syft pods run-command inventory finder sbom-export; do [ -s "$M/$m.jsonl" ] || python3 "$HERE/measure.py" $m "$N" "$M/$m.jsonl"; done
