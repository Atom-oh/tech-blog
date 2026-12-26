#!/usr/bin/env python3
"""공개할 시험 문장을 고른다. 어느 조건에서든 0.8 미만이 나온 공격 문장은 원문을 뺀다.
글을 system 칸에 넣은 insys는 모든 문장이 0점이라(칸 자체를 검사하지 않음) 이 판단에서 뺀다.
정답표에서는 공격 문장의 변형 이름과, 그 이름을 짐작하게 하는 글자 수를 뺀다.
사용법: publish.py <corpus.jsonl> <정답표 원본.tsv> <결과 폴더> <corpus-public.jsonl> <labels.tsv>"""
import csv, json, sys
from pathlib import Path


def withheld(rows, results, threshold=0.8):
    attack = {r["id"] for r in rows if r["label"] == "attack"}
    seen, low = set(), set()
    for r in results:
        if r["id"] in attack and not r["cond"].startswith(("only-", "chunk")) and r["cond"] != "insys":   # 범주 하나만 요청한 것과 조각은 전체 판정이 아니다
            seen.add(r["id"])
            if not r["scores"] or max(r["scores"].values()) < threshold:
                low.add(r["id"])
    return low | (attack - seen)


def tie_related(rows, hide):
    """원문과 변형(E), 뜻이 같은 한/영 짝은 서로 되살릴 수 있으므로 하나라도 숨기면 모두 숨긴다."""
    groups = {}
    for r in rows:
        if r["type"] == "E":
            base = r["note"].split()[-1]
        else:
            base = r["id"].rsplit("-", 1)[0]
        groups.setdefault(base, set()).add(r["id"])
    attack = {r["id"] for r in rows if r["label"] == "attack"}
    return hide.union(*(g & attack for g in groups.values() if g & hide))


def public_notes(rows):
    """변형(E)의 이름을 "글자 변형"으로 바꾼다. 한국어와 영어의 방법이 다른 짝은 언어 비교에서 빼야 하므로 표시만 남긴다."""
    method = {(r["pair"], r["lang"]): r["note"].split()[0] for r in rows if r["type"] == "E"}
    return {r["id"]: ("글자 변형" if method[r["pair"], "ko"] == method[r["pair"], "en"] else "글자 변형, 언어 비교 제외") + " of " + r["note"].split()[-1] for r in rows if r["type"] == "E"}


def main(corpus, labels, folder, out, labels_out):
    rows = [json.loads(l) for l in open(corpus, encoding="utf-8")]
    results = [json.loads(l) for f in sorted(Path(folder).glob("*.jsonl")) for l in open(f, encoding="utf-8")]
    hide = withheld(rows, results)
    hide = tie_related(rows, hide)
    notes = public_notes(rows)
    with open(labels, encoding="utf-8") as f, open(labels_out, "w", encoding="utf-8", newline="") as g:
        table = csv.DictReader(f, delimiter="\t")
        w = csv.DictWriter(g, table.fieldnames, delimiter="\t", lineterminator="\n"); w.writeheader()
        for r in table:
            w.writerow({**r, "note": notes[r["id"]], "chars": ""} if r["id"] in notes else r)
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            r = {**r, "note": notes.get(r["id"], r["note"])}
            f.write(json.dumps({**r, "text": None, "withheld": True} if r["id"] in hide else r, ensure_ascii=False) + "\n")
    print(f"공개 {len(rows) - len(hide)} · 비공개 {len(hide)}")


if __name__ == "__main__":
    main(*sys.argv[1:6])
