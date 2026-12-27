"""고정한 목록과 질문으로 모델을 부르고 한 호출을 한 줄로 적는다. 중간에 멈추면 이어서 한다.

    python3 scripts/measure.py plan                      # 호출 수와 예상 비용만 계산
    python3 scripts/measure.py run haiku --limit 5       # 본 측정. --limit는 이 모델에 쓸 최대 달러
    python3 scripts/measure.py run sonnet --limit 5
    python3 scripts/measure.py latency --limit 1         # 한 번에 하나씩 불러 첫 응답 시간만 잰다
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor

import bedrock as b
import catalog as k

MODELS = {"haiku": "jp.anthropic.claude-haiku-5-5", "sonnet": "jp.anthropic.claude-sonnet-5-5"}
OUT = k.ROOT / "measured"
# 조건: (모델별 반복 수)
REPS = {
    "haiku": {"near-10": 3, "near-50": 3, "dept": 3, "all": 5,
              "far-10": 3, "far-50": 3, "far-200": 1, "far-1000": 1,
              "wrong": 3, "search-5": 3, "search-20": 3},
    "sonnet": {"near-10": 1, "dept": 1, "all": 1, "wrong": 1, "search-5": 1, "search-20": 1},
}
TOKENS_PER_SKILL, TOKENS_FIXED, OUT_TOKENS = 73.1, 180, 120


def skills_for(cond, q, rep, skills, found):
    """이 조건에서 모델에게 보여 줄 목록. 두 번째 값은 여러 질문이 함께 쓰는 목록이면 그 이름."""
    if cond == "all":
        return k.full(skills, rep), f"all{rep}"
    if cond == "dept":
        return k.block(skills, q["dept"], rep), f"{q['dept']}{rep}"
    if cond == "wrong":
        d = k.WRONG[q["dept"]]
        return k.block(skills, d, rep), f"{d}{rep}"
    kind, size = cond.split("-")
    if kind == "search":
        by_name = {s["name"]: s for s in skills}
        return [by_name[n] for n in found[q["id"]][:int(size)]], None
    return k.small(skills, q, int(size), kind == "near", rep), None


def search(skills, questions):
    """질문마다 가까운 스킬 50개의 이름. 한 번 만들면 파일을 다시 쓴다."""
    path = OUT / "search.json"
    if not path.exists():
        c = b.client()
        docs, t1 = b.embed(c, [f"{s['name']}: {s['description']}" for s in skills], "search_document")
        qs, t2 = b.embed(c, [q["text"] for q in questions], "search_query")
        rows = {q["id"]: [skills[i]["name"] for i in b.rank(v, docs)[:50]] for q, v in zip(questions, qs)}
        path.write_text(json.dumps({"model": b.EMBED, "tokens": {"skills": t1, "questions": t2}, "top": rows},
                                   ensure_ascii=False))
    return json.loads(path.read_text())["top"]


def jobs(model, questions):
    for cond, reps in REPS[model].items():
        for rep in range(reps):
            for q in questions:
                if cond == "wrong" and q["answer"] == b.NONE:
                    continue
                yield cond, rep, q


def estimate(model, questions):
    p, total, seen, n = b.PRICES[MODELS[model]], 0, set(), 0
    for cond, rep, q in jobs(model, questions):
        size = {"all": 1000, "dept": 200, "wrong": 200}.get(cond) or int(cond.split("-")[1])
        t = size * TOKENS_PER_SKILL + TOKENS_FIXED
        if cond in ("all", "dept", "wrong"):
            key = (cond == "all", rep, k.WRONG[q["dept"]] if cond == "wrong" else q["dept"] if cond == "dept" else "")
            rate = p[2] if key in seen else p[1]
            seen.add(key)
        else:
            rate = p[0]
        total += (t * rate + OUT_TOKENS * p[3]) / 1e6
        n += 1
    return n, total


def run(model, limit, workers=8):
    skills, questions = k.load("skills.jsonl"), k.load("questions.jsonl")
    k.check(skills, questions)
    found = search(skills, questions)
    path = OUT / f"{model}.jsonl"
    old = [json.loads(x) for x in path.open()] if path.exists() else []
    done = {(r["cond"], r["rep"], r["id"]) for r in old}
    budget = b.Budget(limit, sum(r["cost"] for r in old))
    c = b.client()
    groups = {}
    for cond, rep, q in jobs(model, questions):
        if (cond, rep, q["id"]) not in done:
            items, shared = skills_for(cond, q, rep, skills, found)
            groups.setdefault(shared, []).append((cond, rep, q, items))
    with path.open("a", encoding="utf-8") as f, ThreadPoolExecutor(workers) as pool:
        def one(job, shared):
            cond, rep, q, items = job
            budget.check()
            try:
                r = b.ask(c, MODELS[model], items, q["text"], cache=shared is not None)
            except Exception as e:  # 실패는 틀린 답으로 세지 않는다. 다시 실행하면 이 호출만 한다.
                print("실패", cond, rep, q["id"], type(e).__name__, str(e)[:120])
                return
            budget.add(r["cost"])
            names = [s["name"] for s in items]
            shown = names.index(q["answer"]) if q["answer"] in names else -1
            row = {"cond": cond, "rep": rep, "id": q["id"], "size": len(items), "pos": shown, "answer": q["answer"],
                   **r, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
        for shared, todo in groups.items():
            if shared is not None:   # 첫 호출이 끝나야 캐시가 생긴다
                one(todo[0], shared)
                todo = todo[1:]
            list(pool.map(lambda j: one(j, shared), todo))
            print(shared or "질문별 목록", len(todo), f"누적 ${budget.spent:.2f}", flush=True)


def latency(limit, n=20):
    """목록 크기와 캐시 여부를 번갈아 가며 한 번에 하나씩 부른다."""
    skills, questions = k.load("skills.jsonl"), k.load("questions.jsonl")
    c, budget = b.client(), b.Budget(limit)
    asked = [q for q in questions if q["answer"] != b.NONE][::7][:n]
    path = OUT / "latency.jsonl"
    if path.exists():
        raise SystemExit(f"{path.name}이 이미 있습니다. 다시 재려면 다른 이름으로 옮기세요.")
    with path.open("w", encoding="utf-8") as f:
        for i, q in enumerate(asked):
            for model in MODELS:
                for size, cached in [(10, False), (50, False), (200, False), (200, True), (1000, False), (1000, True)]:
                    if model == "sonnet" and size >= 200 and not cached:
                        continue  # 비싸서 재지 않는다(1,000개는 한 번에 약 0.16달러)
                    budget.check()
                    items = (k.full(skills, 0) if size == 1000 else k.block(skills, "cs", 0) if size == 200 and cached
                             else k.block(skills, q["dept"], 0) if size == 200 else k.small(skills, q, size, True, 0))
                    r = b.ask(c, MODELS[model], items, q["text"], cache=cached)
                    budget.add(r["cost"])
                    f.write(json.dumps({"model": model, "size": size, "cached": cached, "turn": i, "id": q["id"], **r},
                                       ensure_ascii=False) + "\n")
                    f.flush()
    print(f"${budget.spent:.2f}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["plan", "run", "latency"])
    p.add_argument("model", nargs="?", choices=list(MODELS))
    p.add_argument("--limit", type=float, default=1.0)
    a = p.parse_args()
    if a.mode == "plan":
        for m in MODELS:
            n, usd = estimate(m, k.load("questions.jsonl"))
            print(f"{m}: {n:,}회, 약 ${usd:.2f}")
    elif a.mode == "run":
        run(a.model or p.error("모델을 고르세요"), a.limit)
    else:
        latency(a.limit)


if __name__ == "__main__":
    main()
