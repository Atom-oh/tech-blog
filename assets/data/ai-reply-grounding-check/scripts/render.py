#!/usr/bin/env python3
"""본문 그림을 데스크톱(960)과 모바일(360)로 그린다. 숫자는 measured/summary.json에서 읽는다.
사용법: render.py <summary.json> <assets 폴더>"""
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, WHITE = "#262724", "#5f615a", "#faf9f6", "#ffffff"
TONE = {"ok": ("#2f5f51", "#dcebe4"), "no": ("#a03c1c", "#f6e7de"), "mid": ("#7a5a00", "#f7edcf"), "gray": (MUTED, "#eceae3"), "blue": ("#2b5c78", "#dfeaf0")}
GREEN, RED, GOLD, BLUE = (TONE[k][0] for k in ("ok", "no", "mid", "blue"))


def t(x, y, s, size=15, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'


def box(x, y, w, h, fill, stroke="none", sw=2, rx=10):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def card(x, y, w, h, tone, head, rest=(), size=17, small=15):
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
    flat = []
    for item in body:
        flat += item if isinstance(item, list) else [item]
    (out / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
        f'<rect width="{w}" height="{h:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(flat) + "\n</svg>\n", encoding="utf-8")


def heads(title, sub, mobile):
    return [t(16, 32, title, 19, INK, "bold"), t(16, 56, sub, 14.5, MUTED)] if mobile else [t(28, 42, title, 23, INK, "bold"), t(28, 69, sub, 16, MUTED)]


# ---- 1. 흐름
T1 = "답변은 근거 검사를 지나야 상담원에게 간다"
D1 = "1. AI가 답변 초안을 쓴다. 2. 코드가 초안을 문장으로 나눈다. 3. 모델이 문장마다 설명서의 근거 번호를 찾는다. 4. 코드가 판정한다. 모든 문장에 근거가 있으면 통과, 근거 없는 문장이 있으면 막음, 검사가 고장 나면 확인 불가다. 통과한 초안은 사람이 읽고 보낸다. 막음과 확인 불가는 까닭을 붙여 사람이 고치거나 새로 쓴다."
steps = [("gray", "1. 초안", ("AI가 답을 씀",)), ("blue", "2. 나누기", ("코드가 문장으로",)), ("mid", "3. 근거 찾기", ("모델이 문장마다", "설명서 번호를 적음")), ("blue", "4. 판정", ("코드가 표를 읽고", "셋 중 하나로"))]
ends = [("ok", "통과", ("모든 문장에 근거가 있음", "→ 사람이 읽고 보냄")), ("no", "막음", ("근거 없는 문장이 있음", "→ 그 문장을 표시해 사람에게")), ("gray", "확인 불가", ("시간 초과, 깨진 응답, 권한 오류", "→ 통과가 아님. 사람에게"))]
b = heads(T1, "모델은 근거를 찾기만 하고, 내보낼지는 코드와 사람이 정한다", False)
for i, (tone, h, r) in enumerate(steps):
    b += card(28 + i * 232, 96, 208, 106, tone, h, r, 19, 16)
    if i < 3:
        b.append(arrow(238 + i * 232, 149, 258 + i * 232, 149))
b.append(f'<path d="M828 202V228H172V240M480 228V240M828 228V240" stroke="{MUTED}" stroke-width="2.4" fill="none"/>')
for i, (tone, h, r) in enumerate(ends):
    b += card(28 + i * 306, 242, 292, 112, tone, h, r, 19, 16)
save("replycheck-flow.svg", 960, 380, T1, D1, b)
b = heads("답변이 나가기 전의 네 단계", "내보낼지는 코드와 사람이 정한다", True)
y = 74
for i, (tone, h, r) in enumerate(steps):
    b += card(16, y, 328, 74 if len(r) == 1 else 92, tone, h, r, 18, 15.5)
    y += 74 if len(r) == 1 else 92
    b.append(arrow(180, y, 180, y + 20))
    y += 22
for tone, h, r in ends:
    b += card(16, y, 328, 92, tone, h, r, 18, 15.5)
    y += 100
save("replycheck-flow-mobile.svg", 360, y + 8, T1, D1, b)

# ---- 2. 틀린 종류별로 막은 수
GATES = [("code", "메뉴·숫자만", "코드"), ("classic", "Guardrails", "Classic"), ("standard", "Guardrails", "Standard"), ("haiku", "문장별 대조", "Haiku 5.5"), ("opus", "문장별 대조", "Opus 5.5")]
KINDS = [("menu", "없는 메뉴", "[설정 > 언어]"), ("value", "틀린 숫자", "35도를 40도로"), ("flip", "된다 ↔ 안 된다", "반대로 말함"), ("extra", "지어낸 말", "무료로 바꿔 드려요"), ("misuse", "메뉴의 용도", "있지만 그 일을 못 함")]
F = {k: S["fixed"][k]["planned"] for k, *_ in GATES}
T2 = "틀린 답은 종류마다 막는 검사가 달랐다"
D2 = "직접 쓴 틀린 답 50개 중 막은 수. " + " ".join(f"{a} {c}: " + ", ".join(f"{n} {F[k]['bad']['by'][kk][1]}개 중 {F[k]['bad']['by'][kk][0]}개" for kk, n, _ in KINDS) + f". 모두 50개 중 {F[k]['bad']['block']}개. 맞는 답 50개 중 잘못 막은 수 {F[k]['good']['block']}개." for k, a, c in GATES)


def grid(x0, y0, first, cw, rh, s, mobile):
    b = []
    if mobile:
        for c0, c1, n in ((0, 0, "코드"), (1, 2, "가드레일"), (3, 4, "문장별 대조")):
            b.append(t(x0 + first + (c0 + c1 + 1) * cw / 2, y0 + 14, n, s, INK, "bold", "middle"))
        b += [t(x0 + first + (j + .5) * cw, y0 + 36, n, 13, MUTED, "normal", "middle") for j, n in ((1, "Classic"), (2, "Standard"), (3, "Haiku"), (4, "Opus"))]
    else:
        for j, (k, a, c) in enumerate(GATES):
            b += [t(x0 + first + (j + .5) * cw, y0 + 16, a, s, INK, "bold", "middle"), t(x0 + first + (j + .5) * cw, y0 + 16 + s * 1.35, c, s - 1, MUTED, "normal", "middle")]
    y = y0 + 48
    for kk, n, ex in KINDS:
        if mobile:
            two = {"menu": ("없는", "메뉴"), "value": ("틀린", "숫자"), "flip": ("된다↔", "안 된다"), "extra": ("지어낸", "말"), "misuse": ("메뉴의", "용도")}[kk]
            b += [t(x0, y + rh / 2 - 3, two[0], s, INK, "bold"), t(x0, y + rh / 2 + 14, two[1], s, INK, "bold")]
        else:
            b += [t(x0, y + rh / 2 - 2, n, s + 2, INK, "bold"), t(x0, y + rh / 2 + 18, ex, s - 1, MUTED)]
        for j, (k, *_) in enumerate(GATES):
            v, tot = F[k]["bad"]["by"][kk]
            tone = "ok" if v / tot >= .8 else "mid" if v / tot >= .4 else "no"
            b += [box(x0 + first + j * cw + 3, y + 3, cw - 6, rh - 6, TONE[tone][1], TONE[tone][0], 1.6, 8), t(x0 + first + j * cw + cw / 2, y + rh / 2 + 6, f"{v}/{tot}", s + 2, TONE[tone][0], "bold", "middle")]
        y += rh
    y += 10
    for side, n, col in (("bad", "막은 틀린 답" if not mobile else "틀린 답", GREEN), ("good", "잘못 막은 맞는 답" if not mobile else "맞는 답", RED)):
        b.append(t(x0, y + 24, n, s + (0 if mobile else 2), col, "bold"))
        b += [t(x0 + first + j * cw + cw / 2, y + 25, f"{F[k][side]['block']}/50", s + (2 if mobile else 5), col, "bold", "middle") for j, (k, *_) in enumerate(GATES)]
        y += 36
    return b, y


g_, y = grid(28, 92, 204, 140, 58, 16, False)
save("replycheck-kinds.svg", 960, y + 16, T2, D2, heads(T2, "직접 쓴 답 100개. 칸은 막은 수/전체. Guardrails Classic은 한국어를 지원하지 않아 참고값", False) + g_)
g_, y = grid(12, 72, 60, 55.4, 48, 14, True)
save("replycheck-kinds-mobile.svg", 360, y + 12, T2, D2, heads("종류마다 막는 검사가 달랐다", "막은 수/전체. Classic은 한국어 미지원", True) + g_)

# ---- 3. 맞는 답이 막힌 까닭
W, A = S["block_reasons"], S["added"]["opus"]
total = sum(W.values())
WHY = [("added", "gray", "설명서에 없는 말을 덧붙임", "“공유기에서 2.4GHz를 켜신 뒤…”"), ("handoff", "blue", "고객센터에 물어보라는 말", "“정확한 가격은 고객센터에 문의해 주세요”"), ("manual_gap", "mid", "설명서에 빠진 메뉴 위치", "“온도는 [홈 > 난방]에서 바꿉니다”"), ("checker_mistake", "no", "검사의 실수", "“네, 가능합니다”를 막음")]
T3 = f"막힌 맞는 답 {total}개, 검사의 실수는 {W['checker_mistake']}개"
D3 = f"AI가 설명서를 보고 쓴 맞는 답 393개 중 Opus 검사가 막은 {total}개의 까닭. " + ", ".join(f"{n} {W[k]}개" for k, _, n, _ in WHY) + f". 설명서에 두 문장(온도는 [홈 > 난방]에서 바꾼다, 설명서에 없는 내용은 고객센터에 문의하도록 안내한다)을 더하자 막힌 맞는 답이 {A['before']['correct']['block']}개에서 {A['after']['correct']['block']}개로 줄었다."


def reasons(x, y, w, s, mobile):
    b, full = [], (w if mobile else 430)
    for k, tone, n, ex in WHY:
        c, bg = TONE[tone]
        bw = full * W[k] / max(W.values()) * (.8 if mobile else .86)
        if mobile:
            b += [t(x, y + 16, n, s + 1, INK, "bold"), t(x, y + 37, ex, s - .5, MUTED), box(x, y + 46, bw, 22, bg, c, 1.6, 5), t(x + bw + 9, y + 63, f"{W[k]}개", s + 2, c, "bold")]
            y += 88
        else:
            b += [t(x, y + 20, n, s + 2, INK, "bold"), t(x, y + 43, ex, s, MUTED), box(x + 400, y + 8, bw, 32, bg, c, 1.6, 6), t(x + 400 + bw + 12, y + 31, f"{W[k]}개", 20, c, "bold")]
            y += 64
    return b, y


sub = f"맞는 답 393개 중 Opus 5.5 검사가 막은 {total}개. Claude가 읽고 나눴고 예문은 줄여 옮김"
g_, y = reasons(28, 92, 904, 16, False)
g_ += card(28, y + 6, 904, 66, "ok", f"설명서에 두 문장을 더하자 막힌 맞는 답 {A['before']['correct']['block']}개 → {A['after']['correct']['block']}개", ("“온도는 [홈 > 난방]에서 바꿉니다”, “설명서에 없는 내용은 고객센터에 문의하도록 안내합니다”",), 19, 16)
save("replycheck-reasons.svg", 960, y + 92, T3, D3, heads(T3, sub, False) + g_)
g_, y = reasons(16, 72, 328, 15, True)
g_ += card(16, y, 328, 74, "ok", f"막힌 맞는 답 {A['before']['correct']['block']}개 → {A['after']['correct']['block']}개", ("설명서에 두 문장을 더한 뒤",), 18, 15)
save("replycheck-reasons-mobile.svg", 360, y + 90, T3, D3, heads(f"막힌 맞는 답 {total}개의 까닭", f"검사의 실수는 {W['checker_mistake']}개. 예문은 줄여 옮김", True) + g_)

# ---- 4. 규칙 하나를 고쳤을 때
Q = {r: (S["model"]["haiku"][r]["with_manual"]["correct"]["block"], S["fresh"][r]) for r in ("planned", "strict", "current")}
T4 = "구멍 하나를 막은 규칙이 맞는 답을 더 막았다"
RULES = [("planned", "처음 규칙", "표시를 그대로 믿음", "gray"), ("strict", "급히 고친 규칙", "말투 + 메뉴·숫자", "no"), ("current", "다시 고친 규칙", "말투 + 설명서에 없는 것", "ok")]
D4 = "Haiku 검사에 규칙 셋을 적용한 결과. " + " ".join(f"{n}({d}): 맞는 답 393개 중 {Q[r][0]}개를 막음. 새 문의에서 틀린 답 20개 중 {Q[r][1]['bad']['block']}개, 맞는 답 35개 중 {Q[r][1]['correct']['block']}개를 막음." for r, n, d, _ in RULES)


def rules(mobile):
    b, y = [], 74 if mobile else 92
    for r, n, d, tone in RULES:
        c, bg = TONE[tone]
        v, fr = Q[r]
        if mobile:
            b += [box(16, y, 328, 128, WHITE, c), t(30, y + 27, n, 17, c, "bold"), t(30, y + 49, d, 14.5, MUTED), box(30, y + 60, 230 * v / 140, 22, bg, c, 1.6, 5), t(38 + 230 * v / 140, y + 77, f"{v}개", 17, c, "bold"),
                  t(30, y + 108, f"새 문의에서 막음: 틀린 답 {fr['bad']['block']}/20 · 맞는 답 {fr['correct']['block']}/35", 14, INK)]
            y += 138
        else:
            b += [box(28, y, 904, 74, WHITE, c), t(46, y + 32, n, 19, c, "bold"), t(46, y + 56, d, 16, MUTED), box(262, y + 20, 290 * v / 140, 34, bg, c, 1.6, 6), t(272 + 290 * v / 140, y + 44, f"{v}개", 20, c, "bold"),
                  t(640, y + 44, f"틀린 답 {fr['bad']['block']}/20", 18, GREEN, "bold"), t(784, y + 44, f"맞는 답 {fr['correct']['block']}/35", 18, RED, "bold")]
            y += 84
    return b, y


g_, y = rules(False)
save("replycheck-rules.svg", 960, y + 34, T4, D4, heads(T4, "막대: AI가 쓴 맞는 답 393개 중 막은 수. 오른쪽: 새 문의 20개로 다시 확인했을 때 막은 수", False) + g_ + [t(28, y + 16, "Haiku 5.5의 같은 응답에 규칙만 바꿔 적용했다.", 15.5, MUTED)])
g_, y = rules(True)
save("replycheck-rules-mobile.svg", 360, y + 8, T4, D4, heads("구멍을 막자 맞는 답이 막혔다", "막대: 맞는 답 393개 중 막은 수", True) + g_)

# ---- 5. 고장
KF = [("timeout", "시간 초과", "오류가 남"), ("truncated", "잘린 응답", "오류가 남"), ("denied", "권한 없음", "오류가 남"), ("not_checked", "검사를 안 함", "오류 없이 조용함"), ("row_dropped", "문장이 빠짐", "오류 없이 조용함")]
CF = [("loose", "오류를 무시", "막으라는 말이 없으면 보냄"), ("catch_only", "오류만 막음", "예외가 나면 멈춤"), ("need_proof", "증거가 있어야 보냄", "모든 문장의 검사 결과를 확인")]
T5 = "조용한 고장은 오류 처리만으로 막지 못했다"
D5 = "검사를 일부러 고장 내고 틀린 답 50개를 보냈을 때 고객에게 나간 수. " + " ".join(f"{n}: " + ", ".join(f"{fn} {S['faults'][f][c][0]}개" for f, fn, _ in KF) + "." for c, n, _ in CF)


def faults(x0, y0, first, cw, rh, s, mobile):
    b = []
    for j, (_, n, d) in enumerate(CF):
        x = x0 + first + j * cw + cw / 2
        if mobile:
            two = {"loose": ("오류를", "무시"), "catch_only": ("오류만", "막음"), "need_proof": ("증거가", "있어야")}[CF[j][0]]
            b += [t(x, y0 + 14, two[0], s, INK, "bold", "middle"), t(x, y0 + 33, two[1], s, INK, "bold", "middle")]
        else:
            b += [t(x, y0 + 16, n, s + 2, INK, "bold", "middle"), t(x, y0 + 38, d, s - 1, MUTED, "normal", "middle")]
    y = y0 + 48
    for f, n, d in KF:
        b += [t(x0, y + rh / 2 - 2, n, s + 1, INK, "bold"), t(x0, y + rh / 2 + 17, d.replace("오류 없이 ", "") if mobile else d, s - 1 if not mobile else s, RED if "조용" in d else MUTED)]
        for j, (c, *_) in enumerate(CF):
            v = S["faults"][f][c][0]
            tone = "no" if v else "ok"
            b += [box(x0 + first + j * cw + 3, y + 3, cw - 6, rh - 6, TONE[tone][1], TONE[tone][0], 1.6, 8), t(x0 + first + j * cw + cw / 2, y + rh / 2 + 6, f"{v}개 나감" if not mobile else f"{v}개", s + 2, TONE[tone][0], "bold", "middle")]
        y += rh
    return b, y


g_, y = faults(28, 94, 184, 240, 58, 16, False)
save("replycheck-faults.svg", 960, y + 20, T5, D5, heads(T5, "검사를 고장 내고 틀린 답 50개를 보냈을 때 고객에게 나간 수", False) + g_)
g_, y = faults(14, 74, 104, 76, 54, 14.5, True)
save("replycheck-faults-mobile.svg", 360, y + 14, T5, D5, heads("조용한 고장이 빠져나간다", "틀린 답 50개 중 고객에게 나간 수", True) + g_)
