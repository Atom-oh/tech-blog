#!/usr/bin/env python3
"""Draw the article's three figures, each for desktop (960) and mobile (360). Verdicts and times come from summary.json.
Usage: render.py <summary.json> <assets_dir>"""
import json, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL = "#262724", "#5f615a", "#faf9f6", "#f1efe9"
TONE = {"ok": ("#2f5f51", "#dcebe4"), "no": ("#a03c1c", "#f6e7de"), "mid": ("#7a5a00", "#f7edcf"), "gray": (MUTED, "#eceae3")}


def t(x, y, s, size=15, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'
def box(x, y, w, h, fill, stroke="none", rx=10, sw=2, dash=False):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{" stroke-dasharray=" + chr(34) + "6 5" + chr(34) if dash else ""}/>'
def cell(x, y, w, h, tone, ls, size=15, dash=False):
    """A colored box: the first line is bold in the tone's color, the rest is ink."""
    c, b = TONE[tone]; lh = size * 1.45; y0 = y + h / 2 - lh * (len(ls) - 1) / 2 + size * .36
    return [box(x, y, w, h, b, c, dash=dash)] + [t(x + w / 2, y0 + i * lh, l, size, INK if i else c, "normal" if i else "bold", "middle") for i, l in enumerate(ls)]
def arrow(x1, y1, x2, y2, c=MUTED):
    head = f"M{x2} {y2}l-6 -10h12z" if x1 == x2 else f"M{x2} {y2}l-10 -6v12z"
    return f'<path d="M{x1} {y1}L{x2 - (0 if x1 == x2 else 8)} {y2 - (8 if x1 == x2 else 0)}" stroke="{c}" stroke-width="2.4" fill="none"/><path d="{head}" fill="{c}"/>'
def save(name, W, H, title, desc, body):
    (out / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
                            f'<rect width="{W}" height="{H:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8")


# ---- 1. two lists, four answers
T1 = "두 목록을 대조해 나오는 네 가지 경우"
A, B = ("목록 1. 등록된 것", "Agent Registry", "무엇이 만들어져 있나"), ("목록 2. 호출된 것", "CloudTrail 호출 기록", "누가 모델을 불렀나")
FOUR = [("ok", "둘 다 있음", "등록됐고 호출됨", "책임자 이름만 확인"), ("no", "기록만 있음", "등록되지 않은 것", "책임자를 찾아 등록"),
        ("mid", "등록만 있음", "호출 없음 또는 다른 주소", "쓰는지 묻고 정리"), ("gray", "둘 다 없음", "확인되지 않은 것", "사람에게 묻고 코드 찾기")]
D1 = f"{A[0]}({A[1]}: {A[2]})과 {B[0]}({B[1]}: {B[2]})을 대조한다. " + " ".join(f"{h}: {p}, 할 일은 {q}." for _, h, p, q in FOUR)
b = [t(28, 42, T1, 22, INK, "bold"), t(28, 68, "한 목록만으로는 네 경우를 구분할 수 없다", 16, MUTED)]
b += cell(28, 92, 440, 96, "ok", [A[0], A[1], A[2]], 17) + cell(492, 92, 440, 96, "mid", [B[0], B[1], B[2]], 17)
b += [arrow(248, 188, 248, 212), arrow(712, 188, 712, 212), box(28, 214, 904, 38, PANEL), t(480, 239, "두 목록 대조", 17, INK, "bold", "middle")]
for k, (tone, h, p, q) in enumerate(FOUR):
    x = 28 + k * 228; c, bg = TONE[tone]
    b += [arrow(x + 110, 252, x + 110, 276), box(x, 280, 220, 148, bg, c, dash=tone == "gray"), t(x + 110, 314, h, 19, c, "bold", "middle"), t(x + 110, 346, p, 16, INK, "normal", "middle"), f'<path d="M{x + 20} 364H{x + 200}" stroke="{c}" stroke-width="1.2"/>', t(x + 110, 398, q, 16, INK, "bold", "middle")]
save("agent-inventory-lists.svg", 960, 452, T1, D1, b)
b = [t(16, 32, "두 목록, 네 가지 경우", 20, INK, "bold"), t(16, 56, "한 목록만으로는 구분할 수 없다", 15, MUTED)]
b += cell(8, 70, 168, 100, "ok", ["1. 등록된 것", "Agent Registry", "만들어져 있나"], 16) + cell(184, 70, 168, 100, "mid", ["2. 호출된 것", "CloudTrail", "모델을 불렀나"], 16) + [arrow(92, 170, 92, 192), arrow(268, 170, 268, 192), box(8, 194, 344, 34, PANEL), t(180, 217, "두 목록 대조", 16, INK, "bold", "middle")]
y = 236
for tone, h, p, q in FOUR:
    c, bg = TONE[tone]; b += [box(8, y, 344, 84, bg, c, dash=tone == "gray"), t(22, y + 34, h, 18, c, "bold"), t(338, y + 34, p, 16, INK, "normal", "end"), t(22, y + 64, "→ " + q, 16, INK, "bold")]; y += 92
save("agent-inventory-lists-mobile.svg", 360, y + 4, T1, D1, b)

# ---- 2. the 13 targets x what each list said
G, V = S["registry"], S["cloudtrail"]["verdicts"]
LABEL = {"A1": ("주문 도우미", "AgentCore Runtime"), "A2": ("보고서 작성", "AgentCore Runtime"), "A3": ("감사 도우미", "AgentCore Runtime, 호출 없음"), "L1": ("문의 분류", "Lambda"), "L2": ("회의록 정리", "Lambda, 역할을 같이 씀"), "L3": ("환불 도우미", "Lambda, 역할을 같이 씀"),
         "S1": ("야간 보고", "서버의 cron 작업"), "L4": ("분기 결산", "Lambda, 호출 없음"), "L5": ("검색 도우미", "Lambda, bedrock-mantle"), "X1": ("외부 모델 사용", "Lambda, 가짜 외부 모델"),
         "M1": ("도구 서버", "MCP 서버, Runtime, 호출 없음"), "G1": ("도구 게이트웨이", "AgentCore Gateway, 호출 없음"), "L6": ("번역 함수", "Lambda, 모델 한 번 호출")}
def reg(i): return ("ok" if i[0] not in "MGL" else "mid", {"AGENT": "에이전트로 등록", "GATEWAY": "Gateway로 등록"}[G["type"][i]]) if G["found"][i] else ("gray", "없음")
def trail(i): return {"찾음": ("ok", "보임"), "안 보임": ("gray", "없음"), "잘못 의심": ("mid", "보임")}[V[i]]
def verdict(i):
    r, c = G["found"][i], V[i] != "안 보임"
    k = 0 if r and c else 1 if c else 2 if r else 3
    return (FOUR[k][0] if i not in ("M1", "G1", "L6") else "mid", FOUR[k][1])
AG, NON = [i for i in LABEL if i not in ("M1", "G1", "L6")], ["M1", "G1", "L6"]
T2 = "정답을 아는 13개의 두 목록 대조 결과"
D2 = " ".join(f"{LABEL[i][0]}({LABEL[i][1]}): 등록 목록 {reg(i)[1]}, 호출 기록 {trail(i)[1]}, 대조 결과 {verdict(i)[1]}." for i in LABEL)
HD = ("등록 목록", "호출 기록", "대조 결과")
b = [t(28, 42, T2, 22, INK, "bold"), t(28, 68, "호출 기록은 11개를 3회(판정 모두 같음), 감사 도우미와 도구 서버는 1회 확인", 16, MUTED)]; y = 84
for title, ids in (("에이전트 10개", AG), ("에이전트가 아닌데 포함된 3개", NON)):
    b += [t(28, y + 26, title, 17, INK, "bold")] + [t(480 + 158 * k + 76, y + 26, h, 16, INK, "bold", "middle") for k, h in enumerate(HD)]; y += 38
    for i in ids:
        b += [t(28, y + 27, LABEL[i][0], 16.5, INK, "bold"), t(166, y + 27, LABEL[i][1], 15, MUTED)]
        for k, (tone, s) in enumerate((reg(i), trail(i), verdict(i))): b += cell(480 + 158 * k, y + 2, 152, 38, tone, [s], 15.5)
        y += 43
    y += 10
save("agent-inventory-matrix.svg", 960, y + 6, T2, D2, b)
b = [t(16, 32, "정답 13개, 두 목록의 결과", 20, INK, "bold"), t(16, 56, "왼쪽부터 등록 목록, 호출 기록, 대조 결과", 15, MUTED)]; y = 70
for title, ids in (("에이전트 10개", AG), ("에이전트가 아닌데 포함된 3개", NON)):
    b += [t(16, y + 22, title, 18, INK, "bold")]; y += 34
    for i in ids:
        b += [box(8, y, 344, 78, PANEL), t(18, y + 25, LABEL[i][0], 16.5, INK, "bold"), t(342, y + 25, LABEL[i][1], 14, MUTED, "normal", "end")]
        for k, (tone, s) in enumerate((reg(i), trail(i), verdict(i))): b += cell(14 + k * 111.5, y + 36, 108, 36, tone, [s], 14 if len(s) > 7 else 15)
        y += 85
    y += 8
save("agent-inventory-matrix-mobile.svg", 360, y + 4, T2, D2, b)

# ---- 3. what counts as an agent
T3 = "모델을 부른다고 모두 에이전트는 아니다"
ONE = [("ok", "문장을 받음"), ("ok", "모델에 한 번 물음"), ("ok", "답을 돌려주고 끝")]
LOOP = [("mid", "일을 받음"), ("mid", "모델이 도구를 고름"), ("mid", "코드가 도구를 실행"), ("mid", "결과를 모델에 돌려줌")]
D3 = "번역 함수: " + ", ".join(s for _, s in ONE) + ". 다음 할 일을 사람이 정한 코드라 에이전트가 아니다. 주문 도우미: " + ", ".join(s for _, s in LOOP) + ". 모델이 끝났다고 할 때까지 도구 고르기부터 되풀이하므로 에이전트다."
b = [t(28, 42, T3, 22, INK, "bold"), t(28, 68, "다음에 할 일을 모델이 고르고, 그 결과를 다시 보고 되풀이하면 에이전트", 16, MUTED), t(28, 122, "번역 함수", 18, TONE["ok"][0], "bold"), t(28, 146, "에이전트 아님", 15, MUTED), t(28, 236, "주문 도우미", 18, TONE["mid"][0], "bold"), t(28, 260, "에이전트", 15, MUTED)]
for y, st, w in ((94, ONE, 176), (208, LOOP, 176)):
    for k, (tone, s) in enumerate(st):
        x = 160 + k * 196; b += cell(x, y, w, 60, tone, [s], 16) + ([arrow(x + w, y + 30, x + 194, y + 30)] if k < len(st) - 1 else [])
c = TONE["mid"][0]; b += [f'<path d="M836 268V306H444V280" stroke="{c}" stroke-width="2.4" fill="none"/><path d="M444 270l-6 10h12z" fill="{c}"/>', t(640, 330, "끝났다고 할 때까지 되풀이", 16, c, "bold", "middle")]
save("agent-inventory-loop.svg", 960, 352, T3, D3, b)
b = [t(16, 32, "모델을 부르면 다 에이전트?", 20, INK, "bold"), t(16, 56, "모델이 다음 일을 고르고 되풀이해야 에이전트", 15, MUTED), t(16, 90, "번역 함수: 에이전트 아님", 17, TONE["ok"][0], "bold")]; y = 100
for k, (tone, s) in enumerate(ONE): b += cell(8, y, 300, 44, tone, [s], 16) + ([arrow(158, y + 44, 158, y + 62)] if k < 2 else []); y += 64
y += 14; b.append(t(16, y, "주문 도우미: 에이전트", 17, c, "bold")); y += 10; y0 = y
for k, (tone, s) in enumerate(LOOP): b += cell(8, y, 300, 44, tone, [s], 16) + ([arrow(158, y + 44, 158, y + 62)] if k < 3 else []); y += 64
b += [f'<path d="M308 {y0 + 214}H336V{y0 + 86}H320" stroke="{c}" stroke-width="2.4" fill="none"/><path d="M310 {y0 + 86}l10 -6v12z" fill="{c}"/>', t(16, y + 6, "끝났다고 할 때까지 되풀이", 16, c, "bold")]
save("agent-inventory-loop-mobile.svg", 360, y + 24, T3, D3, b)

# ---- 4. from one line of the call record to a person
T4 = "호출 기록에서 만든 사람 확인까지"
CHAIN = [("gray", "1. 호출 기록", "Converse", "누군가 모델을 불렀다"), ("mid", "2. 어떤 역할로", "re-09-fn-shared", "함수 둘이 같이 쓰는 역할"), ("ok", "3. 어느 함수가", "re-09-minutes", "AWS가 적은 함수 ARN"), ("ok", "4. 누가 만들었나", "dev-choi", "CreateFunction 기록"), ("no", "5. 지금은", "퇴사자", "사람 명단과 대조")]
D4 = " ".join(f"{h}: {v}({d})." for _, h, v, d in CHAIN) + " 역할까지만 확인하면 회의록 정리와 환불 도우미가 하나로 집계된다. dev-choi는 이 실험에서 퇴사자로 정한 사람이다."
b = [t(28, 42, T4, 22, INK, "bold"), t(28, 68, "퇴사자로 정한 사람이 만든 '회의록 정리' 함수를 확인한 순서", 16, MUTED)]
for k, (tone, h, v, d) in enumerate(CHAIN):
    x = 28 + k * 183; c, bg = TONE[tone]; b += [box(x, 92, 164, 130, bg, c), t(x + 82, 122, h, 16, c, "bold", "middle"), t(x + 82, 156, v, 16.5 if len(v) < 14 else 15.5, INK, "bold", "middle"), *[t(x + 82, 184 + 21 * i, l, 15, MUTED, "normal", "middle") for i, l in enumerate(d.rsplit(" ", 2 if len(d) > 13 else 1)[:1] + [" ".join(d.rsplit(" ", 2 if len(d) > 13 else 1)[1:])])]] + ([arrow(x + 164, 154, x + 181, 154)] if k < 4 else [])
b += [f'<path d="M293 222V246" stroke="{TONE["mid"][0]}" stroke-width="2" stroke-dasharray="5 4"/>', box(28, 246, 530, 44, *TONE["mid"][::-1]), t(293, 274, "역할만으로는 회의록 정리와 환불 도우미가 구분되지 않음", 16, TONE["mid"][0], "bold", "middle")]
save("agent-inventory-trace.svg", 960, 314, T4, D4, b)
b = [t(16, 32, T4, 20, INK, "bold"), t(16, 56, "퇴사자로 정한 사람이 만든 함수를 확인한 순서", 15, MUTED)]; y = 70
for k, (tone, h, v, d) in enumerate(CHAIN):
    c, bg = TONE[tone]; b += [box(8, y, 344, 70, bg, c), t(22, y + 28, h, 16, c, "bold"), t(338, y + 28, v, 16, INK, "bold", "end"), t(22, y + 54, d, 15, MUTED)]; y += 70
    if k == 1: b.append(t(180, y + 22, "역할만으로는 두 함수가 구분되지 않음", 15, TONE["mid"][0], "bold", "middle")); y += 32
    if k < 4: b.append(arrow(180, y, 180, y + 16)); y += 18
save("agent-inventory-trace-mobile.svg", 360, y + 12, T4, D4, b)

# ---- 5. what an auto-detected record holds
T5 = "자동 생성된 Registry 레코드"
CARD = [("어디에 있나", "Runtime ARN, 계정, 리전", "ok"), ("통신 방식", "HTTP 또는 MCP", "ok"), ("생성 시각", "레코드를 만든 시각", "ok"), ("책임자", "비어 있음", "no"), ("무슨 일을 하나", "비어 있음", "no")]
SRC = [("자원에 이미 적어 둔 것", ["태그: Owner=tool-team", "설명: 담당 audit-team"], "레코드에 반영되지 않음"), ("사람이 채울 것", ["책임자, 하는 일"], "책임자는 필수 항목으로")]
D5 = " ".join(f"{a}: {v}." for a, v, _ in CARD) + " 자원의 Owner 태그와 설명에 적은 책임자는 레코드에 반영되지 않았다. 책임자는 필수 항목으로 정해 사람이 채운다."
def card(x, y, w, size):
    o = [box(x, y, w, 52 + 46 * len(CARD), "#ffffff", MUTED), t(x + 16, y + 32, "Registry 레코드 (DRAFT)", size + 1, INK, "bold")]
    for k, (a, v, tone) in enumerate(CARD): c, bg = TONE[tone]; yy = y + 48 + 46 * k; o += [box(x + 10, yy, w - 20, 40, bg, c, 7, 1.5, tone == "no"), t(x + 22, yy + 26, a, size, INK, "bold"), t(x + w - 22, yy + 26, v, size, c, "bold" if tone == "no" else "normal", "end")]
    return o
b = [t(28, 42, T5, 22, INK, "bold"), t(28, 68, "위치는 자동으로 기록되지만 책임자 항목은 비어 있다", 16, MUTED)] + card(28, 88, 470, 16)
for k, (h, ls, foot) in enumerate(SRC):
    tone = ("no", "mid")[k]; c, bg = TONE[tone]; y = (88, 246)[k]; hh = (142, 124)[k]
    b += [box(560, y, 372, hh, bg, c), t(580, y + 32, h, 17, c, "bold")] + [t(580, y + 62 + 26 * i, l, 16) for i, l in enumerate(ls)] + [t(580, y + hh - 18, ("", "→ ")[k] + foot, 16, c, "bold")]
b += [f'<path d="M556 160H530M530 284" stroke="{TONE["no"][0]}" stroke-width="2.4"/>', f'<path d="M522 152l16 16M538 152l-16 16" stroke="{TONE["no"][0]}" stroke-width="3"/>', f'<path d="M556 308H510" stroke="{TONE["mid"][0]}" stroke-width="2.4"/><path d="M500 308l10 -6v12z" fill="{TONE["mid"][0]}"/>']
save("agent-inventory-card.svg", 960, 392, T5, D5, b)
b = [t(16, 32, T5, 20, INK, "bold"), t(16, 56, "위치는 기록되지만 책임자는 비어 있다", 15, MUTED)] + card(8, 70, 344, 15.5); y = 366
for k, (h, ls, foot) in enumerate(SRC):
    tone = ("no", "mid")[k]; c, bg = TONE[tone]; hh = 70 + 25 * len(ls)
    b += [box(8, y, 344, hh, bg, c), t(22, y + 29, h, 16.5, c, "bold")] + [t(22, y + 55 + 25 * i, l, 15.5) for i, l in enumerate(ls)] + [t(22, y + hh - 14, ("", "→ ")[k] + foot, 15.5, c, "bold")]; y += hh + 10
save("agent-inventory-card-mobile.svg", 360, y + 2, T5, D5, b)

# ---- 6. stopping sessions against quarantine
T6 = "중지 방법 두 가지와 실행 중이던 작업"
if "quarantine" in S:
    st_, q = S["stop"], S["quarantine"]; sec = lambda d: f"{round(d['median'])}초"
    old, new, nb = (q[f"quarantine/{w}"] for w in ("old session", "new session", "neighbour"))
    assert all(st_[f"stopped/{w}"]["not_ok"] == 0 for w in ("old session", "new session")) and nb["not_ok"] == 0
    ROWS = [("스트리밍 응답", f"{sec(st_['stream_last'])} 뒤 끊김", f"{sec(q['stream_last'])} 뒤 끊김"), ("작업 스레드", f"{sec(st_['work_last'])} 뒤 멈춤", f"{sec(q['work_last'])} 뒤 멈춤"),
            ("같은 세션을 다시 부르면", "바로 다시 답함", f"{sec(old['first_change'])} 뒤 확인에서 거절"), ("새로 부르면", "바로 답함", f"{sec(new['first_change'])} 뒤 확인에서 거절")]
    H = ("세션만 멈추기", "격리")
    D6 = " ".join(f"{a}: {H[0]} {x}, {H[1]} {y_}." for a, x, y_ in ROWS) + " 0초는 명령에 답이 온 때다. 세션만 멈추기는 세션 3개에 보낸 명령에 모두 답이 온 때다. 격리하지 않은 다른 에이전트는 계속 답했다. 두 방법 모두 역할의 권한은 그대로 남는다."
    b = [t(28, 42, T6, 22, INK, "bold"), t(28, 68, "각각 3회 측정, 중앙값. 0초는 명령에 답이 온 때(세션만 멈추기는 세션 3개에 보낸 명령 모두)", 16, MUTED), t(480, 108, H[0], 18, INK, "bold", "middle"), t(782, 108, H[1], 18, INK, "bold", "middle")]; y = 120
    for k, (a, x, z) in enumerate(ROWS): b += [t(28, y + 32, a, 17, INK, "bold")] + cell(336, y, 288, 50, "ok" if k < 2 else "no", [x], 17) + cell(638, y, 288, 50, "mid" if k < 2 else "ok", [z], 17); y += 58
    b += [box(28, y + 6, 898, 46, *TONE["mid"][::-1]), t(477, y + 35, "두 방법 모두 역할의 권한은 그대로. 필요하면 권한은 따로 회수한다", 17, TONE["mid"][0], "bold", "middle")]
    save("agent-inventory-stop.svg", 960, y + 74, T6, D6, b)
    b = [t(16, 32, "중지 방법 두 가지", 20, INK, "bold"), t(16, 56, "각각 3회 측정, 중앙값. 0초는 명령에 답이 온 때", 14, MUTED), t(16, 76, "(세션만 멈추기는 세션 3개에 보낸 명령 모두)", 14, MUTED)]; y = 90
    for k, (a, x, z) in enumerate(ROWS):
        b += [box(8, y, 344, 96, PANEL), t(18, y + 27, a, 16.5, INK, "bold")]
        for j, (h, s) in enumerate(zip(H, (x, z))): c, bg = TONE["no" if k > 1 and j == 0 else "mid" if k < 2 and j else "ok"]; xx = 14 + j * 168; b += [box(xx, y + 38, 164, 52, bg, c, 7, 1.5), t(xx + 82, y + 58, h, 13.5, INK, "normal", "middle"), t(xx + 82, y + 80, s, 15.5, c, "bold", "middle")]
        y += 104
    b += cell(8, y, 344, 62, "mid", ["둘 다 역할의 권한은 그대로", "필요하면 권한은 따로 회수한다"], 16)
    save("agent-inventory-stop-mobile.svg", 360, y + 74, T6, D6, b)
