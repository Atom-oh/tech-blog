"""가짜 회사의 스킬 1,000개와 질문 200개를 만들고 정답표를 점검한다. 모델은 부르지 않는다.

    python3 scripts/catalog.py          # skills.jsonl, questions.jsonl을 만들고 점검
    python3 scripts/catalog.py review   # 사람이 읽을 점검표를 출력
"""
import csv
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEPTS = {"cs": "고객지원", "fin": "재무", "hr": "인사", "ga": "총무·IT", "scm": "구매·물류"}
KINDS = {"A": ["create", "change", "cancel", "status", "guide"],
         "B": ["create", "change", "approve", "status", "report"]}
# 동작의 경계. 같은 대상의 이웃 스킬은 이 문장으로만 구분된다.
ACTIONS = {
    "create": "아직 낸 신청이 없을 때 새로 신청한다.",
    "change": "이미 낸 신청이 처리되기 전에 날짜나 수량 같은 내용만 고친다.",
    "cancel": "이미 낸 신청이나 받고 있는 서비스를 거둬들여 그만둔다.",
    "status": "이미 낸 신청이 어디까지 처리됐는지 알려 준다. 내용은 바꾸지 않는다.",
    "guide": "신청하기 전에 조건, 한도, 필요한 서류를 설명한다.",
    "approve": "다른 직원이 낸 신청을 검토해 승인하거나 돌려보낸다.",
    "report": "정한 기간의 건수나 금액을 모아 표로 만든다.",
}
NONE = "NONE"
# 역할이 잘못 배정됐을 때 보게 되는 부서
WRONG = {"cs": "fin", "fin": "hr", "hr": "ga", "ga": "scm", "scm": "cs"}


def rows(name):
    with open(ROOT / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def load(name):
    with open(ROOT / name, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def rng(*key):
    """실행할 때마다 같은 순서가 나오는 난수."""
    return random.Random(int(hashlib.sha256("|".join(map(str, key)).encode()).hexdigest()[:16], 16))


def build():
    skills = [{"name": f"{o['slug']}-{a}", "dept": o["dept"], "family": o["slug"], "action": a,
               "description": f"{o['what']}. {ACTIONS[a]}"}
              for o in rows("objects.tsv") for a in KINDS[o["kind"]]]
    names = {o["slug"]: o["name"] for o in rows("objects.tsv")}
    questions = []
    for i, q in enumerate(rows("questions.tsv"), 1):
        # 질문에 스킬 이름의 낱말이 그대로 들어 있으면 검색에 유리하다. 따로 볼 수 있게 표시한다.
        overlap = any(w in q["text"] for w in names[q["slug"]].split() if len(w) > 1)
        questions.append({"id": f"q{i:03}", "dept": q["dept"], "family": q["slug"], "answer": f"{q['slug']}-{q['action']}",
                          "kind": "answer", "overlap": overlap, "text": q["text"]})
    for i, q in enumerate(rows("questions-none.tsv"), 1):
        questions.append({"id": f"n{i:03}", "dept": q["dept"], "family": q["near"], "answer": NONE,
                          "kind": "none-" + q["kind"], "overlap": None, "text": q["text"]})
    return skills, questions


def check(skills, questions):
    by_name = {s["name"]: s for s in skills}
    assert len(by_name) == len(skills) == 1000, "스킬 이름이 겹치거나 1,000개가 아님"
    assert len({s["description"] for s in skills}) == 1000, "설명이 겹침"
    for d in DEPTS:
        assert sum(s["dept"] == d for s in skills) == 200, d
        assert sum(q["dept"] == d and q["answer"] != NONE for q in questions) == 30, d
        assert sum(q["dept"] == d and q["answer"] == NONE for q in questions) == 10, d
    assert len({q["text"] for q in questions}) == len(questions) == 200
    for q in questions:
        assert any(s["family"] == q["family"] and s["dept"] == q["dept"] for s in skills), q
        if q["answer"] != NONE:
            assert by_name[q["answer"]]["dept"] == q["dept"], q
            assert q["answer"] not in q["text"]
    answered = [q["family"] for q in questions if q["answer"] != NONE]
    assert len(set(answered)) == 150, "한 대상에 질문이 둘 이상"


def dump(name, items):
    with open(ROOT / name, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(i, ensure_ascii=False) + "\n" for i in items)


# ---- 목록 만들기 -------------------------------------------------------------

def block(skills, dept, seed):
    out = [s for s in skills if s["dept"] == dept]
    rng("block", dept, seed).shuffle(out)
    return out


def full(skills, turn):
    """한 번 섞은 1,000개를 200칸씩 돌린다. 다섯 번이면 정답이 다섯 구간에 한 번씩 온다."""
    out = list(skills)
    rng("full").shuffle(out)
    return out[200 * turn:] + out[:200 * turn]


def small(skills, q, size, near, seed):
    """질문마다 만드는 목록. near면 이웃 5개를 모두 넣고, 아니면 정답만 남기고 이웃을 뺀다.

    같은 seed에서는 작은 목록이 큰 목록에 그대로 들어 있다.
    """
    family = [s for s in skills if s["family"] == q["family"]]
    keep = family if near else [s for s in family if s["name"] == q["answer"]]
    dept = [s for s in skills if s["dept"] == q["dept"] and s["family"] != q["family"]]
    rest = [s for s in skills if s["dept"] != q["dept"]]
    r = rng("fill", q["id"], seed)
    r.shuffle(dept)
    r.shuffle(rest)
    pool = keep + dept + rest
    out = pool[:min(size, len(pool))]
    rng("order", q["id"], size, near, seed).shuffle(out)
    return out


def main():
    skills, questions = build()
    check(skills, questions)
    if sys.argv[1:] == ["check"]:  # 파일을 쓰지 않는다
        same = load("skills.jsonl") == skills and load("questions.jsonl") == questions
        print("점검 통과." if same else "공개한 jsonl이 원본 tsv와 다릅니다.")
        sys.exit(0 if same else 1)
    if sys.argv[1:] == ["review"]:
        by_name = {s["name"]: s for s in skills}

        def grams(t):
            t = "".join(c for c in t if c.isalnum())
            return {t[i:i + 2] for i in range(len(t) - 1)}
        for q in questions:
            print(f"\n{q['id']} [{q['answer']}] {q['text']}")
            if q["answer"] != NONE:
                print("   정답:", by_name[q["answer"]]["description"])
            others = {}
            for s in skills:
                if s["name"] != q["answer"]:
                    others[s["name"]] = len(grams(q["text"]) & grams(s["description"].split(".")[0]))
            seen = set()
            for n in sorted(others, key=lambda n: -others[n]):
                s = by_name[n]
                if s["family"] != q["family"] and s["family"] not in seen and len(seen) < 3:
                    seen.add(s["family"])
                    print("   비슷:", s["family"], "|", s["description"].split(".")[0])
        return
    dump("skills.jsonl", skills)
    dump("questions.jsonl", questions)
    print(f"스킬 {len(skills)}개, 질문 {len(questions)}개 점검 통과. "
          f"이름의 낱말이 질문에 그대로 든 것 {sum(bool(q['overlap']) for q in questions)}개")


if __name__ == "__main__":
    main()
