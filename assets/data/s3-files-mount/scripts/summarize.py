#!/usr/bin/env python3
"""원자료를 요약한다. 사용법: summarize.py <measured 폴더> > summary.json"""
import json, statistics as st, sys
from collections import defaultdict
from pathlib import Path

D = Path(sys.argv[1])
ARM, REQ, DISK = .0000133334, 2e-7, 3.52e-8     # Lambda 서울 단가(달러): GB-초, 요청, 512MB를 넘는 /tmp의 GB-초


def rows(name):
    return [json.loads(l) for l in (D / name).read_text().splitlines()]


def stat(v, digits=4):
    v = sorted(v)
    return {"n": len(v), "median": round(st.median(v), digits), "min": round(v[0], digits), "max": round(v[-1], digits)}


def by(rs, *keys):
    g = defaultdict(list)
    for r in rs:
        g[" ".join(str(r[k]) for k in keys)].append(r)
    return g


def source(r):
    """파일 크기의 90% 이상이 온 쪽"""
    for k in ("from_s3", "from_nfs"):
        if r[k] >= .9 * r["bytes"]:
            return k[5:]
    return "ram"


def count(vs):
    c = defaultdict(int)
    for v in vs:
        c[str(v)] += 1
    return dict(c)


S = {}
S["read"] = {k: {"ms": stat([r["sec"] * 1000 for r in g], 1), "source": count(map(source, g))} for k, g in by(rows("read.jsonl"), "cond", "size", "read").items()}
S["read_gap_sec"] = stat([r["gap"] for r in rows("read.jsonl") if "gap" in r], 1)
S["part"] = {k: {"ms": stat([r["sec"] * 1000 for r in g], 1), "source": count(map(source, g)), "received": stat([r["from_nfs"] + r["from_s3"] for r in g], 0)} for k, g in by(rows("part.jsonl"), "cond", "buf").items()}
S["export"] = {k: stat([r["sec"] for r in g], 1) for k, g in by(rows("export.jsonl"), "size").items()}
S["repeat"] = {k: {"writes": count(r["writes"] for r in g), "versions": count(r["versions"] for r in g), "after_last_write": stat([r["after_last_write"] for r in g], 1),
                   "first_version_after": stat([r["first_version_after"] for r in g], 0),
                   "version_times": [st.median(x) for x in zip(*[[v[0] for v in r["version_at_and_content"]] for r in g])]} for k, g in by(rows("repeat.jsonl"), "kind", "gap").items()}
S["import"] = {f"{k} {m}": stat([r[m] for r in g], 2) for k, g in by(rows("import.jsonl"), "case", "size").items() for m in ("default", "nocache")}
S["lookup"] = {k: stat([r["sec"] for r in g], 2) for k, g in by(rows("lookup.jsonl"), "case").items()}
S["folder"] = {k: stat([r["sec"] * 1000 for r in g], 0) for k, g in by(rows("folder.jsonl"), "case").items()}
S["conflict"] = {k: count(json.dumps({x: r[x] for x in ("folder_end", "s3_latest", "s3_history", "lost_found")}, ensure_ascii=False) for r in g) for k, g in by(rows("conflict.jsonl"), "case").items()}


def usd(r):
    gbs = r["billed_ms"] / 1000
    disk = 1.5 * DISK * gbs if r["way"] == "tmp" else 0     # /tmp 2,048MB 가운데 무료 512MB를 뺀 1.5GB. 쓰는 방법에만 더한다
    return gbs * r["mem"] / 1024 * ARM + REQ + disk


def lam(name):
    return {k: {"sec": stat([r["duration_ms"] / 1000 for r in g], 3), "billed_sec": stat([r["billed_ms"] / 1000 for r in g], 3), "max_mb": stat([r["max_mb"] for r in g], 0),
                   "init_ms": stat([r["init_ms"] for r in g if r["init_ms"]] or [0], 0), "usd_per_1000": round(st.median(map(usd, g)) * 1000, 4),
                   "bytes": count(r["bytes"] for r in g), "crc": count(r["crc"] for r in g) if g[0]["part"] == 0 else None} for k, g in by(rows(name), "kind", "mem", "way", "part").items()}


