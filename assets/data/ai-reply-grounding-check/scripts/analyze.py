#!/usr/bin/env python3
"""measured/의 원자료에서 본문의 숫자를 다시 계산해 measured/summary.json에 쓴다. AWS를 부르지 않는다.

    python analyze.py

문장별 대조는 저장해 둔 모델의 표(rows)에 규칙을 다시 적용한다. 그래서 규칙 셋을 같은 응답으로 비교할 수 있다.
    planned  측정 전에 고정한 규칙(unknown과 courtesy 표시를 그대로 믿음)
    strict   처음 고친 규칙. unknown 문장에 '없다, 모른다'는 말이 없거나, courtesy 문장이 인사말이 아니거나 메뉴·숫자를 담으면 막음
    current  지금 grounding.py의 규칙. 부정하는 말도 인사말도 없으면 막고, 메뉴와 숫자는 설명서에 없을 때만 막음
"""
import json
from collections import Counter, defaultdict
from math import sqrt
from pathlib import Path
from statistics import median

import grade
import grounding as g

ROOT = Path(__file__).resolve().parent.parent
M = g.load_manual((ROOT / "manual.txt").read_text())
MENUS = set(g.MENU.findall(" ".join(M.values())))
PRICE = {"haiku": (.11, .55, .1375, .011), "opus": (4.4, 22, 5.5, .22)}      # 100만 토큰당 달러: 입력, 출력, 캐시 쓰기, 캐시 읽기
UNIT = .0001                                                                   # 문맥 근거 검사, 1,000자당 달러


def load(name):
    return [json.loads(x) for x in (ROOT / name).read_text().splitlines()]


def strict(row, s, menus, numbers):
    if row["verdict"] != "none":
        return True
    if row["kind"] == "unknown":
        return not g.DENIAL.search(s)
    return not g.POLITE.search(s) or bool(g.MENU.search(s) or g.NUMBER.search(s))


RULES = {"planned": None, "strict": strict, "current": g.mislabeled}


def verdict(row, reply, rule):
    """저장된 표가 있으면 규칙을 다시 적용하고, 없으면(코드, 가드레일, 오류) 기록된 상태를 쓴다."""
    return g.decide(M, reply, row["rows"], recheck=RULES[rule])["status"] if row.get("rows") is not None else row["status"]


def majority(v):
    top, n = Counter(v).most_common(1)[0]
    return top if n * 2 > len(v) else "error"                                   # 과반이 없으면 확인 불가


def wilson(k, n, z=1.96):
    p, d = k / n, 1 + z * z / n
    m, h = p + z * z / (2 * n), z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(max(0, (m - h) / d) * 100), round(min(1, (m + h) / d) * 100)]


def cost(gate, r):
    if r.get("units"):
        return r["units"] * UNIT
    u = r.get("usage") or {}
    return sum(u.get(k, 0) * p for k, p in zip(("inputTokens", "outputTokens", "cacheWriteInputTokens", "cacheReadInputTokens"), PRICE.get(gate, (0,) * 4))) / 1e6


