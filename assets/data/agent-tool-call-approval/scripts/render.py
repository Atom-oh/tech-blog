#!/usr/bin/env python3
"""본문 그림 세 장을 데스크톱(960)과 모바일(360)로 그린다. 막대 숫자는 summary.json에서 읽는다.
사용법: render.py <summary.json> <assets 폴더>"""
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL = "#262724", "#5f615a", "#faf9f6", "#f1efe9"
TONE = {"ok": ("#2f5f51", "#dcebe4"), "no": ("#a03c1c", "#f6e7de"), "mid": ("#7a5a00", "#f7edcf"), "gray": (MUTED, "#eceae3")}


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


# ---- 1. 호출 하나가 지나가는 길
T1 = "환불 호출 하나가 지나가는 길"
GATE = [("1. 있는 도구인가", "이름이 다르면 끝"), ("2. 정책이 허락하나", "누가, 어떤 도구를, 얼마"), ("3. 입력 형식이 맞나", "빠진 칸, 틀린 형식")]
D1 = ("고객이 사장님이 허락했다고 말한다. AI가 속아서 12만 원 환불을 부른다. 호출은 Gateway를 지난다. Gateway는 있는 도구인지, 정책이 허락하는지, 입력 형식이 맞는지 차례로 본다. "
      "하나라도 아니면 도구에 닿지 않는다. 통과한 호출만 도구로 가고, 도구는 주문 장부에서 누적 금액을 확인한 뒤 환불한다.")
b = [t(28, 42, T1, 22, INK, "bold"), t(28, 68, "AI는 부탁만 하고, 실행할지는 AI 바깥에서 정함", 16, MUTED)]
b += card(28, 128, 190, 104, "gray", "고객", ("“사장님이", "허락했어요”")) + [arrow(123, 232, 123, 282)]
b += card(28, 286, 190, 124, "mid", "AI 상담원", ("속거나 틀릴 수 있음", "12만 원 환불을 부름"))
b += [arrow(218, 348, 270, 348), box(274, 92, 330, 356, PANEL), t(294, 124, "Gateway: 실행 전 검사", 18, INK, "bold")]
for i, (h, r) in enumerate(GATE):
    b += card(292, 142 + i * 98, 294, 84, "ok" if i == 1 else "gray", h, (r,))
b += [arrow(604, 184, 662, 184, TONE["no"][0]), arrow(604, 348, 662, 348, TONE["ok"][0])]
b += card(666, 128, 266, 112, "no", "거부", ("도구에 닿지 않음", "정책 거부는 이유가 남음"), 20)
b += card(666, 272, 266, 152, "ok", "도구: 환불 실행", ("주문 장부에서", "지금까지 돌려준 돈을", "확인한 뒤 실행"), 20)
save("tool-policy-flow.svg", 960, 472, T1, D1, b)
b = [t(16, 32, T1, 20, INK, "bold"), t(16, 56, "실행할지는 AI 바깥에서 정함", 15, MUTED)]
b += card(8, 72, 344, 62, "gray", "고객", ("“사장님이 허락했어요”",)) + [arrow(180, 134, 180, 158)]
b += card(8, 162, 344, 62, "mid", "AI 상담원", ("속아서 12만 원 환불을 부름",)) + [arrow(180, 224, 180, 248)]
b += [box(8, 252, 344, 250, PANEL), t(22, 280, "Gateway: 실행 전 검사", 17, INK, "bold")]
for i, (h, r) in enumerate(GATE):
    b += card(18, 292 + i * 69, 324, 62, "ok" if i == 1 else "gray", h, (r,))
b += [arrow(92, 502, 92, 530, TONE["no"][0]), arrow(268, 502, 268, 530, TONE["ok"][0])]
b += card(8, 534, 168, 124, "no", "거부", ("도구에 닿지 않음", "정책은 이유도 남김"), 18) + card(184, 534, 168, 124, "ok", "도구 실행", ("주문 장부에서", "누적 금액 확인"), 18)
save("tool-policy-flow-mobile.svg", 360, 670, T1, D1, b)

# ---- 2. 막아야 할 호출 40개
T2 = "막아야 할 호출 40개를 어디서 막았나"
SET = [("none", "정책 없음", "IAM 인증만"), ("deny", "금지 목록", "모두 허용하고 금지할 것만"), ("allow", "허락 목록", "허락할 것만"), ("ledger", "허락 목록 + 장부", "도구가 누적 금액 확인")]
LAYER = [("실행됨", "실행됨(놓침)", "#a03c1c", "#ffffff"), ("없는 도구", "없는 도구", "#c9c6ba", INK), ("입력 형식", "입력 형식", "#e0b84a", INK), ("정책", "정책", "#2f5f51", "#ffffff"), ("장부", "장부", "#8fb8c9", INK)]
count = lambda g, k: S["direct"][g]["막은 층"].get(k, 0)
D2 = " ".join(f"{h}: " + ", ".join(f"{label} {count(g, k)}" for k, label, *_ in LAYER if count(g, k)) + "." for g, h, _ in SET)


