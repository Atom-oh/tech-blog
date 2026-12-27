#!/usr/bin/env python3
"""본문 그림을 데스크톱(960)과 모바일(360)로 그린다. 숫자는 breakeven.py의 단가와 summary.json에서 읽는다.
사용법: render.py <summary.json> <assets 폴더>"""
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape as e

sys.path.insert(0, str(Path(__file__).parent))
from breakeven import GB_SECOND, INSTANCES  # noqa: E402

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])


def half_up(node):
    """.0f가 228.5를 228로 내리지 않게, 응답 시간에만 아주 작은 값을 더한다."""
    for k, v in list(node.items()):
        if isinstance(v, dict):
            half_up(v)
        elif k in ("p50", "p99") and v is not None:
            node[k] = v + 1e-6


half_up(S)
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL, WHITE = "#262724", "#5f615a", "#faf9f6", "#f1efe9", "#ffffff"
TONE = {"ok": ("#2f5f51", "#dcebe4"), "no": ("#a03c1c", "#f6e7de"), "mid": ("#7a5a00", "#f7edcf"), "gray": (MUTED, "#eceae3"), "blue": ("#2b5c78", "#dfeaf0")}
GREEN, RED, GOLD, BLUE = (TONE[k][0] for k in ("ok", "no", "mid", "blue"))
FLEET = 3 * sum(INSTANCES["m8g.large"][2:])                 # 3대의 시간당 요금
PER = {2048: 2 * GB_SECOND * 3600, 512: .5 * GB_SECOND * 3600}   # 동시 실행 1개의 시간당 요금
CROSS = {m: FLEET / p for m, p in PER.items()}


