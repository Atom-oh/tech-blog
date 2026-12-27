"""원자료를 정답과 견줘 summary.json을 만든다. AWS를 부르지 않는다. 사용법: python analyze.py "$WORKDIR" > summary.json"""
import json, re, sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np

W = Path(sys.argv[1]); O = W / "out"; EPS, K, B = 1e-6, 10, 10_000
GB = 1024 ** 3
PRICE = {"ddb_search_gb": 0.00217, "ddb_vwrite_gb": 0.56576, "ddb_wru": 0.68e-6, "ddb_storage_gb": 0.27075,
         "ddb_rru": 0.1355e-6, "ddb_ia_search_gb": 0.00273, "ddb_ia_storage_gb": 0.1083, "s3_request": 2.7e-6, "s3_gb_t1": 4.278e-6, "s3_gb_t2": 2.139e-6, "s3_gb_t3": 0.428e-6, "s3_put_gb": 0.219, "s3_storage_gb": 0.066}


def read(n): p = O / n; return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []
def boot(x, f=np.mean, seed=20261226):
    x = np.asarray(x, float); r = np.random.default_rng(seed); s = [f(x[r.integers(0, len(x), len(x))]) for _ in range(B)]; return [round(float(v), 5) for v in np.percentile(s, [2.5, 97.5])]
