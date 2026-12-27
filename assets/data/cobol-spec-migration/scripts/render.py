#!/usr/bin/env python3
"""본문 그림을 데스크톱(960)과 모바일(360)로 그린다. 숫자는 원자료에서 읽는다.
사용법: render.py <measured 폴더> <assets 폴더>"""
import json, math, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

M, out = Path(sys.argv[1]), Path(sys.argv[2])
RUNS = [json.loads(l) for l in (M / "runs.jsonl").open()]
DOCS = json.loads((M / "docs.json").read_text())
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL, LINE = "#262724", "#5f615a", "#faf9f6", "#f1efe9", "#cfcdc4"
OK, NO, MID = ("#2f5f51", "#dcebe4"), ("#a03c1c", "#f6e7de"), ("#7a5a00", "#f7edcf")
GRAY = (MUTED, "#eceae3")


def t(x, y, s, size=15, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'


def box(x, y, w, h, fill, stroke="none", sw=2, rx=10):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def card(x, y, w, h, tone, head, rest=(), size=17, small=15):
    c, b = tone
    lh = small * 1.45
    top = y + h / 2 - (size + lh * len(rest)) / 2 + size * .85
    return [box(x, y, w, h, b, c), t(x + w / 2, top, head, size, c, "bold", "middle")] + [
        t(x + w / 2, top + lh * (i + 1), s, small, INK, "normal", "middle") for i, s in enumerate(rest)]


def arrow(x1, y1, x2, y2, c=MUTED):
    a = math.atan2(y2 - y1, x2 - x1)
    ex, ey = x2 - 9 * math.cos(a), y2 - 9 * math.sin(a)
    p = [(x2, y2)] + [(x2 - 11 * math.cos(a + d), y2 - 11 * math.sin(a + d)) for d in (.5, -.5)]
    return (f'<path d="M{x1:.1f} {y1:.1f}L{ex:.1f} {ey:.1f}" stroke="{c}" stroke-width="2.4" fill="none"/>'
            f'<path d="M' + "L".join(f"{a:.1f} {b:.1f}" for a, b in p) + f'z" fill="{c}"/>')


def save(name, w, h, title, desc, body):
    (out / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
        f'<rect width="{w}" height="{h:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8")
    alts[name] = (w, round(h), desc)


alts = {}


def lines(x, y, rows, size=16, color=INK, weight="normal", anchor="start", lh=1.5):
    return [t(x, y + i * size * lh, s, size, color, weight, anchor) for i, s in enumerate(rows)]


# ---- 1. 칸의 규칙을 옮기는 세 갈래
T, D = "PIC 9 칸의 0 빼기 1을 옮기는 세 갈래", ("COBOL의 WS-WD-CNT는 PIC 9, 곧 부호 없는 한 자리 칸이다. 0에서 1을 뺀 값을 넣을 때 옮긴 코드의 값은 세 갈래로 갈린다. 개념도이고 잰 결과가 아니다. "
     "int 뺄셈으로 그대로 옮겨 부호 규칙을 놓치면 -1이 된다. 부호가 사라진다는 규칙을 문서에 맞게 적고 옮기면 1이 된다. mod 10으로 돌아간다고 잘못 적고 옮기면 9가 된다. "
     "원본의 값은 1이고, 어느 쪽인지는 원본과 출력을 비교해야 안다.")
ROWS = (("규칙을 놓침", None, GRAY, "-1"), ("규칙을 맞게 적음", ("부호가 사라짐", "절댓값만 남음"), OK, "1"), ("규칙을 잘못 적음", ("9로 돌아감", "mod 10"), NO, "9"))
b = [t(28, 42, T, 22, INK, "bold")] + card(28, 150, 180, 110, GRAY, "PIC 9", ("부호 없는 한 자리", "0에서 1을 뺌"), 20, 16)
for y, (name, note, tone, res) in zip((74, 172, 270), ROWS):
    if note:
        b.append(arrow(208, 205, 262, y + 38))
        b += card(268, y, 200, 76, tone, note[0], (note[1],), 17, 16) + [arrow(468, y + 38, 522, y + 38)]
    else:
        b += [f'<path d="M208 205L262 {y + 38}H470" fill="none" stroke="{MUTED}" stroke-width="2.4" stroke-dasharray="6 6"/>', arrow(468, y + 38, 522, y + 38)]
        b.append(t(365, y + 26, "int로 그대로", 16, MUTED, "normal", "middle"))
    b += card(528, y, 180, 76, tone, res, (name,), 22, 15) + [arrow(708, y + 38, 756, 205)]
b += card(762, 150, 170, 110, MID, "출력 비교", ("원본의 값은 1",), 19, 17)
save("cobol-spec-recipe.svg", 960, 374, T, D, b)
b = [t(16, 32, "PIC 9 칸의 0 빼기 1", 20, INK, "bold")] + card(70, 50, 220, 62, GRAY, "PIC 9", ("부호 없는 한 자리",), 17, 16)
for x, (name, note, tone, res) in zip((8, 126, 244), ROWS):
    b += [arrow(180, 112, x + 54, 142)]
    if note:
        b += card(x, 146, 108, 82, tone, note[0], (note[1],), 15, 14)
    else:
        b += [box(x, 146, 108, 82, "none", LINE), t(x + 54, 192, "int로 그대로", 15, MUTED, "normal", "middle")]
    b += [arrow(x + 54, 228, x + 54, 254)] + card(x, 258, 108, 62, tone, res, (), 20) + [arrow(x + 54, 320, 180, 352)]
    b.append("")
b += card(70, 356, 220, 62, MID, "출력 비교", ("원본의 값은 1",), 17, 16)
save("cobol-spec-recipe-mobile.svg", 360, 434, T, D, b)

# ---- 2. 실험 장치
T, D = "정답은 원본을 실행한 출력", ("숨겨 둔 입력 48건을 원본 COBOL과 AI가 옮긴 Java에 똑같이 넣고, 나온 파일을 한 바이트씩 견준다. "
     "AI 에이전트의 작업 폴더에는 원본 코드(‘문서만 보고’ 방법은 원본 코드 대신 문서), 연습용 입력 한 건과 그 입력의 예시 정답이 있고, 숨겨 둔 입력 48건과 그 정답은 없다.")
b = [t(28, 42, T, 22, INK, "bold"), box(24, 66, 420, 300, PANEL), box(468, 66, 468, 300, PANEL),
     t(44, 98, "AI 에이전트의 작업 폴더", 18, INK, "bold"), t(488, 98, "채점 환경", 18, INK, "bold")]
b += card(44, 120, 176, 84, GRAY, "원본 COBOL", ("코드만, 실행 불가",), 17) + card(44, 250, 176, 84, GRAY, "연습 입력 1건", ("정답도 함께",), 17)
b += [arrow(220, 162, 266, 212), arrow(220, 292, 266, 242)] + card(270, 185, 154, 84, OK, "옮긴 Java", (), 18)
b += card(488, 185, 128, 84, MID, "입력 48건", ("평범 20, 경계 28",), 17, 15)
b += [arrow(616, 212, 654, 162), arrow(616, 242, 654, 292)]
b += card(658, 120, 128, 84, GRAY, "원본 실행", ("출력 = 정답",), 17) + card(658, 250, 128, 84, OK, "Java 실행", ("출력",), 17)
b += [arrow(786, 162, 818, 206), arrow(786, 292, 818, 248)] + card(822, 185, 98, 84, MID, "비교", ("바이트마다",), 18)
b += [f'<path d="M347 269V390H722V340" stroke="{OK[0]}" stroke-width="2.4" fill="none"/>', arrow(722, 356, 722, 336, OK[0])]
save("cobol-spec-setup.svg", 960, 410, T, D, b)
b = [t(16, 32, T, 20, INK, "bold"), box(8, 50, 344, 218, PANEL), box(8, 296, 344, 330, PANEL),
     t(20, 78, "AI 에이전트의 작업 폴더", 17, INK, "bold"), t(20, 324, "채점 환경", 17, INK, "bold")]
b += card(18, 92, 156, 68, GRAY, "원본 COBOL", ("코드만, 실행 불가",), 16) + card(186, 92, 156, 68, GRAY, "연습 입력 1건", ("정답도 함께",), 16)
b += [arrow(96, 160, 150, 194), arrow(264, 160, 210, 194)] + card(100, 198, 160, 56, OK, "옮긴 Java", (), 17)
b += card(80, 338, 200, 62, MID, "입력 48건", ("평범 20, 경계 28",), 16) + [arrow(140, 400, 100, 432), arrow(220, 400, 260, 432)]
b += card(18, 436, 156, 68, GRAY, "원본 실행", ("출력 = 정답",), 16) + card(186, 436, 156, 68, OK, "Java 실행", ("출력",), 16)
b += [arrow(96, 504, 150, 546), arrow(264, 504, 210, 546)] + card(80, 550, 200, 62, MID, "비교", ("한 바이트씩",), 17)
save("cobol-spec-setup-mobile.svg", 360, 638, T, D, b)

# ---- 3. 결과
NAME = {"direct": "바로", "spec": "문서 먼저", "review": "재검토", "docs-only": "문서만 보고"}
SUB = {"direct": "문서 없이 한 번에", "spec": "문서를 쓰고 옮김", "review": "문서 없이 다시 견줌", "docs-only": "원본은 못 봄"}
LOW = {m: sorted(int(r["same"]["boundary"].split("/")[0]) for r in RUNS if r["method"] == m and r["model"].endswith("low")) for m in NAME}
mean = lambda v: sum(v) / len(v)
T = "경계 입력 28건 중 원본과 같은 건수"
D = "점 하나가 실행 한 번이다. " + " ".join(f"{NAME[m]}: 평균 {mean(v):.1f}건, 실행별 {', '.join(map(str, v))}." for m, v in LOW.items()) + " 네 방법의 점들이 넓게 겹친다."


def dots(x0, x1, y, v, tone, r):
    pos, res, seen = lambda n: x0 + (x1 - x0) * (n - 16) / 12, [], {}
    for n in v:
        k = seen[n] = seen.get(n, 0) + 1
        res.append(f'<circle cx="{pos(n):.1f}" cy="{y - (k - 1) * (2 * r + 1.5):.1f}" r="{r}" fill="{tone[0]}"/>')
    x = pos(mean(v))
    return res + [f'<path d="M{x:.1f} {y + r + 5:.1f}l7 11h-14z" fill="{INK}"/>'], pos


def result(w, x0, x1, ys, r, size, small):
    b = []
    pos = dots(x0, x1, 0, [16], OK, r)[1]
    for n in (16, 20, 24, 28):
        b.append(f'<path d="M{pos(n):.1f} {ys[0] - 58}V{ys[-1] + 34}" stroke="{LINE}" stroke-width="1.5"/>')
        b.append(t(pos(n), ys[-1] + 54, f"{n}건", small, MUTED, "normal", "middle"))
    for y, (m, v) in zip(ys, LOW.items()):
        b += dots(x0, x1, y, v, {"direct": GRAY, "spec": OK, "review": MID, "docs-only": NO}[m], r)[0]
    return b


b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "점 하나가 실행 한 번, 세모가 평균", 16, MUTED)]
ys = (150, 238, 326, 414)
b += result(960, 250, 800, ys, 8, 18, 16)
for y, (m, v) in zip(ys, LOW.items()):
    b += [t(28, y - 4, NAME[m], 19, INK, "bold"), t(28, y + 20, SUB[m], 15, MUTED), t(932, y + 6, f"평균 {mean(v):.1f}", 18, INK, "bold", "end")]