S["lambda"] = lam("lambda.jsonl")                       # 함수 역할에 s3:ListBucket이 있음
S["lambda_no_list"] = lam("lambda-no-listbucket.jsonl")  # 없음. 나머지 조건은 같음
S["pair"] = {"see_ms": stat([r["sec"] * 1000 for r in rows("pair.jsonl") if r["kind"] == "see"], 1),
             "both": count(json.dumps({x: r[x] for x in ("folder_end", "s3_history", "lost_found")}) for r in rows("pair.jsonl") if r["kind"] == "both")}
S["lock"] = {k: {"expected": sum(r["adds"] for r in g) // len({r["round"] for r in g}), "final": sorted({r["round"]: int(r["final"]) for r in g}.values()), "broken_reads": sum(r["broken_reads"] for r in g)} for k, g in by(rows("lock.jsonl"), "how").items()}

# 요금: CloudWatch가 센 바이트와 작업 수에 서울 단가를 곱한다. 쉬는 동안의 메타데이터 읽기는 뺀다
READ, WRITE, STORE, GET, PUT, G = .03, .07, .33, 3.5e-7, 4.5e-6, 1 << 30
m = {r["phase"]: r for r in rows("small-metrics.jsonl")}
idle = m["idle"]["MetadataReadBytes"]["bytes"]
N = 1000
rd, wr = m["read"], m["write"]
read1 = (rd["DataReadBytes"]["bytes"] + rd["MetadataReadBytes"]["bytes"] - idle) / N / G * READ
write1 = ((wr["DataWriteBytes"]["bytes"] + wr["MetadataWriteBytes"]["bytes"]) * WRITE + (wr["MetadataReadBytes"]["bytes"] - idle) * READ) / N / G
# 동기화는 지표에 잡히지 않아 문서의 최소 단위(데이터 32KiB, 메타데이터 4KiB)로 계산한다
export1 = (32768 + 4096) / G * READ + PUT
import1 = (32768 + 4096) / G * WRITE + GET
S["price"] = {"billed_bytes_per_4KiB_read": rd["DataReadBytes"]["bytes"] // N, "billed_bytes_per_4KiB_write": wr["DataWriteBytes"]["bytes"] // N, "big_read_billed_data_bytes": m["big-read"]["DataReadBytes"]["bytes"],
              "usd_per_million_4KiB": {"read_folder": round(read1 * 1e6, 2), "read_s3": round(GET * 1e6, 2), "first_import": round(import1 * 1e6, 2), "write_folder": round(write1 * 1e6, 2), "write_folder_with_export": round((write1 + export1) * 1e6, 2), "write_s3": round(PUT * 1e6, 2)},
              "usd_month_million_4KiB_files": {"s3files_10KiB_minimum": round(10240 * 1e6 / G * STORE, 2), "s3": round(4096 * 1e6 / G * .025, 2)},
              "usd_per_1000_reads_of_1GiB": {"s3files_data_without_permission": round(1000 * READ, 2)}}
rq = json.loads((D / "requests.json").read_text())
S["requests"] = rq
S["price"]["usd_per_1000_reads_of_1GiB"]["s3_get_folder"] = round(1000 * rq["folder_reads"]["after mount8 by-function"]["requests_per_GiB"] * GET, 2)
S["price"]["usd_per_1000_reads_of_1GiB"]["s3files_metadata_with_permission"] = round(1000 * rq["folder_reads"]["after mount8 by-function"]["requests_per_GiB"] * 4096 / G * READ, 2)   # 직접 읽기는 요청마다 메타데이터 읽기 4KiB
S["price"]["usd_per_1000_reads_of_1GiB"]["s3_get_tmp_8MiB_parts"] = round(1000 * 128 * GET, 3)
print(json.dumps(S, ensure_ascii=False, indent=1))
