#!/usr/bin/env python3
"""서버 두 대가 같은 숫자 파일을 읽고 1을 더해 저장한다. 사용법: measure_lock.py <폴더> none|flock <횟수> <회차>. 두 서버에서 같은 1분 안에 실행한다.
회차마다 새 파일로 하고 10초 간격으로 시작한다. 잃어버린 덧셈이 없으면 마지막 값은 두 서버의 횟수를 더한 값이다."""
import fcntl, os, sys, time
from common import *

d, how, n, rounds = f"{M}/{sys.argv[1]}", sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
os.makedirs(d, exist_ok=True)
start = (time.time() // 60 + 1) * 60
for r in range(rounds):
    p, broken = f"{d}/{how}-{r}.txt", 0
    time.sleep(max(0, start + r * 10 - time.time()))
    t = time.time()
    for _ in range(n):
        with open(f"{p}.lock", "w") as lock:
            if how == "flock":
                fcntl.flock(lock, fcntl.LOCK_EX)
            s = open(p).read() if os.path.exists(p) else "0"
            if not s.isdigit():         # 상대가 저장하는 도중의 빈 파일이나 덜 온 내용을 읽었다. 0으로 보고 이어 간다
                broken, s = broken + 1, "0"
            with open(p, "w") as f:
                f.write(str(int(s) + 1))
    sec = time.time() - t
    time.sleep(max(0, start + r * 10 + 9 - time.time()))
    out(how=how, round=r, host=os.uname().nodename.split(".")[0][-3:], adds=n, sec=round(sec, 1), broken_reads=broken, final=open(p).read())
