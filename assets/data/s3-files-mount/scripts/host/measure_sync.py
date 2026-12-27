#!/usr/bin/env python3
"""저장한 뒤 남에게 보이기까지. 사용법: measure_sync.py <실행 이름> export|repeat|import|lookup|folder <반복>
M은 기본 옵션 마운트, N은 이름과 속성을 기억하지 않는 마운트(noac,lookupcache=none)다."""
import os, sys, threading, time, traceback
from common import *

run, what, n = sys.argv[1], sys.argv[2], int(sys.argv[3])
N = "/mnt/nocache"
if not os.path.ismount(N):
    os.makedirs(N, exist_ok=True)
    sh(f"mount -t s3files -o noac,lookupcache=none {FS}:/ {N}")
base = f"sync/{run}-{what}"
os.makedirs(f"{M}/{base}", exist_ok=True)


def all_at_once(jobs):
    def safe(f, a):
        try:
            f(*a)
        except Exception:
            traceback.print_exc()
            out(error=traceback.format_exc()[-300:], args=[str(x) for x in a])
    ts = [threading.Thread(target=safe, args=(f, a)) for f, *a in jobs]
    for t in ts:
        t.start(); time.sleep(.37)      # 조금씩 어긋나게 시작한다
    for t in ts:
        t.join()


def until(check, every, limit):
    """check가 참이 될 때까지 물어보고, 처음 참이 된 시각을 준다."""
    end = time.time() + limit
    while time.time() < end:
        if check():
            return time.time()
        time.sleep(every)
    return None


def write(path, data):
    with open(path, "wb") as f:
        f.write(data)
    return time.time()          # 닫힌 시각


def export(size, i):
    k = f"{base}/{size}-{i}.bin"
    t = write(f"{M}/{k}", os.urandom(size))
    seen = until(lambda: head(k), .5, 400)
    out(run=run, kind="export", size=size, i=i, sec=seen and round(seen - t, 2), stamped=seen and round(head(k)["LastModified"].timestamp() - t, 1))


def repeat(gap, i, total=300, keep_open=False):
    """gap초마다 total초 동안 같은 파일을 고친다. 버전마다 몇 번째 내용인지 본다."""
    k = f"{base}/{'open' if keep_open else 'every'}{gap}-{i}.txt"
    p, w, j, f = f"{M}/{k}", [], 0, None
    start = time.time()
    while time.time() - start < total:
        if keep_open:           # 로그 파일처럼 열어 둔 채 덧붙인다
            f = f or open(p, "ab", buffering=0)
            f.write(b"%06d\n" % j); os.fsync(f.fileno()); w.append(time.time())
        else:
            w.append(write(p, b"%06d\n" % j))
        j += 1
        time.sleep(max(0, start + j * gap - time.time()))
    if f:
        f.close()
    last = lambda: int(s3.get_object(Bucket=BUCKET, Key=k)["Body"].read().split()[-1])
    seen = until(lambda: head(k) and last() == j - 1, 1, 400)
    vs = sorted(versions(k)[0], key=lambda v: v["LastModified"])
    got = [[round(v["LastModified"].timestamp() - w[0], 0), int(s3.get_object(Bucket=BUCKET, Key=k, VersionId=v["VersionId"])["Body"].read().split()[-1])] for v in vs]
    out(run=run, kind="open" if keep_open else "every", gap=gap, i=i, writes=j, versions=len(vs), version_at_and_content=got,
        after_last_write=seen and round(seen - w[-1], 1), first_version_after=got[0][0] if got else None)