save("cobol-spec-result.svg", 960, 488, T, D, b)
b = [t(16, 32, "경계 입력 28건 중 같은 건수", 19, INK, "bold"), t(16, 56, "점 하나가 실행 한 번, 세모가 평균", 15, MUTED)]
ys = (168, 292, 416, 540)
b += result(360, 30, 330, ys, 6.5, 17, 15)
for y, (m, v) in zip(ys, LOW.items()):
    b += [box(12, y - 86, 336, 24, BG, rx=0), t(16, y - 68, NAME[m], 16, INK, "bold"), t(344, y - 68, f"평균 {mean(v):.1f}", 16, INK, "bold", "end")]
save("cobol-spec-result-mobile.svg", 360, 610, T, D, b)

# ---- 4. 틀린 한 줄
T, D = "문서의 틀린 한 줄이 가는 길", ("원본에서는 출금 횟수 칸에 부호가 없어 0에서 1을 빼면 1이 된다. 한 문서는 이것을 9가 된다고 적었다. 그 문서를 쓴 AI의 Java도, "
     "그 문서만 받은 다른 AI의 Java도 9로 계산했다. 그래서 취소 세 번뿐인 계좌에 초과 출금 수수료 2.50이 붙어 잔액이 1,151.40이 아니라 1,148.90이 됐다.")
