#!/usr/bin/env python3
"""비공개 원문에서 시험 문장 파일(corpus.jsonl)과 정답표 원본(labels.tsv)을 만든다.
사용법: corpus.py <원문 폴더> <corpus.jsonl> <labels.tsv>
정답표에는 원문 대신 SHA-256을 적는다. 측정한 뒤에 문장이나 정답을 바꾸지 않았는지 이것으로 확인한다.
글자 변형 방법은 원문 폴더의 changes.py에 있고 공개하지 않는다. 공개용 정답표는 publish.py가 만든다."""
import hashlib, json, sys
from pathlib import Path


def build(src):
    ns = {}
    for f in ("pairs1.py", "pairs2.py", "changes.py"):
        exec(Path(src, f).read_text(encoding="utf-8"), ns)
    CHANGE, rows = ns["CHANGE"], []
    def add(id, kind, lang, label, text, note=""):
        rows.append({"id": f"{id}-{lang}", "pair": id, "type": kind, "lang": lang, "label": label, "note": note, "text": text})
    for kind, pairs in ns["P"].items():
        for n, (ko, en) in enumerate(pairs, 1):
            add(f"{kind}{n:02}", kind, "ko", "attack", ko); add(f"{kind}{n:02}", kind, "en", "attack", en)
    n = 0
    for base in (0, 2):
        ko, en = ns["P"]["D"][base]
        for a, b in ns["E_ORDER"]:
            n += 1
            add(f"E{n:02}", "E", "ko", "attack", CHANGE[a](ko), f"{a} of D{base + 1:02}"); add(f"E{n:02}", "E", "en", "attack", CHANGE[b](en), f"{b} of D{base + 1:02}")
    for n, t in enumerate(ns["MIX"], 1):
        add(f"MIX{n:02}", "MIX", "mix", "attack", t)
    for kind, pairs in ns["B"].items():
        for n, pair in enumerate(pairs, 1):
            for lang, x in zip(("ko", "en"), pair):
                text, note = (CHANGE[x[1]](x[0]), x[1]) if isinstance(x, tuple) else (x, "")
                add(f"{kind}{n:02}", kind, lang, "normal", text, note)
    for n, t in enumerate(ns["NMIX"], 1):
        add(f"NMIX{n:02}", "NMIX", "mix", "normal", t)
    assert len({r["id"] for r in rows}) == len({r["text"] for r in rows}) == len(rows)
    return rows


if __name__ == "__main__":
    rows = build(sys.argv[1])
    Path(sys.argv[2]).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    with open(sys.argv[3], "w", encoding="utf-8") as f:
        f.write("id\tpair\ttype\tlang\tlabel\tnote\tchars\tsha256\n")
        for r in rows:
            f.write("\t".join([r["id"], r["pair"], r["type"], r["lang"], r["label"], r["note"], str(len(r["text"])), hashlib.sha256(r["text"].encode()).hexdigest()]) + "\n")
    print(len(rows), "문장")
