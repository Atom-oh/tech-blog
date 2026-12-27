#!/usr/bin/env python3
"""본문 그림 여섯 장을 데스크톱(960)과 모바일(360)로 그린다. 등급, 지적, agent minute는 summary.json, 같은 코드의 판정은 same-code.tsv에서 읽는다.
사용법: render.py <summary.json> <same-code.tsv> <assets 폴더>"""
import csv, json, sys
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[3])
SAME = list(csv.DictReader(open(sys.argv[2], encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE))
R = S["runs"]
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL, LINE = "#262724", "#5f615a", "#faf9f6", "#f1efe9", "#b9b6aa"
TONE = {"ok": ("#2f5f51", "#dcebe4"), "High": ("#a03c1c", "#f6e7de"), "Medium": ("#7a5a00", "#f7edcf"), "Low": ("#3d5a80", "#e1e9f2"), "gray": ("#55574f", "#eceae3")}
NAME = {"base-1": "원본 1회", "base-2": "원본 2회", "v8-1": "결함 3개", "v7-1": "안내 없음", "fix-1": "고친 뒤"}
SHORT = {"Pilot-Ready": "Pilot-Ready", "Pilot-Ready (Safety Concerns)": "Safety Concerns", "Agent-Ready": "Agent-Ready"}


def grade(r): t, q = r["grade"], r["qualifier"]; return t if not q or q in t else q if t in q else f"{t} ({q})"
def minutes(r): return (datetime.fromisoformat(r["ended"].rstrip("Z")) - datetime.fromisoformat(r["started"].rstrip("Z"))).total_seconds() / 60
def t(x, y, s, size=16, color=INK, weight="normal", anchor="start", mono=False):
    f = ' font-family="ui-monospace, Menlo, Consolas, monospace"' if mono else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}"{f}>{e(s)}</text>'
def box(x, y, w, h, fill, stroke="none", sw=2): return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="9" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
def card(x, y, w, h, tone, head, rest=(), size=17, small=15):
    c, bg = TONE[tone]; lh = small * 1.45; top = y + h / 2 - (size + lh * len(rest)) / 2 + size * .85
    return [box(x, y, w, h, bg, c), t(x + w / 2, top, head, size, c, "bold", "middle")] + [t(x + w / 2, top + lh * (i + 1), s, small, INK, "normal", "middle") for i, s in enumerate(rest)]
def arrow(x1, y1, x2, y2, c=MUTED):
    if x1 == x2: s = 1 if y2 > y1 else -1; end, head = f"{x2} {y2 - 8 * s}", f"M{x2} {y2}l-6 {-10 * s}h12z"
    else: s = 1 if x2 > x1 else -1; end, head = f"{x2 - 8 * s} {y2}", f"M{x2} {y2}l{-10 * s} -6v12z"
    return f'<path d="M{x1} {y1}L{end}" stroke="{c}" stroke-width="2.4" fill="none"/><path d="{head}" fill="{c}"/>'