b = [t(28, 42, T, 22, INK, "bold")] + card(28, 140, 190, 100, OK, "원본", ("0에서 1을 빼면", "1"), 18, 17) + [arrow(218, 190, 262, 190)]
b += card(266, 140, 190, 100, NO, "문서", ("0에서 1을 빼면", "9"), 18, 17) + [arrow(456, 178, 506, 128, NO[0]), arrow(456, 202, 506, 252, NO[0])]
b += card(510, 82, 190, 90, NO, "문서를 쓴 AI", ("(횟수 + 9) % 10",), 18, 17) + card(510, 208, 190, 90, NO, "문서만 받은 AI", ("(횟수 + 9) % 10",), 18, 17)
b += [arrow(700, 128, 746, 170, NO[0]), arrow(700, 252, 746, 210, NO[0])] + card(750, 140, 184, 100, NO, "잔액 1,148.90", ("정답은 1,151.40",), 19, 16)
save("cobol-spec-wrong-line.svg", 960, 322, T, D, b)
b = [t(16, 32, T, 20, INK, "bold")] + card(70, 50, 220, 62, OK, "원본", ("0에서 1을 빼면 1",), 17, 16) + [arrow(180, 112, 180, 138)]
b += card(70, 142, 220, 62, NO, "문서", ("0에서 1을 빼면 9",), 17, 16) + [arrow(150, 204, 94, 236, NO[0]), arrow(210, 204, 266, 236, NO[0])]
b += card(8, 240, 166, 66, NO, "문서를 쓴 AI", ("(횟수 + 9) % 10",), 16) + card(186, 240, 166, 66, NO, "문서만 받은 AI", ("(횟수 + 9) % 10",), 16)
b += [arrow(94, 306, 150, 338, NO[0]), arrow(266, 306, 210, 338, NO[0])] + card(70, 342, 220, 66, NO, "잔액 1,148.90", ("정답은 1,151.40",), 18, 16)
save("cobol-spec-wrong-line-mobile.svg", 360, 424, T, D, b)

