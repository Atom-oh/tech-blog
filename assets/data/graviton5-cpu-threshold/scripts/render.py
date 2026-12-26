#!/usr/bin/env python3
"""Draw the article's six figures, each for desktop (960) and mobile (360). Every measured number comes from summary.json.
Usage: render.py <summary.json> <assets_dir>"""
import json, statistics as st, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL, GRID = "#262724", "#5f615a", "#faf9f6", "#f1efe9", "#deded6"
ARM, ARMB, X86, X86B, MID, MIDB = "#2f5f51", "#dcebe4", "#a03c1c", "#f6e7de", "#7a5a00", "#f7edcf"
NAME = {"m7g.xlarge": "m7g (Graviton3)", "m8g.xlarge": "m8g (Graviton4)", "m9g.xlarge": "m9g (Graviton5)", "m7i.xlarge": "m7i (Intel)", "m7i.2xlarge ht-off": "m7i, 스레드 1개"}
med = st.median


def t(x, y, s, size=15, color=INK, weight="normal", anchor="start"): return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'
def box(x, y, w, h, fill, stroke="none", rx=10, sw=2, dash=False): return f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(w, 0):.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{" stroke-dasharray=" + chr(34) + "6 5" + chr(34) if dash else ""}/>'
def line(x1, y1, x2, y2, c=GRID, w=1.5, dash=""): return f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{c}" stroke-width="{w}" fill="none"{f" stroke-dasharray={chr(34)}{dash}{chr(34)}" if dash else ""}/>'
def arrow(x1, y1, x2, y2, c=MUTED):
    if y1 == y2: d = 1 if x2 > x1 else -1; return line(x1, y1, x2 - 8 * d, y2, c, 2.4) + f'<path d="M{x2:.1f} {y2:.1f}l{-10 * d} -6v12z" fill="{c}"/>'
    d = 1 if y2 > y1 else -1; return line(x1, y1, x2, y2 - 8 * d, c, 2.4) + f'<path d="M{x2:.1f} {y2:.1f}l-6 {-10 * d}h12z" fill="{c}"/>'
def save(name, W, H, title, desc, body):
    (out / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc><rect width="{W}" height="{H:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8")
def person(x, y, c=MUTED, s=1): return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{5 * s:.1f}" fill="{c}"/><path d="M{x - 7 * s:.1f} {y + 18 * s:.1f}a{7 * s:.1f} {10 * s:.1f} 0 0 1 {14 * s:.1f} 0z" fill="{c}"/>'
def eok(v): return f"{v / 100:.2f}억"
def num(v): return f"{v:,.0f}"


# ---- 1. the shop: when to open another till
T1 = "새 계산대를 언제 열까"; D1 = "계산대 10개인 가게. 왼쪽 가게는 5개가 찼을 때 새 계산대를 부른다. 줄은 없지만 절반이 논다. 오른쪽 가게는 9개가 찼을 때 부른다. 노는 계산대는 적지만 새 계산대가 열리기 전에 손님이 더 오면 줄이 선다. 정할 것은 두 가지다. 몇 개까지 차도 줄이 길어지지 않는가, 새 계산대가 열릴 때까지 손님이 얼마나 더 오는가."
def shop(x, y, w, full, queue, title, notes, c, cb, size=17):
    b = [box(x, y, w, 250, PANEL), t(x + 18, y + 32, title, size, c, "bold")]; g = (w - 36) / 10
    for i in range(10):
        on = i < full; b += [box(x + 18 + g * i + 2, y + 52, g - 4, 40, cb if on else "#fff", c if on else GRID, 5, 1.6)] + ([person(x + 18 + g * (i + .5), y + 63, c, .95)] if on else [])
    for i in range(queue): b.append(person(x + 34 + i * 24, y + 118, X86, 1))
    if not queue: b.append(t(x + 18, y + 132, "기다리는 사람 없음", size - 2, MUTED))
    return b + [t(x + 18, y + 176 + 27 * i, n, size - 1.5, INK) for i, n in enumerate(notes)]
