"""쓴 벡터가 검색에 보일 때까지의 시간. 같은 벡터로 쉬지 않고 검색해 자기 자신이 나오는 때를 찾는다.

보인 시각은 '마지막으로 안 보인 검색을 보낸 때'와 '처음 보인 검색의 답을 받은 때' 사이다. 구간으로 적는다.
"""
import json, sys, time
import numpy as np
from lab import *

check_account(); ddb, s3v = clients(); v = np.load(WORK / "fresh.npy"); ids = json.loads((WORK / "fresh.json").read_text()); pc = time.perf_counter
N = int(sys.argv[1]) if len(sys.argv) > 1 else 200
for i in range(N):
    for svc in (("ddb", "s3") if i % 2 else ("s3", "ddb")):
        key = "fresh_" + ids[i]; q = ddb_vec(v[i]) if svc == "ddb" else s3_vec(v[i])
        if svc == "ddb":
            it = item(key, "fresh", "rest", "t00", v[i]); w0 = pc(); ddb.put_item(TableName=TABLE, Item=it)
        else: w0 = pc(); s3v.put_vectors(vectorBucketName=BUCKET, indexName=S3IDX, vectors=[{"key": key, "data": q, "metadata": {"grp": "rest", "topic": "t00"}}])
        ack = pc(); miss, polls = None, 0
        while True:
            a = pc(); polls += 1
            r = [x["Item"]["id"]["S"] for x in ddb.search_vectors(TableName=TABLE, IndexName=IDX_ALL, SearchVector=q, TopK=10, ProjectionExpression="id")["SearchResults"]] if svc == "ddb" else [x["key"] for x in s3v.query_vectors(vectorBucketName=BUCKET, indexName=S3IDX, queryVector=q, topK=10)["vectors"]]
            b = pc()
            if key in r: break
            miss = a
            if b - ack > 120: b = None; break
        ms = lambda x: None if x is None else round((x - ack) * 1e3, 2)
        append("fresh.jsonl", [{"i": i, "svc": svc, "write_ms": round((ack - w0) * 1e3, 2), "last_miss_sent_ms": ms(miss), "first_hit_sent_ms": ms(a), "first_hit_received_ms": ms(b), "polls": polls, "load": round(load5(), 2), "t": now()}])
