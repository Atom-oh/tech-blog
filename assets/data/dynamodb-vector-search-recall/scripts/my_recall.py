"""내 DynamoDB 테이블의 벡터 인덱스가 진짜 가까운 10개 중 몇 개를 찾는지 잰다. 읽기만 한다.

  python my_recall.py 테이블 인덱스 [질문 수=200]

테이블을 한 번 끝까지 읽어(Scan 요금이 든다) 정답을 계산한다. 저장된 항목을 질문으로 쓰고, 자기 자신은 답에서 뺀다.
파티션 키가 있는 인덱스와 벡터 100만 개가 넘는 테이블은 다루지 않는다. 메모리는 벡터 10만 개(1,024차원)에서 약 2GB를 썼고, 벡터 수에 비례해 는다.
"""
import sys
import boto3, numpy as np

K, EPS, LIMIT = 10, 1e-6, 1_000_000


def distances(fn, q, base):
    """작을수록 가깝다. DynamoDB의 거리 함수 세 가지와 같은 순서가 되게 한다."""
    if fn == "COSINE": return 1 - base @ q / (np.linalg.norm(base, axis=1) * np.linalg.norm(q))
    if fn == "EUCLIDEAN": return np.linalg.norm(base - q, axis=1)
    return -(base @ q)


def recall(found, dist, me, k=K):
    """found: 서비스가 준 항목 번호. 진짜 k번째보다 멀지 않으면 맞은 것이다(동점 인정)."""
    d = dist.copy(); d[me] = np.inf; kth = np.partition(d, k - 1)[k - 1]
    return sum(d[i] <= kth + EPS for i in [i for i in dict.fromkeys(found) if i != me][:k]) / k


def main(table, index, n=200):
    ddb = boto3.client("dynamodb"); t = ddb.describe_table(TableName=table)["Table"]
    ix = next((i for i in t.get("VectorIndexes", []) if i["IndexName"] == index), None)
    if not ix or ix["IndexStatus"] != "ACTIVE" or ix.get("Backfilling"): sys.exit("쓸 수 있는 벡터 인덱스가 없습니다")
    if any(s["SearchSchemaElementType"] == "HASH" for s in ix.get("SearchSchema", [])): sys.exit("파티션 키가 있는 인덱스는 지원하지 않습니다")
    if t["ItemCount"] > LIMIT: sys.exit("항목이 너무 많습니다. 표본 테이블로 재세요")
    keys, attr = [k["AttributeName"] for k in t["KeySchema"]], ix["VectorAttribute"]["AttributeName"]; ident = lambda it: tuple(str(it[k]) for k in keys)
    names = {f"#n{i}": a for i, a in enumerate([*keys, attr])}; ids, vecs, rru = [], [], 0.0
    for page in ddb.get_paginator("scan").paginate(TableName=table, ProjectionExpression=",".join(names), ExpressionAttributeNames=names, ReturnConsumedCapacity="TOTAL"):
        rru += page["ConsumedCapacity"]["CapacityUnits"]
        for it in page["Items"]:
            if "L" in it.get(attr, {}): ids.append(ident(it)); vecs.append(np.array([x["N"] for x in it[attr]["L"]], dtype=np.float32))
    if len(ids) <= K: sys.exit("벡터가 너무 적습니다")
    base = np.stack(vecs).astype(np.float64); where = {k: i for i, k in enumerate(ids)}; score, size = [], []
    for me in np.random.default_rng(0).choice(len(ids), min(n, len(ids)), replace=False):
        r = ddb.search_vectors(TableName=table, IndexName=index, SearchVector=[{"N": str(x)} for x in vecs[me]], TopK=K + 1, ReturnConsumedCapacity="TOTAL")
        score.append(recall([where[ident(x["Item"])] for x in r["SearchResults"] if ident(x["Item"]) in where], distances(ix["DistanceFunction"], base[me], base), me)); size.append(r["ConsumedCapacity"]["VectorSearchRequestBytes"])
    s = np.array(score); b = [np.random.default_rng(i).choice(s, len(s)).mean() for i in range(2000)]
    print(f"벡터 {len(ids):,}개, 질문 {len(s)}개, 거리 {ix['DistanceFunction']}")
    print(f"recall@10  {s.mean():.2%}  (95% 구간 {np.percentile(b, 2.5):.2%}~{np.percentile(b, 97.5):.2%})")
    print(f"10개를 모두 맞힌 질문  {(s > 1 - 1e-9).mean():.1%}   가장 나쁜 질문  10개 중 {round(s.min() * 10)}개")
    print(f"검색 한 번에 처리한 양  평균 {np.mean(size) / 1024:,.0f} KB   정답을 만들며 읽은 양  {rru:,.0f} RRU")


if __name__ == "__main__":
    if len(sys.argv) < 3: sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 200)
