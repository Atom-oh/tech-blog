"""받은 임베딩에서 저장할 10만 개와 질문을 나누고, 전수 계산으로 정답을 만든다. AWS를 부르지 않는다.

사용법: python -I prepare.py "$WORKDIR"            (질문 임베딩 전, 1단계)
        python -I prepare.py "$WORKDIR" truth      (질문 임베딩 뒤, 2단계)
"""
import hashlib, json, sys
from pathlib import Path
import numpy as np, pyarrow.parquet as pq

SEED, N_BASE, DIM = 20261226, 100_000, 1024
N_PARA, N_FRESH, K = 5000, 300, 10
GROUPS = {"g5": 5, "g100": 100, "g1k": 1000, "g10k": 10_000, "g50k": 50_000}   # 나머지는 rest
N_TOPIC = 100
work = Path(sys.argv[1]); rng = np.random.default_rng(SEED)
sha = lambda b: hashlib.sha256(b).hexdigest()


def split():
    ids, titles, texts, embs = [], [], [], []
    for f in ("en-000.parquet", "en-001.parquet"):
        t = pq.read_table(work / "data" / f, columns=["id", "title", "text", "embedding"])
        ids += t["id"].to_pylist(); titles += t["title"].to_pylist(); texts += t["text"].to_pylist()
        embs.append(np.concatenate([c.flatten().to_numpy() for c in t["embedding"].chunks]).astype(np.float32).reshape(-1, DIM))
    emb = np.concatenate(embs); norm = np.linalg.norm(emb.astype(np.float64), axis=1)
    stats = {"rows": len(ids), "norm_min": float(norm.min()), "norm_max": float(norm.max()), "not_finite": int((~np.isfinite(emb)).any(1).sum())}
    # 바이트까지 같은 벡터는 처음 것만 남긴다
    seen, keep = set(), []
    for i in range(len(ids)):
        h = emb[i].tobytes()
        if h not in seen and norm[i] > 0: seen.add(h); keep.append(i)
    stats["duplicates_removed"] = len(ids) - len(keep)
    # 문서(기사) 단위로 가른다. 질문으로 쓸 기사의 문단은 하나도 저장하지 않는다
    article = lambda i: ids[i].split("_")[0]
    held = lambda i: int(sha(article(i).encode())[:8], 16) % 100 < 12
    base = [i for i in keep if not held(i)][:N_BASE]
    pool = [i for i in keep if held(i) and i < base[-1]]
    pick = rng.permutation(pool)[:N_PARA + N_FRESH]
    np.save(work / "base.npy", emb[base]); np.save(work / "para.npy", emb[pick[:N_PARA]]); np.save(work / "fresh.npy", emb[pick[N_PARA:]])
    grp = np.array(["rest"] * N_BASE, dtype=object); order = rng.permutation(N_BASE); at = 0
    for g, n in GROUPS.items(): grp[order[at:at + n]] = g; at += n
    (work / "base.json").write_text(json.dumps({"id": [ids[i] for i in base], "title": [titles[i] for i in base], "grp": grp.tolist()}, ensure_ascii=False))
    (work / "para.json").write_text(json.dumps([ids[i] for i in pick[:N_PARA]])); (work / "fresh.json").write_text(json.dumps([ids[i] for i in pick[N_PARA:]]))
    (work / "embed-check.json").write_text(json.dumps([{"title": titles[i], "text": texts[i], "embedding": emb[i].tolist()} for i in base[:: N_BASE // 20]]))
    stats |= {"base": len(base), "base_articles": len({article(i) for i in base}), "query_pool": len(pool), "shared_articles": len({article(i) for i in base} & {article(i) for i in pick})}
    (work / "split.json").write_text(json.dumps(stats, indent=1)); print(json.dumps(stats, indent=1))


def unit(x): x = x.astype(np.float64); return x / np.linalg.norm(x, axis=1, keepdims=True)


def topics(b):
    """k-평균 군집 100개. 같은 주제의 문단이 모이므로 '주제로 거르는' 필터를 흉내 낸다."""
    b = b.astype(np.float32); c = b[rng.choice(len(b), N_TOPIC, replace=False)]
    for _ in range(15):
        a = (b @ c.T).argmax(1)
        c = np.stack([b[a == k].mean(0) if (a == k).any() else c[k] for k in range(N_TOPIC)]); c /= np.linalg.norm(c, axis=1, keepdims=True)
    return (b @ c.T).argmax(1), c


def truth():
    base = unit(np.load(work / "base.npy")); meta = json.loads((work / "base.json").read_text())
    lab, cen = topics(base); meta["topic"] = [f"t{k:02d}" for k in lab]; (work / "base.json").write_text(json.dumps(meta, ensure_ascii=False))
    size = np.bincount(lab, minlength=N_TOPIC); grp = np.array(meta["grp"])
    para, ques = unit(np.load(work / "para.npy")), unit(np.load(work / "questions.npy"))
    # 먼 주제: 질문과 가까운 순으로 줄 세운 주제 가운데 뒤쪽 절반에서, 200개 이상인 것 하나를 고른다
    far = []
    for q in para[:1000]:
        cand = [k for k in np.argsort(-(cen @ q))[N_TOPIC // 2:] if size[k] >= 200]; far.append(int(rng.choice(cand)))
    near = (para[:1000] @ cen.T).argmax(1).tolist()
    conds = {"para": (para, None), "question": (ques, None), "para10k": (para[:1000], np.arange(N_BASE) < 10_000)}
    conds |= {g: (para[:1000], grp == g) for g in GROUPS}
    conds |= {"far": (para[:1000], [lab == k for k in far]), "near": (para[:1000], [lab == k for k in near])}
    out = {"far_topic": [f"t{k:02d}" for k in far], "near_topic": [f"t{k:02d}" for k in near], "topic_sizes": size.tolist()}; h = {}
    for name, (q, mask) in conds.items():
        idx, dist = [], []
        for s in range(0, len(q), 250):
            d = 1 - q[s:s + 250] @ base.T
            for j in range(len(d)):
                m = mask[s + j] if isinstance(mask, list) else mask; row = d[j] if m is None else np.where(m, d[j], np.inf)
                top = np.argpartition(row, K)[:K]; top = top[np.argsort(row[top], kind="stable")]; top = top[np.isfinite(row[top])]
                idx.append(top.tolist()); dist.append(row[top].tolist())
        out[name] = {"idx": idx, "dist": dist}; h[name] = sha(json.dumps(idx).encode())
    (work / "truth.json").write_text(json.dumps(out))
    man = json.loads((work / "split.json").read_text()) | {
        "sha256": {f: sha((work / f).read_bytes()) for f in ("base.npy", "para.npy", "fresh.npy", "base.json", "questions.npy", "truth.json")}, "truth_ids_sha256": h,
        "topic_size_min_median_max": [int(size.min()), int(np.median(size)), int(size.max())],
        "far_size_median": int(np.median([size[k] for k in far])), "near_size_median": int(np.median([size[k] for k in near]))}
    (work / "manifest.json").write_text(json.dumps(man, indent=1) + "\n"); print(json.dumps(man, indent=1))


truth() if sys.argv[2:] == ["truth"] else split()
