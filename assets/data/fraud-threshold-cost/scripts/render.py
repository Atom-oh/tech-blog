#!/usr/bin/env python3
"""본문 그림을 데스크톱(960)과 모바일(360)로 그린다. 숫자는 측정 결과에서 읽는다.
사용법: render.py <measured 폴더> <assets 폴더>"""
import json
import statistics
import sys
from pathlib import Path
from xml.sax.saxutils import escape as e

src, out = Path(sys.argv[1]), Path(sys.argv[2])
S = json.loads((src / "summary.json").read_text())
R = [json.loads(line) for line in (src / "splits.jsonl").read_text().splitlines()]
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, WHITE, RULE = "#262724", "#5f615a", "#faf9f6", "#ffffff", "#d8d5cb"
TONE = {"ok": ("#2f5f51", "#dcebe4"), "no": ("#a03c1c", "#f6e7de"), "mid": ("#7a5a00", "#f7edcf"), "gray": (MUTED, "#eceae3"), "blue": ("#2b5c78", "#dfeaf0")}
GREEN, RED, GOLD, BLUE = (TONE[k][0] for k in ("ok", "no", "mid", "blue"))
N, FRAUD = S["pass_all"]["n"], S["pass_all"]["fraud"]
K = 1e4 / N


def t(x, y, s, size=15, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'


def box(x, y, w, h, fill, stroke="none", sw=2, rx=10):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def line(x1, y1, x2, y2, c=RULE, w=1.5, dash=""):
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{c}" stroke-width="{w}"{d} fill="none"/>'


def arrow(x1, y1, x2, y2, c=MUTED):
    head = f"M{x2} {y2}l-6 -10h12z" if x1 == x2 else f"M{x2} {y2}l-10 -6v12z"
    end = f"{x2} {y2 - 8}" if x1 == x2 else f"{x2 - 8} {y2}"
    return f'<path d="M{x1} {y1}L{end}" stroke="{c}" stroke-width="2.4" fill="none"/><path d="{head}" fill="{c}"/>'


def card(x, y, w, h, tone, head, rest=(), size=17, small=15):
    c, b = TONE[tone]
    lh = small * 1.45
    top = y + h / 2 - (size + lh * len(rest)) / 2 + size * .85
    return [box(x, y, w, h, b, c), t(x + w / 2, top, head, size, c, "bold", "middle")] + [
        t(x + w / 2, top + lh * (i + 1), s, small, INK, "normal", "middle") for i, s in enumerate(rest)]


def save(name, w, h, title, desc, body):
    flat = []
    for item in body:
        flat += item if isinstance(item, list) else [item]
    (out / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
        f'<rect width="{w}" height="{h:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(flat) + "\n</svg>\n", encoding="utf-8")


M = {b: v["model"] for b, v in S["budget"].items()}

# ---- 1. 네 칸
m = M["10"]
good_ok = N - FRAUD - m["blocked_good"]
T1 = "거래 1만 건을 네 칸으로 나누면"
D1 = (f"채점 자료의 거래 1만 건당 건수. 사기 {FRAUD * K:.1f}건 중 막은 사기 {m['caught'] * K:.1f}건, 놓친 사기 {m['missed'] * K:.1f}건. 정상 {(N - FRAUD) * K:,.1f}건 중 잘못 막은 정상 {m['blocked_good'] * K:.1f}건, 통과한 정상 {good_ok * K:,.1f}건. "
      f"모두 통과시켜도 정확도는 {S['pass_all']['accuracy'] * 100:.2f}%지만 막은 사기는 0건이다. 이 기준값의 정확도는 {m['accuracy'] * 100:.2f}%다.")
cells = [("ok", "막은 사기", m["caught"], "잘한 일"), ("no", "놓친 사기", m["missed"], "사기 피해"), ("mid", "잘못 막은 정상", m["blocked_good"], "고객 피해"), ("gray", "통과한 정상", good_ok, "잘한 일")]
b = [t(28, 42, T1, 22, INK, "bold"), t(28, 68, "정상을 10건까지만 막기로 하고 고른 기준값의 결과", 16, MUTED), t(330, 108, "막음", 17, INK, "bold", "middle"), t(700, 108, "통과", 17, INK, "bold", "middle"),
     t(28, 172, "사기", 18, RED, "bold"), t(28, 196, f"{FRAUD * K:.1f}건", 16, MUTED), t(28, 288, "정상", 18, GREEN, "bold"), t(28, 312, f"{(N - FRAUD) * K:,.1f}건", 16, MUTED)]
for i, (tone, h, v, q) in enumerate(cells):
    b += card(150 + (i % 2) * 370, 122 + (i // 2) * 116, 356, 104, tone, f"{v * K:,.1f}건", (h, q), 28, 16.5)
b += card(28, 366, 442, 66, "gray", f"모두 통과: 정확도 {S['pass_all']['accuracy'] * 100:.2f}%", ("막은 사기 0건",), 18, 16) + card(490, 366, 442, 66, "blue", f"이 기준값: 정확도 {m['accuracy'] * 100:.2f}%", (f"사기 {FRAUD}건 중 {m['caught']}건을 막음",), 18, 16)
save("fraudcost-cells.svg", 960, 454, T1, D1, b)
b = [t(16, 32, T1, 20, INK, "bold"), t(16, 56, "채점 자료의 1만 건당 건수", 15, MUTED), t(16, 88, f"사기 {FRAUD * K:.1f}건", 16, RED, "bold"), t(16, 214, f"정상 {(N - FRAUD) * K:,.1f}건", 16, GREEN, "bold")]
for i, (tone, h, v, q) in enumerate(cells):
    b += card(8 + (i % 2) * 176, 98 + (i // 2) * 126, 168, 92, tone, f"{v * K:,.1f}건", (h, q), 23, 15)
b += card(8, 336, 344, 60, "gray", f"모두 통과: 정확도 {S['pass_all']['accuracy'] * 100:.2f}%", ("막은 사기 0건",), 16.5) + card(8, 404, 344, 60, "blue", f"이 기준값: 정확도 {m['accuracy'] * 100:.2f}%", (f"사기 {FRAUD}건 중 {m['caught']}건을 막음",), 16.5)
save("fraudcost-cells-mobile.svg", 360, 480, T1, D1, b)

# ---- 2. 기준값을 낮추면
T2 = "사기는 조금 더, 정상은 훨씬 더 막힌다"
B2 = ["5", "10", "20", "50", "100"]
D2 = f"채점 자료의 사기 {FRAUD}건과 정상 {N - FRAUD:,}건. " + " ".join(f"한도 {k}건(기준값 {S_t:.4f}): 막은 사기 {M[k]['caught']}건, 1만 건당 잘못 막은 정상 {M[k]['blocked_good'] * K:.1f}건." for k in B2 for S_t in [json.loads((src / 'choices.json').read_text())["budget"][k]["model"]["t"]])
top = max(M[k]["blocked_good"] * K for k in B2)
b = [t(28, 42, T2, 22, INK, "bold"), t(28, 68, "아래로 갈수록 기준값을 낮춰 더 많이 의심한다", 16, MUTED), t(28, 104, "정상 한도", 16, MUTED), t(150, 104, f"막은 사기 (전체 {FRAUD}건)", 16, GREEN, "bold"), t(540, 104, "잘못 막은 정상 (1만 건당)", 16, RED, "bold")]
for i, k in enumerate(B2):
    y = 120 + i * 52
    b += [t(28, y + 25, f"{k}건", 19, INK, "bold"), box(150, y, 290, 36, TONE["ok"][1], rx=5), box(150, y, 290 * M[k]["recall"], 36, GREEN, rx=5), t(452, y + 25, f"{M[k]['caught']}건", 18, INK, "bold"),
          box(540, y, 310 * M[k]["blocked_good"] * K / top, 36, RED, rx=5), t(550 + 310 * M[k]["blocked_good"] * K / top, y + 25, f"{M[k]['blocked_good'] * K:.1f}건", 18, INK, "bold")]
b += [t(28, 408, f"한도 5건 → 100건: 사기 {M['100']['caught'] - M['5']['caught']}건을 더 막는 동안, 정상 {M['100']['blocked_good'] - M['5']['blocked_good']}건을 더 막았다 (채점 자료 {N:,}건에서)", 17, INK, "bold")]
save("fraudcost-dial.svg", 960, 430, T2, D2, b)
b = [t(16, 32, "기준값을 낮출수록", 20, INK, "bold"), t(16, 56, "아래로 갈수록 더 많이 의심한다", 15, MUTED)]
for i, k in enumerate(B2):
    y = 74 + i * 88
    b += [t(16, y + 16, f"정상 한도 {k}건", 16, INK, "bold"), box(16, y + 25, 200, 20, TONE["ok"][1], rx=4), box(16, y + 25, 200 * M[k]["recall"], 20, GREEN, rx=4), t(344, y + 41, f"막은 사기 {M[k]['caught']}건", 15, GREEN, "bold", "end"),
          box(16, y + 50, 200 * M[k]["blocked_good"] * K / top, 20, RED, rx=4), t(344, y + 66, f"막힌 정상 {M[k]['blocked_good'] * K:.1f}건", 15, RED, "bold", "end")]
b += [line(16, 512, 344, 512), t(16, 536, f"사기는 전체 {FRAUD}건 중, 정상은 1만 건당", 14.5, MUTED), t(16, 562, "한도 5건 → 100건 (채점 자료에서)", 15, INK, "bold"), t(16, 586, f"사기 {M['100']['caught'] - M['5']['caught']}건 더, 정상 {M['100']['blocked_good'] - M['5']['blocked_good']}건 더 막음", 16, INK, "bold")]
save("fraudcost-dial-mobile.svg", 360, 604, T2, D2, b)

# ---- 3. 경보 100개
T3 = "경보 100건 중 진짜 사기"
B3 = ["5", "20", "100"]
D3 = "점 100개가 그 한도의 경보 전체다. 점 하나는 경보의 1%다. " + " ".join(f"정상 한도 {k}건: 경보 {M[k]['caught'] + M[k]['blocked_good']}건 중 사기 {M[k]['caught']}건, {M[k]['precision'] * 100:.0f}%." for k in B3)


def dots(x, y, red, step, r):
    return [f'<circle cx="{x + step * (i % 10 + .5):.1f}" cy="{y + step * (i // 10 + .5):.1f}" r="{r}" fill="{RED if i < red else WHITE}" stroke="{RED if i < red else "#a9a79c"}" stroke-width="1.5"/>' for i in range(100)]


b = [t(28, 42, T3, 22, INK, "bold"), t(28, 68, "빨간 점은 진짜 사기, 흰 점은 정상인데 막힌 거래", 16, MUTED)]
for i, k in enumerate(B3):
    x = 28 + i * 312
    b += [box(x, 88, 280, 372, WHITE, RULE), t(x + 140, 118, f"정상 한도 {k}건", 17, MUTED, "bold", "middle")] + dots(x + 20, 134, round(M[k]["precision"] * 100), 24, 8.5) + [t(x + 140, 408, f"100건 중 {M[k]['precision'] * 100:.0f}건", 22, RED, "bold", "middle"), t(x + 140, 438, f"실제 경보 {M[k]['caught'] + M[k]['blocked_good']:,}건", 16, MUTED, "normal", "middle")]
save("fraudcost-alarms.svg", 960, 480, T3, D3, b)
b = [t(16, 32, T3, 20, INK, "bold"), t(16, 56, "빨간 점은 진짜 사기, 흰 점은 정상", 15, MUTED)]
for i, k in enumerate(B3):
    y = 72 + i * 184
    b += [box(8, y, 344, 176, WHITE, RULE)] + dots(16, y + 8, round(M[k]["precision"] * 100), 16, 5.8) + [t(266, y + 50, f"정상 한도 {k}건", 15.5, MUTED, "bold", "middle"), t(266, y + 88, f"100건 중 {M[k]['precision'] * 100:.0f}건", 19, RED, "bold", "middle"), t(266, y + 118, f"실제 경보 {M[k]['caught'] + M[k]['blocked_good']:,}건", 15, INK, "normal", "middle"), t(266, y + 140, f"그중 사기 {M[k]['caught']}건", 15, INK, "normal", "middle")]
save("fraudcost-alarms-mobile.svg", 360, 636, T3, D3, b)

# ---- 4. 시간 순서와 무작위
T4 = "섞어 나누면 성적이 높게 나온다"
rand = [r for r in R if r["kind"] == "random" and r["dedup"]]
avg = lambda key: statistics.mean(r["budget"]["10"][key] for r in rand)
tm, rd, late = M["10"]["recall"], avg("recall"), avg("late_recall")
lo, hi = min(r["budget"]["10"]["recall"] for r in rand), max(r["budget"]["10"]["recall"] for r in rand)
rows = S["rows"]
D4 = (f"시간 순서로 나누면 0~24시간 학습(사기 {rows['train'][1]}건), 24~36시간 기준값 고르기({rows['pick'][1]}건), 36~48시간 채점({rows['final'][1]}건)이다. 막은 사기의 비율은 시간 순서 {tm * 100:.1f}%, 무작위 20번 평균 {rd * 100:.1f}%({lo * 100:.1f}~{hi * 100:.1f}%). "
      f"무작위로 나눈 뒤 36시간 이후의 거래만 채점하면 평균 {late * 100:.1f}%다. 정상 한도 10건.")
BARS = [("시간 순서로 나눔", "뒤 12시간으로 채점", tm, GREEN), ("무작위로 섞어 나눔", "20번 평균", rd, GOLD), ("무작위, 같은 시간대만", "36시간 뒤 거래만 채점", late, BLUE)]


def timeline(x, y, w, h, s):
    segs = [("학습", 24, rows["train"][1], "blue"), ("고르기", 12, rows["pick"][1], "mid"), ("채점", 12, rows["final"][1], "ok")]
    o = []
    for label, hours, n, tone in segs:
        ww = w * hours / 48
        o += [box(x, y, ww - 4, h, TONE[tone][1], TONE[tone][0]), t(x + ww / 2 - 2, y + h / 2 - 2, label, s + 1, TONE[tone][0], "bold", "middle"), t(x + ww / 2 - 2, y + h / 2 + s + 4, f"사기 {n}건", s - .5, INK, "normal", "middle")]
        x += ww
    return o


def mixed(x, y, w, h):
    order = [0, 2, 0, 1, 0, 0, 2, 1, 0, 2, 0, 0, 1, 2, 0, 0, 2, 0, 1, 0, 2, 0, 1, 0]
    tones = ("blue", "mid", "ok")
    return [box(x + i * w / 24, y, w / 24 - 2, h, TONE[tones[k]][1], TONE[tones[k]][0], 1.6, 3) for i, k in enumerate(order)]


b = [t(28, 42, T4, 22, INK, "bold"), t(28, 68, "막은 사기의 비율. 정상 한도는 모두 1만 건 중 10건", 16, MUTED), t(28, 104, "시간 순서", 17, GREEN, "bold")] + timeline(160, 84, 772, 62, 16) + [t(160, 166, "0시간", 15, MUTED), t(546, 166, "24시간", 15, MUTED, "normal", "middle"), t(739, 166, "36시간", 15, MUTED, "normal", "middle"), t(932, 166, "48시간", 15, MUTED, "normal", "end"), t(28, 206, "무작위", 17, GOLD, "bold")] + mixed(160, 184, 772, 36)
for i, (h, q, v, c) in enumerate(BARS):
    y = 246 + i * 60
    b += [t(28, y + 19, h, 17, c, "bold"), t(28, y + 41, q, 15.5, MUTED), box(260, y, 560, 42, "#eceae3", rx=5), box(260, y, 560 * v, 42, c, rx=5), t(834, y + 29, f"{v * 100:.1f}%", 21, INK, "bold")]
save("fraudcost-split.svg", 960, 440, T4, D4, b)
b = [t(16, 32, T4, 20, INK, "bold"), t(16, 56, "막은 사기의 비율(정상 한도 10건)", 15, MUTED), t(16, 86, "시간 순서", 16, GREEN, "bold")] + timeline(12, 96, 340, 62, 14.5) + [t(16, 186, "무작위", 16, GOLD, "bold")] + mixed(12, 196, 338, 30)
for i, (h, q, v, c) in enumerate(BARS):
    y = 246 + i * 82
    b += [t(16, y + 16, h, 16, c, "bold"), t(344, y + 16, f"{v * 100:.1f}%", 18, INK, "bold", "end"), box(16, y + 25, 328, 20, "#eceae3", rx=4), box(16, y + 25, 328 * v, 20, c, rx=4), t(16, y + 64, q, 14.5, MUTED)]
save("fraudcost-split-mobile.svg", 360, 498, T4, D4, b)

# ---- 5. 손해의 비율
T5 = "놓친 손해가 클수록 기준값은 내려간다"
B5 = ["1", "10", "100", "1000"]
C5 = {k: S["cost"][k] for k in B5}
sig = lambda v: f"{v:.2f}" if v >= .1 else f"{v:.4f}"
D5 = "사기 하나를 놓친 손해가 정상 하나를 막은 손해의 몇 배인지에 따라 고른 기준값. 배수는 가정이다. " + " ".join(f"{k}배: 기준값 {sig(v['t'])}, 1만 건당 놓친 사기 {v['cell']['missed'] * K:.1f}건, 잘못 막은 정상 {v['cell']['blocked_good'] * K:.1f}건." for k, v in C5.items())
b = [t(28, 42, T5, 22, INK, "bold"), t(28, 68, "사기 하나를 놓친 손해 = 정상 하나를 막은 손해 × ? (배수는 가정)", 16, MUTED), t(120, 108, "배수", 16, MUTED, "normal", "middle"), t(350, 108, "고른 기준값", 16, MUTED, "normal", "middle"), t(590, 108, "놓친 사기", 16, RED, "bold", "middle"), t(810, 108, "잘못 막은 정상", 16, GOLD, "bold", "middle")]
for i, (k, v) in enumerate(C5.items()):
    y = 122 + i * 66
    b += [box(28, y, 904, 56, WHITE, RULE), t(120, y + 36, f"{int(k):,}배", 21, INK, "bold", "middle"), arrow(190, y + 28, 260, y + 28), t(350, y + 36, sig(v["t"]), 21, BLUE, "bold", "middle"), t(590, y + 36, f"{v['cell']['missed'] * K:.1f}건", 21, RED, "bold", "middle"), t(810, y + 36, f"{v['cell']['blocked_good'] * K:.1f}건", 21, GOLD, "bold", "middle")]
b.append(t(28, 412, "건수는 채점 자료의 거래 1만 건당", 15.5, MUTED))
save("fraudcost-money.svg", 960, 432, T5, D5, b)
b = [t(16, 32, "놓친 손해가 클수록", 20, INK, "bold"), t(16, 56, "사기 하나의 손해가 정상 하나의 몇 배?", 15, MUTED)]
for i, (k, v) in enumerate(C5.items()):
    y = 72 + i * 104
    b += [box(8, y, 344, 94, WHITE, RULE), t(24, y + 32, f"{int(k):,}배", 20, INK, "bold"), t(336, y + 32, f"기준값 {sig(v['t'])}", 17, BLUE, "bold", "end"), t(24, y + 58, f"놓친 사기 {v['cell']['missed'] * K:.1f}건", 16, RED, "bold"), t(24, y + 81, f"잘못 막은 정상 {v['cell']['blocked_good'] * K:.1f}건", 16, GOLD, "bold")]
b += [t(16, 506, "배수는 가정, 건수는 1만 건당", 14.5, MUTED)]
save("fraudcost-money-mobile.svg", 360, 522, T5, D5, b)

# ---- 6. 세 갈래
T6 = "애매한 거래만 사람에게"
v = S["review"]["20"]
total = v["reject"]["caught"] + v["queue_fraud"]
D6 = (f"채점 자료의 거래 {N:,}건. 점수가 {v['hi']:.3f} 이상이면 거절: 사기 {v['reject']['caught']}건, 정상 {v['reject']['blocked_good']}건. {v['lo']:.3f} 이상이면 사람이 확인: {v['queue']}건(1만 건당 {v['queue_per10k']:.1f}건), 그중 사기 {v['queue_fraud']}건, 정상 {v['queue_good']}건. 나머지는 통과: 사기 {v['passed_fraud']}건 포함. "
      f"같은 거래를 모두 자동으로 거절하면 정상 {v['single_low']['blocked_good']}건을 막는다. 사람이 모두 맞히면 0건, 90%만 맞히면 약 {v['human']['0.9']['blocked_good']:.0f}건이다. 사람의 정답률은 가정이다.")
passed = N - v["queue"] - v["reject"]["caught"] - v["reject"]["blocked_good"]
L6 = [("ok", "통과", f"{passed:,}건", f"놓친 사기 {v['passed_fraud']}건"), ("mid", "사람이 확인", f"{v['queue']}건", f"사기 {v['queue_fraud']}건, 정상 {v['queue_good']}건"), ("no", "자동 거절", f"{v['reject']['caught'] + v['reject']['blocked_good']}건", f"사기 {v['reject']['caught']}건, 정상 {v['reject']['blocked_good']}건")]
H6 = [("모두 자동 거절", v["single_low"]["caught"], v["single_low"]["blocked_good"]), ("사람이 90% 맞힘", v["human"]["0.9"]["caught"], v["human"]["0.9"]["blocked_good"]), ("사람이 다 맞힘", v["human"]["1.0"]["caught"], v["human"]["1.0"]["blocked_good"])]
b = [t(28, 42, T6, 22, INK, "bold"), t(28, 68, f"채점 자료 {N:,}건을 점수로 세 갈래로 나눴을 때", 16, MUTED)]
for i, (tone, h, q, r) in enumerate(L6):
    b += card(28 + i * 308, 88, 288, 110, tone, h, (q, r), 20, 17)
b += [arrow(28, 222, 932, 222), t(28, 246, "점수 낮음", 15.5, MUTED), t(326, 246, f"{v['lo']:.3f}", 16, INK, "bold", "middle"), t(634, 246, f"{v['hi']:.3f}", 16, INK, "bold", "middle"), t(932, 246, "점수 높음", 15.5, MUTED, "normal", "end"), line(28, 266, 932, 266), t(28, 298, "확인할 거래를 누가 판단하나", 17, INK, "bold"), t(560, 298, "막은 사기", 16, GREEN, "bold", "middle"), t(780, 298, "잘못 막은 정상", 16, RED, "bold", "middle")]
for i, (h, c, g) in enumerate(H6):
    y = 332 + i * 34
    b += [t(28, y, h + (" (가정)" if i else ""), 17), t(560, y, f"{c:.0f}건", 18, INK, "bold", "middle"), t(780, y, f"{g:.0f}건", 18, INK, "bold", "middle")]
save("fraudcost-lanes.svg", 960, 424, T6, D6, b)
b = [t(16, 32, T6, 20, INK, "bold"), t(16, 56, f"채점 자료 {N:,}건을 나눈 결과", 15, MUTED)]
for i, (tone, h, q, r) in enumerate(reversed(L6)):
    b += card(8, 72 + i * 106, 344, 80, tone, f"{h} {q}", (r,), 18, 15.5)
    if i < 2:
        b.append(t(180, 171 + i * 106, f"↑ 점수 {(v['hi'], v['lo'])[i]:.3f} 이상", 15, INK, "bold", "middle"))
b += [t(16, 398, "확인할 거래를 누가 판단하나", 16, INK, "bold"), t(222, 424, "막은 사기", 14.5, GREEN, "bold", "middle"), t(308, 424, "막힌 정상", 14.5, RED, "bold", "middle")]
for i, (h, c, g) in enumerate(H6):
    y = 452 + i * 30
    b += [t(16, y, h + ("*" if i else ""), 15.5), t(222, y, f"{c:.0f}건", 16.5, INK, "bold", "middle"), t(308, y, f"{g:.0f}건", 16.5, INK, "bold", "middle")]
b.append(t(16, 544, "* 사람의 정답률은 가정", 14.5, MUTED))
save("fraudcost-lanes-mobile.svg", 360, 560, T6, D6, b)
