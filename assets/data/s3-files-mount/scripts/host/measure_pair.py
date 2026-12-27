#!/usr/bin/env python3
"""정말 서버 두 대에서: 한쪽에서 저장한 것이 다른 쪽 폴더에 보이는 시간과, 2초 간격으로 덮어쓴 결말.
사용법: 두 서버에서 같은 1분 안에 실행한다. measure_pair.py <폴더> first|second <반복>. 두 서버의 시계 오차는 health.sh로 본다."""
import os, sys, time
from common import *

d, me, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
os.makedirs(f"{M}/{d}", exist_ok=True)
start = (time.time() // 60 + 2) * 60        # 다음다음 정각에 맞춰 함께 시작한다
if me == "first":
    for i in range(n):
        with open(f"{M}/{d}/see-{i}.txt", "w") as f:
            f.write("0")
for i in range(n):                          # 3초마다 하나: first가 저장하고 second가 0.01초마다 새로 연다
    p, at = f"{M}/{d}/see-{i}.txt", start + 3 * i
    if me == "first":
        time.sleep(max(0, at - time.time()))
        with open(p, "w") as f:
            f.write(f"{time.time():.6f}")
        closed = time.time()
        with open(f"{M}/{d}/closed-{i}.txt", "w") as f:
            f.write(f"{closed:.6f}")
    else:
        time.sleep(max(0, at - .5 - time.time()))
        while len(open(p).read()) < 5:
            time.sleep(.01)
        seen = time.time()
        time.sleep(1)
        out(kind="see", i=i, sec=round(seen - float(open(f"{M}/{d}/closed-{i}.txt").read()), 4))
start += 3 * n + 10
time.sleep(max(0, start + (0 if me == "first" else 2) - time.time()))
for i in range(n):
    with open(f"{M}/{d}/both-{i}.txt", "w") as f:
        f.write(f"{me} {d} {i}")
time.sleep(150)
if me == "second":
    lost = f"{M}/.s3files-lost+found-{FS}"
    kept = [open(f"{lost}/{f}", errors="replace").read(200) for f in os.listdir(lost)] if os.path.isdir(lost) else []
    for i in range(n):
        k = f"{d}/both-{i}.txt"
        hist = [s3.get_object(Bucket=BUCKET, Key=k, VersionId=v["VersionId"])["Body"].read().decode().split()[0] for v in versions(k)[0]]
        out(kind="both", i=i, folder_end=open(f"{M}/{k}").read().split()[0], s3_history=hist, lost_found=[x.split()[0] for x in kept if x.endswith(f" {d} {i}")])