A = ("절반 찼을 때 부르는 가게", ["줄은 없다", "계산대 절반이 늘 놀고 있다"]); B = ("거의 다 찼을 때 부르는 가게", ["노는 계산대가 적다", "새 계산대가 늦으면 줄이 선다"])
b = [t(28, 42, T1, 22, INK, "bold"), t(28, 68, "계산대는 서버의 CPU, 새 계산대는 새 서버", 16, MUTED)] + shop(28, 88, 440, 5, 0, *A, ARM, ARMB) + shop(492, 88, 440, 9, 6, *B, X86, X86B)
b += [box(28, 356, 904, 86, MIDB, MID), t(48, 388, "재야 할 것 1", 16, MID, "bold"), t(160, 388, "계산대가 몇 개까지 차도 줄이 길어지지 않나", 17), t(48, 422, "재야 할 것 2", 16, MID, "bold"), t(160, 422, "새 계산대가 열릴 때까지 손님이 얼마나 더 오나", 17)]
save("graviton-shop.svg", 960, 462, T1, D1, b)
b = [t(16, 32, T1, 20, INK, "bold"), t(16, 56, "계산대는 CPU, 새 계산대는 새 서버", 15, MUTED)] + shop(8, 70, 344, 5, 0, *A, ARM, ARMB) + shop(8, 330, 344, 9, 6, *B, X86, X86B)
b += [box(8, 590, 344, 140, MIDB, MID), t(22, 618, "재야 할 것", 16.5, MID, "bold"), t(22, 646, "1. 몇 개까지 차도 줄이 안 길어지나", 16), t(22, 676, "2. 새 계산대가 열릴 때까지", 16), t(42, 702, "손님이 얼마나 더 오나", 16)]
save("graviton-shop-mobile.svg", 360, 744, T1, D1, b)

# ---- 2. one core for two vCPUs
smt = lambda k, ty: med([x[k] for x in S["smt"][ty]])
same, two, two9 = smt("same_core", "m7i.xlarge"), smt("two_cores", "m7i.xlarge"), smt("two_cores", "m9g.xlarge")
share = lambda ty, w="web": 100 * S["share_at_cpu"][w][ty]["50"]["median"]
s7, s9, d7, d9 = share("m7i.xlarge"), share("m9g.xlarge"), share("m7i.xlarge", "db"), share("m9g.xlarge", "db")
T2 = "vCPU 4개, 코어는 2개와 4개"; D2 = f"m7i.xlarge는 물리 코어 2개에 vCPU가 두 개씩 붙는다. m9g.xlarge는 코어 4개에 vCPU가 하나씩이다. vCPU 하나의 일을 1이라 하면 m7i에서 같은 코어의 vCPU 둘은 {same:.2f}, 다른 코어의 둘은 {two:.2f}. m9g의 둘은 {two9:.2f}. CPU 50%일 때 이미 쓰고 있는 최대 처리량의 비율은 웹에서 m7i {s7:.0f}%, m9g {s9:.0f}%, PostgreSQL에서 m7i {d7:.0f}%, m9g {d9:.0f}%."
def chip(x, y, w, cores, per, c, cb):
    b = []; g = w / cores
    for i in range(cores):
        b += [box(x + g * i + 5, y, g - 10, 112, "#fff", c, 10, 2.2), t(x + g * (i + .5), y + 24, f"코어 {i + 1}", 15, MUTED, "bold", "middle")]; k = (g - 26) / per
        for j in range(per): b += [box(x + g * i + 13 + k * j + 2, y + 36, k - 4, 62, cb, c, 6, 1.4), t(x + g * i + 13 + k * (j + .5), y + 73, "vCPU", 15 if k > 52 else 13.5, c, "bold", "middle")]
    return b
def bars2(x, y, w, rows, mx, lw):
    b = []
    for i, (n, v, lab, c) in enumerate(rows): b += [t(x, y + 21 + i * 38, n, 15.5), box(x + lw, y + 4 + i * 38, (w - lw - 62) * v / mx, 24, c, rx=4), t(x + lw + (w - lw - 62) * v / mx + 8, y + 22 + i * 38, lab, 16, c, "bold")]
    return b