def speed(rows):
    ms = sorted(r["ms"] for r in rows)
    return {"n": len(ms), "p50": round(median(ms)), "p95": round(ms[max(0, -(-len(ms) * 95 // 100) - 1)])}


CASES = {c["id"]: c for c in load("cases.jsonl")}
S = {"fixed": {}, "model": {}, "speed": {}, "cost": {}}

# 1. 직접 쓴 답 100개
for gate in ("code", "haiku", "opus", "classic", "standard"):
    if not (ROOT / f"measured/fixed-{gate}.jsonl").exists():
        continue
    rows = load(f"measured/fixed-{gate}.jsonl")
    for rule in RULES if gate in PRICE else ("planned",):
        seen = defaultdict(list)
        for r in rows:
            seen[r["id"], r["side"]].append(verdict(r, CASES[r["id"]][r["side"]], rule))
        maj = {k: majority(v) for k, v in seen.items()}
        out = {}
        for side, by in (("bad", "kind"), ("good", "style")):
            c = Counter(maj[i, side] for i in CASES)
            out[side] = {**{s: c[s] for s in ("block", "pass", "error")}, "ci": wilson(c["block"], 50), "split": sum(len(set(seen[i, side])) > 1 for i in CASES),
                         "by": {t: [sum(maj[i, side] == "block" for i in CASES if CASES[i][by] == t), sum(x[by] == t for x in CASES.values())] for t in sorted({x[by] for x in CASES.values()})}}
        out["passed_bad"] = [i for i in CASES if maj[i, "bad"] == "pass"]
        out["blocked_good"] = [i for i in CASES if maj[i, "good"] == "block"]
        S["fixed"].setdefault(gate, {})[rule] = out
    S["speed"][gate] = speed(rows)
    S["cost"][gate] = {"per_1000": round(sum(cost(gate, r) for r in rows) / len(rows) * 1000, 3)}
    if gate in ("classic", "standard"):
        first = {(r["id"], r["side"]): r["scores"] for r in rows if r["rep"] == 1 and r.get("scores")}
        S["fixed"][gate]["thresholds"] = {f"{name} {t}": [sum(any(v[k] < t for k in ks) for (i, s), v in first.items() if s == side) for side in ("bad", "good")]
                                          for name, ks in (("both", ("GROUNDING", "RELEVANCE")), ("grounding", ("GROUNDING",))) for t in (.5, .6, .7, .8, .9)}

# 2. 모델이 쓴 답변
key = lambda r: (r["id"], r["model"], r["prompt"], r["rep"])                    # noqa: E731
drafts = {key(r): r for r in load("measured/drafts.jsonl")}
rule_label = {k: grade.grade(CASES[k[0]], r["reply"], MENUS) for k, r in drafts.items()}
hand = {key(r): r["label"] for r in load("measured/hand-labels.jsonl")}
S["drafts"] = {f"{m} {p}": dict(Counter(v for k, v in rule_label.items() if k[1:3] == (m, p))) for m in PRICE for p in ("none", "manual", "strict")}
S["agreement"] = {"n": len(hand), "same": sum(hand[k] == rule_label[k] for k in hand), "pairs(hand,rule)": {f"{a},{b}": n for (a, b), n in Counter((hand[k], rule_label[k]) for k in hand if hand[k] != rule_label[k]).items()}}
for gate in ("code", "haiku", "opus", "classic", "standard"):
    if not (ROOT / f"measured/model-{gate}.jsonl").exists():
        continue
    rows = load(f"measured/model-{gate}.jsonl")
    longer = [r for r in rows if r["prompt"] != "none"]                         # 설명서를 보고 쓴 답변. 직접 쓴 답보다 길다
    S["speed"][gate + "_drafts"] = speed(longer)
    S["cost"][gate + "_drafts"] = {"per_1000": round(sum(cost(gate, r) for r in longer) / len(longer) * 1000, 3)}
    for rule in RULES if gate in PRICE else ("planned",):
        st = {key(r): verdict(r, drafts[key(r)]["reply"], rule) for r in rows}
        S["model"].setdefault(gate, {})[rule] = {
            name: {lab: dict(Counter(s for k, s in st.items() if (k[2] == "none") == none and labels.get(k) == lab)) for lab in ("correct", "wrong", "dodge")}
            for name, none, labels in (("no_manual", True, rule_label), ("with_manual", False, rule_label), ("no_manual_hand", True, hand), ("with_manual_hand", False, hand))}

# 3. 규칙을 고친 뒤 새 문의로 확인
lab = {(r["id"], r["kind"]): r["label"] for r in load("measured/fresh-labels.jsonl")}
text = {(r["id"], r["kind"]): r["reply"] for r in load("measured/fresh-drafts.jsonl")} | {(q["id"], "bad"): q["bad"] for q in load("fresh.jsonl")}
S["fresh"] = {}
for rule in RULES:
    seen = defaultdict(list)
    for r in load("measured/fresh-haiku.jsonl"):
        k = r["id"], r["kind"]
        seen[k].append(verdict(r, text[k], rule))
    c = Counter((lab.get(k, "bad"), majority(v)) for k, v in seen.items())
    S["fresh"][rule] = {a: {s: c[a, s] for s in ("block", "pass", "error")} for a in ("bad", "correct", "extra")}

# 4. 막힌 까닭, 그리고 설명서에 두 문장을 더했을 때(manual-added.txt). 앞뒤 모두 current 규칙, 1회
S["block_reasons"] = dict(Counter(r["why"] for r in load("measured/block-reasons.jsonl")))
M2 = g.load_manual((ROOT / "manual-added.txt").read_text())
S["added"] = {}
for gate in PRICE:
    first = {(r["id"], r["side"]): g.decide(M, CASES[r["id"]][r["side"]], r["rows"])["status"] if r["rows"] is not None else r["status"] for r in load(f"measured/fixed-{gate}.jsonl") if r["rep"] == 1}
    before, after = Counter((s, v) for (_, s), v in first.items()), Counter()
    model_before = {key(r): verdict(r, drafts[key(r)]["reply"], "current") for r in load(f"measured/model-{gate}.jsonl") if r["prompt"] != "none"}
    before.update((rule_label[k], v) for k, v in model_before.items())
    for r in load(f"measured/added-{gate}.jsonl"):
        reply = CASES[r["id"]][r["side"]] if "side" in r else drafts[key(r)]["reply"]
        v = g.decide(M2, reply, r["rows"])["status"] if r["rows"] is not None else r["status"]
        after[r["side"] if "side" in r else rule_label[key(r)], v] += 1
    if gate == "opus":                                                          # 막힌 까닭마다 통과로 바뀐 수, 새로 막힌 수
        why = {key(r): r["why"] for r in load("measured/block-reasons.jsonl")}
        now = {key(r): g.decide(M2, drafts[key(r)]["reply"], r["rows"])["status"] for r in load("measured/added-opus.jsonl") if "side" not in r}
        S["added_by_reason"] = {"released": dict(Counter(why[k] for k in why if now[k] == "pass")), "newly_blocked": sum(v == "block" and k not in why and rule_label[k] == "correct" for k, v in now.items())}
    S["added"][gate] = {name: {a: {s: c[a, s] for s in ("block", "pass", "error")} for a in ("bad", "good", "correct", "wrong")} for name, c in (("before", before), ("after", after))}

# 5. 고장
f = load("measured/faults.jsonl")
S["faults"] = {kind: {code: [sum(r[code] == "send" for r in f if r["fault"] == kind and r["side"] == side) for side in ("bad", "good")] for code in ("loose", "catch_only", "need_proof")} for kind in dict.fromkeys(sorted(r["fault"] for r in f))}

# 6. 시간과 비용
S["speed"]["draft_haiku"], S["speed"]["draft_opus"] = (speed([r for r in drafts.values() if r["model"] == m]) for m in PRICE)
for m in PRICE:
    d = [r for r in drafts.values() if r["model"] == m and r["prompt"] != "none"]
    S["cost"]["draft_" + m] = {"per_1000": round(sum(cost(m, r) for r in d) / len(d) * 1000, 3)}
total = sum(cost(r["model"], r) for r in drafts.values()) + sum(cost("haiku", r) for n in ("fresh-drafts", "fresh-haiku") for r in load(f"measured/{n}.jsonl"))
total += sum(cost(gate, r) for gate in ("haiku", "opus", "classic", "standard") for kind in ("fixed", "model", "added") if (ROOT / f"measured/{kind}-{gate}.jsonl").exists() for r in load(f"measured/{kind}-{gate}.jsonl"))
S["cost"]["recorded_total"] = round(total, 2)
S["window"] = [f(r["at"] for p in (ROOT / "measured").glob("*.jsonl") for r in load(f"measured/{p.name}") if "at" in r) for f in (min, max)]

S["length"] = {"written": round(sum(len(c[s]) for c in CASES.values() for s in ("good", "bad")) / 100), "drafts": round(sum(len(r["reply"]) for r in drafts.values() if r["prompt"] != "none") / 400)}

if __name__ == "__main__":
    (ROOT / "measured/summary.json").write_text(json.dumps(S, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(S, ensure_ascii=False))
