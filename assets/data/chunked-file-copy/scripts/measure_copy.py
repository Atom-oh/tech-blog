"""복사 시간: S3 객체 복사와 목록 복사.  measure_copy.py tune | run [크기...]"""
import hashlib, os, random, subprocess, sys

import numpy as np

import chunks, store
from measure_diff import GIB
from measure_s3 import MIB, put_whole, say, timed
from store import Store

PLAN = [("1MiB", MIB, 10), ("1GiB", GIB, 10), ("4GiB", 4 * GIB, 10), ("10GiB", 10 * GIB, 10), ("100GiB", 100 * GIB, 5), ("1TiB", 1024 * GIB, 3)]
RUN = os.urandom(2).hex()                      # 다시 재도 이름이 겹치지 않게


def multipart_copy(st, src, dst, size, part, repeat=1):
    """src를 repeat번 이어 붙여 dst를 만든다. repeat가 1이면 그냥 복사."""
    b, up = st.bucket, st.s3.create_multipart_upload(Bucket=st.bucket, Key=dst)["UploadId"]

    def one(job):
        n, at = job
        r = st.s3.upload_part_copy(Bucket=b, Key=dst, UploadId=up, PartNumber=n, CopySource={"Bucket": b, "Key": src},
                                   CopySourceRange=f"bytes={at}-{min(at + part, size) - 1}")
        return {"PartNumber": n, "ETag": r["CopyPartResult"]["ETag"]}
    jobs = list(enumerate([at for _ in range(repeat) for at in range(0, size, part)], 1))
    try:
        parts = list(st.pool.map(one, jobs))
        st.s3.complete_multipart_upload(Bucket=b, Key=dst, UploadId=up, MultipartUpload={"Parts": parts})
    except BaseException:
        st.s3.abort_multipart_upload(Bucket=b, Key=dst, UploadId=up)
        raise
    return len(jobs) + 2


def part_for(size):
    return max(64 * MIB, size // 8192)      # tune에서 가장 빨랐던 크기. 1TiB는 128MiB(파트 8,192개, 한도는 1만 개)


def tune():
    """S3 쪽에 유리한 설정을 고른다. 10GiB 복사."""
    for workers in (64, 128, 256):
        st = Store(workers=workers)
        for part in (16, 64, 256):
            for _ in range(2):
                n, sec = timed(lambda: multipart_copy(st, "copy/10GiB", "copy/tune", 10 * GIB, part * MIB))
                say(test="tune", workers=workers, part_mib=part, requests=n, sec=sec)
            st.s3.delete_object(Bucket=st.bucket, Key="copy/tune")


def prepare(st):
    """1GiB를 실제로 올리고, 큰 파일은 그것을 이어 붙여 만든다. 조각 쪽도 같은 바이트의 목록을 만든다."""
    small, base = np.random.default_rng(300).bytes(MIB), np.random.default_rng(301).bytes(GIB)
    st.s3.put_object(Bucket=st.bucket, Key="copy/1MiB", Body=small); st.push(small, "copy/1MiB")
    put_whole(st, "copy/1GiB", base); st.push(base, "copy/1GiB")
    line, whole = store.pack(chunks.split(base, "content", 65536)), hashlib.sha256()
    done = 0
    for label, size, _ in PLAN[2:]:
        n = size // GIB
        multipart_copy(st, "copy/1GiB", "copy/" + label, GIB, 256 * MIB if n < 1000 else GIB, n)
        while done < n:
            whole.update(base); done += 1
        top = store.tree(line * n, "content", 65536)        # 목록부터 시작하는 나무
        for body, pieces in top:
            for h, at, length in pieces:
                st.put(h, body[at:at + length])
        ref = {"root": top[-1][1][0][0], "depth": len(top), "size": size, "sha256": whole.digest(), "method": "content", "avg": 65536}
        st.write(("Put", {"Item": st.item("copy/" + label, ref)}))
        say(test="prepare", size=label, chunks=len(line) // store.ENTRY.size * n, list_bytes=len(line) * n, depth=ref["depth"])
    return base


def span(st, name, at, length):
    """조각 저장소의 파일에서 일부만 읽는다. 목록도 필요한 가지만 내려간다."""
    ref = st.ref(name)
    parts = [(ref["root"], None)]
    # 여기서는 목록 전체를 읽어 자리를 찾는다. 큰 파일에서 일부만 자주 읽으려면 목록에 누적 위치를 함께 적는다.
    for _ in range(ref["depth"]):
        parts = list(store.ENTRY.iter_unpack(b"".join(st.pool.map(st.get, [h for h, _ in parts]))))
    ends = np.cumsum([s for _, s in parts])
    first, last = np.searchsorted(ends, at, "right"), np.searchsorted(ends, at + length - 1, "right")
    begin = int(ends[first]) - parts[first][1]
    return b"".join(st.get(h) for h, _ in parts[first:last + 1])[at - begin:at - begin + length]


def run(*only):
    """run 1GiB 10GiB처럼 크기를 적으면 그것만 잰다."""
    st = Store(workers=256)
    base = np.random.default_rng(301).bytes(GIB) if st.ref("copy/1TiB") else prepare(st)
    sizes, wire = {}, []
    st.db.meta.events.register("before-send.dynamodb.*", lambda request, **_: wire.append(len(request.body or b"")))
    order = random.Random(300)
    turns = [(label, size, r) for label, size, reps in PLAN if not only or label in only for r in range(reps)]
    order.shuffle(turns)
    for label, size, r in turns:
        src, dst = "copy/" + label, f"copy/{label}/{RUN}-{r}"
        ways = ["list", "multipart"] + (["single"] if size <= 5 * 10**9 else []) + (["cli"] if label == "10GiB" else [])
        for w in order.sample(ways, len(ways)):
            if w == "list":
                wire.clear()
                _, sec = timed(lambda: st.copy(src, dst))
                say(test="copy", size=label, round=r, way=w, sec=sec, requests=len(wire), wire=list(wire), same=st.ref(dst) == st.ref(src))
                continue
            if w == "single":
                _, sec = timed(lambda: st.s3.copy_object(Bucket=st.bucket, Key=dst, CopySource={"Bucket": st.bucket, "Key": src}))
                n = 1
            elif w == "cli":                    # AWS CLI의 기본 설정(동시 10개, 8MiB)
                at = f"s3://{st.bucket}/"
                _, sec = timed(lambda: subprocess.run(["aws", "s3", "cp", at + src, at + dst, "--only-show-errors"], check=True))
                n = -(-size // (8 * MIB)) + 3
            else:
                n, sec = timed(lambda: multipart_copy(st, src, dst, size, part_for(size)))
            head = st.s3.head_object(Bucket=st.bucket, Key=dst)["ContentLength"]
            say(test="copy", size=label, round=r, way=w, sec=sec, requests=n, same=head == size)
            st.s3.delete_object(Bucket=st.bucket, Key=dst)
    pick = random.Random(301)
    for label, size, _ in PLAN[1:]:
        if only and label not in only:
            continue
        ok = 0
        for _ in range(5):
            at = pick.randrange(size - MIB)
            want = (base + base[:MIB])[at % GIB:at % GIB + MIB]
            ok += span(st, f"copy/{label}/{RUN}-0", at, MIB) == want
        say(test="copy-check", size=label, places=5, same=ok)


if __name__ == "__main__":
    {"tune": tune, "run": run}[sys.argv[1]](*sys.argv[2:])
