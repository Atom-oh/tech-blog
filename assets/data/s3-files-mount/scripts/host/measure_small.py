#!/usr/bin/env python3
"""요금 계산용: 4KiB 파일 1,000개. 단계마다 정각에 시작하고 2분을 비워 CloudWatch의 1분 지표와 짝을 맞춘다.
사용법: measure_small.py <실행 이름>. 이 동안 파일 시스템에 다른 일을 시키지 않는다."""
import os, sys, time
from concurrent.futures import ThreadPoolExecutor
from common import *

run, N = sys.argv[1], 1000
d = f"small/{run}"


def phase(name, fn):
    time.sleep(60 - time.time() % 60 + 1)
    a, t = counters(), time.time()
    fn()
    b, sec = counters(), time.time() - t
    out(run=run, phase=name, start=int(t), sec=round(sec, 2), from_nfs=b["nfs"] - a["nfs"], from_s3=b["s3"] - a["s3"])
    time.sleep(150)


def put():
    with ThreadPoolExecutor(16) as ex:
        list(ex.map(lambda i: s3.put_object(Bucket=BUCKET, Key=f"{d}/{i:04}.txt", Body=os.urandom(4096)), range(N)))


def read():
    drop()
    for i in range(N):
        read_all(f"{M}/{d}/{i:04}.txt")


def write():
    os.makedirs(f"{M}/{d}-w")
    for i in range(N):
        with open(f"{M}/{d}-w/{i:04}.txt", "wb") as f:
            f.write(os.urandom(4096))


counters_up()
phase("idle", lambda: None)
phase("put-to-s3", put)
phase("first-ls", lambda: os.listdir(f"{M}/{d}"))
phase("read", read)
phase("write", write)
phase("big-put", lambda: s3.put_object(Bucket=BUCKET, Key=f"{d}-big/f.bin", Body=os.urandom(100 << 20)))
phase("big-read", lambda: read_all(f"{M}/{d}-big/f.bin"))