def side(x, y, w, ty, lw):
    a = ty == "m9g.xlarge"; c, cb = (ARM, ARMB) if a else (X86, X86B); rows = [("vCPU 하나", 1, "1.0", c)] + ([] if a else [("같은 코어의 둘", same, f"{same:.1f}", c)]) + [("다른 코어의 둘", two9 if a else two, f"{two9 if a else two:.1f}", c)]
    b = [box(x, y, w, 390, PANEL), t(x + 16, y + 32, "m9g.xlarge: 코어 4개" if a else "m7i.xlarge: 코어 2개", 18, c, "bold")] + chip(x + 10, y + 48, w - 20, 4 if a else 2, 1 if a else 2, c, cb) + [t(x + 16, y + 194, "함께 한 일의 양", 15.5, MUTED, "bold")] + bars2(x + 16, y + 204, w - 32, rows, 2.1, lw)
    v, q = (s9, d9) if a else (s7, d7); return b + [line(x + 16, y + 324, x + w - 16, y + 324), t(x + 16, y + 348, "CPU 50%일 때 이미 쓴 힘(최대 처리량 대비)", 15, MUTED), t(x + 16, y + 376, f"웹 {v:.0f}%", 19, c, "bold"), t(x + w - 16, y + 376, f"PostgreSQL {q:.0f}%", 19, c, "bold", "end")]
b = [t(28, 42, T2, 22, INK, "bold"), t(28, 68, "같은 웹 작업을 vCPU에 고정해 잰 값", 16, MUTED)] + side(28, 86, 440, "m7i.xlarge", 116) + side(492, 86, 440, "m9g.xlarge", 116)
save("graviton-cores.svg", 960, 496, T2, D2, b)
b = [t(16, 32, T2, 19.5, INK, "bold"), t(16, 56, "같은 웹 작업을 vCPU에 고정해 잰 값", 15, MUTED)] + side(8, 70, 344, "m7i.xlarge", 112) + side(8, 470, 344, "m9g.xlarge", 112)
save("graviton-cores-mobile.svg", 360, 872, T2, D2, b)

# ---- 3. closed loop and open loop
O = [o for o in S["overload"] if o["type"] == "m9g.xlarge"]; ov = {k: med([o[k] for o in O]) for k in ("closed_rps", "closed_p50", "closed_p99", "open_offered", "open_p50", "open_p99")}
sec = lambda ms: f"{ms / 1000:.1f}초" if ms >= 1000 else f"{ms:.0f}ms" if ms >= 20 else f"{ms:.1f}ms"
T3 = "부하를 보내는 두 가지 방식"; D3 = f"답을 받아야 다음을 보내는 방식은 서버가 느려지면 요청도 줄어든다. 정한 시각에 보내는 방식은 서버가 느려져도 계속 보내므로 밀린 시간이 지연에 드러난다. 한계에 이른 m9g에서 앞의 방식은 p99 {sec(ov['closed_p99'])}, 한계보다 10% 많이 보낸 뒤의 방식은 p99 {sec(ov['open_p99'])}."
def lane(x, y, w, opened):
    c, cb = (ARM, ARMB) if opened else (X86, X86B); b = [box(x, y, w, 236, PANEL), t(x + 16, y + 30, "정한 시각에 보내기 (open loop)" if opened else "답을 받아야 보내기 (closed loop)", 17, c, "bold")]
    x0, u, ys = x + 16, (w - 32) / 12, y + 86; b += [t(x0, y + 60, "보냄", 14.5, MUTED)]; sends = range(0, 10, 2) if opened else (0, 2, 7); durs = {0: 1.8, 2: 4.8, 4: 7, 6: 6, 8: 4} if opened else {0: 1.8, 2: 4.8, 7: 4.8}
    for i, s in enumerate(sends): yy = ys + i * 19; b += [f'<circle cx="{x0 + s * u + 5:.1f}" cy="{y + 74}" r="4.5" fill="{c}"/>', box(x0 + s * u, yy, durs[s] * u, 13, cb, c, 3, 1.3)]
    if not opened: b += [box(x0 + 4 * u - 2, y + 64, 2.8 * u, 18, "#fff", X86, 5, 1.3, True), t(x0 + 5.4 * u, y + 78, "안 보냄", 13.5, X86, "bold", "middle")]
    return b + [t(x + 16, y + 204, "서버가 느려져도 계속 온다" if opened else "서버가 느려지면 손님도 줄어든다", 15.5), t(x + 16, y + 226, "실제 사용자에 가깝다" if opened else "느린 순간이 기록에서 빠진다", 15.5)]