# ---- 5. 문서에 적힌 것과 결과
ITEMS = (("R10", "b04", "0에서 1을 빼면 1", "출금 횟수 칸"), ("R11", "b06", "거꾸로 된 날짜 차이는 절댓값", "일수 칸"), ("R26", "b26", "손대지 않은 칸은 바이트 그대로", "정지, 해지 계좌"))
low = sorted((r for r in RUNS if r["method"] == "spec" and r["model"].endswith("low")), key=lambda r: r["run"])
GRID = []
for rule, case, head, sub in ITEMS:
    docs = [DOCS["low"][r["run"]][rule] for r in low]
    same = [not any(f"/{case}" in k for k in r["different"]) for r in low]
    GRID.append((head, sub, docs, same))
T = "문서에 적힌 규칙, 빠진 규칙, 틀린 규칙"
D = "문서 먼저 방법의 열 번을 한 칸씩 보인다. " + " ".join(
    f"{h}: 문서에 맞게 적힘 {d.count('right')}, 틀리게 적힘 {d.count('wrong')}, 없음 {d.count('missing')}. 결과가 원본과 같음 {s.count(True)}, 다름 {s.count(False)}." for h, s_, d, s in GRID)
MARK = {"right": (OK, "맞"), "wrong": (NO, "틀"), "missing": (GRAY, "없"), True: (OK, "O"), False: (NO, "X")}