def imported(case, size, i):
    """S3에 올린(지운) 것이 폴더에 보이기까지. 같은 객체를 두 마운트에서 동시에 지켜본다."""
    d = f"{base}/{case}-{size}-{i}"
    k = f"{d}/f.bin"
    s3.put_object(Bucket=BUCKET, Key=f"{d}/old.txt", Body=b"old")
    if case in ("update", "delete"):
        s3.put_object(Bucket=BUCKET, Key=k, Body=b"0" * size)
    until(lambda: os.path.exists(f"{N}/{d}/old.txt"), 1, 100)
    for m in (M, N):
        os.listdir(f"{m}/{d}")
        if case in ("update", "delete"):
            until(lambda: os.path.exists(f"{m}/{k}"), 1, 100); read_all(f"{m}/{k}")
        else:
            os.path.exists(f"{m}/{k}")      # "없음"도 기억에 남는다
    time.sleep(20)
    def look(m):
        try:
            with open(f"{m}/{k}", "rb") as f:
                return f.read(1)
        except FileNotFoundError:
            return None
    want = {"new": b"1", "update": b"1", "delete": None}[case]
    r = {}
    go = threading.Event()
    def watch(name, m):
        go.wait()
        r[name] = until(lambda: look(m) == want, .2, 200)
    ts = [threading.Thread(target=watch, args=a) for a in (("default", M), ("nocache", N))]
    for t in ts:
        t.start()
    if case == "delete":
        s3.delete_object(Bucket=BUCKET, Key=k)
    else:
        s3.put_object(Bucket=BUCKET, Key=k, Body=b"1" * (size + 1))
    t0 = time.time(); go.set()
    for t in ts:
        t.join()
    out(run=run, kind="import", case=case, size=size, i=i, **{a: r[a] and round(r[a] - t0, 2) for a in r})


def lookup(case, i):
    """기본 마운트에서 새 파일이 보이기까지. 직전에 폴더를 어떻게 봤느냐만 다르다.
    asked: 그 파일을 찾아 '없음'을 들은 직후에 올린다. listed: 폴더는 ls로 봤지만 그 파일은 찾은 적이 없다. ls: ls로만 지켜본다.
    asked-ls: asked와 같지만 찾기 전에 매번 ls를 한다."""
    d = f"{base}/{case}-{i}"; k = f"{d}/f.bin"
    s3.put_object(Bucket=BUCKET, Key=f"{d}/old.txt", Body=b"old")
    until(lambda: os.path.exists(f"{N}/{d}/old.txt"), 1, 100)
    os.listdir(f"{M}/{d}"); time.sleep(65)
    os.listdir(f"{M}/{d}")
    if case.startswith("asked"):
        os.path.exists(f"{M}/{k}")
    s3.put_object(Bucket=BUCKET, Key=k, Body=b"1" * 16384)
    t = time.time()
    if case == "listed":        # 서버에 도착한 것을 다른 마운트로 확인한 뒤, 기본 마운트에서 처음 찾는다
        until(lambda: os.path.exists(f"{N}/{k}"), .2, 100)
    def look():
        names = os.listdir(f"{M}/{d}") if case.endswith("ls") else []
        return "f.bin" in names if case == "ls" else os.path.exists(f"{M}/{k}")
    seen = until(look, .2, 200)
    out(run=run, kind="lookup", case=case, i=i, sec=seen and round(seen - t, 2))


def folder(i):
    """한 마운트에서 저장하고 닫은 파일을 다른 마운트에서 열어 보기까지."""
    for name, a, b in (("to-default", N, M), ("to-nocache", M, N)):
        p = f"{base}/{name}-{i}.txt"
        write(f"{a}/{p}", b"0"); until(lambda: os.path.exists(f"{b}/{p}"), .2, 90); read_all(f"{b}/{p}")
        t = write(f"{a}/{p}", b"1")
        seen = until(lambda: open(f"{b}/{p}", "rb").read() == b"1", .02, 90)
        out(run=run, kind="folder", case=name, i=i, sec=seen and round(seen - t, 3))


all_at_once({
    "export": [(export, 16384, i) for i in range(n)] + [(export, 100 << 20, i) for i in range(max(1, n // 4))],
    "repeat": [(repeat, g, i) for g in (10, 30, 50, 70, 90) for i in range(n)] + [(repeat, 10, i, 300, True) for i in range(n)],
    "import": [(imported, c, s, i) for c, s in (("new", 16384), ("update", 16384), ("update", 1 << 20), ("delete", 16384)) for i in range(n)],
    "lookup": [(lookup, c, i) for c in (sys.argv[4:] or ("asked", "listed", "ls", "asked-ls")) for i in range(n)],
    "folder": [(folder, i) for i in range(n)],
}[what])
