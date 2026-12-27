"""원자료를 집계한다. 표를 화면에 보이고 measured/summary.json에 적는다.

    python3 scripts/analyze.py
"""
import json
import math
import random
import statistics as st
from collections import Counter, defaultdict

import bedrock as b
import catalog as k
from skillcheck import made_up

M = k.ROOT / "measured"
PAIRS = [("near-10", "near-50"), ("near-10", "dept"), ("near-10", "all"), ("near-50", "all"), ("dept", "all"),
         ("far-10", "far-1000"), ("far-10", "near-10"), ("far-50", "near-50"), ("far-200", "dept"), ("far-1000", "all"),
         ("search-5", "all"), ("search-20", "all"), ("search-20", "dept"), ("search-5", "search-20")]


def wilson(x, n, z=1.96):
    p, d = x / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((c - h) / d, 4), round((c + h) / d, 4)]


def mcnemar(a, b):
    """같은 질문끼리 비교. a만 맞은 수, b만 맞은 수, 양쪽 정확 p"""
    ids = a.keys() & b.keys()
    x, y = sum(a[i] and not b[i] for i in ids), sum(b[i] and not a[i] for i in ids)
    n = x + y
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(min(x, y) + 1)) / 2 ** n) if n else 1.0
    return {"only_a": x, "only_b": y, "p": round(p, 4)}


def outcome(r, family):
    if r["pick"] == r["answer"]:
        return "맞음"
    if made_up(r["pick"]):
        return "없는 이름을 지어냄"
    if r["pick"].startswith("?"):
        return "형식 밖"
    if r["answer"] == k.NONE:
        return "엉뚱한 것을 고름"
    if r["pos"] < 0:
        return "목록에 없음: 없다고 함" if r["pick"] == k.NONE else "목록에 없음: 엉뚱한 것을 고름"
    if r["pick"] == k.NONE:
        return "있는데 없다고 함"
    return "이웃을 고름" if family[r["pick"]] == family[r["answer"]] else "다른 스킬을 고름"


def split(rows):
    return [r for r in rows if r["answer"] != k.NONE], [r for r in rows if r["answer"] == k.NONE]


def majority(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["id"]].append(r["pick"] == r["answer"])
    return {i: sum(v) * 2 > len(v) for i, v in by.items()}


