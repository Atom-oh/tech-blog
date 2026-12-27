"""테이블과 벡터 저장소를 만들고 데이터를 넣는다. 네트워크 자원과 IAM 역할은 만들지 않는다.

  up.py create           DynamoDB 온디맨드 테이블(인덱스 없음), S3 벡터 버킷과 인덱스
  up.py load FROM TO     base[FROM:TO]를 두 곳에 똑같이 넣는다
  up.py index all|by-grp 이미 데이터가 있는 테이블에 벡터 인덱스를 추가하고 ACTIVE까지 잰다
  up.py size             DescribeTable이 알려 주는 크기를 적는다(약 6시간마다 갱신)
  up.py verify N         양쪽 개수와 저장된 값, 자기 자신 찾기를 확인한다
"""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from lab import *

check_account(); ddb, s3v = clients(retries=8); cmd = sys.argv[1]


def base(): return np.load(WORK / "base.npy"), json.loads((WORK / "base.json").read_text())


def create():
    ddb.create_table(TableName=TABLE, BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
                     AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}], Tags=[{"Key": k, "Value": v} for k, v in TAG.items()])
    s3v.create_vector_bucket(vectorBucketName=BUCKET, tags=TAG)
    s3v.create_index(vectorBucketName=BUCKET, indexName=S3IDX, dataType="float32", dimension=1024, distanceMetric="cosine", tags=TAG)
    ddb.get_waiter("table_exists").wait(TableName=TABLE)
    i = s3v.get_index(vectorBucketName=BUCKET, indexName=S3IDX)["index"]
    append("setup.jsonl", [{"t": now(), "what": "s3 index", **{k: i.get(k) for k in ("dimension", "distanceMetric", "dataType", "indexMode")}}]); print(i.get("indexMode"))


def load(a, b):
    v, m = base(); tot = {"wcu": 0.0, "vec": 0.0, "retry": 0}

    def put_ddb(s):
        req = [{"PutRequest": {"Item": item(m["id"][i], m["title"][i], m["grp"][i], m["topic"][i], v[i])}} for i in range(s, min(s + 25, b))]
        n = 0
        while req:
            r = ddb.batch_write_item(RequestItems={TABLE: req}, ReturnConsumedCapacity="INDEXES")
            for c in r["ConsumedCapacity"]:
                tot["wcu"] += c["CapacityUnits"]; tot["vec"] += sum(x.get("VectorWriteRequestBytes", 0) for x in c.get("VectorIndexes", {}).values())
            req = r.get("UnprocessedItems", {}).get(TABLE, [])          # 처리하지 못한 항목은 조용히 버려지지 않게 다시 보낸다
            if req: n += 1; tot["retry"] += 1; time.sleep(min(0.1 * 2 ** n, 5))

    def put_s3(s):
        s3v.put_vectors(vectorBucketName=BUCKET, indexName=S3IDX, vectors=[{"key": m["id"][i], "data": s3_vec(v[i]), "metadata": {"grp": m["grp"][i], "topic": m["topic"][i]}} for i in range(s, min(s + 500, b))])

    t = time.time()
    with ThreadPoolExecutor(4) as ex: list(ex.map(put_s3, range(a, b, 500)))
    ts = time.time() - t; t = time.time()
    with ThreadPoolExecutor(12) as ex: list(ex.map(put_ddb, range(a, b, 25)))
    row = {"t": now(), "what": f"load {a}-{b}", "s3_s": round(ts, 1), "ddb_s": round(time.time() - t, 1), "ddb_wcu": tot["wcu"], "ddb_vector_write_bytes": tot["vec"], "unprocessed_rounds": tot["retry"]}
    append("setup.jsonl", [row]); print(row)