def t(x, y, s, size=15, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'


def box(x, y, w, h, fill, stroke="none", sw=2, rx=10):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def line(x1, y1, x2, y2, c=MUTED, w=2.0, dash=""):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{c}" stroke-width="{w}"{d} fill="none"/>'


def dot(x, y, r, fill, stroke="none"):
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>'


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


# ---- 1. 두 요금이 만나는 곳
T1 = "바쁠수록 일반 Lambda의 요금은 오르고, 인스턴스 요금은 그대로"
D1 = (f"가로축은 평균 동시 실행 수, 세로축은 한 시간 요금이다. Managed Instances 3대는 바쁘든 한가하든 시간당 {FLEET:.2f}달러다. "
      f"일반 Lambda 2,048 MB는 동시 실행 하나마다 {PER[2048]:.3f}달러씩 올라 {CROSS[2048]:.1f}개에서 만난다. 512 MB로 충분한 일은 {CROSS[512]:.1f}개에서야 만난다. 공개 가격으로 계산했고 요청 요금은 같아서 뺐다.")


def lines(x0, y0, w, h, s, mobile):
    X, Y = lambda c: x0 + c / 20 * w, lambda d: y0 + h - d / .8 * h
    b = [line(x0, y0 + h, x0 + w, y0 + h, INK), line(x0, y0, x0, y0 + h, INK)]
    b += [t(X(c), y0 + h + s * 1.35, str(c), s, MUTED, "normal", "middle") for c in (0, 5, 10, 15, 20)]
    b += [t(x0 - 6, Y(d) + s * .35, f"${d:.1f}", s, MUTED, "normal", "end") for d in (0, .2, .4, .6, .8)]
    b += [line(X(0), Y(0), X(.8 / PER[2048]), Y(.8), RED, 4), line(X(0), Y(0), X(20), Y(20 * PER[512]), GOLD, 4), line(X(0), Y(FLEET), X(20), Y(FLEET), GREEN, 4)]
    for m, c in ((2048, RED), (512, GOLD)):
        b += [line(X(CROSS[m]), Y(FLEET), X(CROSS[m]), y0 + h, c, 2, "5 5"), dot(X(CROSS[m]), Y(FLEET), 8, WHITE, c), dot(X(CROSS[m]), Y(FLEET), 4.5, c)]
    if mobile:
        b += [t(X(8.7), Y(.70), "일반 2,048 MB", 14.5, RED, "bold"), t(X(6.6), Y(.42), "인스턴스 3대", 14.5, GREEN, "bold"), t(X(9.2), Y(.105), "일반 512 MB", 14.5, GOLD, "bold")]
    else:
        b += [t(X(8.2), Y(.72), "일반 Lambda 2,048 MB: 실행 시간만큼 내는 요금", 17, RED, "bold"), t(X(5.2), Y(.42), "Managed Instances 3대: 떠 있는 시간의 요금", 17, GREEN, "bold"), t(X(8.6), Y(.13), "일반 Lambda 512 MB", 17, GOLD, "bold")]
    b += [t(X(CROSS[2048]) + 7, y0 + h - 10, f"{CROSS[2048]:.1f}개", s + 2, RED, "bold"), t(X(CROSS[512]) + 7, y0 + h - 10, f"{CROSS[512]:.1f}개", s + 2, GOLD, "bold")]
    return b


b = [t(28, 42, T1, 22, INK, "bold"), t(28, 68, "한 시간 요금. 세로 점선이 손익분기", 16, MUTED)] + lines(84, 92, 840, 320, 15, False) + [t(504, 460, "평균 동시 실행 수(지금 이 순간 평균 몇 개가 실행 중인가)", 16, INK, "bold", "middle")]
save("lmi-lines.svg", 960, 484, T1, D1, b)
b = [t(16, 32, "인스턴스 요금은 그대로", 20, INK, "bold"), t(16, 56, "한 시간 요금. 점선이 손익분기", 15, MUTED)] + lines(50, 76, 294, 300, 14, True) + [t(180, 424, "평균 동시 실행 수", 15.5, INK, "bold", "middle")]
save("lmi-lines-mobile.svg", 360, 442, T1, D1, b)

# ---- 2. 사용률의 분모
T2 = "같은 4개가 실행 중인데 사용률은 다르다"
D2 = ("인스턴스 3대가 떠 있다. 한 대는 2 vCPU이고 그중 1 vCPU에 실행 환경이 하나씩 있다. 나머지 1 vCPU는 이미 할당된 것으로 나와 실행 환경을 더 올리지 못했다. 실행 환경마다 요청을 받는 자리가 16개라 모두 48개다. 요청 4개가 실행 중이면 사용률은 8.3%다. "
      "자리를 실행 환경마다 64개로 늘리면 같은 4개가 192개 중 2.1%가 된다. 인스턴스 요금은 두 경우가 같다. 아무도 부르지 않아도 최소 대수의 요금은 나간다.")


def server(x, y, w, n, busy, cell, s):
    """인스턴스 한 대: 왼쪽은 실행 환경과 자리 16개, 오른쪽은 함수가 쓰지 못한 1 vCPU."""
    h = cell * 4 + 74
    left = cell * 4 + 22
    b = [box(x, y, w, h, WHITE, INK), t(x + 12, y + 22, f"인스턴스 {n}", s, INK, "bold"), box(x + 8, y + 32, left, h - 40, TONE["ok"][1], GREEN), t(x + 8 + left / 2, y + 51, "실행 환경", s - 1, GREEN, "bold", "middle")]
    for i in range(16):
        b.append(dot(x + 19 + cell * (i % 4 + .5), y + 58 + cell * (i // 4 + .5), cell * .34, RED if i < busy else WHITE, RED if i < busy else GREEN))
    rx = x + 8 + left + 6
    b += [f'<rect x="{rx:.1f}" y="{y + 32}" width="{x + w - 8 - rx:.1f}" height="{h - 40}" rx="10" fill="{PANEL}" stroke="{MUTED}" stroke-width="1.6" stroke-dasharray="5 5"/>',
          t((rx + x + w - 8) / 2, y + h / 2 + 10, "1 vCPU", s - 1, MUTED, "normal", "middle"), t((rx + x + w - 8) / 2, y + h / 2 + 10 + s * 1.2, "못 씀", s - 1, MUTED, "normal", "middle")]
    return b


b = [t(28, 42, T2, 22, INK, "bold"), t(28, 68, "빨간 점이 지금 처리 중인 요청, 흰 점이 빈자리", 16, MUTED)]
for i, busy in enumerate((2, 1, 1)):
    b += server(28 + i * 306, 88, 292, i + 1, busy, 32, 16)
b += card(28, 316, 292, 104, "ok", "자리 48개 중 4개", ("실행 환경마다 16개일 때", "사용률 8.3%"), 18, 16) + card(334, 316, 292, 104, "blue", "자리 192개 중 4개", ("실행 환경마다 64개일 때", "사용률 2.1%"), 18, 16) + card(640, 316, 292, 104, "no", "요금은 모두 같음", ("시간당 $" + f"{FLEET:.2f}", "요청이 0개여도 나감"), 18, 16)
save("lmi-slots.svg", 960, 444, T2, D2, b)
b = [t(16, 32, "4개가 실행 중일 때의 사용률", 20, INK, "bold"), t(16, 56, "빨간 점은 처리 중, 흰 점은 빈자리", 15, MUTED)]
for i, busy in enumerate((2, 1, 1)):
    b += server(8, 72 + i * 166, 344, i + 1, busy, 21, 15)
b += card(8, 572, 344, 62, "ok", "48자리 중 4개: 8.3%", ("실행 환경마다 16자리",)) + card(8, 642, 344, 62, "blue", "192자리 중 4개: 2.1%", ("실행 환경마다 64자리",)) + card(8, 712, 344, 62, "no", f"요금은 모두 시간당 ${FLEET:.2f}", ("요청이 0개여도 나감",))
save("lmi-slots-mobile.svg", 360, 788, T2, D2, b)

if "burst" not in S:
    sys.exit("summary.json에 측정값이 없어 개념 그림 두 장만 그림")

# ---- 3. 사용률 네 단계의 비용과 지연
T3 = "바쁠수록 싸진 것은 Managed Instances뿐"
M = S["matrix"]
ARMS = [("managed", "Managed Instances", GREEN), ("standard", "일반 2,048 MB", RED), ("standard512", "일반 512 MB", GOLD)]
D3 = "100만 회당 비용. " + " ".join(f"사용률 {v['managed']['slot_util']}%(동시 실행 {v['managed']['concurrency']:.1f}개): " + ", ".join(f"{n} {v[k]['usd_per_million']:.2f}달러, p50 {v[k]['p50']:.0f}ms, p99 {v[k]['p99']:.0f}ms" for k, n, _ in ARMS) + "." for v in M.values())
top = max(v[k]["usd_per_million"] for v in M.values() for k, *_ in ARMS)
b = [t(28, 42, T3, 22, INK, "bold"), t(28, 68, "100만 회당 비용. 요청 요금 0.20달러 포함", 16, MUTED), t(932, 68, "p50 / p99 (ms)", 16, MUTED, "normal", "end")]
for i, v in enumerate(M.values()):
    y = 92 + i * 112
    b += [t(28, y + 38, f"{v['managed']['slot_util']}%", 26, INK, "bold"), t(28, y + 62, f"동시 {v['managed']['concurrency']:.1f}개", 16, MUTED)]
    cheap = min(ARMS[:2], key=lambda a: v[a[0]]["usd_per_million"])[0]
    for j, (k, n, c) in enumerate(ARMS):
        yy, w = y + j * 32, v[k]["usd_per_million"] / top * 400
        b += [t(318, yy + 19, n, 15.5, c, "bold", "end"), box(330, yy, w, 26, c, rx=4), t(338 + w, yy + 19, f"${v[k]['usd_per_million']:.2f}" + (" (2 GB끼리 더 쌈)" if k == cheap else ""), 16, INK, "bold" if k == cheap else "normal"),
              t(932, yy + 19, f"{v[k]['p50']:.0f} / {v[k]['p99']:.0f}", 15.5, INK, "normal", "end")]
    if i:
        b.append(line(28, y - 9, 932, y - 9, "#d8d5cb", 1.5))
b.append(t(28, 554, "“2 GB끼리 더 쌈”은 512 MB를 빼고 견준 결과", 15, MUTED))
save("lmi-results.svg", 960, 574, T3, D3, b)
b = [t(16, 32, "바쁠수록 싸진 쪽", 20, INK, "bold"), t(16, 56, "100만 회당 비용과 p50 / p99(ms)", 15, MUTED)]
for i, v in enumerate(M.values()):
    y = 74 + i * 182
    b += [t(16, y + 22, f"사용률 {v['managed']['slot_util']}%", 18, INK, "bold"), t(344, y + 22, f"동시 {v['managed']['concurrency']:.1f}개", 15, MUTED, "normal", "end")]
    cheap = min(ARMS[:2], key=lambda a: v[a[0]]["usd_per_million"])[0]
    for j, (k, n, c) in enumerate(ARMS):
        yy = y + 32 + j * 46
        b += [t(16, yy + 14, n, 14.5, c, "bold"), t(344, yy + 14, f"{v[k]['p50']:.0f} / {v[k]['p99']:.0f}", 14.5, MUTED, "normal", "end"), box(16, yy + 20, v[k]["usd_per_million"] / top * 200, 18, c, rx=3),
              t(22 + v[k]["usd_per_million"] / top * 200, yy + 35, f"${v[k]['usd_per_million']:.2f}" + (" (2 GB끼리 더 쌈)" if k == cheap else ""), 15.5, INK, "bold" if k == cheap else "normal")]
b.append(t(16, 814, "“2 GB끼리”는 512 MB를 뺀 비교", 14.5, MUTED))
save("lmi-results-mobile.svg", 360, 830, T3, D3, b)

# ---- 4. 기다림은 겹치고 계산은 줄을 선다
T4 = "기다림은 겹치지만 계산은 줄을 선다"
C = S["cpu"]
bad = lambda v: 100 - v["managed"]["ok"] / v["managed"]["sent"] * 100
D4 = "vCPU 하나에서 요청 세 개를 함께 처리할 때, 기다리는 시간은 겹칠 수 있지만 계산은 차례로 한다. 측정: " + " ".join(
    f"사용률 목표 {k}%: 대기 위주 p50 {M[k]['managed']['p50']:.0f}ms, 계산이 많은 요청 p50 {C[k]['managed']['p50']:.0f}ms, p99 {C[k]['managed']['p99']:.0f}ms, 실패 {bad(C[k]):.1f}%." for k in C)


def lanes(x, y, w, cpu, wait, s):
    """vCPU 하나를 요청 셋이 나눠 쓴다. 진한 칸은 계산, 옅은 칸은 대기, 빗금 없는 빈 칸은 차례 기다리기."""
    b, unit = [], w / (46 * 3 + 140)      # 두 그림의 시간 눈금을 맞춘다
    for i in range(3):
        yy = y + i * 34
        q = cpu * i
        if q:
            b += [f'<rect x="{x:.1f}" y="{yy}" width="{q * unit:.1f}" height="26" rx="4" fill="none" stroke="{RED}" stroke-width="1.6" stroke-dasharray="4 4"/>']
        b += [box(x + q * unit, yy, max(cpu * unit, 4), 26, INK, rx=4), box(x + (q + cpu) * unit, yy, wait * unit, 26, "#b9d2c6", rx=4)]
    return b


b = [t(28, 42, T4, 22, INK, "bold"), t(28, 68, "vCPU 하나에 요청 셋이 동시에 왔을 때. 두 그림의 시간 눈금은 같다", 16, MUTED)]
b += [t(28, 104, "대기 위주: 계산 4 ms + 대기 195 ms", 17, GREEN, "bold"), lanes(28, 118, 420, 4, 195, 15), t(512, 104, "계산 위주: 계산 46 ms + 대기 140 ms", 17, RED, "bold"), lanes(512, 118, 420, 46, 140, 15)]
for x, fill, stroke, label in ((28, INK, INK, "계산"), (110, "#b9d2c6", "#b9d2c6", "대기"), (192, "none", RED, "차례를 기다림")):
    b += [f'<rect x="{x}" y="232" width="18" height="16" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>', t(x + 25, 246, label, 15.5)]
b += [line(28, 266, 932, 266, "#d8d5cb", 1.5), t(28, 296, "측정: Managed Instances의 응답 시간", 17, INK, "bold")]
for x, h in ((330, "사용률 목표"), (520, "대기 위주 p50 / p99"), (730, "계산 위주 p50 / p99"), (888, "429")):
    b.append(t(x, 326, h, 15.5, MUTED, "normal", "middle"))
for i, k in enumerate(C):
    y = 356 + i * 34
    hot = C[k]["managed"]["p50"] > M[k]["managed"]["p50"] * 1.2 or C[k]["managed"]["p99"] > M[k]["managed"]["p99"] * 1.5
    lost = bad(C[k]) > 1
    b += [t(330, y, f"{k}%", 18, INK, "bold", "middle"), t(520, y, f"{M[k]['managed']['p50']:.0f} / {M[k]['managed']['p99']:.0f} ms", 17, INK, "normal", "middle"),
          t(730, y, f"{C[k]['managed']['p50']:.0f} / {C[k]['managed']['p99']:.0f} ms", 17, RED if hot else INK, "bold" if hot else "normal", "middle"), t(888, y, f"{bad(C[k]):.1f}%", 17, RED if lost else INK, "bold" if lost else "normal", "middle")]
save("lmi-cpu.svg", 960, 446, T4, D4, b)
b = [t(16, 32, "계산은 줄을 선다", 20, INK, "bold"), t(16, 56, "vCPU 하나에 요청 셋이 왔을 때", 15, MUTED)]
b += [t(16, 86, "대기 위주: 계산 4, 대기 195 ms", 15.5, GREEN, "bold"), lanes(16, 96, 328, 4, 195, 14), t(16, 226, "계산 위주: 계산 46, 대기 140 ms", 15.5, RED, "bold"), lanes(16, 236, 328, 46, 140, 14)]
for x, fill, stroke, label in ((16, INK, INK, "계산"), (88, "#b9d2c6", "#b9d2c6", "대기"), (160, "none", RED, "차례를 기다림")):
    b += [f'<rect x="{x}" y="346" width="16" height="15" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>', t(x + 22, 359, label, 14.5)]
b += [t(16, 396, "측정한 p50 / p99(ms)와 429", 16, INK, "bold"), t(40, 422, "목표", 14.5, MUTED, "normal", "middle"), t(130, 422, "대기 위주", 14.5, MUTED, "normal", "middle"), t(228, 422, "계산 위주", 14.5, MUTED, "normal", "middle"), t(316, 422, "429", 14.5, MUTED, "normal", "middle")]
for i, k in enumerate(C):
    y = 450 + i * 30
    hot = C[k]["managed"]["p50"] > M[k]["managed"]["p50"] * 1.2 or C[k]["managed"]["p99"] > M[k]["managed"]["p99"] * 1.5
    lost = bad(C[k]) > 1
    b += [t(40, y, f"{k}%", 16, INK, "bold", "middle"), t(130, y, f"{M[k]['managed']['p50']:.0f} / {M[k]['managed']['p99']:.0f}", 15.5, INK, "normal", "middle"),
          t(228, y, f"{C[k]['managed']['p50']:.0f} / {C[k]['managed']['p99']:.0f}", 15.5, RED if hot else INK, "bold" if hot else "normal", "middle"), t(316, y, f"{bad(C[k]):.1f}%", 15.5, RED if lost else INK, "bold" if lost else "normal", "middle")]
save("lmi-cpu-mobile.svg", 360, 530, T4, D4, b)

# ---- 5. 넘치면 넘기기
T5 = "자리가 없다는 답(429)을 받았을 때"
B = S["burst"]
POL = [("retry3-fail", "다시 시도만", "3번 뒤 포기"), ("retry0-spill", "바로 넘기기", "429면 일반 Lambda로"), ("retry3-spill", "다시 시도 뒤 넘기기", "3번 뒤 일반 Lambda로"), ("standard-only", "일반 Lambda만", "비교 기준")]


def parts(p):
    n, v = B[p]["sent"], B[p]
    if p == "standard-only":
        return [("일반", v["sent"] - v["failed"], GOLD), ("실패", v["failed"], RED)]
    return [("한 번에", v["direct"]["n"], GREEN), ("재시도", v["rescued"]["n"], "#7fb09c"), ("넘김", v["spilled"]["n"], GOLD), ("실패", v["failed"], RED)]


D5 = "요청은 Managed Instances로 먼저 간다. 429를 받으면 잠깐 쉬고 다시 시도하고, 그래도 자리가 없으면 일반 Lambda로 넘긴다. 측정: " + " ".join(
    f"{h}: " + ", ".join(f"{k} {n / B[p]['sent'] * 100:.1f}%" for k, n, _ in parts(p) if n) + f", p50 {B[p]['all']['p50']:.0f}ms, p99 {B[p]['all']['p99']:.0f}ms." for p, h, _ in POL)


def stack(p, x, y, w, h, s):
    b = []
    for k, n, c in parts(p):
        ww = n / B[p]["sent"] * w
        if ww < 1:
            continue
        b.append(box(x, y, ww - 1.5, h, c, rx=3))
        label = f"{k} {n / B[p]['sent'] * 100:.0f}%"
        if ww > len(label) * s * .78:
            b.append(t(x + ww / 2, y + h / 2 + s * .36, label, s, INK if c == "#7fb09c" else WHITE, "bold", "middle"))
        elif ww > s * 2.4:
            b.append(t(x + ww / 2, y + h / 2 + s * .36, f"{n / B[p]['sent'] * 100:.0f}%", s, INK if c == "#7fb09c" else WHITE, "bold", "middle"))
        x += ww
    return b


b = [t(28, 42, T5, 22, INK, "bold"), t(28, 68, "먼저 Managed Instances를 부르고, 429가 오면 일반 Lambda로", 16, MUTED)]
b += card(28, 92, 120, 76, "gray", "요청") + [arrow(148, 130, 190, 130)] + card(194, 92, 230, 76, "ok", "Managed Instances", ("자리 48개",)) + [arrow(424, 130, 510, 130, RED), t(466, 118, "429", 16, RED, "bold", "middle")]
b += card(514, 92, 176, 76, "mid", "다시 시도", ("0~100 ms 쉬고 3번",)) + [arrow(690, 130, 752, 130, RED), t(720, 118, "429", 16, RED, "bold", "middle")] + card(756, 92, 176, 76, "mid", "일반 Lambda", ("넘친 것만",))
b += [t(300, 208, "요청을 누가 처리했나", 15.5, MUTED), t(932, 208, "p50 / p99 (ms)", 15.5, MUTED, "normal", "end")]
for i, (p, h, q) in enumerate(POL):
    y = 222 + i * 62
    b += [t(28, y + 19, h, 17, INK, "bold"), t(28, y + 41, q, 15, MUTED)] + stack(p, 300, y, 490, 42, 15.5) + [t(932, y + 27, f"{B[p]['all']['p50']:.0f} / {B[p]['all']['p99']:.0f}", 17, INK, "bold", "end")]
save("lmi-spill.svg", 960, 482, T5, D5, b)
b = [t(16, 32, "429를 받았을 때", 20, INK, "bold"), t(16, 56, "자리가 없을 때만 일반 Lambda로", 15, MUTED)]
b += card(8, 72, 344, 58, "ok", "Managed Instances", ("자리 48개",)) + [arrow(180, 130, 180, 158, RED), t(194, 149, "429", 15, RED, "bold")] + card(8, 162, 344, 58, "mid", "다시 시도", ("0~100 ms 쉬고 3번",)) + [arrow(180, 220, 180, 248, RED), t(194, 239, "429", 15, RED, "bold")] + card(8, 252, 344, 58, "mid", "일반 Lambda", ("넘친 것만",))
x = 16
for k, c in (("한 번에", GREEN), ("재시도", "#7fb09c"), ("넘김·일반", GOLD), ("실패", RED)):
    b += [box(x, 330, 14, 14, c, rx=3), t(x + 19, 342, k, 14)]
    x += 30 + len(k) * 13.5
for i, (p, h, q) in enumerate(POL):
    y = 360 + i * 78
    b += [t(16, y + 17, h, 16, INK, "bold"), t(344, y + 17, f"p50 {B[p]['all']['p50']:.0f} / p99 {B[p]['all']['p99']:.0f}", 14.5, MUTED, "normal", "end")] + stack(p, 16, y + 26, 328, 34, 14.5)
save("lmi-spill-mobile.svg", 360, 678, T5, D5, b)

# ---- 6. 고르는 순서
T6 = "내 함수에 맞는 쪽을 고르는 네 질문"
Q = [("평균 동시 실행이 손익분기를 넘나", "계산기로 확인", "일반 Lambda"), ("대부분 기다리는 일인가", "DB, API, 파일 읽기", "일반 Lambda 먼저"), ("요청이 섞여도 안전한 코드인가", "전역 변수, /tmp, 연결", "코드부터 고치기"), ("몰릴 때 429를 처리하나", "다시 시도, 넘기기", "넘기는 코드 추가")]
D6 = " ".join(f"질문 {i + 1}: {q}? ({r}) 아니라면 {n}." for i, (q, r, n) in enumerate(Q)) + " 넷 다 그렇다면 Managed Instances로 옮길 후보다."
b = [t(28, 42, T6, 22, INK, "bold"), t(28, 68, "위에서부터 하나씩. 아니라면 오른쪽으로", 16, MUTED)]
for i, (q, r, n) in enumerate(Q):
    y = 90 + i * 92
    b += card(28, y, 500, 70, "blue", f"{i + 1}. {q}?", (r,), 18, 15.5) + [arrow(528, y + 35, 640, y + 35, RED), t(582, y + 25, "아니오", 15.5, RED, "bold", "middle")] + card(644, y, 288, 70, "gray", n, (), 17)
    b += [arrow(278, y + 70, 278, y + 90, GREEN), t(292, y + 86, "예", 15, GREEN, "bold")]
b += card(28, 458, 500, 66, "ok", "Managed Instances로 옮길 후보", ("같은 부하로 시험한 뒤 결정",), 18, 15.5)
save("lmi-choose.svg", 960, 548, T6, D6, b)
b = [t(16, 32, "고르는 네 질문", 20, INK, "bold"), t(16, 56, "“아니오”면 빨간 글씨로", 15, MUTED)]
for i, (q, r, n) in enumerate(Q):
    y = 72 + i * 110
    b += card(8, y, 344, 62, "blue", f"{i + 1}. {q}?", (r,), 15.5, 14.5) + [t(344, y + 82, f"아니오 → {n}", 15, RED, "bold", "end"), arrow(60, y + 62, 60, y + 106, GREEN), t(72, y + 88, "예", 15, GREEN, "bold")]
b += card(8, 512, 344, 66, "ok", "Managed Instances 후보", ("같은 부하로 시험한 뒤 결정",), 17)
save("lmi-choose-mobile.svg", 360, 594, T6, D6, b)
