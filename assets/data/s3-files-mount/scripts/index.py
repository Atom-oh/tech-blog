"""큰 파일을 세 가지 방법으로 읽는 Lambda 함수. event = {"way": tmp|range|mount|mount8, "key": ..., "part": 0 또는 읽을 바이트, "at": 시작 위치}"""
import os, time, zlib
from concurrent.futures import ThreadPoolExecutor

import boto3
from boto3.s3.transfer import TransferConfig

s3, BUCKET, MIB = boto3.client("s3"), os.environ["BUCKET"], 1 << 20
cold = True


def eat(f, left):
    """1MiB씩 읽고 버린다. 메모리에 쌓지 않는다. 내용이 맞는지 볼 수 있게 crc32를 남긴다."""
    crc = n = 0
    while left and (b := f.read(min(MIB, left))):
        crc, n, left = zlib.crc32(b, crc), n + len(b), left - len(b)
    return n, crc


def eat8(path):
    """8MiB씩 나눠 스레드 8개가 함께 읽는다. 순서가 섞이므로 crc 대신 바이트 수만 확인한다."""
    fd = os.open(path, os.O_RDONLY)
    def piece(at):
        n = 0
        while n < 8 * MIB and (b := os.pread(fd, MIB, at + n)):
            n += len(b)
        return n
    try:
        with ThreadPoolExecutor(8) as ex:
            return sum(ex.map(piece, range(0, os.fstat(fd).st_size, 8 * MIB))), None
    finally:
        os.close(fd)


def handler(e, _):
    global cold
    was, cold = cold, False
    way, key, part, at = e["way"], e["key"], e.get("part", 0), e.get("at", 0)
    if e.get("warm"):               # S3 연결을 미리 맺는다
        s3.head_object(Bucket=BUCKET, Key=key)
        return {"cold": was}
    if way == "info":               # 이 실행 환경의 마운트 옵션
        return {"kernel": os.uname().release, "bdi": os.listdir("/sys/class/bdi") if os.path.isdir("/sys/class/bdi") else None, "mounts": [l.split()[1:4] for l in open("/proc/mounts") if "/mnt/s3files" in l]}
    left, t = part or 1 << 50, time.perf_counter()
    if way == "tmp":                # 전체를 내려받은 뒤 읽는다
        s3.download_file(BUCKET, key, "/tmp/f", Config=TransferConfig(max_concurrency=10, multipart_chunksize=8 * MIB))
        path = "/tmp/f"
    else:                           # 마운트한 폴더에서 바로 읽는다
        path = "/mnt/s3files/" + key
    if way == "range":              # 필요한 바이트만 S3에 달라고 한다
        n, crc = eat(s3.get_object(Bucket=BUCKET, Key=key, **({"Range": f"bytes={at}-{at + part - 1}"} if part else {}))["Body"], left)
    elif way == "mount8":
        n, crc = eat8(path)
    else:
        with open(path, "rb", buffering=0) as f:
            f.seek(at)
            n, crc = eat(f, left)
    sec = time.perf_counter() - t
    if way == "tmp":
        os.remove("/tmp/f")
    return {"cold": was, "sec": sec, "bytes": n, "crc": crc}