def shuffle_test(rows, times=20000):
    """질문마다 정답이 놓인 다섯 구간의 맞음/틀림을 섞어, 구간별 맞은 수의 흩어짐이 지금보다 큰 비율(p)을 본다."""
    by = defaultdict(dict)
    for r in split(rows)[0]:
        by[r["id"]][r["pos"] // 200] = r["pick"] == r["answer"]
    lines = [[v[j] for j in range(5)] for v in by.values() if len(v) == 5 and len(set(v.values())) == 2]
    if not lines:
        return None
    spread = lambda ls: sum(sum(c) ** 2 for c in zip(*ls))
    rng, now = random.Random(1), spread(lines)
    return round(sum(spread([rng.sample(l, 5) for l in lines]) >= now for _ in range(times)) / times, 3)


def share(ok):
    x, n = sum(ok.values()), len(ok)
    return {"ok": x, "n": n, "ci": wilson(x, n)} if n else None


def tokens(r):
    return sum(r["usage"].get(f, 0) for f in ("inputTokens", "cacheReadInputTokens", "cacheWriteInputTokens"))


def model_result(rows, family, questions):
    by = defaultdict(list)
    for r in rows:
        by[r["cond"]].append(r)
    res, ok = {"calls": len(rows), "usd": round(sum(r["cost"] for r in rows), 3), "cond": {}}, {}
    for c, rs in by.items():
        has, non = split(rs)
        ok[c], ok[c + "/none"] = majority(has), majority(non)
        res["cond"][c] = {
            "reps": len({r["rep"] for r in rs}), "answer": share(ok[c]), "none": share(ok[c + "/none"]),
            "outcomes": dict(Counter(outcome(r, family) for r in has)),
            "none_outcomes": dict(Counter(outcome(r, family) for r in non)),
            "tokens": round(st.mean(map(tokens, rs))), "out_tokens": round(st.mean(r["usage"]["outputTokens"] for r in rs), 1),
            "made_up": sum(made_up(r["pick"]) for r in rs), "calls": len(rs),
            "not_shown": sum(r["pos"] < 0 for r in has if r["rep"] == 0)}
    res["pairs"] = {f"{a} vs {b}{s}": mcnemar(ok[a + s], ok[b + s]) for a, b in PAIRS for s in ("", "/none") if a in ok and b in ok}
    # 부서 목록에서 NONE이면 검색 20개로 다시 묻는다(같은 반복의 두 답을 이어 붙임)
    again = {(r["rep"], r["id"]): r for r in by["search-20"]}
    res["chain"] = {}
    for c in ("dept", "wrong"):
        has, non = split([{**again[r["rep"], r["id"]], "twice": True} if r["pick"] == k.NONE else r for r in by[c]])
        res["chain"][c] = {"answer": share(majority(has)), "none": share(majority(non)),
                           "twice": sum("twice" in r for r in has), "of": len(has)}
        res["pairs"][f"{c}+search vs all"] = mcnemar(majority(has), ok["all"])
    # 측정 뒤에 더한 계산 둘: 목록에 없는 이름을 코드가 NONE으로 바꿨을 때, 부서 목록에서 NONE이면 전부 다시 보여 줬을 때
    res["checked_none"] = {c: share(majority([{**r, "pick": k.NONE if r["pick"].startswith("?") else r["pick"]} for r in split(rs)[1]]))
                           for c, rs in by.items() if c != "wrong"}
    full = {(r["rep"], r["id"]): r for r in by["all"]}
    res["chain_all"] = {c: {"answer": share(majority(split(x)[0])), "none": share(majority(split(x)[1]))} for c in ("dept", "wrong")
                        for x in [[full[r["rep"], r["id"]] if r["pick"] == k.NONE else r for r in by[c]]]}
    pos, flips = defaultdict(list), defaultdict(set)
    for r in split(by["all"])[0]:
        pos[r["pos"] // 200].append(r["pick"] == r["answer"])
        flips[r["id"]].add(r["pick"] == r["answer"])
    res["position"] = [{"ok": sum(v), "n": len(v), "ci": wilson(sum(v), len(v))} for _, v in sorted(pos.items())]
    res["position_flips"] = sum(len(v) > 1 for v in flips.values())
    # 여기부터는 측정 뒤에 더한 계산. 다수결이 가리는 호출 하나하나의 실수, "없음" 질문의 두 종류, 이름 확인까지 넣은 이어 묻기
    res["position_p"] = shuffle_test(by["all"])
    res["wrong_calls"] = {c: {"wrong": sum(r["pick"] != r["answer"] for r in split(rs)[0]), "n": len(split(rs)[0])} for c, rs in by.items()}
    res["none_kind"] = {c: {kind: share({i: v for i, v in ok[c + "/none"].items() if questions[i]["kind"] == kind})
                            for kind in ("none-action", "none-topic")} for c in by if c != "wrong"}
    few = {c: Counter(r["id"] for r in split(by[c])[0] if r["rep"] < 3 and r["pick"] != r["answer"]) for c in ("all", "dept")}
    more = [few["all"][i] - few["dept"][i] for i in few["all"].keys() | few["dept"].keys()]
    x, y = sum(d > 0 for d in more), sum(d < 0 for d in more)
    res["calls_all_vs_dept"] = {"all_worse": x, "dept_worse": y, "p": mcnemar(dict(enumerate([True] * x + [False] * y)), dict(enumerate([False] * x + [True] * y)))["p"]}
    checked = lambda r: {**r, "pick": k.NONE if r["pick"].startswith("?") else r["pick"]}
    res["chain_all_checked"] = {c: {"answer": share(majority(split(x)[0])), "none": share(majority(split(x)[1]))} for c in ("dept", "wrong")
                                for x in [[checked(full[r["rep"], r["id"]]) if checked(r)["pick"] == k.NONE else r for r in by[c]]]}
    res["overlap"] = {c: {str(f): share({i: v for i, v in ok[c].items() if questions[i]["overlap"] is f}) for f in (True, False)}
                      for c in ("all", "search-20", "search-5")}
    res["missed"] = {c: sorted(i for i, v in ok[c].items() if not v) for c in ok}
    return res


def list_cost(model, cond):
    """질문 1,000개에 목록을 읽히는 입력 비용(달러). 답(출력)은 뺀다.
    캐시를 처음 쓰는 비용은 1,000개 비용에서는 빼고, 손익분기 호출 수(dept-breakeven-calls)에는 넣는다. 한 번 쓰는 비용은 dept-write에 따로 둔다."""
    p, t = b.PRICES[model], {c: cond[c]["tokens"] for c in ("all", "dept", "search-20")}
    # 캐시를 한 번 쓰는 비용까지 넣어, 역할 목록이 검색 20개보다 싸지는 호출 수
    calls = 1
    while t["dept"] * (p[1] + (calls - 1) * p[2]) >= calls * t["search-20"] * p[0]:
        calls += 1
    # 역할 목록 뒤에 다른 부서 일의 비율(10%, 30%)만큼 한 번 더 물을 때. 캐시는 살아 있다고 본다
    again = {f"dept+{c} {x}%": round((t["dept"] * p[2] + x / 100 * t[c] * r) / 1000, 2)
             for c, r in (("all", p[2]), ("search-20", p[0])) for x in (10, 30)}
    return {"dept-breakeven-calls": calls, **again, **{c: round(cond[c]["tokens"] * p[0] / 1000, 2) for c in ("all", "dept", "search-20", "search-5")},
            **{"dept-write": round(cond["dept"]["tokens"] * p[1] / 1e6, 5)},
            **{c + "-cache": round(cond[c]["tokens"] * p[2] / 1000, 2) for c in ("all", "dept")}}


def main():
    questions = {q["id"]: q for q in k.load("questions.jsonl")}
    family = {s["name"]: s["family"] for s in k.load("skills.jsonl")}
    out = {"models": {m: model_result([json.loads(x) for x in (M / f"{m}.jsonl").open()], family, questions)
                      for m in ("haiku", "sonnet")}}
    out["cost"] = {m: list_cost(f"jp.anthropic.claude-{m}-5-5", out["models"][m]["cond"]) for m in out["models"]}
    top = json.loads((M / "search.json").read_text())["top"]
    has = [q for q in questions.values() if q["answer"] != k.NONE]
    out["recall"] = {str(n): sum(q["answer"] in top[q["id"]][:n] for q in has) for n in (1, 3, 5, 10, 20, 30, 50)}
    out["recall_family"] = {str(n): sum(any(family[s] == q["family"] for s in top[q["id"]][:n]) for q in has) for n in (1, 5, 20)}
    # 측정 뒤에 더한 계산: 검색에 걸린 스킬의 이웃을 묶음째 넣으면 정답이 드는 질문 수와 평균 목록 길이
    kin = Counter(family.values())
    out["recall_group"] = {str(n): {"ok": out["recall_family"][str(n)],
                                    "size": round(st.mean(sum(kin[f] for f in {family[s] for s in top[q["id"]][:n]}) for q in has), 1)}
                           for n in (5, 20)}
    if (M / "latency.jsonl").exists():
        lat = defaultdict(list)
        for r in map(json.loads, (M / "latency.jsonl").open()):
            if r["cached"] == (r["usage"].get("cacheReadInputTokens", 0) > 0):  # 캐시를 만든 호출은 뺀다
                lat[f"{r['model']} {r['size']} {'캐시' if r['cached'] else '캐시 없음'}"].append(r["first"])
        out["latency"] = {n: {"n": len(v), "median": round(st.median(v), 2), "min": min(v), "max": max(v)} for n, v in lat.items()}
    (M / "summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    for m, r in out["models"].items():
        print(f"\n{m}: {r['calls']}회 ${r['usd']}")
        for c, v in r["cond"].items():
            n = v["none"] or {"ok": "-", "n": "-"}
            print(f"  {c:10} 정답 {v['answer']['ok']}/{v['answer']['n']} {v['answer']['ci']}  없음 {n['ok']}/{n['n']}"
                  f"  입력 {v['tokens']:,}  출력 {v['out_tokens']}  정답이 빠진 질문 {v['not_shown']}\n      {v['outcomes']} {v['none_outcomes']}")
        for f in ("position_p", "wrong_calls", "none_kind", "calls_all_vs_dept", "chain_all_checked"):
            print("  " + f, r[f])
        print("  위치", [x["ok"] for x in r["position"]], "순서에 따라 바뀐 질문", r["position_flips"])
        print("  이름 확인 뒤 없음", {c: v["ok"] for c, v in r["checked_none"].items()}, "\n  없음이면 전부", r["chain_all"])
        print("  이어 묻기", r["chain"])
        for name, v in r["pairs"].items():
            print("   ", name, v)
        print("  낱말 겹침", r["overlap"])
    print("\n목록 비용", out["cost"])
    print("\n검색에 정답이 든 질문 수", out["recall"], "\n이웃 중 하나라도", out["recall_family"], "\n이웃째 넣으면", out["recall_group"], "\n첫 응답", out.get("latency"))


if __name__ == "__main__":
    main()
