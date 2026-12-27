#!/usr/bin/env python3
"""100MiB 파일에서 조금씩 띄엄띄엄 읽기. 사용법: measure_part.py <실행 이름> <파일 수> <파일당 읽기 수>"""
import os, random, sys, time
from common import *

run, files, reads = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
SIZE = 100 << 20
counters_up()
rng = random.Random(18)
key = lambda c, i: f"{'tuned/' if c == 'tuned' else ''}part/{run}/{c}-{i}/f.bin"
for c in ("plain", "tuned"):
    for i in range(files):
        s3.put_object(Bucket=BUCKET, Key=key(c, i), Body=os.urandom(SIZE))
time.sleep(15)
for c in ("plain", "tuned"):
    for i in range(files):
        os.listdir(os.path.dirname(f"{M}/{key(c, i)}"))
time.sleep(60)          # tuned는 이 사이에 고성능 저장소로 끌려온다
todo = [(c, i, b) for c in ("plain", "tuned", "s3-range") for i in range(files) for b in (4096, 65536)]
rng.shuffle(todo)
for c, i, b in todo:
    drop()
    spots = [rng.randrange(SIZE // b) * b for _ in range(reads)]
    if c == "s3-range":
        head(key("plain", i))
        one = lambda o: len(s3.get_object(Bucket=BUCKET, Key=key("plain", i), Range=f"bytes={o}-{o + b - 1}")["Body"].read())
        fd = None
    else:
        fd = os.open(f"{M}/{key(c, i)}", os.O_RDONLY)
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_RANDOM)       # 커널이 앞질러 읽지 않게 한다
        one = lambda o: len(os.pread(fd, b, o))
    for o in spots:
        out(run=run, cond=c, i=i, buf=b, **measured(lambda: one(o)))
    if fd is not None:
        os.close(fd)
