#!/bin/bash
# EC2 마운트의 미리 읽기 크기와, 그것을 줄였을 때 100MiB를 순서대로 읽는 시간. 사용법: readahead.sh <S3 Files 안의 100MiB 파일>
B=/sys/class/bdi/$(python3 -c 'import os; d = os.stat("/mnt/s3files").st_dev; print(f"{os.major(d)}:{os.minor(d)}")')/read_ahead_kb
set -e
was=$(cat "$B"); echo "기본 read_ahead_kb=$was"
for kb in $was 128 $was 128; do
  echo $kb > "$B"
  for i in 1 2 3 4 5; do
    sync; echo 3 > /proc/sys/vm/drop_caches
    python3 - "$1" $kb <<'P'
import sys, time
t = time.perf_counter(); n = 0
with open("/mnt/s3files/" + sys.argv[1], "rb", buffering=0) as f:
    while b := f.read(1 << 20): n += len(b)
print(f"read_ahead_kb={sys.argv[2]} bytes={n} sec={time.perf_counter() - t:.3f}")
P
  done
done
echo $was > "$B"