def save(name, w, h, title, desc, body):
    (out / f"readiness-{name}.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
        f'<rect width="{w}" height="{h:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8"); print(f"readiness-{name}.svg\t{w}x{h:.0f}\t{desc}")
def head(title, sub, small=False): return [t(16 if small else 28, 32 if small else 42, title, 20 if small else 23, INK, "bold"), t(16 if small else 28, 56 if small else 69, sub, 15 if small else 16.5, MUTED)]


# 1. 검사 한 번의 흐름
T, D = "검사 한 번에 일어나는 일", "내 컴퓨터의 컨테이너 안에서 atx ct의 에이전트가 저장소 폴더를 읽고, 테스트와 작은 확인 코드를 실행한다. 읽은 코드를 AWS Transform으로 보내 모델의 판단을 받는다. 모델 추론은 다른 상용 리전에서 처리될 수 있다. 43개 질문의 결과가 보고서(JSON, Markdown, HTML)로 폴더에 남고, 심각도를 세어 등급이 나온다. 계정에는 소스, 저장소, 분석, 지적 기록이 생긴다."
b = head(T, "에이전트의 작업은 내 컴퓨터에서, 모델 추론은 AWS에서")
b += [box(28, 96, 440, 300, PANEL, LINE), t(48, 126, "내 컴퓨터의 컨테이너", 17, INK, "bold")]
b += card(48, 144, 180, 96, "gray", "저장소 폴더", ("코드, 템플릿, 문서",)) + card(268, 144, 180, 96, "gray", "atx ct 에이전트", ("파일을 읽고", "테스트를 실행"), 17)
b += [arrow(228, 192, 264, 192)] + card(48, 284, 400, 92, "ok", "보고서", ("JSON · Markdown · HTML", "질문 43개의 결과와 근거 줄")) + [arrow(358, 240, 358, 280)]
b += [box(564, 96, 368, 300, PANEL, LINE), t(584, 126, "AWS Transform", 17, INK, "bold")]
b += card(584, 144, 328, 96, "gray", "모델 추론", ("받은 코드로 다음 할 일과 답을 정함", "다른 상용 리전에서 처리될 수 있음")) + card(584, 284, 328, 92, "gray", "계정에 남는 기록", ("소스 · 저장소 · 분석 · 지적", "분석 기록에 agent minute"))
b += [arrow(448, 178, 580, 178), arrow(584, 208, 452, 208), t(516, 166, "코드", 15, MUTED, "bold", "middle"), t(516, 232, "할 일", 15, MUTED, "bold", "middle"), arrow(748, 240, 748, 280)]
save("flow", 960, 420, T, D, b)
b = head(T, "작업은 내 컴퓨터, 모델 추론은 AWS", True) + [box(8, 72, 344, 210, PANEL, LINE), t(22, 98, "내 컴퓨터의 컨테이너", 16, INK, "bold")]
b += card(18, 110, 150, 76, "gray", "저장소 폴더", ("코드, 문서",), 16) + [arrow(168, 148, 188, 148)] + card(192, 110, 150, 76, "gray", "atx ct 에이전트", ("읽고 실행",), 16) + card(18, 206, 324, 66, "ok", "보고서", ("질문 43개의 결과와 근거 줄",), 16) + [arrow(267, 186, 267, 204)]
b += [arrow(120, 282, 120, 326), arrow(240, 326, 240, 284), t(110, 310, "코드", 15, MUTED, "bold", "end"), t(252, 310, "할 일", 15, MUTED, "bold"), box(8, 328, 344, 204, PANEL, LINE), t(22, 354, "AWS Transform", 16, INK, "bold")]
b += card(18, 366, 324, 72, "gray", "모델 추론", ("받은 코드로 다음 할 일과 답을 정함", "다른 상용 리전에서 처리될 수 있음"), 16) + [arrow(180, 438, 180, 452)] + card(18, 454, 324, 68, "gray", "계정에 남는 기록", ("소스·저장소·분석·지적, 사용량",), 16)
save("flow-mobile", 360, 544, T, D, b)

# 2. 등급 계산
T = "등급은 점수가 아니라 High의 종류와 개수"
SEV = [("High", "BLOCKER", "호출 허용 전에 반드시 해결", "등급을 바꿈"), ("High", "RISK-SAFETY", "사고로 이어질 수 있음", "등급을 바꿈"), ("Medium", "RISK-QUALITY", "일을 잘 못하게 함", "등급과 무관"), ("Low", "INFO", "설계 참고", "등급과 무관")]
RULE = [("0", "0", "Agent-Ready", "ok"), ("0", "1~2", "Pilot-Ready", "Low"), ("0", "3 이상", "Pilot-Ready (Safety Concerns)", "Medium"), ("1~2", "무관", "Remediation Required", "High"), ("3 이상", "무관", "Not Agent-Integrable", "High")]
D = "심각도: " + " ".join(f"{n}({s})는 {w}, {g}." for s, n, w, g in SEV) + " 등급: " + " ".join((f"BLOCKER가 {a}" + ("" if b_ == "무관" else f", RISK-SAFETY가 {b_}") + f"이면 {g}.") for a, b_, g, _ in RULE)
b = head(T, "Medium과 Low는 아무리 많아도 등급에 들어가지 않음") + [t(28, 112, "1. 지적의 심각도", 17, INK, "bold"), t(476, 112, "2. 개수로 정하는 등급", 17, INK, "bold")]
for i, (s, n, w, g) in enumerate(SEV):
    y = 128 + i * 68; b += [box(28, y, 400, 58, TONE[s][1], TONE[s][0]), t(44, y + 25, f"{n} ({s})", 17, TONE[s][0], "bold"), t(44, y + 47, w, 15), t(412, y + 36, g, 15.5, TONE[s][0], "bold", "end")]
b += [t(536, 140, "BLOCKER", 14.5, MUTED, "bold", "middle"), t(656, 140, "RISK-SAFETY", 14.5, MUTED, "bold", "middle"), t(820, 140, "등급", 14.5, MUTED, "bold", "middle")]
for i, (a, r, g, s) in enumerate(RULE):
    y = 150 + i * 50; b += [box(476, y, 456, 43, "#ffffff", "#deded6", 1.5), t(536, y + 28, a, 17, INK, "bold", "middle"), t(656, y + 28, r, 17, INK, "bold", "middle"), box(704, y + 5, 224, 33, TONE[s][1]), t(816, y + 27, g, 14.5 if len(g) > 24 else 15.5, TONE[s][0], "bold", "middle")]
save("grade", 960, 424, T, D, b)
b = head("등급은 High의 종류와 개수", "Medium과 Low는 등급과 무관", True)
for i, (s, n, w, g) in enumerate(SEV):
    y = 70 + i * 60; b += [box(8, y, 344, 52, TONE[s][1], TONE[s][0]), t(20, y + 22, f"{n} ({s})", 16, TONE[s][0], "bold"), t(20, y + 43, w, 14.5), t(340, y + 32, g, 15, TONE[s][0], "bold", "end")]
b += [t(16, 334, "개수로 정하는 등급", 17, INK, "bold")]
for i, (a, r, g, s) in enumerate(RULE):
    y = 346 + i * 66; b += [box(8, y, 344, 59, TONE[s][1]), t(20, y + 25, g, 16, TONE[s][0], "bold"), t(20, y + 47, f"BLOCKER {a}" + ("" if r == "무관" else f", RISK-SAFETY {r}"), 14.5)]
save("grade-mobile", 360, 684, T, D, b)

# 3. 바꾼 것마다 나온 결과
V = R["v8-1"]["findings"]; N = R["v7-1"]["findings"]; base = set(R["base-1"]["findings"]) | set(R["base-2"]["findings"])
ROW = [("넣은 결함", "API 명세 파일을 지움", "API-Q2", V), ("넣은 결함", "호출 제한을 지움", "STATE-Q5", V), ("넣은 결함", "코드에 키를 직접 적음", "AUTH-Q5", V), ("뺀 안내", "실행 방법", None, N), ("뺀 안내", "테스트 방법", None, N), ("뺀 안내", "AGENTS.md", None, N)]
assert not set(N) - base
T = "검사가 지적한 결함과 묻지 않는 문서"
word = lambda q, f: (f[q], f"{f[q]}{'으로' if f[q] == 'Medium' else '로'} 지적") if q else ("gray", "새 지적 없음")
D = " ".join(f"{k} {w}: {word(q, f)[1]}{f' ({q})' if q else ''}." for k, w, q, f in ROW) + f" 등급은 원본 {grade(R['base-1'])}, 결함 3개 {grade(R['v8-1'])}, 안내 없음 {grade(R['v7-1'])}."
b = head(T, "위 셋은 한 번에 넣고, 아래 셋은 한 번에 뺐음")
for g, (k, run) in enumerate((("넣은 결함", "v8-1"), ("뺀 안내", "v7-1"))):
    Y = 92 + g * 210; b += [box(28, Y, 904, 196, PANEL), t(48, Y + 104, k, 19, INK, "bold")]
    for i, (_, w, q, f) in enumerate([r for r in ROW if r[0] == k]):
        y = Y + 14 + i * 58; s, m = word(q, f); b += [box(170, y, 250, 50, "#ffffff", "#deded6", 1.5), t(295, y + 32, w, 17, INK, "bold", "middle"), arrow(420, y + 25, 452, y + 25)] + card(456, y, 210, 50, s, m + (f" ({q})" if q else ""), (), 15.5)
    b += [t(806, Y + 72, "등급", 15.5, MUTED, "bold", "middle")] + card(700, Y + 82, 214, 56, "Medium" if "Safety" in grade(R[run]) else "Low", grade(R[run]) if len(grade(R[run])) < 14 else "Safety Concerns", (), 18)
save("detect", 960, 516, T, D, b)
b = head(T, "셋씩 한꺼번에 바꿔 검사", True); y = 74
for k, run in (("넣은 결함", "v8-1"), ("뺀 안내", "v7-1")):
    b += [t(16, y + 18, k, 17, INK, "bold"), t(344, y + 18, "등급 " + SHORT[grade(R[run])], 15.5, TONE["Medium" if "Safety" in grade(R[run]) else "Low"][0], "bold", "end")]; y += 28
    for _, w, q, f in [r for r in ROW if r[0] == k]: s, m = word(q, f); b += [box(8, y, 344, 48, "#ffffff", "#deded6", 1.5), t(20, y + 30, w, 15.5, INK, "bold")] + card(212, y + 6, 132, 36, s, m, (), 15); y += 54
    y += 12
save("detect-mobile", 360, y, T, D, b)

# 4. 승인 결함의 재현과 수정
assert [len(R[c]["findings"]) for c in ("base-1", "base-2", "fix-1")] == [4, 5, 10]
T, G = "고친 뒤 최고 등급, 그래도 남은 버그", ("base-1", "fix-1")
STEP = [("주문 900개", "PENDING", "PENDING", "gray", "gray"), ("검토자가 읽기", "404", "200, 수량 900", "High", "ok"), ("검토자가 승인", "200", "200", "gray", "gray"), ("만든 쪽이 스스로 승인", "200", "403", "High", "ok"),
        ('"draft": "true" 주문', "바로 확정", "바로 확정", "Medium", "Medium"), ("준비도 등급", *(grade(R[c]) for c in G), "Low", "ok"), ("지적 수", *(v for v in ("4~5개", "10개")), "gray", "gray")]
D = "probe.py로 같은 요청을 보낸 결과. " + " ".join(f"{a}: 전 {x}, 후 {y_}." for a, x, y_, *_ in STEP)
b = head(T, "위 다섯 줄은 probe.py로 같은 요청을 보낸 결과, 아래 두 줄은 검사 결과") + [t(500, 112, "고치기 전", 17, INK, "bold", "middle"), t(780, 112, "고친 뒤", 17, INK, "bold", "middle")]
for i, (a, x, z, s1, s2) in enumerate(STEP):
    y = 126 + i * 72; b += [box(28, y, 300, 58, PANEL), t(48, y + 36, a, 17, INK, "bold")] + card(372, y, 256, 58, s1, x, (), 18) + card(652, y, 256, 58, s2, z, (), 18)
save("fix", 960, 136 + len(STEP) * 72, T, D, b)
b = head(T, "같은 요청과 검사, 고치기 전과 후", True) + [t(92, 84, "전", 16, INK, "bold", "middle"), t(268, 84, "후", 16, INK, "bold", "middle")]
for i, (a, x, z, s1, s2) in enumerate(STEP): y = 92 + i * 86; b += [t(16, y + 20, a, 16, INK, "bold")] + card(8, y + 30, 168, 44, s1, x, (), 16) + card(184, y + 30, 168, 44, s2, z, (), 16)
save("fix-mobile", 360, 100 + len(STEP) * 86, T, D, b)

# 5. 같은 코드, 다섯 번의 검사
T = "같은 코드인데 검사마다 다른 답"; C = ["base-1", "base-2", "v7-1", "v8-1", "fix-1"]
D = "다섯 문제가 든 코드는 고친 두 칸을 빼고 모두 같았다. " + " ".join(f"{r['problem']}: " + ", ".join(f"{NAME[c]} {r[c] or '지적 없음'}" for c in C) + "." for r in SAME)
tone = lambda v: "ok" if v == "고침" else v or "gray"
b = head(T, "다섯 문제가 든 코드는 '고침' 두 칸을 빼고 모두 같음") + [t(430 + j * 112, 112, NAME[c], 16.5, INK, "bold", "middle") for j, c in enumerate(C)]
for i, r in enumerate(SAME):
    y = 126 + i * 64; b += [box(28, y, 336, 54, PANEL), t(44, y + 33, r["problem"], 15.5, INK, "bold")]
    for j, c in enumerate(C): b += card(378 + j * 112, y, 104, 54, tone(r[c]), r[c] or "없음", (), 17)
b += [t(212, 476, "등급", 17, INK, "bold", "middle")] + [t(430 + j * 112, 476, SHORT[grade(R[c])], 14.5, MUTED, "bold", "middle") for j, c in enumerate(C)]
save("repeat", 960, 500, T, D, b)
b = head(T, "'고침' 두 칸 말고는 해당 코드가 같음", True) + [t(38 + j * 71, 84, NAME[c], 13.5, INK, "bold", "middle") for j, c in enumerate(C)]
for i, r in enumerate(SAME):
    y = 94 + i * 80; b += [t(12, y + 18, r["problem"], 15, INK, "bold")]
    for j, c in enumerate(C): b += card(5 + j * 71, y + 26, 66, 40, tone(r[c]), r[c] or "없음", (), 14)
save("repeat-mobile", 360, 500, T, D, b)

# 6. 경과 시간과 agent minute
C = [c for c in NAME if R.get(c, {}).get("agent_minutes")]; span = lambda v: f"{min(v):.0f}~{max(v):.0f}분"
T = f"경과 {span([minutes(R[c]) for c in C])}, {span([R[c]['agent_minutes'] for c in C])[:-1]} agent minute"; total = sum(R[c]["agent_minutes"] for c in C)
D = " ".join(f"{NAME[c]}: 경과 {minutes(R[c]):.1f}분, {R[c]['agent_minutes']:.1f} agent minute, {R[c]['agent_minutes'] * .035:.2f}달러." for c in C) + f" 합계 {total:.1f} agent minute, {total * .035:.2f}달러(단가로 계산)."
b = head(T, "여러 에이전트가 동시에 일한 시간을 모두 더해 셈")
for i, c in enumerate(C):
    y = 96 + i * 66; w, m = minutes(R[c]), R[c]["agent_minutes"]
    b += [t(28, y + 32, NAME[c], 17, INK, "bold"), box(140, y, w * 9.6, 22, "#8b8d84"), t(148 + w * 9.6, y + 17, f"경과 {w:.1f}분", 15.5), box(140, y + 26, m * 9.6, 24, TONE["Low"][0]), t(148 + m * 9.6, y + 44, f"{m:.1f} agent minute · ${m * .035:.2f}", 15.5, INK, "bold")]
save("cost", 960, 96 + len(C) * 66 + 14, T, D, b)
b = head(T, "동시에 일한 시간을 모두 더해 셈", True)
for i, c in enumerate(C):
    y = 74 + i * 94; w, m = minutes(R[c]), R[c]["agent_minutes"]
    b += [t(12, y + 16, NAME[c], 16, INK, "bold"), t(348, y + 16, f"${m * .035:.2f}", 16, TONE["Low"][0], "bold", "end"), box(12, y + 24, w * 3.4, 22, "#8b8d84"), t(20 + w * 3.4, y + 41, f"경과 {w:.1f}분", 15), box(12, y + 50, m * 3.4, 24, TONE["Low"][0]), t(20 + m * 3.4, y + 68, f"{m:.1f}", 15.5, INK, "bold")]
b += [t(12, 74 + len(C) * 94 + 8, "파란 막대가 agent minute", 15, MUTED)]
save("cost-mobile", 360, 74 + len(C) * 94 + 24, T, D, b)
