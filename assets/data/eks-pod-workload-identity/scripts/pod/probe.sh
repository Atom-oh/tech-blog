#!/bin/sh
# probe.sh <label> : one S3 ListObjectsV2 + GetObject call from inside the pod, prints one JSON line
L=${1:-probe}
t0=$(date +%s.%N)
out=$(aws s3api list-objects-v2 --bucket "$BUCKET" --max-keys 1 --query 'KeyCount' --output text 2>&1); rc=$?
t1=$(date +%s.%N)
case "$out" in
  *AccessDenied*) r=denied;; *"Unable to locate credentials"*|*"credential"*|*Credential*) r=cred_error;; *) [ $rc -eq 0 ] && r=ok || r=error;;
esac
d=$(printf '%s' "$out" | tr '\n"' '  ' | cut -c1-160)
printf '{"label":"%s","pod":"%s","t_start":%s,"t_end":%s,"op":"ListObjectsV2","result":"%s","detail":"%s"}\n' "$L" "$(cat /etc/hostname)" "$t0" "$t1" "$r" "$d"