def res3(x, y, w, opened):
    c, cb = (ARM, ARMB) if opened else (X86, X86B); v = ov["open_p99"] if opened else ov["closed_p99"]
    return [box(x, y, w, 78, cb, c), t(x + 16, y + 31, f"초당 {num(ov['open_offered'] if opened else ov['closed_rps'])}개", 16), t(x + 16, y + 57, "한계보다 10% 많이" if opened else "연결 64개, 한계", 15, MUTED), t(x + w - 16, y + 48, f"p99 {sec(v)}", 23, c, "bold", "end")]
b = [t(28, 42, T3, 22, INK, "bold"), t(28, 68, "막대의 길이가 답을 기다린 시간", 16, MUTED)] + lane(28, 86, 440, False) + lane(492, 86, 440, True) + res3(28, 336, 440, False) + res3(492, 336, 440, True)
save("graviton-openloop.svg", 960, 434, T3, D3, b)
b = [t(16, 32, T3, 19.5, INK, "bold"), t(16, 56, "막대의 길이가 답을 기다린 시간", 15, MUTED)] + lane(8, 70, 344, False) + res3(8, 314, 344, False) + lane(8, 412, 344, True) + res3(8, 656, 344, True)
save("graviton-openloop-mobile.svg", 360, 748, T3, D3, b)

# ---- 4. generations
T4 = "같은 크기, 세대별 처리량"; GEN = ["m7g.xlarge", "m8g.xlarge", "m9g.xlarge", "m7i.xlarge"]; TP = S["throughput"]
D4 = " ".join(f"{n}: " + ", ".join(f"{NAME[g]} 초당 {num(TP[w][g]['median'])}개(최소 {num(TP[w][g]['min'])}, 최대 {num(TP[w][g]['max'])}), 1달러에 {eok(TP[w][g]['per_dollar_million']['median'])} 개" for g in GEN) + "." for w, n in (("web", "웹"), ("db", "PostgreSQL 읽기")))
def gen(x, y, w, work, title, lw):
    b = [box(x, y, w, 334, PANEL), t(x + 16, y + 31, title, 18, INK, "bold")]; full = w - 32
    for k, (h, get, f) in enumerate((("초당 처리량", lambda g: TP[work][g], lambda v: num(v)), ("1달러에 처리한 양", lambda g: TP[work][g]["per_dollar_million"], eok))):
        yy = y + 58 + k * 140; mx = max(get(g)["max"] for g in GEN); b.append(t(x + 16, yy, h, 15, MUTED, "bold")); bw = full - lw - 74
        for i, g in enumerate(GEN):
            r = get(g); c = {"m9g.xlarge": ARM, "m7i.xlarge": X86}.get(g, "#8fb3a6"); yb = yy + 9 + i * 27; ex = x + 16 + lw
            b += [t(x + 16, yb + 16, NAME[g].split(" ")[0], 15.5, INK, "bold" if g == "m9g.xlarge" else "normal"), box(ex, yb + 2, bw * r["median"] / mx, 18, c, rx=3), line(ex + bw * r["min"] / mx, yb + 11, ex + bw * r["max"] / mx, yb + 11, INK, 2), t(x + w - 14, yb + 17, f(r["median"]), 15.5, INK, "bold", "end")]
    return b
b = [t(28, 42, T4, 22, INK, "bold"), t(28, 68, "xlarge(vCPU 4개), 종류마다 새 서버 5대. 막대는 중앙값, 검은 선은 최소~최대", 16, MUTED)] + gen(28, 86, 440, "web", "웹", 52) + gen(492, 86, 440, "db", "PostgreSQL 읽기", 52)
save("graviton-generations.svg", 960, 440, T4, D4, b)
b = [t(16, 32, T4, 20, INK, "bold"), t(16, 56, "막대는 5대의 중앙값, 검은 선은 최소~최대", 15, MUTED)] + gen(8, 70, 344, "web", "웹", 48) + gen(8, 414, 344, "db", "PostgreSQL 읽기", 48)
save("graviton-generations-mobile.svg", 360, 760, T4, D4, b)

