#!/usr/bin/env python3
"""실제 카드 거래로 규칙, 모델, 둘을 합친 판정을 잰다. 조건은 ../plan.md에 고정했다.

  measure.py pick  <creditcard.csv> <출력 폴더>   앞 24시간으로 학습하고 가운데 12시간으로 기준값을 고른다
  measure.py final <creditcard.csv> <출력 폴더>   고른 기준값을 마지막 12시간에 그대로 적용한다
  measure.py split <creditcard.csv> <출력 폴더>   무작위로 섞어 나눈 경우, 씨앗, 섞은 라벨을 잰다
"""
import csv
import gzip
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import xgboost as xgb

H = 3600
CUTS = (24 * H, 36 * H)
BUDGETS = (1, 5, 10, 20, 50, 100)          # 거래 1만 건 중 잘못 막아도 되는 정상 거래
RATIOS = (1, 5, 10, 20, 50, 100, 200, 500, 1000)   # 놓친 사기 1건의 손해 / 잘못 막은 1건의 손해
REVIEWS = (10, 20, 50, 100)                # 거래 1만 건 중 사람이 볼 수 있는 수
HUMAN = (1.0, .9, .8)                      # 사람이 맞게 판정하는 비율(가정)
SEEDS = range(10)
PARAMS = dict(objective="binary:logistic", tree_method="hist", max_depth=4, eta=.1, subsample=.8, colsample_bytree=.8, nthread=1)
ROUNDS = 300                               # 고정. 가운데 자료로 멈출 시점을 고르지 않는다


def load(path, dedup=True):
    raw = np.loadtxt(path, delimiter=",", skiprows=1, converters=lambda s: float(s.strip('"')), encoding="utf-8")
    if dedup:
        _, first = np.unique(raw, axis=0, return_index=True)
        raw = raw[np.sort(first)]
    return raw[:, 0], raw[:, 1:-1], raw[:, -1].astype(int)      # 시간, V1~V28과 Amount, 사기 여부


def fit(X, y, seed):
    return xgb.train({**PARAMS, "seed": seed}, xgb.DMatrix(X, label=y), ROUNDS)


def score(model, X):
    return model.predict(xgb.DMatrix(X)).astype(float)


def learn_rules(X, y, n=5, noise=.001):
    """조건 하나짜리 규칙. 정상의 0.1%까지만 걸리는 경계를 두고, 새로 잡는 사기가 많은 순서로 n개."""
    good, bad = X[y == 0], X[y == 1]
    k = int(noise * len(good))
    cand = []
    for f in range(X.shape[1]):
        s = np.sort(good[:, f])
        cand += [(f, ">", float(s[-k - 1])), (f, "<", float(s[k]))]
    hit = {c: (bad[:, c[0]] > c[2]) if c[1] == ">" else (bad[:, c[0]] < c[2]) for c in cand}
    chosen, got = [], np.zeros(len(bad), bool)
    for _ in range(n):
        # 새로 잡는 사기가 같으면(0건 포함) 혼자 잡는 사기가 많은 쪽. 이미 고른 조건은 다시 고르지 않는다
        best = max((c for c in cand if c not in chosen), key=lambda c: (int((hit[c] & ~got).sum()), int(hit[c].sum())))
        chosen.append(best)
        got |= hit[best]
    return chosen


def hits(rules, X):
    return sum((X[:, f] > c if op == ">" else X[:, f] < c).astype(int) for f, op, c in rules)


def threshold_for(s, y, allowed, already=None):
    """정상 거래를 allowed건까지만 막는 가장 낮은 기준값. s >= 기준값이면 막는다. already는 규칙이 이미 막은 것."""
    left = np.ones(len(s), bool) if already is None else ~already
    room = allowed - (0 if already is None else int((already & (y == 0)).sum()))
    if room < 0:
        return None
    g = np.sort(s[left & (y == 0)])[::-1]
    if room >= len(g):
        return 0.0
    return float(np.nextafter(g[int(room)], math.inf))


def wilson(k, n, z=1.959964):
    if n == 0:
        return [None, None]
    p, d = k / n, 1 + z * z / n
    m, w = (p + z * z / 2 / n) / d, z * math.sqrt(p * (1 - p) / n + z * z / 4 / n / n) / d
    return [max(0, m - w), min(1, m + w)]


