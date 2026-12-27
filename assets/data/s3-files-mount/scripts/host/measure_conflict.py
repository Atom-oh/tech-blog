#!/usr/bin/env python3
"""폴더와 S3에서 같은 파일을 함께 고치면 무엇이 남나. 사용법: measure_conflict.py <실행 이름> <반복>
원래 경로, S3의 최신 객체, S3의 모든 버전, lost+found 네 곳을 모두 본다. 내용에는 누가 썼는지를 적는다."""
import os, sys, time
from concurrent.futures import ThreadPoolExecutor
from common import *

run, n = sys.argv[1], int(sys.argv[2])
N = "/mnt/nocache"
assert os.path.ismount(N), "measure_sync.py가 먼저 마운트한다"
LOST = f"{M}/.s3files-lost+found-{FS}"
CASES = ("folder-then-s3", "s3-then-folder", "s3-wait-folder", "both-new", "folder-edit-s3-delete", "folder-delete-s3-edit", "folder-folder")
base = f"conflict/{run}"


def put(k, who):
    s3.put_object(Bucket=BUCKET, Key=k, Body=f"{who} {k}".encode())


def write(m, k, who):
    with open(f"{m}/{k}", "w") as f:
        f.write(f"{who} {k}")


def text(p):
    try:
        with open(p) as f:
            return f.read().split()[0]
    except FileNotFoundError:
        return None


def one(case, i):
    k = f"{base}/{case}-{i}/report.csv"
    if case != "both-new":
        put(k, "처음")
    else:
        put(f"{os.path.dirname(k)}/other", "처음")
    time.sleep(15)
    os.listdir(f"{M}/{os.path.dirname(k)}"); os.listdir(f"{N}/{os.path.dirname(k)}")
    if case != "both-new":
        assert text(f"{M}/{k}") == "처음"
    time.sleep(5)
    if case in ("folder-then-s3", "both-new"):
        write(M, k, "폴더"); time.sleep(5); put(k, "S3")
    elif case == "s3-then-folder":
        put(k, "S3"); write(M, k, "폴더")
    elif case == "s3-wait-folder":
        put(k, "S3")
        while text(f"{N}/{k}") != "S3":
            time.sleep(.5)
        write(M, k, "폴더")
    elif case == "folder-edit-s3-delete":
        write(M, k, "폴더"); time.sleep(5); s3.delete_object(Bucket=BUCKET, Key=k)
    elif case == "folder-delete-s3-edit":
        os.remove(f"{M}/{k}"); time.sleep(5); put(k, "S3")
    elif case == "folder-folder":
        write(M, k, "폴더1"); time.sleep(2); write(N, k, "폴더2")
    early = {}
    for at in (10, 150):        # 직후와, 동기화가 끝나고도 남을 시간 뒤
        time.sleep(at - (10 if at > 10 else 0))
        early[at] = text(f"{N}/{k}")
    vs, dm = versions(k)
    body = lambda **a: s3.get_object(Bucket=BUCKET, Key=k, **a)["Body"].read().decode().split()[0]
    hist = sorted([(v["LastModified"], body(VersionId=v["VersionId"])) for v in vs] + [(d["LastModified"], "(삭제 표시)") for d in dm])
    return dict(run=run, case=case, i=i, folder_10s=early[10], folder_end=early[150], s3_latest=body() if head(k) else None, s3_history=[h[1] for h in hist], key=k)


with ThreadPoolExecutor(80) as ex:
    rows = list(ex.map(lambda a: one(*a), [(c, i) for c in CASES for i in range(n)]))
lost = {}
if os.path.isdir(LOST):
    for f in os.listdir(LOST):
        with open(f"{LOST}/{f}") as g:
            w = g.read().split()
        if len(w) == 2:
            lost.setdefault(w[1], []).append(w[0])
for r in rows:
    k = r.pop("key")
    out(**r, lost_found=lost.get(k, []))