# ---- 5. latency against CPU
T5 = "CPU 사용률과 p99 지연"; KEYS = ["50", "60", "70", "80", "85", "90", "95"]
D5 = " ".join(f"{n}, {NAME[g]}: " + ", ".join(f"CPU {S['curve'][w][g][k]['cpu']['median']:.0f}%에서 {S['curve'][w][g][k]['p99']['median']:.1f}ms" for k in KEYS) + "." for w, n in (("web", "웹"), ("db", "PostgreSQL 읽기")) for g in ("m7i.xlarge", "m9g.xlarge"))
def curve(x, y, w, h, work, title, top, step):
    b = [box(x, y, w, h, PANEL), t(x + 16, y + 30, title, 18, INK, "bold")]; X0, X1, Y0, Y1 = x + 48, x + w - 20, y + h - 46, y + 74
    px = lambda c: X0 + (X1 - X0) * (c - 45) / 55; py = lambda v: Y0 - (Y0 - Y1) * min(v, top) / top
    b += [t(x + 16, y + 56, "p99(ms)", 14.5, MUTED)] + [line(X0, py(v), X1, py(v)) + t(X0 - 8, py(v) + 5, f"{v:g}", 14.5, MUTED, "normal", "end") for v in [step * i for i in range(int(top / step) + 1)]]
    b += [t(px(c), Y0 + 22, f"{c}%", 14.5, MUTED, "normal", "middle") for c in (50, 60, 70, 85, 95)] + [line(px(85), Y0, px(85), Y1 - 4, MID, 1.6, "5 4")]
    for g, c, cb in (("m7i.xlarge", X86, X86B), ("m9g.xlarge", ARM, ARMB)):
        C = S["curve"][work][g]; ks = [k for k in KEYS if k in C]; up = [(px(C[k]["cpu"]["median"]), py(C[k]["p99"]["max"])) for k in ks]; dn = [(px(C[k]["cpu"]["median"]), py(C[k]["p99"]["min"])) for k in ks][::-1]
        b.append(f'<path d="M{"L".join(f"{a:.1f} {q:.1f}" for a, q in up + dn)}z" fill="{c}" opacity=".16"/>')
        pts = [(px(C[k]["cpu"]["median"]), py(C[k]["p99"]["median"]), C[k]["p99"]["median"]) for k in ks]; b.append(f'<path d="M{"L".join(f"{a:.1f} {q:.1f}" for a, q, _ in pts)}" fill="none" stroke="{c}" stroke-width="2.8" stroke-linejoin="round"/>')
        b += [f'<circle cx="{a:.1f}" cy="{q:.1f}" r="4" fill="{c}"/>' if v <= top else t(X1, Y1 - 8, f"{NAME[g].split(' ')[0]} 95%: {v:.0f}ms ↑", 14.5, c, "bold", "end") for a, q, v in pts]
    return b + [box(x + w - 208, y + 14, 14, 14, X86, rx=3), t(x + w - 189, y + 27, "m7i", 15.5, X86, "bold"), box(x + w - 140, y + 14, 14, 14, ARM, rx=3), t(x + w - 121, y + 27, "m9g", 15.5, ARM, "bold")]
topw = lambda w: max(S["curve"][w][g][k]["p99"]["median"] for g in ("m7i.xlarge", "m9g.xlarge") for k in ("50", "60", "70", "80", "85", "90"))
WT = 10 * (int(topw("web") * 1.25 / 10) + 1); DT = 2 * (int(min(topw("db"), 12) * 1.25 / 2) + 1)
b = [t(28, 42, T5, 22, INK, "bold"), t(28, 68, "선은 중앙값, 옅은 띠는 최소~최대. 서버는 웹 3대씩, PostgreSQL 2~5대씩", 16, MUTED)] + curve(28, 86, 440, 340, "web", "웹", WT, WT / 5) + curve(492, 86, 440, 340, "db", "PostgreSQL", DT, DT / 4 if DT % 4 == 0 else 2)
save("graviton-latency.svg", 960, 444, T5, D5, b)
b = [t(16, 32, T5, 20, INK, "bold"), t(16, 56, "선은 중앙값, 띠는 최소~최대", 15, MUTED)] + curve(8, 70, 344, 320, "web", "웹", WT, WT / 5) + curve(8, 400, 344, 320, "db", "PostgreSQL", DT, DT / 4 if DT % 4 == 0 else 2)
save("graviton-latency-mobile.svg", 360, 732, T5, D5, b)

