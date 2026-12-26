"""같은 질문을 두 서비스에 번갈아 보내고, 돌려받은 ID와 걸린 시간, 알려 준 사용량을 한 줄씩 적는다.

  measure.py pilot10k|main|question|filter|topk|repeat|connect|cold
질문 100개가 한 묶음이다. 묶음 앞뒤의 1분 부하가 LOAD_MAX(기본 8, CPU 16개의 절반)를 넘으면 그 묶음을 버리고 다시 잰다(최대 3번).
"""
import json, os, socket, sys, time
import numpy as np
from lab import *

LOAD_MAX = float(os.environ.get("LOAD_MAX", 8)); phase = sys.argv[1]
check_account(); ddb, s3v = clients(); wire = {}
for c in (ddb, s3v):                                   # SDK의 직렬화와 서명을 뺀 시간도 함께 남긴다
    c.meta.events.register_last("before-send.*", lambda **k: wire.__setitem__("a", time.perf_counter()))
    c.meta.events.register_first("response-received.*", lambda **k: wire.__setitem__("b", time.perf_counter()))


def call(svc, vec, k=10, cond=None, val=None, index=IDX_ALL, client=None):
    wire.clear(); r = {"svc": svc}
    if svc == "s3":
        kw = {"filter": {cond: {"$eq": val}}} if cond else {}; f = lambda: (client or s3v).query_vectors(vectorBucketName=BUCKET, indexName=S3IDX, queryVector=vec, topK=k, returnDistance=True, **kw)
    else:
        kw = {"SearchConditionExpression": "#a = :v", "ExpressionAttributeNames": {"#a": cond}, "ExpressionAttributeValues": {":v": {"S": val}}} if cond else {}
        f = lambda: (client or ddb).search_vectors(TableName=TABLE, IndexName=index, SearchVector=vec, TopK=k, ProjectionExpression="id", ReturnConsumedCapacity="TOTAL", **kw)
    t = time.perf_counter()
    try: x = f()
    except Exception as e: return r | {"ms": round((time.perf_counter() - t) * 1e3, 2), "err": type(e).__name__ + ": " + str(e)[:200]}
    r["ms"] = round((time.perf_counter() - t) * 1e3, 2)
    if "a" in wire and "b" in wire: r["wire"] = round((wire["b"] - wire["a"]) * 1e3, 2)
    if svc == "s3": r["ids"] = [v["key"] for v in x["vectors"]]
    else: r["ids"] = [v["Item"]["id"]["S"] for v in x["SearchResults"]]; r["bytes"] = x["ConsumedCapacity"]["VectorSearchRequestBytes"]
    return r


def blocks(name, vecs, plan):
    """plan(i)는 질문 i에 할 호출 목록. 질문마다 순서를 돌려 어느 쪽도 늘 먼저 가지 않게 한다."""
    call("ddb", ddb_vec(vecs[0])); call("s3", s3_vec(vecs[0]))      # 연결을 먼저 맺는다. 기록하지 않는다
    for s in range(0, len(vecs), 100):
        qs = range(s, min(s + 100, len(vecs))); ready = {i: (ddb_vec(vecs[i]), s3_vec(vecs[i])) for i in qs}
        for attempt in range(1, 4):
            for _ in range(20):
                if load5() <= LOAD_MAX: break
                time.sleep(15)
            l0, rows = load5(), []
            for i in qs:
                p = plan(i); p = p[i % len(p):] + p[:i % len(p)]
                rows += [{"q": i, "tag": tag, **call(svc, ready[i][svc == "s3"], **kw)} for tag, svc, kw in p]
            l1 = load5(); ok = max(l0, l1) <= LOAD_MAX
            append("blocks.jsonl", [{"t": now(), "phase": name, "from": s, "attempt": attempt, "load": [round(l0, 2), round(l1, 2)], "used": ok or attempt == 3}])
            if ok or attempt == 3: append(f"{name}.jsonl", rows); break
    print(name, "끝", now())


para = np.load(WORK / "para.npy"); both = lambda i: [("ddb", "ddb", {}), ("s3", "s3", {})]
if phase == "pilot10k": blocks("pilot10k", para[:1000], both)
if phase == "main": blocks("main", para, both)
if phase == "repeat": blocks("repeat", para[:1000], both)
if phase == "question": blocks("question", np.load(WORK / "questions.npy"), both)
if phase == "topk": blocks("topk", para[:100], lambda i: [(f"{s}-{k}", s, {"k": k}) for k in (1, 10, 50, 100) for s in ("ddb", "s3")])
if phase == "filter":
    T = json.loads((WORK / "truth.json").read_text())
    def plan(i):
        p = []
        for g in ("g5", "g100", "g1k", "g10k", "g50k"):
            p += [(f"inline-{g}", "ddb", {"cond": "grp", "val": g}), (f"hash-{g}", "ddb", {"cond": "grp", "val": g, "index": IDX_GRP}), (f"s3-{g}", "s3", {"cond": "grp", "val": g})]
        for n in ("far", "near"): p += [(f"inline-{n}", "ddb", {"cond": "topic", "val": T[f"{n}_topic"][i]}), (f"s3-{n}", "s3", {"cond": "topic", "val": T[f"{n}_topic"][i]})]
        return p
    blocks("filter", para[:1000], plan)
if phase == "connect":
    rows = []
    for host in (f"dynamodb.{REGION}.amazonaws.com", f"s3vectors.{REGION}.api.aws"):
        for _ in range(50):
            ip = socket.getaddrinfo(host, 443, socket.AF_INET)[0][4]; t = time.perf_counter(); s = socket.create_connection(ip, 5); rows.append({"host": host, "tcp_ms": round((time.perf_counter() - t) * 1e3, 3)}); s.close(); time.sleep(0.05)
    append("connect.jsonl", rows)
if phase == "cold":
    # 새 클라이언트로 처음 부른 것과 이어서 부른 것을 나눈다. IDLE초 쉬고 다시 한다
    idle, rounds, at = int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    for r in range(rounds):
        if r or idle: time.sleep(idle)
        order = ["ddb", "s3"] if r % 2 else ["s3", "ddb"]; rows = []
        for svc in order:
            c = clients()[svc == "s3"]
            for n in range(10):
                i = at + r * 10 + n; x = call(svc, (ddb_vec, s3_vec)[svc == "s3"](para[i]), client=c); rows.append({"t": now(), "idle": idle, "round": r, "n": n, "q": i, "load": round(load5(), 2), "ms": x["ms"], "svc": svc, "err": x.get("err")})
        append("cold.jsonl", rows)