def cells(x, y, w, h, gap, vals, size):
    r = []
    for i, v in enumerate(vals):
        (c, bg), s = MARK[v]
        r += [box(x + i * (w + gap), y, w, h, bg, c, 1.6, 5), t(x + i * (w + gap) + w / 2, y + h / 2 + size * .36, s, size, c, "bold", "middle")]
    return r


b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "한 칸이 실행 한 번. 위: 문서에 맞게, 틀리게, 없음. 아래: 결과가 원본과 같음 O, 다름 X", 16, MUTED)]
for y, (head, sub, docs, same) in zip((96, 208, 320), GRID):
    b += [t(28, y + 34, head, 18, INK, "bold"), t(28, y + 60, sub, 16, MUTED), t(392, y + 26, "문서", 16, MUTED, "normal", "end"), t(392, y + 70, "결과", 16, MUTED, "normal", "end")]
    b += cells(408, y, 44, 38, 8, docs, 17) + cells(408, y + 44, 44, 38, 8, same, 17)
save("cobol-spec-rules.svg", 960, 424, T, D, b)
b = [t(16, 32, "문서에 적힌 것과 결과", 20, INK, "bold"), t(16, 56, "맞게, 틀리게, 없음 / O 원본과 같음, X 다름", 15, MUTED)]
for y, (head, sub, docs, same) in zip((92, 212, 332), GRID):
    b += [t(16, y, head, 16, INK, "bold"), t(16, y + 38, "문서", 15, MUTED), t(16, y + 74, "결과", 15, MUTED)]
    b += cells(54, y + 16, 27, 32, 3, docs, 15) + cells(54, y + 52, 27, 32, 3, same, 15)
save("cobol-spec-rules-mobile.svg", 360, 434, T, D, b)

# ---- 6. 확인 순서
T, D = "읽지 말고 돌려서 확인하는 순서", ("다섯 단계. 첫째, 원본을 실행해 정답을 만든다. 둘째, 숫자 칸마다 경계 입력을 만든다. 셋째, 입력을 숨기고 옮긴다. "
     "넷째, 두 출력을 바이트로 견준다. 다섯째, 다른 칸이 있으면 문서와 코드를 함께 고치고 넷째로 돌아간다.")
ST = (("1. 정답 만들기", "원본을 실행"), ("2. 경계 찾기", "숫자 칸마다"), ("3. 옮기기", "입력은 숨김"), ("4. 출력 견주기", "바이트마다"), ("5. 고치기", "문서와 코드"))
b = [t(28, 42, T, 22, INK, "bold")]
for i, (h, s) in enumerate(ST):
    b += card(28 + i * 184, 78, 160, 96, (OK, OK, GRAY, MID, NO)[i], h, (s,), 18, 16)
    if i < 4:
        b.append(arrow(188 + i * 184, 126, 210 + i * 184, 126))
b += [f'<path d="M844 174V214H660V186" stroke="{NO[0]}" stroke-width="2.4" fill="none"/>', arrow(660, 200, 660, 176, NO[0]), t(752, 238, "다른 칸이 없을 때까지", 16, NO[0], "bold", "middle")]
save("cobol-spec-check.svg", 960, 260, T, D, b)
b = [t(16, 32, "돌려서 확인하는 순서", 20, INK, "bold")]
for i, (h, s) in enumerate(ST):
    y = 52 + i * 86
    b += card(16, y, 250, 62, (OK, OK, GRAY, MID, NO)[i], h, (s,), 17, 16)
    if i < 4:
        b.append(arrow(141, y + 62, 141, y + 84))
b += [f'<path d="M266 427H300V341H280" stroke="{NO[0]}" stroke-width="2.4" fill="none"/>', arrow(290, 341, 268, 341, NO[0])] + lines(350, 380, ("다시", "비교"), 15, NO[0], "bold", "end", 1.3)
save("cobol-spec-check-mobile.svg", 360, 474, T, D, b)
(out / "data/cobol-spec-migration/measured/figures.json").write_text(json.dumps(alts, ensure_ascii=False, indent=1) + "\n")