def cell(block, y, amount=None):
    n, tp, fp, fraud = len(y), int((block & (y == 1)).sum()), int((block & (y == 0)).sum()), int(y.sum())
    r = dict(n=n, fraud=fraud, caught=tp, missed=fraud - tp, blocked_good=fp,
             recall=tp / fraud, recall_ci=wilson(tp, fraud), precision=tp / (tp + fp) if tp + fp else None, precision_ci=wilson(tp, tp + fp),
             accuracy=(n - fp - fraud + tp) / n,
             per10k=dict(caught=tp / n * 1e4, missed=(fraud - tp) / n * 1e4, blocked_good=fp / n * 1e4, blocked_good_ci=[v * 1e4 for v in wilson(fp, n)]))
    if amount is not None:
        r["caught_amount_share"] = float(amount[block & (y == 1)].sum() / amount[y == 1].sum())
    return r


def average_precision(s, y):
    o = np.argsort(-s, kind="stable")
    s, y = s[o], y[o]
    last = np.r_[np.where(np.diff(s))[0], len(s) - 1]
    tp = np.cumsum(y)[last]
    return float((np.diff(np.r_[0, tp]) * tp / (last + 1)).sum() / y.sum())


def paired(a, b, rng, n=10000):
    """같은 사기 거래를 두 방법이 잡았는지 짝지어 다시 뽑는다. 잡은 비율의 차이 a - b."""
    d = a.astype(int) - b.astype(int)
    boot = d[rng.integers(0, len(d), (n, len(d)))].mean(1)
    return dict(diff=float(d.mean()), ci=[float(v) for v in np.quantile(boot, (.025, .975))], only_a=int((d > 0).sum()), only_b=int((d < 0).sum()))


def cost_gap(a, b, y, r, rng, n=10000):
    """손해의 차이 a - b를 거래를 다시 뽑아 구한다. 두 판정이 갈린 거래만 차이를 만든다."""
    miss, extra = (a < b) & (y == 1), (a > b) & (y == 1)
    more, less = (a > b) & (y == 0), (a < b) & (y == 0)
    v = np.array([r, -r, 1, -1, 0])
    k = np.array([m.sum() for m in (miss, extra, more, less)])
    draw = rng.multinomial(len(y), np.r_[k, len(y) - k.sum()] / len(y), n)
    return [float(q) for q in np.quantile(draw @ v, (.025, .975))]


def parts(t):
    return t < CUTS[0], (t >= CUTS[0]) & (t < CUTS[1]), t >= CUTS[1]


def decide(rule, s, h):
    """{'t': 기준값, 'k': 규칙 수}: 모델 점수가 t 이상이거나 규칙이 k개 이상 맞으면 막는다."""
    return (s >= rule["t"] if rule.get("t") is not None else np.zeros(len(s), bool)) | (h >= rule["k"] if rule.get("k") else np.zeros(len(s), bool))


def pick_all(s, h, y):
    n, choice = len(y), dict(budget={}, cost={}, review={})
    for b in BUDGETS:
        allowed = math.floor(b * n / 1e4)
        rules = [k for k in range(1, 6) if ((h >= k) & (y == 0)).sum() <= allowed]
        both = [dict(k=None, t=threshold_for(s, y, allowed))]
        both += [dict(k=k, t=threshold_for(s, y, allowed, h >= k)) for k in rules]
        def rank(c):
            d = decide(c, s, h)
            return int((d & (y == 1)).sum()), -int((d & (y == 0)).sum()), c["k"] or 9
        choice["budget"][b] = dict(rules=dict(k=min(rules)) if rules else None, model=dict(t=threshold_for(s, y, allowed)), both=max(both, key=rank))
    o = np.argsort(-s, kind="stable")
    ys, last = y[o], np.r_[np.where(np.diff(s[o]))[0], n - 1]
    tp, fp = np.cumsum(ys)[last], np.cumsum(1 - ys)[last]
    for r in RATIOS:
        cost = r * (y.sum() - tp) + fp
        i = int(cost.argmin())
        choice["cost"][r] = dict(t=float(s[o][last[i]]) if cost[i] < r * y.sum() else math.inf)
    hi = threshold_for(s, y, math.floor(n / 1e4))
    below = np.sort(s[s < hi])[::-1]
    for r in REVIEWS:
        choice["review"][r] = dict(hi=hi, lo=float(np.nextafter(below[math.floor(r * n / 1e4)], math.inf)))
    return choice