def lat(rows, key="ms"):
    """100개 묶음을 단위로 다시 뽑아 p50과 p99의 구간을 구한다."""
    g = defaultdict(list); [g[r["q"] // 100].append(r[key]) for r in rows if key in r]; g = [np.array(v) for v in g.values()]; a = np.concatenate(g); r = np.random.default_rng(20261226)
    s = np.array([np.percentile(np.concatenate([g[i] for i in r.integers(0, len(g), len(g))]), [50, 99]) for _ in range(2000)])
    return {"n": len(a), "p50": round(float(np.percentile(a, 50)), 1), "p99": round(float(np.percentile(a, 99)), 1), "max": round(float(a.max()), 1),
            "p50_ci": [round(float(v), 1) for v in np.percentile(s[:, 0], [2.5, 97.5])], "p99_ci": [round(float(v), 1) for v in np.percentile(s[:, 1], [2.5, 97.5])]}


# 같은 묶음을 여러 번 쟀으면 마지막 것이 남은 자료다. 지연은 앞뒤 부하가 모두 8 이하인 묶음만 쓴다
LOAD = {(b["phase"], b["from"]): max(b["load"]) for b in read("blocks.jsonl") if b.get("used", True)}
def quiet(rows, phase): return [r for r in rows if "err" not in r and LOAD.get((phase, r["q"] // 100 * 100), 99) <= 8]
def lat_or_none(rows, key="ms"): return lat(rows, key) if len(rows) >= 200 else {"n": len(rows), "note": "부하가 낮은 묶음이 모자람"}


meta = json.loads((W / "base.json").read_text()); pos = {k: i for i, k in enumerate(meta["id"])}; T = json.loads((W / "truth.json").read_text())
unit = lambda x: x.astype(np.float64) / np.linalg.norm(x.astype(np.float64), axis=1, keepdims=True)
base, para, ques = (unit(np.load(W / f"{n}.npy")) for n in ("base", "para", "questions"))


def hits(rows, truth, vecs, allowed=None):
    """질문마다 맞은 비율, 돌려받은 개수, 필터를 어긴 개수."""
    rec, got, bad = {}, {}, 0
    for r in rows:
        if "err" in r: continue
        d10, ids = truth["dist"][r["q"]], [pos[k] for k in r["ids"]]; ids = list(dict.fromkeys(ids))
        d = 1 - base[ids] @ vecs[r["q"]] if ids else np.array([])
        ok = [allowed is None or allowed(r["q"], i) for i in ids]; bad += len(ok) - sum(ok)
        rec[r["q"]] = min(sum(1 for x, o in zip(d, ok) if o and x <= d10[-1] + EPS), len(d10)) / len(d10); got[r["q"]] = len(ids)
    return rec, got, bad


def pair(rows, truth, vecs, phase, a="ddb", b="s3", allowed=None):
    out, rec = {}, {}
    for t in (a, b):
        sub = [r for r in rows if r["tag"] == t]; rec[t], got, bad = hits(sub, truth, vecs, allowed); v = list(rec[t].values())
        out[t] = {"n": len(v), "errors": sum("err" in r for r in sub), "recall": round(float(np.mean(v)), 5), "recall_ci": boot(v), "perfect_share": round(float(np.mean(np.array(v) >= 1 - 1e-9)), 5),
                  "hits_hist": dict(sorted(Counter(round(x * len(truth["dist"][0])) for x in v).items())), "returned": dict(sorted(Counter(got.values()).items())), "wrong_filter": bad, "latency": lat_or_none(quiet(sub, phase)), "latency_all_load": lat([r for r in sub if "err" not in r])}
        if any("wire" in r for r in sub): out[t]["wire"] = lat_or_none(quiet(sub, phase), "wire")
        by = [r["bytes"] for r in sub if "bytes" in r]
        if by: out[t]["bytes"] = {"mean": round(float(np.mean(by))), "min": min(by), "median": float(np.median(by)), "max": max(by)}; out[t]["usd_per_million"] = round(float(np.mean(by)) / GB * PRICE["ddb_search_gb"] * 1e6, 3)
    q = sorted(rec[a].keys() & rec[b].keys()); d = [rec[a][i] - rec[b][i] for i in q]; ci = boot(d)
    out["recall_diff"] = {"mean": round(float(np.mean(d)), 5), "ci": ci, "zero_inside": ci[0] <= 0 <= ci[1]}
    return out


def misses(rows, truth, vecs, tag):
    """결과를 본 뒤 더한 계산. 틀린 답이 실제로는 몇 등이었는지, 진짜 1등을 놓친 질문이 있는지 본다."""
    rank, gap, first, wrong = [], [], 0, 0
    for r in rows:
        if r["tag"] != tag or "err" in r: continue
        d10 = truth["dist"][r["q"]]; ids = [pos[k] for k in r["ids"]]; d = 1 - base[ids] @ vecs[r["q"]]; bad = d[d > d10[-1] + EPS]
        first += not (d <= d10[0] + EPS).any()
        if len(bad): full = 1 - base @ vecs[r["q"]]; wrong += 1; rank += [int((full < x).sum()) + 1 for x in bad]; gap += (bad - d10[-1]).tolist()
    return {"questions_with_miss": wrong, "wrong_items": len(rank), "true_first_missing": int(first), "true_rank_of_wrong": {k: float(np.percentile(rank, q)) for k, q in (("p50", 50), ("p90", 90), ("max", 100))} if rank else None,
            "share_rank_11_20": round(float(np.mean(np.array(rank) <= 20)), 4) if rank else None, "distance_beyond_10th": {k: round(float(np.percentile(gap, q)), 5) for k, q in (("p50", 50), ("p90", 90), ("max", 100))} if gap else None}


S = {"setup": read("setup.jsonl")}
for name, vecs, tr in (("pilot10k", para, "para10k"), ("main", para, "para"), ("repeat", para, "para"), ("question", ques, "question")):
    if read(f"{name}.jsonl"): S[name] = pair(read(f"{name}.jsonl"), T[tr], vecs, name)
for name, vecs in (("main", para), ("question", ques)):
    if name in S:
        for t in ("ddb", "s3"): S[name][t]["misses"] = misses(read(f"{name}.jsonl"), T["para" if name == "main" else name], vecs, t)
if rows := read("filter.jsonl"):
    S["filter"] = {}
    for g in ("g5", "g100", "g1k", "g10k", "g50k", "far", "near"):
        col = "topic" if g in ("far", "near") else "grp"; want = (lambda q, c=g: T[f"{c}_topic"][q]) if col == "topic" else (lambda q, c=g: c); al = lambda q, i: meta[col][i] == want(q)
        S["filter"][g] = pair(rows, T[g], para, "filter", f"inline-{g}", f"s3-{g}", al)
        if col == "grp": h = pair(rows, T[g], para, "filter", f"hash-{g}", f"s3-{g}", al); S["filter"][g][f"hash-{g}"] = h[f"hash-{g}"]; S["filter"][g]["recall_diff_hash"] = h["recall_diff"]
if rows := read("topk.jsonl"):
    S["topk_bytes"] = {k: round(float(np.mean([r["bytes"] for r in rows if r["tag"] == f"ddb-{k}"]))) for k in (1, 10, 50, 100)}
    # 결과를 본 뒤 더한 계산. S3 Vectors에 더 많이 달라고 하면 진짜 10개가 그 안에 들어 있는가(다시 줄 세우면 얻을 수 있는 recall의 상한)
    S["s3_wider_net"] = {k: round(float(np.mean([sum(1 - base[pos[v]] @ para[r["q"]] <= T["para"]["dist"][r["q"]][-1] + EPS for v in r["ids"]) / K for r in rows if r["tag"] == f"s3-{k}"])), 4) for k in (10, 50, 100)}
if rows := read("filter2.jsonl"):
    S["filter2"] = {}
    for g in ("g5", "g100", "g1k", "far"):
        al = (lambda q, i: meta["topic"][i] == T["far_topic"][q]) if g == "far" else (lambda q, i, c=g: meta["grp"][i] == c)
        for t in (f"late-{g}", f"k100-{g}"):
            # 신선도용 새 글 200개는 주제가 t00이라 filter2 때 정답에 끼어든다. 먼 주제가 t00인 질문은 뺀다
            sub = [r for r in rows if r["tag"] == t and not (g == "far" and T["far_topic"][r["q"]] == "t00")]; rec, got, bad = hits(sub, T[g], para, al); v = list(rec.values()); S["filter2"][t] = {"n": len(v), "recall": round(float(np.mean(v)), 5), "recall_ci": boot(v), "returned_mean": round(float(np.mean(list(got.values()))), 2), "returned_min": min(got.values()), "wrong_filter": bad, "errors": sum("err" in r for r in sub)}
if read("repeat.jsonl"):
    a = {(r["q"], r["tag"]): r.get("ids") for r in read("main.jsonl") if r["q"] < 1000}; b = {(r["q"], r["tag"]): r.get("ids") for r in read("repeat.jsonl")}
    S["repeat"]["same_answer"] = {s: sum(set(a[k] or []) == set(b[k] or []) for k in b if k[1] == s) for s in ("ddb", "s3")}
c = read("connect.jsonl"); S["tcp_ms_median"] = {h: round(float(np.median([r["tcp_ms"] for r in c if r["host"] == h])), 2) for h in {r["host"] for r in c}}
S["cold"] = {f"{s}-idle{i}": {"rounds": len({r["round"] for r in x}), "first": {"median": float(np.median(f)), "max": max(f)}, "later": {"median": float(np.median(l)), "max": max(l)}}
             for i in sorted({r["idle"] for r in read("cold.jsonl")}) for s in ("ddb", "s3") if (x := [r for r in read("cold.jsonl") if r["idle"] == i and r["svc"] == s and not r["err"]]) for f, l in [([r["ms"] for r in x if r["n"] == 0], [r["ms"] for r in x if r["n"] > 0])]}
S["fresh"] = {}
for s in ("ddb", "s3"):
    x = [r for r in read("fresh.jsonl") if r["svc"] == s]
    if x:
        ub = np.array([r["first_hit_received_ms"] if r["first_hit_received_ms"] is not None else np.inf for r in x]); pv = np.percentile(ub, [50, 90, 99], method="higher")
        S["fresh"][s] = {"n": len(x), "seen_on_first_search": sum(r["polls"] == 1 for r in x), "not_seen_120s": int(np.isinf(ub).sum()), "visible_by_ms": {"p50": float(pv[0]), "p90": float(pv[1]), "p99": float(pv[2]), "max": float(ub.max())},
                         "still_missing_ms_max": max([r["last_miss_sent_ms"] or 0 for r in x]), "poll_interval_ms_median": round(float(np.median([(r["first_hit_received_ms"] or 0) / r["polls"] for r in x])), 1), "write_ms_median": float(np.median([r["write_ms"] for r in x])), "write_start_to_visible_ms": {k: round(float(v), 1) for k, v in zip(("p50", "p99"), np.percentile([r["write_ms"] + r["first_hit_received_ms"] for r in x], [50, 99]))}}
S["blocks"] = {p: {"blocks": sum(k[0] == p for k in LOAD), "quiet": sum(k[0] == p and v <= 8 for k, v in LOAD.items()), "load_max": max(v for k, v in LOAD.items() if k[0] == p)} for p in dict.fromkeys(k[0] for k in LOAD)}

avg = 4096 + float(np.mean([len(k) + len("grp") + len(g) + len("topic") + len(t) for k, g, t in zip(meta["id"], meta["grp"], meta["topic"])]))


def s3_query(n, size=avg):
    t = [min(n, 1e5), max(min(n, 1e7) - 1e5, 0), max(n - 1e7, 0)]
    return PRICE["s3_request"] + sum(v * size / GB * PRICE[f"s3_gb_t{i + 1}"] for i, v in enumerate(t))


# 원본 항목의 크기. 인덱스가 없을 때 쓴 1만 개는 인덱스를 만든 뒤에도 테이블 크기에 7,269바이트로 남았고, 그 뒤에 쓴 항목은 4,142바이트쯤이다
SIZE = [r for r in S["setup"] if r["what"] == "size"]; full = [r for r in SIZE if r["items"] >= 100_000]; first = next((r for r in SIZE if r["items"] == 10_000), None)
if not full: sys.exit("10만 개일 때의 테이블 크기가 없습니다. 적재하고 몇 시간 뒤 up.py size를 실행하세요(items가 100000 이상이어야 함)")
BEFORE = first and first["table_bytes"] / first["items"]; BASE = (full[-1]["table_bytes"] - (first["table_bytes"] if first else 0)) / (full[-1]["items"] - (first["items"] if first else 0)); LOADS = [r for r in S["setup"] if r["what"].startswith("load")]
IDX = LOADS[-1]["ddb_vector_write_bytes"] / 90_000 if LOADS else 0
S["cost"] = {"prices_seoul": PRICE, "s3_avg_vector_bytes": round(avg, 1), "s3_usd_per_million_queries_calculated": {str(n): round(s3_query(n) * 1e6, 2) for n in (10_000, 100_000, 1_000_000, 10_000_000, 100_000_000)}}
if "filter" in S and "main" in S:
    pts = [(n, S["filter"][g][f"hash-{g}"]["bytes"]["mean"]) for g, n in (("g1k", 1000), ("g10k", 10_000), ("g50k", 50_000))] + [(100_000, S["main"]["ddb"]["bytes"]["mean"])]
    x, y = np.log10([p[0] for p in pts]), np.array([p[1] for p in pts], float); m, c0 = np.polyfit(x, y, 1)
    S["cost"]["ddb_bytes_points"] = pts; S["cost"]["ddb_fit"] = {"per_10x_bytes": round(float(m)), "intercept": round(float(c0)), "residual_max": round(float(np.abs(y - m * x - c0).max()))}
    S["cost"]["ddb_usd_per_million_queries_estimated"] = {str(n): round(float((m * np.log10(n) + c0) / GB * PRICE["ddb_search_gb"] * 1e6), 2) for n in (1_000_000, 10_000_000, 100_000_000)}
    est = lambda n: (m * np.log10(n) + c0) / GB * PRICE["ddb_search_gb"]; S["cost"]["scale"] = {}
    for n in (100_000, 1_000_000, 10_000_000):
        d0, s0 = n * (BASE + IDX) / GB * PRICE["ddb_storage_gb"], n * avg / GB * PRICE["s3_storage_gb"]
        S["cost"]["scale"][str(n)] = {"ddb_storage_month": round(d0, 3), "of_which_index": round(n * IDX / GB * PRICE["ddb_storage_gb"], 3), "s3_storage_month": round(s0, 3), "ddb_per_million_queries": round(float(est(n)) * 1e6, 3), "s3_per_million_queries": round(s3_query(n) * 1e6, 3),
                                      "break_even_queries_per_month": round((d0 - s0) / (s3_query(n) - float(est(n)))), "ddb_storage_month_data_first": BEFORE and round(n * (BEFORE + IDX) / GB * PRICE["ddb_storage_gb"], 3), "break_even_data_first": BEFORE and round((n * (BEFORE + IDX) / GB * PRICE["ddb_storage_gb"] - s0) / (s3_query(n) - float(est(n)))), "break_even_index_only": round((n * IDX / GB * PRICE["ddb_storage_gb"] - s0) / (s3_query(n) - float(est(n)))),
                                      "total_month": {str(q): [round(d0 + q * float(est(n)), 2), round(s0 + q * s3_query(n), 2)] for q in (10_000, 100_000, 1_000_000, 10_000_000)}}
if "scale" in S["cost"]:
    # 갈림길이 달라지는 두 조건: Standard-IA 테이블 클래스, 벡터 1만 개짜리 고객별 S3 인덱스(DynamoDB는 1만 개짜리 칸). 순서는 인덱스 먼저, 임베딩 먼저, 이미 있음
    CASES = [BASE + IDX, (BEFORE or BASE) + IDX, IDX]; per = S["filter"]["g10k"]["hash-g10k"]["bytes"]["mean"] / GB * PRICE["ddb_search_gb"]
    S["cost"]["break_even_standard_ia"] = {str(n): [round((n * x / GB * PRICE["ddb_ia_storage_gb"] - n * avg / GB * PRICE["s3_storage_gb"]) / (s3_query(n) - float(est(n)) / PRICE["ddb_search_gb"] * PRICE["ddb_ia_search_gb"])) for x in CASES] for n in (100_000, 1_000_000, 10_000_000)}
    S["cost"]["break_even_10k_per_customer"] = {str(n): [round((n * x / GB * PRICE["ddb_storage_gb"] - n * avg / GB * PRICE["s3_storage_gb"]) / (s3_query(10_000) - per)) for x in CASES] for n in (1_000_000,)}
S["cost"]["write_per_million_vectors"] = {"ddb_index_first": round(1e6 * (5 * PRICE["ddb_wru"] + IDX / GB * PRICE["ddb_vwrite_gb"]), 2), "ddb_load_then_backfill": round(1e6 * 8 * PRICE["ddb_wru"], 2), "s3": round(1e6 * avg / GB * PRICE["s3_put_gb"], 2), "s3_one_by_one": round(1e6 * 128 * 1024 / GB * PRICE["s3_put_gb"], 2)}
S["cost"]["bytes_per_vector"] = {"ddb_table": round(BASE), "ddb_table_before_index": BEFORE and round(BEFORE), "ddb_index_write": round(IDX), "s3": round(avg)}
print(json.dumps(S, ensure_ascii=False, indent=1))
