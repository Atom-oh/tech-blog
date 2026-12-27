#!/usr/bin/env python3
"""크기별 첫 읽기와 두 번째 읽기. 사용법: measure_read.py <실행 이름> <반복> [크기...]
파일은 S3 API로 올리고, 아무도 연 적 없는 새 폴더에 하나씩 둔다. 읽기 버퍼는 1MiB로 고정한다."""
import os, random, sys, time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

from boto3.s3.transfer import TransferConfig
from common import *

run, n = sys.argv[1], int(sys.argv[2])
sizes = [int(x) for x in sys.argv[3:]] or [65536, 131071, 131072, 1000000, 1048576, 104857600]
GAP = 30
counters_up()
rng = random.Random(17)
# plain: 폴더를 처음 여는 읽기. listed: 폴더를 ls로 먼저 열어 둔 읽기. tuned: 큰 파일도 끌어오게 설정한 폴더
items = [(c, s, i) for c in ("plain", "listed", "tuned") for s in sizes for i in range(n) if c != "tuned" or s >= 1000000]
key = lambda c, s, i: f"{'tuned/' if c == 'tuned' else ''}read/{run}/{c}-{s}-{i}/f.bin"
with ThreadPoolExecutor(8) as ex:
    list(ex.map(lambda x: s3.put_object(Bucket=BUCKET, Key=key(*x), Body=os.urandom(x[1])), items))
time.sleep(20)          # S3에 올린 일이 폴더에 알려질 시간
for c, s, i in items:
    if c == "listed":
        os.listdir(f"{M}/read/{run}/{c}-{s}-{i}")
time.sleep(GAP)
rng.shuffle(items)
seen = {}
for x in items:
    p = f"{M}/{key(*x)}"
    drop()
    r = measured(lambda: read_all(p))
    seen[x] = time.time()
    out(run=run, cond=x[0], size=x[1], i=x[2], read="first", at=round(seen[x], 3), **r)
    if x[0] == "plain":     # 페이지 캐시를 비우지 않은 두 번째 읽기. 비우지 않으면 이 값이 '캐시 읽기'로 둔갑한다
        out(run=run, cond=x[0], size=x[1], i=x[2], read="again-ram", **measured(lambda: read_all(p)))
time.sleep(GAP)
rng.shuffle(items)
for x in items:
    p = f"{M}/{key(*x)}"
    drop()
    gap = time.time() - seen[x]
    out(run=run, cond=x[0], size=x[1], i=x[2], read="second", gap=round(gap, 1), **measured(lambda: read_all(p)))
    with open(p, "rb") as f:        # 내용만 버리고 이름표는 남긴 읽기. 켜 둔 앱이 같은 폴더를 계속 쓰는 상황에 가깝다
        os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    out(run=run, cond=x[0], size=x[1], i=x[2], read="second-path-known", **measured(lambda: read_all(p)))
    if x[0] == "plain":
        head(key(*x))       # 연결을 데운다
        out(run=run, cond=x[0], size=x[1], i=x[2], read="s3-get", **measured(lambda: get_all(key(*x))))
        if x[1] > 8 << 20:
            def par():
                b = BytesIO()
                s3.download_fileobj(BUCKET, key(*x), b, Config=TransferConfig(max_concurrency=10))
                return b.tell()
            out(run=run, cond=x[0], size=x[1], i=x[2], read="s3-parallel", **measured(par))
