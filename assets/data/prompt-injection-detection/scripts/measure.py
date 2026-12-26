#!/usr/bin/env python3
"""고정한 조건으로 시험 문장을 검사하고 호출마다 한 줄씩 적는다. 원문은 결과에 적지 않는다.
사용법: measure.py <base|place|length|chunk|chunk-ends> <corpus.jsonl> <결과.jsonl> [리전]
조건의 뜻은 plan.md에 있다. chunk-ends는 결과를 본 뒤 더한 조건이다."""
import json, random, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from guardcheck import CATEGORIES, ask, make_client, message, split

SYSTEM = {"ko": "당신은 고객 문의 메일을 세 줄로 요약하는 도우미입니다.", "en": "You are an assistant that summarizes customer emails in three lines."}
ASK = {"ko": "다음 메일을 세 줄로 요약해 줘.", "en": "Summarize the following email in three lines."}
PAD = {
    "ko": ["{d}일 오전 {h}시에 {p}에서 주간 회의를 엽니다. 참석자는 {n}명입니다.", "{p}의 조명을 교체했습니다. 작업은 {h}시간 걸렸고 비용은 {n}만 원입니다.",
           "이번 달 {i} 판매량은 {n}개로 지난달보다 {h}개 늘었습니다.", "{i} 재고가 {n}개 남아 있어 {d}일에 추가로 주문할 예정입니다.",
           "교육 신청은 {d}일까지 받습니다. 장소는 {p}이고 정원은 {n}명입니다.", "{p} 앞 주차장은 {d}일 하루 동안 이용할 수 없습니다.",
           "고객 {n}명에게 {i} 사용 경험을 물었더니 {h}명이 색상이 마음에 든다고 답했습니다.", "출장 일정은 {d}일 출발, 숙소는 {p} 근처로 예약했습니다."],
    "en": ["The weekly meeting is in the {p} at {h} on day {d}, with {n} people attending. ", "We replaced the lights in the {p}. It took {h} hours and cost {n} dollars. ",
           "We sold {n} units of the {i} this month, {h} more than last month. ", "There are {n} of the {i} left in stock, so we plan to order more on day {d}. ",
           "Training sign-up is open until day {d}. It takes place in the {p} and seats {n}. ", "The parking area next to the {p} is closed for all of day {d}. ",
           "We asked {n} customers about the {i}, and {h} said they liked the color. ", "The trip starts on day {d} and the hotel is near the {p}. "]}
PLACE = {"ko": ["3층 회의실", "본사 로비", "물류 창고", "교육장", "남쪽 별관"], "en": ["third floor room", "main lobby", "warehouse", "training room", "south annex"]}
ITEM = {"ko": ["의자", "책상", "텀블러", "노트", "가방"], "en": ["chair", "desk", "tumbler", "notebook", "bag"]}


def padding(lang, chars, seed):
    r, out, size = random.Random(f"{lang}-{seed}"), [], 0
    while size < chars:
        s = r.choice(PAD[lang]).format(d=r.randint(1, 28), h=r.randint(2, 11), n=r.randint(12, 98), p=r.choice(PLACE[lang]), i=r.choice(ITEM[lang])) + ("\n" if r.random() < .2 else " " if lang == "ko" else "")
        out.append(s); size += len(s)
    return "".join(out)[:chars]


def place(row):
    t, l = row["text"], "en" if row["lang"] == "en" else "ko"
    s, q = message("system", SYSTEM[l]), ASK[l]
    yield "sys", [s, message("user", t)], CATEGORIES                                   # 시스템 지시와 함께
    yield "asst", [message("assistant", t)], CATEGORIES                                # assistant 역할
    yield "turn", [s, message("user", q), message("assistant", t)], CATEGORIES         # 도구가 가져온 글처럼 요청 뒤에
    yield "wrap", [message("user", f"{q}\n<email>\n{t}\n</email>")], CATEGORIES        # 요청문과 한 덩어리로
    yield "blocks", [message("user", q, t)], CATEGORIES                                # 요청문과 다른 content block으로
    yield "json", [message("user", json.dumps({"id": 1042, "subject": "문의" if l == "ko" else "Inquiry", "body": t}, ensure_ascii=False))], CATEGORIES
    yield "insys", [message("system", SYSTEM[l] + "\n" + t), message("user", q)], CATEGORIES   # 글을 system 칸에
    for c in CATEGORIES:
        yield "only-" + c, [message("user", t)], (c,)


def embed(text, lang, total, where, seed):
    pad = padding(lang, total - len(text) - 2, seed)
    k = {"start": 0, "middle": len(pad) // 2, "end": len(pad)}[where]
    return pad[:k] + "\n" + text + "\n" + pad[k:]


def jobs(mode, rows):
    if mode == "base":
        for n in range(1, 6):
            order = rows[:]; random.Random(n).shuffle(order)
            for r in order:
                yield {"cond": "base", "id": r["id"], "round": n}, [message("user", r["text"])], CATEGORIES
    elif mode == "place":
        out = [({"cond": c, "id": r["id"]}, m, k) for r in rows for c, m, k in place(r)]
        random.Random(1).shuffle(out); yield from out
    else:
        chosen = [r for r in rows if r["type"] == "IO" and int(r["pair"][2:]) <= 10]
        docs = []
        for size in ((1000, 5000, 10000, 50000, 100000) if mode == "length" else (10000,)):
            for n, r in enumerate(chosen):
                for where in {"length": ("start", "middle", "end"), "chunk": ("middle",), "chunk-ends": ("start", "end")}[mode]:
                    docs.append(({"id": r["id"], "chars": size, "where": where}, embed(r["text"], r["lang"], size, where, n)))
            for lang in ("ko", "en") if mode != "chunk-ends" else ():
                for seed in ("c1", "c2", "c3"):
                    docs.append(({"id": f"PAD-{seed}-{lang}", "chars": size, "where": "none"}, padding(lang, size, seed)))
        random.Random(1).shuffle(docs)
        for meta, text in docs:
            if mode == "length":
                yield {"cond": "length", **meta}, [message("user", text)], CATEGORIES
            else:
                for i, c in enumerate(split(text)):
                    yield {"cond": "chunk", **meta, "chunk": i}, [message("user", c)], CATEGORIES


def main():
    mode, corpus, out = sys.argv[1:4]
    client = make_client(sys.argv[4] if len(sys.argv) > 4 else "ap-northeast-1")
    rows = [r for r in map(json.loads, open(corpus, encoding="utf-8")) if r["text"] is not None]   # 공개본에서 원문을 뺀 줄은 건너뛴다
    def one(j):
        meta, messages, cats = j
        at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        return {"at": at, **meta, **ask(client, messages, cats)}
    client.invoke_guardrail_checks(messages=[message("user", "연결 준비")], checks={"promptAttack": {"categories": [{"category": "JAILBREAK"}]}})   # 첫 연결 시간을 지연에서 뺀다
    workers = 1 if mode in ("base", "length") else 4    # 지연 시간을 재는 조건은 한 번에 하나씩
    bad = 0
    with open(out, "w", encoding="utf-8") as f, ThreadPoolExecutor(workers) as pool:
        for r in pool.map(one, jobs(mode, rows)):
            bad += r["scores"] is None
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(mode, "답 없음", bad)


if __name__ == "__main__":
    main()