def index(name):
    schema = [{"AttributeName": "grp", "SearchSchemaElementType": "HASH"}] if name == IDX_GRP else [{"AttributeName": a, "SearchSchemaElementType": "INLINE_FILTER"} for a in ("grp", "topic")]
    attrs = [{"AttributeName": a, "AttributeType": "S"} for a in ("id", "grp", "topic")]
    c = {"IndexName": name, "VectorAttribute": {"AttributeName": "emb"}, "SearchSchema": schema, "Projection": {"ProjectionType": "KEYS_ONLY"}, "Dimensions": 1024, "DistanceFunction": "COSINE"}
    t = time.time(); used = attrs if name != IDX_GRP else attrs[:2]
    try: ddb.update_table(TableName=TABLE, AttributeDefinitions=used, VectorIndexUpdates=[{"Create": c}])
    except ddb.exceptions.ClientError as e:
        print("속성 정의 없이 다시 시도:", e.response["Error"]["Message"][:300]); ddb.update_table(TableName=TABLE, VectorIndexUpdates=[{"Create": c}])
    while True:
        x = next(i for i in ddb.describe_table(TableName=TABLE)["Table"]["VectorIndexes"] if i["IndexName"] == name)
        if x["IndexStatus"] == "ACTIVE" and not x.get("Backfilling"): break
        time.sleep(5)
    row = {"t": now(), "what": f"index {name}", "active_s": round(time.time() - t), "poll_s": 5}; append("setup.jsonl", [row]); print(row)


def size():
    t = ddb.describe_table(TableName=TABLE)["Table"]
    row = {"t": now(), "what": "size", "table_bytes": t["TableSizeBytes"], "items": t["ItemCount"], "indexes": {i["IndexName"]: [i["IndexSizeBytes"], i["ItemCount"]] for i in t["VectorIndexes"]}}; append("setup.jsonl", [row]); print(row)


def verify(n):
    v, m = base(); cnt = 0; kw = {}
    from collections import Counter; seen = []
    while True:
        r = s3v.list_vectors(vectorBucketName=BUCKET, indexName=S3IDX, maxResults=1000, **kw); seen += [x["key"] for x in r["vectors"]]
        if not r.get("nextToken"): break
        kw = {"nextToken": r["nextToken"]}
    def seg(s):
        c, k = 0, {}
        while True:
            r = ddb.scan(TableName=TABLE, Select="COUNT", Segment=s, TotalSegments=8, **k); c += r["Count"]
            if "LastEvaluatedKey" not in r: return c
            k = {"ExclusiveStartKey": r["LastEvaluatedKey"]}
    with ThreadPoolExecutor(8) as ex: cnt = sum(ex.map(seg, range(8)))
    rng = np.random.default_rng(1); pick = rng.choice(n, 200, replace=False); same = {"ddb_value": 0, "s3_value": 0, "ddb_self": 0, "s3_self": 0}
    u = v.astype(np.float64); worst = {"ddb": 0.0, "s3": 0.0}
    for i in pick:
        k = m["id"][i]
        it = ddb.get_item(TableName=TABLE, Key={"id": {"S": k}})["Item"]; same["ddb_value"] += np.array_equal(np.array([float(x["N"]) for x in it["emb"]["L"]], dtype=np.float32), v[i])
        g = s3v.get_vectors(vectorBucketName=BUCKET, indexName=S3IDX, keys=[k], returnData=True)["vectors"][0]; same["s3_value"] += np.array_equal(np.array(g["data"]["float32"], dtype=np.float32), v[i])
        a = ddb.search_vectors(TableName=TABLE, IndexName=IDX_ALL, SearchVector=ddb_vec(v[i]), TopK=10)["SearchResults"]
        b = s3v.query_vectors(vectorBucketName=BUCKET, indexName=S3IDX, queryVector=s3_vec(v[i]), topK=10, returnDistance=True)["vectors"]
        same["ddb_self"] += a[0]["Item"]["id"]["S"] == k; same["s3_self"] += b[0]["key"] == k
        pos = {x: j for j, x in enumerate(m["id"])} if not hasattr(verify, "pos") else verify.pos; verify.pos = pos
        loc = lambda key: 1 - u[i] @ u[pos[key]] / np.linalg.norm(u[i]) / np.linalg.norm(u[pos[key]])
        worst["ddb"] = max([worst["ddb"]] + [abs(x["Score"] - loc(x["Item"]["id"]["S"])) for x in a]); worst["s3"] = max([worst["s3"]] + [abs(x["distance"] - loc(x["key"])) for x in b])
    row = {"t": now(), "what": "verify", "expected": n, "ddb_count": cnt, "s3_count": len(set(seen)), "sample": 200, **{k: int(x) for k, x in same.items()}, "max_distance_diff": worst}
    append("setup.jsonl", [row]); print(json.dumps(row))


{"create": create, "size": size, "load": lambda: load(int(sys.argv[2]), int(sys.argv[3])), "index": lambda: index(sys.argv[2]), "verify": lambda: verify(int(sys.argv[2]))}[cmd]()