def write_scores(path, t, X, y, s, h):
    with gzip.GzipFile(path, "wb", mtime=0) as f:
        f.write("time,amount,label,score,rule_hits\n".encode())
        for row in zip(t, X[:, -1], y, s, h):
            f.write("{:.0f},{:g},{},{!r},{}\n".format(*row[:3], float(row[3]), row[4]).encode())


def read_scores(path):
    with gzip.open(path, "rt") as f:
        rows = np.array([[float(v) for v in r.values()] for r in csv.DictReader(f)])
    return rows[:, 1], rows[:, 2].astype(int), rows[:, 3], rows[:, 4].astype(int)


def stage_pick(data, out):
    t, X, y = load(data)
    a, b, _ = parts(t)
    model, rules = fit(X[a], y[a], 0), learn_rules(X[a], y[a])
    model.save_model(out / "model.ubj")
    s, h = score(model, X[b]), hits(rules, X[b])
    write_scores(out / "pick.csv.gz", t[b], X[b], y[b], s, h)
    names = [f"V{i}" for i in range(1, 29)] + ["Amount"]
    choice = pick_all(s, h, y[b])
    choice["rules"] = [dict(feature=names[f], op=op, cut=c, index=f) for f, op, c in rules]
    choice["on_pick"] = {str(k): {m: cell(decide(c, s, h), y[b]) if c else None for m, c in v.items()} for k, v in choice["budget"].items()}
    choice["rows"] = dict(train=[int(a.sum()), int(y[a].sum())], pick=[int(b.sum()), int(y[b].sum())])
    (out / "choices.json").write_text(json.dumps(choice, indent=1))
    print("기준값을 고정:", out / "choices.json")


def stage_final(data, out):
    choice = json.loads((out / "choices.json").read_text())
    t, X, y = load(data)
    _, _, c = parts(t)
    model = xgb.Booster(model_file=out / "model.ubj")
    s, h = score(model, X[c]), hits([(r["index"], r["op"], r["cut"]) for r in choice["rules"]], X[c])
    write_scores(out / "final.csv.gz", t[c], X[c], y[c], s, h)
    y, amount, rng = y[c], X[c][:, -1], np.random.default_rng(29)
    res = dict(versions=dict(python=sys.version.split()[0], numpy=np.__version__, xgboost=xgb.__version__), rows=choice["rows"] | dict(final=[len(y), int(y.sum())]),
               ap=average_precision(s, y), pass_all=cell(np.zeros(len(y), bool), y), half=cell(s >= .5, y, amount), budget={}, cost={}, review={}, base_rate={})
    for b, arms in choice["budget"].items():
        d = {m: decide(r, s, h) for m, r in arms.items() if r}
        res["budget"][b] = {m: cell(v, y, amount) for m, v in d.items()}
        res["budget"][b]["paired"] = {f"{p}-{q}": paired(d[p][y == 1], d[q][y == 1], rng) for p, q in (("model", "rules"), ("both", "model")) if p in d and q in d}
    order = np.unique(s)[::-1]
    fp = np.array([(s[y == 0] >= v).sum() for v in order[:20000]])
    tp = np.array([(s[y == 1] >= v).sum() for v in order[:20000]])
    for r, v in choice["cost"].items():
        k = cell(s >= v["t"], y)
        cost = lambda x: int(r) * x["missed"] + x["blocked_good"]
        best = int((int(r) * (y.sum() - tp) + fp).min())
        res["cost"][r] = dict(t=v["t"], cell=k, cost=cost(k), cost_half=cost(res["half"]), cost_pass_all=int(r) * int(y.sum()), cost_best_hindsight=min(best, int(r) * int(y.sum())), vs_half_ci=cost_gap(s >= v["t"], s >= .5, y, int(r), rng))
    for r, v in choice["review"].items():
        rej, rev = s >= v["hi"], (s >= v["lo"]) & (s < v["hi"])
        n = len(y)
        res["review"][r] = dict(hi=v["hi"], lo=v["lo"], reject=cell(rej, y), queue=int(rev.sum()), queue_per10k=float(rev.sum() / n * 1e4), queue_fraud=int((rev & (y == 1)).sum()), queue_good=int((rev & (y == 0)).sum()),
                                passed_fraud=int((~rej & ~rev & (y == 1)).sum()), single_low=cell(rej | rev, y),
                                human={str(a): dict(caught=int((rej & (y == 1)).sum()) + a * int((rev & (y == 1)).sum()), blocked_good=int((rej & (y == 0)).sum()) + (1 - a) * int((rev & (y == 0)).sum())) for a in HUMAN})
    # 계획에 없던 참고 비교: 규칙과 같은 수의 정상을 막도록 모델 기준값을 채점 자료에서 맞춘다
    res["matched"] = {}
    for n in (1, 2, 3):
        r = h >= n
        m = s >= threshold_for(s, y, int((r & (y == 0)).sum()))
        res["matched"][n] = dict(blocked_good=int((r & (y == 0)).sum()), rules=int((r & (y == 1)).sum()), model=int((m & (y == 1)).sum()), paired=paired(m[y == 1], r[y == 1], rng))
    k = res["budget"]["10"]["model"]
    good = k["n"] - k["fraud"]
    for p in (.0001, .001, .01, .1, .5):
        hit, wrong = p * k["recall"], (1 - p) * k["blocked_good"] / good
        res["base_rate"][str(p)] = dict(alarms_per10k=(hit + wrong) * 1e4, precision=hit / (hit + wrong))
    (out / "summary.json").write_text(json.dumps(res, indent=1))
    print("채점:", out / "summary.json")