# ---- 6. waiting for the new server
T6 = "새 서버가 답하기까지"; SO = {m: {k: med([r[k] for r in S["scale_out"] if r["metric"] == n]) for k in ("alarm_s", "launch_s", "answer_s")} for m, n in (("1분 지표", "ASGAverageCPUUtilization"), ("10초 지표", "ASGAverageCPUUtilizationHighResolution"))}
RAMP = [r for r in S["ramp"] if r["type"] == "m9g.xlarge"]; clock = lambda s: f"{round(s) // 60}분 {round(s) % 60}초" if round(s) >= 60 else f"{round(s)}초"
def rp(f): v = [r for r in RAMP if r["from"] == f]; return med([r["base_p99"] for r in v]), med([r["last_minute_p99"] for r in v])
D6 = " ".join(f"{m}: 부하 시작 {clock(v['alarm_s'])} 뒤 경보, {clock(v['answer_s'])} 뒤 새 서버의 첫 응답." for m, v in SO.items()) + " 요청이 분당 5%씩 5분 동안 늘 때 m9g의 p99: " + ", ".join(f"CPU {f}%에서 시작하면 {sec(rp(f)[0])}에서 마지막 1분 최대 {sec(rp(f)[1])}" for f in (50, 70, 85)) + "."
def wait(x, y, w):
    b = []; mx = max(v["answer_s"] for v in SO.values())
    for i, (m, v) in enumerate(SO.items()):
        yy = y + i * 88; k = w / mx; b += [t(x, yy + 16, m, 16.5, INK, "bold"), t(x + w, yy + 16, clock(v["answer_s"]), 18, X86 if i == 0 else ARM, "bold", "end"), box(x, yy + 26, v["alarm_s"] * k, 26, MIDB, MID, 5, 1.6), box(x + v["alarm_s"] * k, yy + 26, max(5, (v["answer_s"] - v["alarm_s"]) * k), 26, ARM, rx=3), t(x, yy + 70, f"알아채기 {clock(v['alarm_s'])}, 켜기 {clock(round(v['answer_s']) - round(v['alarm_s']))}", 15, MUTED)]
    return b
def grow(x, y, w):
    b = [t(x, y + 16, "그동안 요청이 분당 5%씩 늘면 (m9g)", 16.5, INK, "bold")]
    for i, f in enumerate((50, 70, 85)):
        yy = y + 32 + i * 46; a, z = rp(f); bad = z > 2 * a; b += [box(x, yy, w, 40, X86B if bad else ARMB, X86 if bad else ARM, 7, 1.6), t(x + 12, yy + 26, f"CPU {f}%에서 시작", 15.5), t(x + w - 12, yy + 26, f"p99 {sec(a)} → {sec(z)}", 16, X86 if bad else ARM, "bold", "end")]
    return b
b = [t(28, 42, T6, 22, INK, "bold"), t(28, 68, "가벼운 웹 서버를 Auto Scaling으로 늘린 시간. 각 3회의 중앙값", 16, MUTED), box(28, 86, 440, 212, PANEL), box(492, 86, 440, 212, PANEL)] + wait(48, 104, 400) + grow(512, 100, 400)
save("graviton-wait.svg", 960, 316, T6, D6, b)
b = [t(16, 32, T6, 20, INK, "bold"), t(16, 56, "가벼운 웹 서버. 각 3회의 중앙값", 15, MUTED), box(8, 70, 344, 200, PANEL), box(8, 280, 344, 206, PANEL)] + wait(22, 84, 316) + grow(22, 292, 316)
save("graviton-wait-mobile.svg", 360, 498, T6, D6, b)
for f in ("shop", "cores", "openloop", "generations", "latency", "wait"): print(f, {"shop": D1, "cores": D2, "openloop": D3, "generations": D4, "latency": D5, "wait": D6}[f])
