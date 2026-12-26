#!/usr/bin/env python3
"""조각 저장소. 조각과 목록은 S3에, 이름은 DynamoDB에 둔다.

  store.py push <파일> <이름> [--method content|fixed] [--avg 65536] [--like <다른 이름>]
  store.py pull <이름> <파일>
  store.py copy <이름> <새 이름>
  store.py ls | rm <이름> | gc [--dry-run] | unlock <작업>

RE33_BUCKET, RE33_TABLE 환경 변수가 필요하다. 시험용 샘플이다. 압축, 권한 분리, 이어 올리기는 없다.
"""
import argparse, base64, hashlib, os, random, struct, sys, threading, time, uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

import chunks

GATE = "#gate"                                  # 올리기와 청소가 겹치지 않게 하는 항목의 이름
ENTRY = struct.Struct("<32sI")                  # 목록의 한 줄: 조각의 해시 32바이트 + 길이 4바이트


class Conflict(Exception):
    """다른 작업이 먼저 바꿨다. 다시 읽고 판단해야 한다."""


def pack(parts):
    return b"".join(ENTRY.pack(h, size) for h, _, size in parts)


def tree(data, method, avg):
    """데이터와 목록을 조각으로 나눈다. 목록도 크면 같은 방법으로 다시 나눈다.

    돌려주는 값은 단계마다 (바이트, 조각들)이고, 마지막 단계는 조각 하나다."""
    levels = [(data, chunks.split(data, method, avg))]
    while len(levels[-1][1]) > 1:
        listing = pack(levels[-1][1])
        one = len(listing) <= avg
        levels.append((listing, chunks.name(listing, [0, len(listing)]) if one else chunks.split(listing, method, avg)))
    return levels