def one_split(job):
    kind, seed, data, dedup = job
    t, X, y = load(data, dedup)
    a, b, c = parts(t)
    if kind == "random":
        order = np.random.default_rng(1000 + seed).permutation(len(y))
        n1, n2 = int(a.sum()), int(b.sum())
        a, b, c = order[:n1], order[n1:n1 + n2], order[n1 + n2:]
    ya = y[a].copy()
    if kind == "shuffled":
        ya = np.random.default_rng(seed).permutation(ya)
    m = fit(X[a], ya, seed)
    sb, sc = score(m, X[b]), score(m, X[c])
    r = dict(kind=kind, seed=seed, dedup=dedup, fraud=int(y[c].sum()), ap=average_precision(sc, y[c]), budget={})
    late = t[c] >= CUTS[1]
    for g in BUDGETS:
        th = threshold_for(sb, y[b], math.floor(g * len(sb) / 1e4))
        k = cell(sc >= th, y[c])
        v = dict(threshold=th, recall=k["recall"], blocked_good_per10k=k["per10k"]["blocked_good"], precision=k["precision"])
        if kind == "random":
            v["late_recall"], v["late_fraud"] = float((sc[late & (y[c] == 1)] >= th).mean()), int((late & (y[c] == 1)).sum())
            good = (sc >= th) & (y[c] == 0)
            v["late_n"], v["late_blocked_good"] = int(late.sum()), int((good & late).sum())
            v["late_blocked_good_per10k"] = v["late_blocked_good"] / v["late_n"] * 1e4
        r["budget"][g] = v
    if kind == "random" and not dedup:
        key = {row.tobytes() for row in np.column_stack([t[a], X[a]])}
        r["test_fraud_also_in_train"] = sum(row.tobytes() in key for row in np.column_stack([t[c], X[c]])[y[c] == 1])
    return r


def stage_split(data, out):
    jobs = [("time", s, data, True) for s in SEEDS] + [("random", s, data, d) for d in (True, False) for s in range(20)] + [("time", 0, data, False)] + [("shuffled", s, data, True) for s in range(3)]
    with ProcessPoolExecutor(8) as pool, open(out / "splits.jsonl", "w") as f:
        for r in pool.map(one_split, jobs):
            f.write(json.dumps(r) + "\n")
    print("나누는 방법 비교:", out / "splits.jsonl")


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] not in ("pick", "final", "split"):
        sys.exit(__doc__)
    Path(sys.argv[3]).mkdir(parents=True, exist_ok=True)
    {"pick": stage_pick, "final": stage_final, "split": stage_split}[sys.argv[1]](sys.argv[2], Path(sys.argv[3]))
