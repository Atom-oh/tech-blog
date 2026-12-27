#!/usr/bin/env python3
"""내 스킬 목록을 전부 보여 줄 때, 역할로 좁힐 때, 검색으로 좁힐 때의 정답률과 비용을 견준다.

    python3 skillcheck.py --skills ./skills --questions questions.tsv --dry-run   # 점검과 예상 비용만
    python3 skillcheck.py --skills ./skills --questions questions.tsv --max-usd 1

--skills     SKILL.md가 든 폴더(<폴더>/<역할>/<스킬>/SKILL.md이면 역할로도 견줌) 또는 name, description, role을 적은 JSONL
--questions  text, answer, role 열이 있는 TSV 또는 JSONL. 맞는 스킬이 없는 질문은 answer에 NONE을 적는다

종료 코드: 0 끝까지 잼, 2 목록이나 질문에 고칠 것이 있음, 3 일부 호출이 실패하거나 비용 한도에 닿음
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import bedrock as b

MODELS = {"haiku": "jp.anthropic.claude-haiku-5-5", "sonnet": "jp.anthropic.claude-sonnet-5-5"}


def front_matter(text):
    """SKILL.md 앞부분에서 name과 description을 읽는다. 여러 줄로 적은 description도 한 줄로 잇는다."""
    m = re.match(r"\ufeff?---\s*\n(.*?)\n---\s*(\n|$)", text, re.S)
    out, key = {}, None
    for line in (m.group(1).splitlines() if m else []):
        top = re.match(r"([A-Za-z_-]+):\s*(.*)$", line)
        if top:
            key, value = top.group(1), top.group(2).strip()
            out[key] = "" if re.fullmatch(r"[>|][+-]?\d*", value) else value
        elif key and line.strip():
            out[key] = (out[key] + " " + line.strip()).strip()
    return {k: v[1:-1] if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'" else v for k, v in out.items()}


def read_table(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        if str(path).endswith(".jsonl"):
            rows = [json.loads(line) for line in f if line.strip()]
        else:
            rows = list(csv.DictReader(f, delimiter="\t"))
    return [{**r, "role": (r.get("role") or r.get("dept") or "").strip()} for r in rows]


def read_skills(path):
    path = Path(path)
    if path.is_file():
        return read_table(path)
    out = []
    for p in sorted(path.rglob("SKILL.md")):
        meta, parts = front_matter(p.read_text(encoding="utf-8")), p.relative_to(path).parts
        out.append({"name": meta.get("name") or p.parent.name, "description": meta.get("description", ""),
                    "role": parts[0] if len(parts) > 2 else ""})
    return out


def problems(skills, questions):
    names = Counter(s.get("name") for s in skills)
    out = [f"이름이 겹침: {n} ({c}개)" for n, c in names.items() if c > 1]
    out += [f"설명이 비어 있음: {s.get('name')}" for s in skills if not (s.get("description") or "").strip()]
    out += [f"질문의 정답이 목록에 없음: {q.get('answer')} ← {(q.get('text') or '')[:40]}" for q in questions
            if q.get("answer") != b.NONE and q.get("answer") not in names]
    out += [f"글이 빈 질문: {i}번째" for i, q in enumerate(questions, 1) if not (q.get("text") or "").strip()]
    if not skills or not questions:
        out.append("스킬이나 질문이 하나도 없음")
    return out


def made_up(pick):
    """목록에 없는 이름을 스킬 이름처럼 적은 답인가. bedrock.pick은 목록에 없는 답 앞에 '?'를 붙인다."""
    return re.fullmatch(r"\?[A-Za-z0-9]+([-_:][A-Za-z0-9]+)*", pick) is not None


def guess_tokens(skills):
    """어림값. 한글은 글자마다 1.44토큰, 나머지는 3글자에 1토큰으로 센다(이 글의 목록 1,000개의 실제 토큰에 맞춤)."""
    text = b.menu(skills)
    ko = sum("가" <= c <= "힣" for c in text)
    return round(ko * 1.44 + (len(text) - ko) / 3)


def methods(skills, questions, tops, order):
    """방법 이름과, 질문마다 보여 줄 목록"""
    out = {"전부": [skills] * len(questions)}
    roles = {s["role"] for s in skills}
    if roles != {""} and all(q["role"] in roles for q in questions):
        by = {r: [s for s in skills if s["role"] == r] for r in roles}
        out["역할"] = [by[q["role"]] for q in questions]
    for n in tops:
        if n < len(skills):
            out[f"검색 {n}개"] = [[skills[j] for j in order[i][:n]] if order else skills[:n] for i in range(len(questions))]
    return out


def summary(name, shown, questions, answers):
    done = [(s, q, a) for s, q, a in zip(shown, questions, answers) if a]
    has = [x for x in done if x[1]["answer"] != b.NONE]
    non = [x for x in done if x[1]["answer"] == b.NONE]
    gone = [x for x in has if x[1]["answer"] not in {s["name"] for s in x[0]}]
    right = [x for x in has if x[2]["pick"] == x[1]["answer"]]
    return {"방법": name, "정답": f"{len(right)}/{len(has)}", "목록에 없었음": len(gone),
            "있었는데 틀림": len(has) - len(right) - len(gone),
            "없음 맞힘": f"{sum(x[2]['pick'] == b.NONE for x in non)}/{len(non)}",
            "지어낸 이름": sum(made_up(x[2]["pick"]) for x in done),
            "입력 토큰": round(sum(sum(a["usage"].get(k, 0) for k in ("inputTokens", "cacheReadInputTokens", "cacheWriteInputTokens"))
                               for _, _, a in done) / max(1, len(done))),
            "이번 비용": f"${sum(a['cost'] for _, _, a in done):.3f}", "답 못 받음": len(questions) - len(done)}


def ask_all(c, model, shown, questions, budget, workers):
    """같은 목록을 쓰는 질문끼리 모아, 첫 호출로 캐시를 만든 뒤 나머지를 함께 부른다."""
    answers, groups = [None] * len(questions), {}
    for i, s in enumerate(shown):
        groups.setdefault(id(s), []).append(i)

    def one(i, cache):
        if budget.spent >= budget.limit:
            return
        try:
            answers[i] = b.ask(c, model, shown[i], questions[i]["text"], cache=cache)
            budget.add(answers[i]["cost"])
        except Exception as e:
            print(f"  실패: {questions[i]['text'][:30]} ({type(e).__name__})", file=sys.stderr)
    single = []
    with ThreadPoolExecutor(workers) as pool:
        for ids in groups.values():
            if len(ids) == 1:
                single += ids
                continue
            one(ids[0], True)
            list(pool.map(lambda i: one(i, True), ids[1:]))
        list(pool.map(lambda i: one(i, False), single))
    return answers


def main(argv=None, client=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--skills", required=True)
    p.add_argument("--questions", required=True)
    p.add_argument("--model", choices=list(MODELS), default="haiku")
    p.add_argument("--top", default="5,20", help="검색으로 고를 개수")
    p.add_argument("--max-usd", type=float, default=1.0)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--details", help="틀린 질문을 적을 TSV")
    a = p.parse_args(argv)
    skills, questions, tops = read_skills(a.skills), read_table(a.questions), [int(x) for x in a.top.split(",") if x]
    bad = problems(skills, questions)
    if bad:
        print("먼저 고칠 것:", *bad[:20], sep="\n  ")
        return 2
    model, price = MODELS[a.model], b.PRICES[MODELS[a.model]]
    none = sum(q["answer"] == b.NONE for q in questions)
    print(f"스킬 {len(skills)}개, 질문 {len(questions)}개(없음이 정답 {none}개), {model}")
    if not none:
        print("주의: '없음'이 정답인 질문이 없어 엉뚱한 스킬을 고르는 버릇을 볼 수 없습니다.")
    print("\n예상 (글자 수로 어림, 비용은 질문 1,000개의 입력)")
    for name, shown in methods(skills, questions, tops, None).items():
        t = sum(guess_tokens(s) for s in {id(s): s for s in shown}.values()) / len({id(s) for s in shown})
        x = b.LONG[model][1] if model in b.LONG and t > b.LONG[model][0] else 1
        cached = "질문마다 달라 캐시 못 씀" if name.startswith("검색") else f"캐시에서 읽으면 ${t * x * price[2] / 1000:.2f}"
        print(f"{name}: {t:,.0f}토큰, ${t * x * price[0] / 1000:.2f}, {cached}")
    if a.dry_run:
        return 0
    c, budget, order = client or b.client(), b.Budget(a.max_usd), None
    if any(n < len(skills) for n in tops):
        docs, t1 = b.embed(c, [f"{s['name']}: {s['description']}" for s in skills], "search_document")
        qs, t2 = b.embed(c, [q["text"] for q in questions], "search_query")
        budget.add((t1 + t2) * b.EMBED_PRICE / 1e6)
        order = [b.rank(v, docs) for v in qs]
    rows, wrong = [], []
    for name, shown in methods(skills, questions, tops, order).items():
        answers = ask_all(c, model, shown, questions, budget, a.workers)
        rows.append(summary(name, shown, questions, answers))
        wrong += [(name, q["text"], q["answer"], r["pick"], "-" if q["answer"] == b.NONE else "예" if q["answer"] in {s["name"] for s in s_} else "아니요")
                  for s_, q, r in zip(shown, questions, answers) if r and r["pick"] != q["answer"]]
    print("\n결과")
    for r in rows:
        print(f"{r['방법']}: 정답 {r['정답']}, 없음 {r['없음 맞힘']}\n"
              f"  목록에 없었음 {r['목록에 없었음']}, 있었는데 틀림 {r['있었는데 틀림']}, 지어낸 이름 {r['지어낸 이름']}\n"
              f"  입력 {r['입력 토큰']:,}토큰, {r['이번 비용']}" + (f", 답 못 받음 {r['답 못 받음']}" if r["답 못 받음"] else ""))
    print(f"\n모두 ${budget.spent:.3f}")
    if a.details:
        with open(a.details, "w", encoding="utf-8", newline="") as f:
            csv.writer(f, delimiter="\t").writerows([("방법", "질문", "정답", "고른 것", "정답이 목록에 있었나"), *wrong])
    return 3 if any(r["답 못 받음"] for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