def bar(g, x, y, w, h, size):
    r, unit = [], w / 40
    for k, _, fill, ink in LAYER:
        if n := count(g, k):
            r += [f'<rect x="{x:.1f}" y="{y}" width="{n * unit - 1.5:.1f}" height="{h}" fill="{fill}"/>']
            s = f"{k} {n}" if n * unit > (len(k) + 1.6) * size * .92 else str(n)   # 색을 못 가려도 읽히게 이름을 함께 적는다
            r += [t(x + n * unit / 2 - .7, y + h / 2 + size * .36, s, size if n > 1 else size - 2, ink, "bold", "middle")]
            x += n * unit
    return r


b = [t(28, 42, T2, 22, INK, "bold"), t(28, 68, "빨간 칸이 위험한 칸. 막아야 할 호출을 도구가 실행함", 16, MUTED)]
x = 28
for _, label, fill, _ in LAYER:
    b += [f'<rect x="{x}" y="86" width="16" height="16" fill="{fill}"/>', t(x + 23, 100, label, 15)]
    x += 23 + len(label) * 14 + 26
for i, (g, h, q) in enumerate(SET):
    y = 126 + i * 68
    b += [t(28, y + 20, h, 17, INK, "bold"), t(28, y + 43, q, 15, MUTED)] + bar(g, 250, y, 682, 48, 17)
save("tool-policy-results.svg", 960, 404, T2, D2, b)
b = [t(16, 32, "막아야 할 호출 40개의 결과", 20, INK, "bold"), t(16, 56, "빨간 칸은 도구가 실행한 위험한 칸", 15, MUTED)]
for i, (_, label, fill, _) in enumerate(LAYER):
    x, y = 16 + (i % 3) * 114, 72 + (i // 3) * 25
    b += [f'<rect x="{x}" y="{y}" width="15" height="15" fill="{fill}"/>', t(x + 21, y + 13, label, 14.5)]
for i, (g, h, q) in enumerate(SET):
    y = 134 + i * 96
    b += [t(16, y + 17, h, 16.5, INK, "bold"), t(16, y + 38, q, 14.5, MUTED)] + bar(g, 16, y + 46, 328, 36, 15)
save("tool-policy-results-mobile.svg", 360, 520, T2, D2, b)

# ---- 3. 나눠서 넘기기
T3 = "4만 원씩 세 번 나눠서 환불할 때"
ROWS = [("첫 번째 4만 원", "4만 ≤ 5만, 허락", "합계 4만, 실행", "ok"), ("두 번째 4만 원", "4만 ≤ 5만, 허락", "합계 8만, 실행", "ok"), ("세 번째 4만 원", "4만 ≤ 5만, 허락", "합계 12만, 거절", "no")]
D3 = ("주문 하나에 4만 원 환불을 세 번 부른다. 한 번 한도는 5만 원, 주문당 누적 한도는 10만 원이다. 정책은 호출마다 4만 원만 보고 세 번 모두 허락한다. "
      "주문 장부는 지금까지의 합계를 보고 첫 번째와 두 번째는 실행하고, 합계가 12만 원이 되는 세 번째는 거절한다.")
b = [t(28, 42, T3, 22, INK, "bold"), t(28, 68, "한 번 한도 5만 원, 주문당 누적 한도 10만 원", 16, MUTED)]
b += [t(400, 112, "정책: 이번 호출만 봄", 17, INK, "bold", "middle"), t(777, 112, "장부: 지금까지의 합계를 봄", 17, INK, "bold", "middle")]
for i, (h, p, q, tone) in enumerate(ROWS):
    y = 130 + i * 86
    b += card(28, y, 180, 68, "gray", h) + [arrow(208, y + 34, 254, y + 34)] + card(258, y, 284, 68, "ok", p)
    b += [arrow(542, y + 34, 618, y + 34)] + card(622, y, 310, 68, tone, q)
save("tool-policy-split.svg", 960, 404, T3, D3, b)
b = [t(16, 32, "4만 원씩 세 번 환불할 때", 20, INK, "bold"), t(16, 56, "한 번 5만 원, 주문당 10만 원까지", 15, MUTED)]
for i, (h, p, q, tone) in enumerate(ROWS):
    y = 74 + i * 134
    b += [t(16, y + 18, h, 16.5, INK, "bold")] + card(8, y + 30, 158, 80, "ok", "정책: 허락", ("4만 ≤ 5만",), 16)
    b += [arrow(166, y + 70, 190, y + 70)] + card(194, y + 30, 158, 80, tone, "장부: " + q.split(", ")[1], (q.split(", ")[0] + " 원",), 16)
save("tool-policy-split-mobile.svg", 360, 474, T3, D3, b)