class Store:
    def __init__(self, bucket=None, table=None, workers=64):
        config = Config(max_pool_connections=workers, retries={"mode": "standard", "max_attempts": 10})
        self.s3 = boto3.client("s3", config=config)
        self.db = boto3.client("dynamodb", config=config)
        self.bucket, self.table = bucket or os.environ["RE33_BUCKET"], table or os.environ["RE33_TABLE"]
        self.pool = ThreadPoolExecutor(workers)
        self.count, self._lock = Counter(), threading.Lock()

    def tally(self, **n):
        with self._lock:
            self.count.update(n)

    # ── S3: 바뀌지 않는 것 ─────────────────────────────────

    def put(self, digest, body):
        """같은 이름이 없을 때만 저장한다. 이름(해시)과 내용이 다르면 S3가 거절한다."""
        for wait in (0, .1, .3, 1, 3, None):
            self.tally(put=1, sent=len(body))
            try:
                self.s3.put_object(Bucket=self.bucket, Key="c/" + digest.hex(), Body=body, IfNoneMatch="*",
                                   ChecksumSHA256=base64.b64encode(digest).decode())
                self.tally(stored=len(body))
                return True
            except ClientError as e:
                code = e.response["Error"]["Code"]
                if code == "PreconditionFailed":
                    self.tally(already=1)
                    return False
                if code != "ConditionalRequestConflict" or wait is None:
                    raise
                time.sleep(wait)

    def get(self, digest):
        self.tally(get=1)
        body = self.s3.get_object(Bucket=self.bucket, Key="c/" + digest.hex())["Body"].read()
        if hashlib.sha256(body).digest() != digest:
            raise ValueError("조각의 내용이 이름과 다름: " + digest.hex())
        self.tally(received=len(body))
        return body

    def listing(self, ref):
        """이름이 가리키는 조각들 [(해시, 길이)]과, 거기까지 오는 데 읽은 목록 조각의 해시."""
        parts, lists = [(ref["root"], None)], []
        for _ in range(ref["depth"]):
            lists += [h for h, _ in parts]
            body = b"".join(self.pool.map(self.get, [h for h, _ in parts]))
            parts = list(ENTRY.iter_unpack(body))
        return parts, lists

    # ── DynamoDB: 바뀌는 것 ────────────────────────────────

    def ref(self, name):
        self.tally(db_read=1)
        r = self.db.get_item(TableName=self.table, Key={"name": {"S": name}}, ConsistentRead=True).get("Item")
        return r and {"root": r["root"]["B"], "depth": int(r["depth"]["N"]), "size": int(r["size"]["N"]),
                      "sha256": r["sha256"]["B"], "method": r["method"]["S"], "avg": int(r["avg"]["N"])}

    def need(self, name):
        ref = self.ref(name)
        if not ref:
            raise SystemExit("없는 이름: " + name)
        return ref

    def item(self, name, ref):
        return {"name": {"S": name}, "root": {"B": ref["root"]}, "sha256": {"B": ref["sha256"]}, "method": {"S": ref["method"]},
                **{k: {"N": str(ref[k])} for k in ("depth", "size", "avg")}}

    def write(self, *actions):
        """모두 되거나 모두 안 된다."""
        for wait in (.05, .1, .2, .4, .8, 1.6, None):
            self.tally(db_write=1)
            try:
                return self.db.transact_write_items(TransactItems=[{k: {"TableName": self.table, **v}} for k, v in actions])
            except self.db.exceptions.TransactionCanceledException as e:
                why = {r["Code"] for r in e.response.get("CancellationReasons", [])}
                if "ConditionalCheckFailed" in why or wait is None:
                    raise Conflict("먼저 바뀌었거나, 청소 중이거나, 이미 있는 이름입니다") from None
                time.sleep(wait * (1 + random.random()))

    def gate(self, change, condition, **values):
        for wait in (.05, .1, .2, .4, .8, 1.6, None):
            self.tally(db_write=1)
            try:
                return self.db.update_item(TableName=self.table, Key={"name": {"S": GATE}}, UpdateExpression=change,
                                           ConditionExpression=condition, **({"ExpressionAttributeValues": values} if values else {}))
            except self.db.exceptions.ConditionalCheckFailedException:
                raise Conflict("올리기와 청소는 함께 할 수 없습니다. 남은 작업은 ls로 확인하세요") from None
            except self.db.exceptions.TransactionConflictException:     # 다른 트랜잭션이 이 항목을 쓰는 중. SDK가 재시도하지 않는다
                if wait is None:
                    raise
                time.sleep(wait * (1 + random.random()))

    # ── 명령 ───────────────────────────────────────────────

    def push(self, data, name, method="content", avg=65536, like=None, pause=None):
        job = time.strftime("%Y%m%dT%H%M%SZ-", time.gmtime()) + uuid.uuid4().hex[:6]
        me = {"SS": [job]}
        self.gate("ADD pushers :me", "attribute_not_exists(gc)", **{":me": me})     # 1. 청소를 막고
        try:
            old = self.ref(name)
            base = self.ref(like) if like else old
            parts, lists = self.listing(base) if base else ([], [])
            known = {h for h, _ in parts} | set(lists)
            levels = tree(data, method, avg)
            for body, pieces in levels:                                             # 2. 조각, 목록 순서로 저장하고
                view, fresh = memoryview(body), {}
                for h, at, size in pieces:
                    if h not in known:
                        fresh[h] = (at, size)
                list(self.pool.map(lambda c: self.put(c[0], bytes(view[c[1][0]:c[1][0] + c[1][1]])), fresh.items()))
                known.update(fresh)
            ref = {"root": levels[-1][1][0][0], "depth": len(levels) - 1, "size": len(data),
                   "sha256": hashlib.sha256(data).digest(), "method": method, "avg": avg}
            if pause:
                pause()
            same = {"ConditionExpression": "root = :old", "ExpressionAttributeValues": {":old": {"B": old["root"]}}} if old \
                else {"ConditionExpression": "attribute_not_exists(#n)", "ExpressionAttributeNames": {"#n": "name"}}
            self.write(("Put", {"Item": self.item(name, ref), **same}),              # 3. 마지막에 이름을 바꾼다
                       ("Update", {"Key": {"name": {"S": GATE}}, "UpdateExpression": "DELETE pushers :me",
                                   "ConditionExpression": "contains(pushers, :job)",
                                   "ExpressionAttributeValues": {":me": me, ":job": {"S": job}}}))
            return ref
        except BaseException:
            self.gate("DELETE pushers :me", "attribute_not_exists(gc)", **{":me": me})
            raise

    def pull(self, name):
        ref = self.need(name)
        parts, _ = self.listing(ref)
        data = b"".join(self.pool.map(self.get, [h for h, _ in parts]))
        if hashlib.sha256(data).digest() != ref["sha256"]:
            raise ValueError("되돌린 파일이 원본과 다름: " + name)
        return data

    def copy(self, name, new):
        """목록을 가리키는 값만 새 이름으로 적는다. 조각도 목록도 읽지 않는다."""
        ref = self.need(name)
        self.write(("ConditionCheck", {"Key": {"name": {"S": name}}, "ConditionExpression": "root = :root",
                                       "ExpressionAttributeValues": {":root": {"B": ref["root"]}}}),
                   ("Put", {"Item": self.item(new, ref), "ConditionExpression": "attribute_not_exists(#n)",
                            "ExpressionAttributeNames": {"#n": "name"}}))
        return ref

    def remove(self, name):
        """이름만 지운다. 조각은 다른 이름이 쓸 수 있으므로 건드리지 않는다."""
        self.write(("Delete", {"Key": {"name": {"S": name}}, "ConditionExpression": "attribute_exists(#n)",
                               "ExpressionAttributeNames": {"#n": "name"}}),
                   ("ConditionCheck", {"Key": {"name": {"S": GATE}}, "ConditionExpression": "attribute_not_exists(gc)"}))

    def names(self):
        pages = self.db.get_paginator("scan").paginate(TableName=self.table, ConsistentRead=True)
        return {i["name"]["S"]: i for p in pages for i in p["Items"]}

    def sweep(self, dry=False):
        """어느 이름에서도 닿지 않는 조각을 지운다. 혼자 부르면 위험하다. gc()를 쓴다."""
        live = set()
        for name in self.names():
            if name != GATE:
                parts, lists = self.listing(self.need(name))
                live |= {h.hex() for h, _ in parts} | {h.hex() for h in lists}
        dead = kept = size = 0
        for page in self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix="c/"):
            old = [o for o in page.get("Contents", []) if o["Key"][2:] not in live]
            kept += len(page.get("Contents", [])) - len(old)
            dead, size = dead + len(old), size + sum(o["Size"] for o in old)
            if old and not dry:
                r = self.s3.delete_objects(Bucket=self.bucket, Delete={"Objects": [{"Key": o["Key"]} for o in old], "Quiet": True})
                if r.get("Errors"):
                    raise RuntimeError(r["Errors"][:3])
        return {"deleted": dead, "deleted_bytes": size, "kept": kept}

    def gc(self, dry=False):
        self.gate("SET gc = :t", "attribute_not_exists(gc) AND attribute_not_exists(pushers)",
                  **{":t": {"S": time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())}})
        try:
            return self.sweep(dry)
        finally:
            self.gate("REMOVE gc", "attribute_exists(gc)")

    def unlock(self, job):
        """죽은 작업이 남긴 표시를 지운다. 정말 끝난 작업인지 먼저 확인한다."""
        if job == "gc":
            self.gate("REMOVE gc", "attribute_exists(gc)")
        else:
            self.gate("DELETE pushers :me", "contains(pushers, :job)", **{":me": {"SS": [job]}, ":job": {"S": job}})


