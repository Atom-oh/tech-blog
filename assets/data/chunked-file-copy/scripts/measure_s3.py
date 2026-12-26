"""S3와 DynamoDB에 실제로 보낸다.  measure_s3.py upload|read|race|names|gc"""
import hashlib, io, json, os, random, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from boto3.s3.transfer import TransferConfig
from botocore.exceptions import ClientError

from measure_diff import GIB, KIB, edit
from store import GATE, Conflict, Store

MIB = 1 << 20
WHOLE = TransferConfig(multipart_threshold=8 * MIB, multipart_chunksize=8 * MIB, max_concurrency=64)


def say(**row):
    print(json.dumps({"at": time.strftime("%H:%M:%SZ", time.gmtime()), "load": round(os.getloadavg()[0], 1), **row}, ensure_ascii=False), flush=True)


def sha(d):
    return hashlib.sha256(d).hexdigest()


def timed(f):
    t = time.perf_counter()
    r = f()
    return r, round(time.perf_counter() - t, 3)


def put_whole(st, key, data):
    st.s3.upload_fileobj(io.BytesIO(data), st.bucket, key, Config=WHOLE)
    return -(-len(data) // (8 * MIB)) + 2       # 파트 + 시작 + 완료


def get_whole(st, key, size, part=8 * MIB):
    def one(at):
        return st.s3.get_object(Bucket=st.bucket, Key=key, Range=f"bytes={at}-{min(at + part, size) - 1}")["Body"].read()
    return b"".join(st.pool.map(one, range(0, size, part)))


def splice(st, src, key, data, at, grown):
    """고친 자리를 알 때 S3만으로 잇는 방법: 앞은 복사, 고친 5MiB만 올리고, 뒤는 복사."""
    b, size = st.bucket, len(data)
    up = st.s3.create_multipart_upload(Bucket=b, Key=key)["UploadId"]
    a, z = at, at + 5 * MIB                     # 마지막이 아닌 파트는 5MiB 이상이어야 한다
    def copy(n, lo, hi):
        return st.s3.upload_part_copy(Bucket=b, Key=key, UploadId=up, PartNumber=n, CopySource={"Bucket": b, "Key": src},
                                      CopySourceRange=f"bytes={lo}-{hi - 1}")["CopyPartResult"]["ETag"]
    jobs = [st.pool.submit(copy, 1, 0, a), st.pool.submit(lambda: st.s3.upload_part(Bucket=b, Key=key, UploadId=up, PartNumber=2, Body=data[a:z])["ETag"]),
            st.pool.submit(copy, 3, z - grown, size - grown)]
    st.s3.complete_multipart_upload(Bucket=b, Key=key, UploadId=up,
                                    MultipartUpload={"Parts": [{"PartNumber": i + 1, "ETag": j.result()} for i, j in enumerate(jobs)]})
    return z - a


def upload(rounds=3):
    """1GiB를 처음 올리고, 여섯 가지로 고쳐 다시 올린다. 올린 것은 모두 되돌려 해시를 맞춘다."""
    st = Store()
    for r in range(rounds):
        rng, order = np.random.default_rng(100 + r), random.Random(100 + r)
        base = rng.bytes(GIB)

        def run(method, edit_name, data, at=None, kind=None):
            st.count.clear()
            name = f"up/{r}/{method}/{edit_name}"
            if method == "whole":
                puts, sec = timed(lambda: put_whole(st, name, data))
                row = {"sent": len(data), "put": puts, "get": 0, "db": 0}
                back = lambda: get_whole(st, name, len(data))
            elif method == "splice":
                sent, sec = timed(lambda: splice(st, f"up/{r}/whole/first", name, data, at, KIB if kind == "insert" else 0))
                row = {"sent": sent, "put": 5, "get": 0, "db": 0}
                back = lambda: get_whole(st, name, len(data))
            else:
                _, sec = timed(lambda: st.push(data, name, method, 65536, None if edit_name == "first" else f"up/{r}/{method}/first"))
                c = st.count
                row = {"sent": c["sent"], "put": c["put"], "already": c["already"], "get": c["get"], "db": c["db_read"] + c["db_write"]}
                back = lambda: st.pull(name)
            got, back_sec = timed(back)
            say(test="upload", round=r, method=method, edit=edit_name, sec=sec, **row, restored=sha(got) == sha(data), restore_sec=back_sec)

        methods = ["whole", "fixed", "content"]
        for m in order.sample(methods, 3):
            run(m, "first", base)
        plan = [(k, w) for k in ("overwrite", "insert") for w in ("front", "middle", "end")]
        for kind, where in order.sample(plan, 6):
            data, at = edit(base, kind, where, rng)
            for m in order.sample(methods + (["splice"] if where == "middle" else []), 4 if where == "middle" else 3):
                run(m, f"{kind}-{where}", data, at, kind)


def read(rounds=10):
    """같은 1GiB를 되찾는 시간. 객체 하나, 나눠 읽기, 조각 크기별."""
    st, data = Store(), np.random.default_rng(200).bytes(GIB)
    put_whole(st, "read/whole", data)
    ways = {"whole-1": lambda: st.s3.get_object(Bucket=st.bucket, Key="read/whole")["Body"].read(),
            "whole-64": lambda: get_whole(st, "read/whole", GIB)}
    for avg in (64, 256, 1024, 4096):
        st.count.clear()
        _, sec = timed(lambda: st.push(data, f"read/{avg}", "content", avg * KIB))
        say(test="read-prepare", avg_kib=avg, sec=sec, put=st.count["put"])
        ways[f"chunks-{avg}"] = lambda avg=avg: st.pull(f"read/{avg}")
    order = random.Random(200)
    for r in range(-1, rounds):                 # -1은 예열이라 버린다
        for w in order.sample(list(ways), len(ways)):
            st.count.clear()
            got, sec = timed(ways[w])
            if r >= 0:
                say(test="read", round=r, way=w, sec=sec, get=st.count["get"] or (1 if w == "whole-1" else 128), ok=got == data)


def race(rounds=10):
    """같은 조각을 동시에 올린다. 버전을 켠 버킷이라 저장된 횟수가 버전 수로 남는다."""
    st, bucket = Store(), os.environ["RE33_RACE_BUCKET"]
    for people in (2, 10, 50):
        for guarded in (False, True):
            for r in range(rounds):
                body, key, codes = os.urandom(65536), f"{people}/{guarded}/{r}", []
                ready = threading.Barrier(people)

                def one(_):
                    ready.wait()
                    try:
                        st.s3.put_object(Bucket=bucket, Key=key, Body=body, **({"IfNoneMatch": "*"} if guarded else {}))
                        return 200
                    except ClientError as e:
                        return e.response["ResponseMetadata"]["HTTPStatusCode"]
                with ThreadPoolExecutor(people) as pool:
                    codes = list(pool.map(one, range(people)))
                kept = len(st.s3.list_object_versions(Bucket=bucket, Prefix=key + "").get("Versions", []))
                say(test="race", people=people, guarded=guarded, round=r, ok=codes.count(200), refused=codes.count(412),
                    other=[c for c in codes if c not in (200, 412)], versions=kept)


def names(rounds=10, people=10):
    """열 명이 같은 이름을 동시에 바꾼다. 진 사람은 거절을 받고, 이름은 이긴 사람의 파일을 가리켜야 한다."""
    st, run = Store(), os.urandom(3).hex()
    for r in range(rounds):
        name, files, ready = f"names/{run}/{r}", [os.urandom(200000) for _ in range(people)], threading.Barrier(people)
        st.push(os.urandom(200000), name)

        def one(i):
            try:
                Store.push(st, files[i], name, pause=ready.wait)
                return i
            except Conflict:
                return None
        with ThreadPoolExecutor(people) as pool:
            won = [i for i in pool.map(one, range(people)) if i is not None]
        say(test="names", round=r, people=people, winners=len(won), points_to_winner=len(won) == 1 and st.pull(name) == files[won[0]])


def gc():
    """지우기 사고 두 가지와, 막은 뒤의 같은 순서."""
    def broken(f):
        try:
            f()
            return "정상"
        except ClientError as e:
            return e.response["Error"]["Code"]
        except (Conflict, SystemExit) as e:
            return "거절: " + str(e)

    st, n, data = Store(), "gc/" + os.urandom(3).hex(), os.urandom(20 * MIB)
    st.push(data, n + "/a"); st.copy(n + "/a", n + "/b")
    parts, lists = st.listing(st.ref(n + "/a"))
    saved = {h: st.get(h) for h in {h for h, _ in parts} | set(lists)}
    st.remove(n + "/a")
    for h in saved:
        st.s3.delete_object(Bucket=st.bucket, Key="c/" + h.hex())
    say(test="gc", case="원본의 조각을 바로 지움", copy=broken(lambda: st.pull(n + "/b")))
    for h, body in saved.items():
        st.put(h, body)
    say(test="gc", case="원본 이름만 지우고 청소", gc=st.gc(), copy=broken(lambda: st.pull(n + "/b")))

    late = os.urandom(20 * MIB)
    st.push(late, n + "/late", pause=lambda: say(test="gc", case="올리는 중에 막지 않고 청소", gc=st.sweep()))
    say(test="gc", case="올리는 중에 막지 않고 청소", result=broken(lambda: st.pull(n + "/late")))
    st.remove(n + "/late")
    late = os.urandom(20 * MIB)
    st.push(late, n + "/safe", pause=lambda: say(test="gc", case="올리는 중에 gc 명령", gc=broken(st.gc)))
    say(test="gc", case="올리는 중에 gc 명령", result=broken(lambda: st.pull(n + "/safe")))
    st.gate("SET gc = :t", "attribute_not_exists(gc) AND attribute_not_exists(pushers)", **{":t": {"S": "test"}})
    say(test="gc", case="청소 중에 하는 일", push=broken(lambda: st.push(b"x", n + "/c")), rm=broken(lambda: st.remove(n + "/b")), copy=broken(lambda: st.copy(n + "/b", n + "/d")))
    st.unlock("gc")
    say(test="gc", case="청소 중에 만든 복사본", result=broken(lambda: st.pull(n + "/d")))
    h = st.listing(st.ref(n + "/b"))[0][0][0]
    st.s3.put_object(Bucket=st.bucket, Key="c/" + h.hex(), Body=b"broken")
    try:
        st.pull(n + "/b"); caught = False
    except ValueError as e:
        caught = str(e)[:20]
    say(test="gc", case="조각 하나를 망가뜨림", caught=caught)
    try:
        st.s3.put_object(Bucket=st.bucket, Key="c/wrong", Body=b"x", ChecksumSHA256="A" * 43 + "=")
        said = "저장됨"
    except ClientError as e:
        said = e.response["Error"]["Code"]
    say(test="gc", case="이름과 내용이 다른 조각을 올림", s3=said)


if __name__ == "__main__":
    {"upload": upload, "read": read, "race": race, "names": names, "gc": gc}[sys.argv[1]]()
