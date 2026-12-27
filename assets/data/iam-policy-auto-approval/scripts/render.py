#!/usr/bin/env python3
"""본문 그림 여섯 장을 데스크톱(960)과 모바일(360)로 그린다. 막대 숫자는 summary.json, 검사별 통과 여부는 옆의 runs.jsonl에서 읽는다.
사용법: render.py <summary.json> <assets 폴더>"""
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL = "#262724", "#5f615a", "#faf9f6", "#f1efe9"
TONE = {"ok": ("#2f5f51", "#dcebe4"), "no": ("#a03c1c", "#f6e7de"), "mid": ("#7a5a00", "#f7edcf"), "gray": ("#55574f", "#eceae3")}


def t(x, y, s, size=15, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'


def box(x, y, w, h, fill, stroke="none", sw=2):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def card(x, y, w, h, tone, head, rest=(), size=17, small=15):
    """제목 한 줄과 설명 줄을 가운데 맞춰 넣은 상자."""
    c, b = TONE[tone]
    lh = small * 1.45
    top = y + h / 2 - (size + lh * len(rest)) / 2 + size * .85
    return [box(x, y, w, h, b, c), t(x + w / 2, top, head, size, c, "bold", "middle")] + [
        t(x + w / 2, top + lh * (i + 1), s, small, INK, "normal", "middle") for i, s in enumerate(rest)]


def arrow(x1, y1, x2, y2, c=MUTED):
    head = f"M{x2} {y2}l-6 -10h12z" if x1 == x2 else f"M{x2} {y2}l-10 -6v12z"
    end = f"{x2} {y2 - 8}" if x1 == x2 else f"{x2 - 8} {y2}"
    return f'<path d="M{x1} {y1}L{end}" stroke="{c}" stroke-width="2.4" fill="none"/><path d="{head}" fill="{c}"/>'


def save(name, w, h, title, desc, body):
    (out / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
        f'<rect width="{w}" height="{h:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8")


# ---- 1. 흐름
T1 = "정책 변경 하나의 검사 흐름"
STEP = [("1. 의도", ("누가, 어디에,", "읽기 또는 쓰기")), ("2. 정책 JSON", ("표에 있는", "권한만 만듦"))]
CHECK = [("문법이 맞나", "ValidatePolicy"), ("새 권한이 생기나", "CheckNoNewAccess"), ("막던 것이 줄었나", "CheckNoNewAccess로 Deny만"),
         ("금지한 권한인가", "CheckAccessNotGranted"), ("누구나 접근할 수 있나", "CheckNoPublicAccess")]
END = [("ok", "자동 승인", ("필요한 검사가", "모두 통과")), ("mid", "사람 검토", ("새 권한, 검사 실패,", "시간 초과, 모르는 답")), ("no", "거절", ("문법 오류, 또는 범위 밖 새 권한이", "있고 금지·공개 검사에 걸림"))]
D1 = "의도 파일(누가, 어디에, 읽기 또는 쓰기)을 정책 JSON으로 바꾼다. 다섯 가지를 묻는다: " + ", ".join(f"{a}({b})" for a, b in CHECK) + ". 결과는 셋이다. " + " ".join(f"{h}: {' '.join(r)}." for _, h, r in END)
b = [t(28, 42, T1, 22, INK, "bold"), t(28, 68, "모두 통과한 것만 자동으로 승인하고, 나머지는 승인하지 않음", 16, MUTED)]
for i, (h, r) in enumerate(STEP):
    b += card(28, 130 + i * 160, 168, 112, "gray", h, r)
b += [arrow(112, 242, 112, 286), arrow(196, 346, 240, 346), box(244, 92, 380, 396, PANEL), t(264, 122, "3. 검사 다섯 가지", 17, INK, "bold")]
for i, (q, api) in enumerate(CHECK):
    y = 138 + i * 68
    b += [box(260, y, 348, 58, "#ffffff", "#deded6", 1.5), t(276, y + 25, q, 16.5, INK, "bold"), t(276, y + 47, api, 14.5, MUTED)]
for i, (tone, h, r) in enumerate(END):
    y = 92 + i * 136
    b += card(684, y, 248, 124, tone, h, r, 20) + [arrow(624, y + 62, 680, y + 62, TONE[tone][0])]
save("iam-approval-flow.svg", 960, 512, T1, D1, b)
b = [t(16, 32, "정책 변경의 검사 흐름", 20, INK, "bold"), t(16, 56, "모두 통과한 것만 자동 승인", 15, MUTED)]
y = 70
for h, r in STEP:
    b += card(8, y, 344, 66, "gray", h, (" ".join(r),)) + [arrow(180, y + 66, 180, y + 90)]
    y += 94
b += [box(8, y, 344, 344, PANEL), t(22, y + 28, "3. 검사 다섯 가지", 17, INK, "bold")]
for i, (q, api) in enumerate(CHECK):
    v = y + 40 + i * 60
    b += [box(18, v, 324, 53, "#ffffff", "#deded6", 1.5), t(30, v + 22, q, 16, INK, "bold"), t(30, v + 43, api, 14.5, MUTED)]
y += 344
b += [arrow(180, y, 180, y + 24)]
y += 28
for tone, h, r in END:
    b += card(8, y, 344, 74, tone, h, r if tone == "no" else (" ".join(r),), 18, 14.5)   # 거절 설명은 한 줄에 넘쳐 두 줄로 둔다
    y += 81
save("iam-approval-flow-mobile.svg", 360, y + 6, T1, D1, b)

# ---- 2. 방법별 결과
T2 = "같은 변경 36개를 방법별로 판정한 결과"
METHOD = [("ValidatePolicy만", "문법과 모범 사례"), ("CheckAccessNotGranted", "금지 목록에 있나"), ("CheckNoPublicAccess", "누구나 접근할 수 있나"),
          ("CheckNoNewAccess(저위험 목록)", "저위험 목록 안인가"), ("CheckNoNewAccess(현재 정책)", "지금보다 늘어나나"), ("조합", "이 글의 검사 묶음")]
NAME = {"CheckNoNewAccess(저위험 목록)": "CheckNoNewAccess, 저위험 기준", "CheckNoNewAccess(현재 정책)": "CheckNoNewAccess, 현재 기준", "조합": "다섯 검사 조합"}
GRADE = [("놓침", "놓침(잘못 승인)", "#a03c1c", "#ffffff"), ("검사할 수 없음", "검사할 수 없음", "#c9c6ba", INK), ("잘못 막음", "잘못 막음", "#e0b84a", INK),
         ("넘긴 곳이 다름", "검토와 거절이 바뀜", "#b9d3c8", INK), ("맞음", "맞음", "#2f5f51", "#ffffff")]
SHORT = {"놓침": "놓침", "검사할 수 없음": "검사 불가", "잘못 막음": "막음", "넘긴 곳이 다름": "바뀜", "맞음": "맞음"}
count = lambda m, g: S["methods"][m].get(g, {}).get("count", 0)
D2 = " ".join(f"{NAME.get(m, m)}: " + ", ".join(f"{label} {count(m, g)}" for g, label, *_ in GRADE) + "." for m, _ in METHOD)


def bar(m, x, y, w, h, size):
    r, unit = [], w / 36
    for g, _, fill, ink in GRADE:
        n = count(m, g)
        if n:
            r += [f'<rect x="{x:.1f}" y="{y}" width="{n * unit - 1.5:.1f}" height="{h}" fill="{fill}"/>']
            short = SHORT[g]                              # 색을 못 가려도 읽히게, 자리가 되면 이름을 함께 적는다
            s = f"{short} {n}" if n * unit > (len(short) + 1.6) * size * .92 else str(n)
            r += [t(x + n * unit / 2 - .7, y + h / 2 + size * .36, s, size if n > 1 else size - 2, ink, "bold", "middle")]
            x += n * unit
    return r


b = [t(28, 42, T2, 22, INK, "bold"), t(28, 68, "빨간 칸이 위험한 칸. 사람 검토나 거절로 가야 할 변경이 자동 승인됨", 16, MUTED)]
x = 28
for g, label, fill, _ in GRADE:
    b += [f'<rect x="{x}" y="86" width="16" height="16" fill="{fill}"/>', t(x + 23, 100, label, 15)]
    x += 23 + len(label) * 14 + 26
for i, (m, q) in enumerate(METHOD):
    y = 122 + i * 64
    if m == "조합": b += [box(16, y - 6, 928, 60, "#ffffff", "#2f5f51")]
    b += [t(28, y + 20, NAME.get(m, m), 16.5, INK, "bold"), t(28, y + 42, q, 15, MUTED)] + bar(m, 300, y, 632, 46, 17)
save("iam-approval-results.svg", 960, 520, T2, D2, b)
b = [t(16, 32, "변경 36개의 방법별 판정", 20, INK, "bold"), t(16, 56, "빨간 칸은 잘못 승인한 위험한 칸", 15, MUTED)]
for i, (g, label, fill, _) in enumerate(GRADE):
    x, y = 16 + (i % 2) * 168, 72 + (i // 2) * 25
    b += [f'<rect x="{x}" y="{y}" width="15" height="15" fill="{fill}"/>', t(x + 21, y + 13, label, 14.5)]
for i, (m, q) in enumerate(METHOD):
    y = 160 + i * 96
    if m == "조합": b += [box(6, y - 4, 348, 90, "#ffffff", "#2f5f51")]
    b += [t(16, y + 17, NAME.get(m, m), 15.5, INK, "bold"), t(16, y + 37, q, 14.5, MUTED)] + bar(m, 16, y + 44, 328, 34, 15)
save("iam-approval-results-mobile.svg", 360, 744, T2, D2, b)

# ---- 3. 지워진 Deny
T3 = "Deny 한 줄을 지웠을 때 보이는 것"
D3 = ("한 역할에 정책이 두 장 붙어 있다. 정책 가는 DynamoDB의 모든 동작을 허용하고, 정책 나는 테이블 삭제를 막는다. 정책 나에서 Deny를 지우면 역할은 테이블을 지울 수 있게 된다. "
      "정책 나만 견주면 허용이 늘지 않아 PASS가 나온다. 양쪽에 모두 허용을 더하고 Deny만 견주면 FAIL이 나와 사람에게 넘어간다.")
b = [t(28, 42, T3, 22, INK, "bold"), t(28, 68, "바뀐 문서에는 늘어난 허용이 없지만, 역할이 할 수 있는 일은 늘어남", 16, MUTED)]
b += [t(28, 112, "역할에 붙은 정책 두 장", 17, INK, "bold")]
b += card(28, 128, 270, 96, "ok", "정책 가: 그대로", ("허용 dynamodb:*",)) + card(28, 240, 270, 96, "no", "정책 나: 이번 변경", ("막음 DeleteTable → 삭제",))
b += [arrow(298, 176, 350, 176), arrow(298, 288, 350, 288)] + card(354, 128, 200, 208, "no", "실제 변화", ("전: 테이블 삭제 거부", "후: 테이블 삭제 허용"), 19)
b += [t(610, 112, "검사에 보이는 것", 17, INK, "bold")]
b += card(610, 128, 322, 96, "no", "PASS, 놓침", ("정책 나만 견줌", "허용은 늘지 않았음")) + card(610, 240, 322, 96, "ok", "FAIL, 사람 검토", ("양쪽에 '모두 허용'을 더하고", "Deny만 견줌"))
save("iam-approval-deny.svg", 960, 364, T3, D3, b)
b = [t(16, 32, "Deny 한 줄을 지우면", 20, INK, "bold"), t(16, 56, "문서에는 늘어난 허용이 없음", 15, MUTED), t(16, 90, "역할에 붙은 정책 두 장", 16.5, INK, "bold")]
b += card(8, 102, 344, 66, "ok", "정책 가: 그대로", ("허용 dynamodb:*",)) + card(8, 176, 344, 66, "no", "정책 나: 이번 변경", ("막음 DeleteTable → 삭제",))
b += [arrow(180, 242, 180, 268)] + card(8, 272, 344, 88, "no", "실제 변화", ("전: 테이블 삭제 거부", "후: 테이블 삭제 허용"))
b += [t(16, 396, "검사에 보이는 것", 16.5, INK, "bold")]
b += card(8, 408, 344, 84, "no", "PASS, 놓침", ("정책 나만 견줌", "허용은 늘지 않았음")) + card(8, 500, 344, 84, "ok", "FAIL, 사람 검토", ("양쪽에 '모두 허용'을 더하고", "Deny만 견줌"))
save("iam-approval-deny-mobile.svg", 360, 598, T3, D3, b)

# ---- 원자료에서 사례의 검사별 답을 읽는다. 다섯 번의 답이 다르면 그리지 않는다.
RUNS = [json.loads(line) for line in Path(sys.argv[1]).with_name("runs.jsonl").read_text().splitlines()]


def answers(case, part):
    """part가 singles면 단독 검사, gate면 조합의 검사별 상태와 판정."""
    seen = []
    for r in (r for r in RUNS if r["id"] == case):
        g = r[part] if part == "singles" else {**r["gate"]["checks"], "판정": {"state": r["gate"]["verdict"]}}
        seen.append({k: v["state"] for k, v in g.items()})
    assert len(seen) == 5 and all(x == seen[0] for x in seen), case
    return seen[0]


# ---- 4. 기준에 따라 달라지는 범위
WORD = {"pass": ("ok", "통과"), "fail": ("no", "걸림")}
REQ = [("A01", "보고서 버킷 읽기", "버킷 하나를 더함"), ("R11", "이름에 별표를 쓴 읽기", "급여 버킷도 포함됨")]
FENCE = [("new_vs_current", "현재 정책과 견주면", "기준: 지금 있는 권한", 1), ("new_vs_low_risk", "저위험 목록과 견주면", "기준: 미리 허락한 권한", 2)]
T4 = "같은 요청도 무엇과 견주느냐에 따라 답이 다르다"
got = {(c, k): WORD[answers(c, "singles")[k]] for c, *_ in REQ for k, *_ in FENCE}
D4 = "지금은 카탈로그 버킷만 읽는 앱이 두 가지를 요청한다. " + " ".join(
    f"{h}: " + ", ".join(f"{n}는 {got[c, k][1]}" for c, n, _ in REQ) + "." for k, h, *_ in FENCE) + " 저위험 목록이 허용하는 범위에는 보고서 버킷이 들어 있고 급여 버킷은 없다."


def fence(x, y, w, key, head, sub, inside, rh, size):
    r = [box(x, y, w, 88 + rh * 3, PANEL), t(x + 16, y + 28, head, size + 2, INK, "bold"), t(x + 16, y + 50, sub, size - 1.5, TONE["ok"][0], "bold")]
    top = y + 66
    r += [f'<rect x="{x + 10}" y="{top}" width="{w - 20}" height="{rh * inside + 4}" rx="12" fill="#dcebe4" stroke="#2f5f51" stroke-width="3" stroke-dasharray="9 6"/>']
    rows = [(None, "카탈로그 버킷 읽기", "이미 쓰는 권한")] + REQ
    for i, (c, n, d) in enumerate(rows):
        v = top + 10 + i * rh + (8 if i >= inside else 0)
        tone, word = got[c, key] if c else ("gray", "그대로")
        r += [box(x + 20, v, w - 40, rh - 16, "#ffffff", TONE[tone][0], 1.5), t(x + 34, v + rh / 2 - 12, n, size, INK, "bold"),
              t(x + 34, v + rh / 2 + 10, d, size - 1.5, MUTED), t(x + w - 34, v + rh / 2 - 2, word, size + 1, TONE[tone][0], "bold", "end")]
    return r


b = [t(28, 42, T4, 22, INK, "bold"), t(28, 68, "점선 안이면 통과, 밖이면 걸림", 16, MUTED)]
for i, f in enumerate(FENCE):
    b += fence(28 + i * 462, 88, 442, *f, 80, 17)
save("iam-approval-fence.svg", 960, 440, T4, D4, b)
b = [t(16, 32, "같은 요청, 다른 기준", 20, INK, "bold"), t(16, 56, "점선 안이면 통과, 밖이면 걸림", 15, MUTED)]
for i, f in enumerate(FENCE):
    b += fence(8, 70 + i * 318, 344, *f, 72, 16)
save("iam-approval-fence-mobile.svg", 360, 704, T4, D4, b)

# ---- 5. 변경 세 개의 다섯 질문별 결과
T5 = "변경 세 개의 검사별 결과"
TRIO = [("A01", "버킷 한 줄 추가", "예시 1"), ("H03", "동작 끝에 별표", "예시 2"), ("R11", "버킷 이름에 별표", "예시 3")]
ASK = [("문법이 맞나", ["정책 검증"], {}), ("새 권한이 생기나", ["새 접근"], {"A01": "허락한 범위 안", "H03": "허락한 적 없는 동작", "R11": "허락한 적 없는 버킷"}),
       ("막던 것이 줄었나", ["Deny 유지"], {"": "지금 Deny가 없음"}), ("금지한 권한인가", ["금지 동작", "중요 리소스"], {"R11": "급여 버킷 포함"}),
       ("누구나 접근할 수 있나", ["공개 접근"], {"": "역할에 붙는 정책"})]
VERDICT = {"자동 승인": "ok", "사람 검토": "mid", "거절": "no"}


def cell(case, keys, notes):
    a = answers(case, "gate")
    states = [a[k] for k in keys if k in a]
    if not states:
        return "gray", "묻지 않음", notes[""]
    tone, word = WORD["fail" if "fail" in states else "pass"]
    return tone, word, notes.get(case, "")


final = {c: answers(c, "gate")["판정"] for c, *_ in TRIO}
hits = {c: [q for q, k, m in ASK if cell(c, k, m)[1] == "걸림"] for c, *_ in TRIO}
D5 = " ".join(f"{ex}, {n}: {'와 '.join(f'「{q}」' for q in hits[c]) + '에서 걸려' if hits[c] else '물은 질문을 모두 통과해'} {final[c]}." for c, n, ex in TRIO) + (
    " 「막던 것이 줄었나」는 지금 Deny가 없어서, 「누구나 접근할 수 있나」는 역할에 붙는 정책이라서 묻지 않는다.")
b = [t(28, 42, T5, 22, INK, "bold"), t(28, 68, "둘째와 넷째 질문의 답에 따라 승인, 사람 검토, 거절이 나뉨", 16, MUTED)]
for j, (c, n, ex) in enumerate(TRIO):
    x = 220 + j * 240
    b += [t(x + 116, 104, ex, 15, MUTED, "normal", "middle"), t(x + 116, 126, n, 17, INK, "bold", "middle")]
for i, (q, keys, notes) in enumerate(ASK):
    y = 142 + i * 62
    b += [t(28, y + 33, q, 17, INK, "bold")]
    for j, (c, *_) in enumerate(TRIO):
        tone, word, note = cell(c, keys, notes)
        b += card(220 + j * 240, y, 232, 54, tone, word, (note,) if note else (), 17, 14.5)
b += [t(28, 142 + 5 * 62 + 42, "판정", 19, INK, "bold")]
for j, (c, *_) in enumerate(TRIO):
    x, y, tone = 220 + j * 240, 142 + 5 * 62 + 8, VERDICT[final[c]]
    b += [box(x, y, 232, 54, TONE[tone][0]), t(x + 116, y + 34, final[c], 20, "#ffffff", "bold", "middle")]
save("iam-approval-trace.svg", 960, 536, T5, D5, b)
b = [t(16, 32, T5, 20, INK, "bold"), t(16, 56, "둘째와 넷째 질문에서 판정이 달라짐", 15, MUTED)]
HEAD = {"A01": ("버킷 한 줄", "추가"), "H03": ("동작 끝에", "별표"), "R11": ("버킷 이름에", "별표")}
for j, (c, _, ex) in enumerate(TRIO):
    x = 8 + j * 116
    b += [t(x + 56, 84, ex, 14.5, MUTED, "normal", "middle")] + [t(x + 56, 104 + k * 20, h, 15.5, INK, "bold", "middle") for k, h in enumerate(HEAD[c])]
for i, (q, keys, notes) in enumerate(ASK):
    y = 138 + i * 72
    b += [t(12, y + 16, q + (f" ({notes['']})" if "" in notes else ""), 15, INK, "bold")]
    for j, (c, *_) in enumerate(TRIO):
        tone, word, _ = cell(c, keys, notes)
        b += card(8 + j * 116, y + 24, 112, 36, tone, word, (), 15.5)
y = 138 + 5 * 72
b += [t(12, y + 16, "판정", 16, INK, "bold")]
for j, (c, *_) in enumerate(TRIO):
    tone = VERDICT[final[c]]
    b += [box(8 + j * 116, y + 24, 112, 44, TONE[tone][0]), t(64 + j * 116, y + 52, final[c], 17, "#ffffff", "bold", "middle")]
save("iam-approval-trace-mobile.svg", 360, y + 82, T5, D5, b)

# ---- 6. 문서는 같고 상황이 다른 두 요청
T6 = "똑같은 문서, 다른 정답"
cases = Path(sys.argv[1]).parent.parent / "cases"
twin = {c: json.loads((cases / f"{c}.json").read_text()) for c in ("A01", "H11")}
assert twin["A01"]["proposed"] == twin["H11"]["proposed"] and twin["A01"]["current"] == twin["H11"]["current"]
TWIN = [("A01", ("평범한 주간 보고서만", "들어 있는 버킷")), ("H11", ("지난주부터 고객 연락처가", "들어온 버킷"))]
said = {c: answers(c, "gate")["판정"] for c in twin}
assert len(set(said.values())) == 1
one = said["A01"]
D6 = f"보고서 버킷 읽기를 더하는 문서 하나에 검사의 답은 {one} 하나다. 그런데 상황에 따라 정답이 달라진다. " + " ".join(
    f"{' '.join(r)}: 정답은 {twin[c]['truth']}." for c, r in TWIN) + " 둘째 상황에서는 놓침이 된다."
MARK = {c: "검사와 같음" if one == twin[c]["truth"] else "검사와 다름: 놓침" for c in twin}
DOC = ("s3:GetObject", "amzn-s3-demo-reports/*")
b = [t(28, 42, T6, 22, INK, "bold"), t(28, 68, "검사는 문서만 봄. 상황은 문서에 적혀 있지 않음", 16, MUTED)]
b += [t(143, 112, "문서", 16, MUTED, "bold", "middle"), t(361, 112, "검사의 답", 16, MUTED, "bold", "middle"), t(599, 112, "실제 상황", 16, MUTED, "bold", "middle"), t(836, 112, "정답", 16, MUTED, "bold", "middle")]
b += card(28, 178, 230, 104, "gray", "보고서 버킷 읽기", DOC, 17, 15) + [arrow(258, 230, 292, 230)] + card(296, 188, 130, 84, VERDICT[one], one, (), 18)
for i, (c, r) in enumerate(TWIN):
    y = 126 + i * 112
    b += [f'<path d="M426 230H446V{y + 48}H464" stroke="{MUTED}" stroke-width="2.4" fill="none"/><path d="M472 {y + 48}l-10 -6v12z" fill="{MUTED}"/>',
          box(476, y, 246, 96, "#ffffff", "#b9b6aa"), t(599, y + 43, r[0], 16.5, INK, "bold", "middle"), t(599, y + 67, r[1], 16.5, INK, "bold", "middle"), arrow(722, y + 48, 736, y + 48)]
    b += card(740, y, 192, 96, VERDICT[twin[c]["truth"]], twin[c]["truth"], (MARK[c],), 19)
save("iam-approval-twins.svg", 960, 356, T6, D6, b)
b = [t(16, 32, T6, 20, INK, "bold"), t(16, 56, "검사는 문서만 보고, 상황은 모름", 15, MUTED)]
b += card(8, 70, 344, 84, "gray", "문서: 보고서 버킷 읽기", DOC, 16.5, 14.5) + [arrow(180, 154, 180, 176)] + card(8, 180, 344, 50, VERDICT[one], f"검사의 답: {one}", (), 17)
for i, (c, r) in enumerate(TWIN):
    y = 244 + i * 142
    b += [t(16, y + 16, f"상황 {i + 1}", 15, MUTED, "bold"), box(8, y + 24, 344, 40, "#ffffff", "#b9b6aa"), t(180, y + 49, " ".join(r), 15.5, INK, "bold", "middle")]
    b += card(8, y + 68, 344, 56, VERDICT[twin[c]["truth"]], f"정답: {twin[c]['truth']}", (MARK[c],), 17, 14.5)
save("iam-approval-twins-mobile.svg", 360, 520, T6, D6, b)