def human(n):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or unit == "TiB":
            return f"{n:,.0f} {unit}" if unit == "B" else f"{n:,.1f} {unit}"
        n /= 1024


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    a = s.add_parser("push"); a.add_argument("file"); a.add_argument("name"); a.add_argument("--like")
    a.add_argument("--method", choices=["content", "fixed"], default="content"); a.add_argument("--avg", type=int, default=65536)
    a = s.add_parser("pull"); a.add_argument("name"); a.add_argument("file")
    a = s.add_parser("copy"); a.add_argument("name"); a.add_argument("new")
    a = s.add_parser("rm"); a.add_argument("name")
    a = s.add_parser("gc"); a.add_argument("--dry-run", action="store_true")
    a = s.add_parser("unlock"); a.add_argument("job")
    s.add_parser("ls")
    o = p.parse_args()
    if getattr(o, "avg", 65536) not in [1 << b for b in range(12, 25)]:
        p.error("--avg는 4096부터 16777216까지의 2의 거듭제곱")
    if GATE in (getattr(o, "name", ""), getattr(o, "new", "")):
        p.error("쓸 수 없는 이름")
    st = Store()
    t = time.perf_counter()
    try:
        if o.cmd == "push":
            data = open(o.file, "rb").read()
            r = st.push(data, o.name, o.method, o.avg, o.like)
            c = st.count
            print(f"{o.name}: 파일 {human(r['size'])}, 보낸 양 {human(c['sent'])}, S3 PUT {c['put']:,}번(이미 있던 조각 {c['already']:,}), GET {c['get']:,}번")
        elif o.cmd == "pull":
            data = st.pull(o.name)
            with open(o.file + ".part", "wb") as f:
                f.write(data)
            os.replace(o.file + ".part", o.file)
            print(f"{o.file}: {human(len(data))}, S3 GET {st.count['get']:,}번, sha256 {hashlib.sha256(data).hexdigest()[:16]}… 원본과 같음")
        elif o.cmd == "copy":
            r = st.copy(o.name, o.new)
            print(f"{o.new}: {human(r['size'])} 복사, S3 요청 {st.count['put'] + st.count['get']}번, DynamoDB 읽기 {st.count['db_read']}번과 쓰기 {st.count['db_write']}번")
        elif o.cmd == "ls":
            for n, i in sorted(st.names().items()):
                if n == GATE:
                    for j in i.get("pushers", {}).get("SS", []) + (["gc"] if "gc" in i else []):
                        print("진행 중인 작업:", j)
                else:
                    print(f"{i['root']['B'].hex()[:12]}  {human(int(i['size']['N'])):>12}  {n}")
        elif o.cmd == "rm":
            st.remove(o.name)
            print("이름을 지움:", o.name)
        elif o.cmd == "gc":
            r = st.gc(o.dry_run)
            print(f"{'지울' if o.dry_run else '지운'} 조각 {r['deleted']:,}개({human(r['deleted_bytes'])}), 남긴 조각 {r['kept']:,}개")
        else:
            st.unlock(o.job)
            print("표시를 지움:", o.job)
    except Conflict as e:
        sys.exit(f"거절: {e}")
    print(f"걸린 시간 {time.perf_counter() - t:.2f}초", file=sys.stderr)


if __name__ == "__main__":
    main()
