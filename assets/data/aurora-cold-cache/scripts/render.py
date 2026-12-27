#!/usr/bin/env python3
"""본문 그림을 데스크톱(960)과 모바일(360)로 그린다. 숫자는 summary.json과 series/에서 읽는다.
사용법: render.py <measured 폴더> <assets 폴더>      본문에 붙일 <figure> 코드를 출력한다"""
import csv, json, math, statistics as st, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

SRC, out = Path(sys.argv[1]), Path(sys.argv[2])
S = json.loads((SRC / "summary.json").read_text()); C = S["conditions"]
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL, LINE = "#262724", "#5f615a", "#faf9f6", "#f1efe9", "#cfcdc4"
OK, NO, MID, GRAY = ("#2f5f51", "#dcebe4"), ("#a03c1c", "#f6e7de"), ("#7a5a00", "#f7edcf"), (MUTED, "#eceae3")
alts = {}


def t(x, y, s, size=15, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'


def box(x, y, w, h, fill, stroke="none", sw=2, rx=10):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def card(x, y, w, h, tone, head, rest=(), size=17, small=15):
    c, b = tone; lh = small * 1.45; top = y + h / 2 - (size + lh * len(rest)) / 2 + size * .85
    return [box(x, y, w, h, b, c), t(x + w / 2, top, head, size, c, "bold", "middle")] + [t(x + w / 2, top + lh * (i + 1), s, small, INK, "normal", "middle") for i, s in enumerate(rest)]


def arrow(x1, y1, x2, y2, c=MUTED):
    a = math.atan2(y2 - y1, x2 - x1); ex, ey = x2 - 9 * math.cos(a), y2 - 9 * math.sin(a)
    p = [(x2, y2)] + [(x2 - 11 * math.cos(a + d), y2 - 11 * math.sin(a + d)) for d in (.5, -.5)]
    return (f'<path d="M{x1:.1f} {y1:.1f}L{ex:.1f} {ey:.1f}" stroke="{c}" stroke-width="2.4" fill="none"/>'
            f'<path d="M' + "L".join(f"{a:.1f} {b:.1f}" for a, b in p) + f'z" fill="{c}"/>')


def save(name, w, h, title, desc, body):
    (out / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
                            f'<rect width="{w}" height="{h:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8")
    alts[name] = (w, round(h), desc)


def shelf(x, y, w, h, n, full, tone, cols):
    """캐시를 선반으로 그린다: n칸 가운데 full칸이 차 있다."""
    rows = math.ceil(n / cols); cw, ch = w / cols, h / rows; r = []
    for i in range(n):
        on = i < full
        r.append(box(x + (i % cols) * cw + 2, y + (i // cols) * ch + 2, cw - 4, ch - 4, tone[0] if on else "#ffffff", tone[0] if on else LINE, 1.5, 3))
    return r



def m(c, k, w="median"): return C[c][k][w] if C.get(c, {}).get(k) else None
def ms(v): return f"{v / 1000:.1f}초" if v >= 1000 else f"{v:.0f}ms" if v >= 10 else f"{v:.1f}ms"
def pct(v): return f"{100 * v:.0f}%" if v < .995 or v == 1 else f"{round(100 * v, 1):g}%" if v < .9995 or v == 1 else "거의 100%"
def sec(v): return f"{v:.1f}초" if v < 10 and v % 1 else f"{v:.0f}초"
def both(name, wide, narrow, T, D):
    b, h = wide(); save(f"{name}.svg", 960, h, T, D, [t(28, 42, T, 22, INK, "bold"), *b])
    b, h = narrow(); save(f"{name}-mobile.svg", 360, h, T, D, [t(16, 32, T, 18, INK, "bold"), *b])


# ---- 1. 끊긴 시간과 느린 시간
def split():
    rows = [("off", "CCM 끔", NO), ("on", "CCM 켬", OK)]; top = max(m(c, "outage") + m(c, "p50_slow_s") for c, *_ in rows)
    T = "DB가 돌아온 뒤에 남는 시간"
    D = "장애 조치 뒤의 시간을 둘로 나눈 막대. " + " ".join(f"{n}: 쓰기가 끊긴 시간 {m(c, 'outage'):.1f}초, 쓰기가 돌아온 뒤 p50이 평소 수준이 될 때까지 {sec(m(c, 'p50_slow_s'))}." for c, n, _ in rows) + f" 조건마다 {C['off']['n']}회의 중앙값."
    def draw(x0, w, y, gap, bar, head, small, lab):
        b = []; k = (w - 4) / top
        for i, (c, n, tone) in enumerate(rows):
            yy = y + i * gap; o, s = m(c, "outage"), m(c, "p50_slow_s")
            b += [t(x0, yy - 12, n, head, INK, "bold"), box(x0, yy, w, bar, PANEL, rx=6), box(x0, yy, max(o * k, 5), bar, INK, rx=2), box(x0 + max(o * k, 5) + 2, yy, max(s * k, 5), bar, tone[0], rx=2)]
            b += [t(x0, yy + bar + small * 1.5, f"끊김 {o:.1f}초", small, INK, "bold"), t(x0 + lab, yy + bar + small * 1.5, f"느림 {sec(s)}", small, tone[0], "bold")]
        return b
    foot = f"조건마다 {C['off']['n']}회의 중앙값. 느림 = 응답 시간의 중앙값(p50)이 평소 수준으로 올 때까지. 짧은 막대는 실제보다 조금 넓게 그림"
    both("cold-cache-split", lambda: (draw(28, 904, 96, 128, 44, 19, 18, 130) + [t(28, 344, foot, 15, MUTED)], 364),
         lambda: (draw(16, 328, 82, 128, 40, 17, 17, 116) + [t(16, 326, foot.split(". ")[0], 15, MUTED), t(16, 348, "느림 = 응답 시간의 중앙값(p50)이", 15, MUTED), t(16, 370, "평소 수준으로 올 때까지", 15, MUTED), t(16, 392, "짧은 막대는 실제보다 넓게 그림", 15, MUTED)], 410), T, D)


# ---- 2. CCM이 하는 일
def ccm():
    T, D = "CCM이 켜졌을 때 오가는 것", ("라이터의 캐시는 자주 쓰는 페이지로 차 있고 리더의 캐시는 절반쯤 차 있다. 1. 리더가 이미 가진 페이지의 요약을 라이터에 보낸다. "
        "2. 라이터가 리더에 없는 페이지 가운데 자주 쓴 것의 주소만 보낸다. 3. 리더가 그 페이지를 저장소에서 직접 읽어 캐시에 올린다. 이 일을 되풀이한다.")
    def wide():
        b = [box(24, 66, 270, 236, PANEL), box(666, 66, 270, 236, PANEL)]
        b += [t(159, 96, "라이터", 19, INK, "bold", "middle"), t(159, 120, "자주 쓴 페이지가 캐시에 있음", 16, MUTED, "normal", "middle"), t(801, 96, "지정 리더", 19, INK, "bold", "middle"), t(801, 120, "다음 라이터", 16, MUTED, "normal", "middle")]
        b += shelf(48, 138, 222, 144, 24, 22, OK, 6) + shelf(690, 138, 222, 144, 24, 13, OK, 6)
        b += [t(480, 98, "1. 내가 가진 페이지의 요약", 18, INK, "bold", "middle"), t(480, 121, "블룸 필터", 15, MUTED, "normal", "middle"), arrow(656, 136, 304, 136)]
        b += [t(480, 206, "2. 없는 것 중 자주 쓴 페이지의 주소", 18, OK[0], "bold", "middle"), t(480, 229, "내용은 보내지 않음", 15, MUTED, "normal", "middle"), arrow(304, 244, 656, 244, OK[0])]
        b += [box(24, 348, 912, 62, GRAY[1], MUTED), t(48, 386, "클러스터 저장소", 18, INK, "bold"), t(636, 386, "3. 리더가 직접 읽어 채움", 18, MID[0], "bold", "end"), arrow(801, 346, 801, 308, MID[0])]
        return b, 430
    def narrow():
        b = [box(8, 50, 344, 128, PANEL), t(20, 78, "라이터", 17, INK, "bold"), t(340, 78, "자주 쓴 페이지가 캐시에 있음", 15, MUTED, "normal", "end")] + shelf(18, 90, 324, 76, 24, 22, OK, 12)
        b += [arrow(40, 304, 40, 188), t(54, 218, "1. 가진 페이지", 16, INK, "bold"), t(54, 240, "요약", 16, INK, "bold"), arrow(196, 188, 196, 304, OK[0]), t(210, 252, "2. 자주 쓴", 16, OK[0], "bold"), t(210, 274, "페이지의 주소", 16, OK[0], "bold")]
        b += [box(8, 314, 344, 128, PANEL), t(20, 342, "지정 리더", 17, INK, "bold"), t(340, 342, "다음 라이터", 15, MUTED, "normal", "end")] + shelf(18, 354, 324, 76, 24, 13, OK, 12)
        b += [arrow(40, 506, 40, 452, MID[0]), t(54, 486, "3. 리더가 직접 읽어 채움", 16, MID[0], "bold"), box(8, 514, 344, 48, GRAY[1], MUTED), t(180, 544, "클러스터 저장소", 17, INK, "bold", "middle")]
        return b, 576
    both("cold-cache-ccm", wide, narrow, T, D)


# ---- 3. 시간에 따른 p50과 적중률 (10초 구간, 조건별 중앙값)
def series():
    def med(c, k):
        xs = [r for r in S["trials"] if r["condition"] == c and r["start_ok"]]; n = min(len(r["windows"]) for r in xs); r_ = []
        for i in range(n):
            v = [r["windows"][i][k] for r in xs if r["windows"][i][k] is not None]
            r_.append((xs[0]["windows"][i]["after"], st.median(v)))
        return [p for p in r_ if p[0] <= 300]
    P = {(c, k): med(c, k) for c in ("off", "on") for k in ("p50", "hit_table")}; col = {"off": NO[0], "on": OK[0]}; nm = {"off": "CCM 끔", "on": "CCM 켬"}
    f = lambda c, k, a: next(v for x, v in P[c, k] if x == a)
    T = "쓰기가 돌아온 뒤 5분"
    D = ("쓰기가 돌아온 때부터 10초씩 묶은 값의 중앙값. " + " ".join(f"{nm[c]}: 표 페이지의 적중률은 처음 10초 {pct(f(c, 'hit_table', 0))}, 60초 뒤 {pct(f(c, 'hit_table', 60))}, 180초 뒤 {pct(f(c, 'hit_table', 180))}. "
         f"p50은 처음 10초 {ms(f(c, 'p50', 0))}, 60초 뒤 {ms(f(c, 'p50', 60))}, 180초 뒤 {ms(f(c, 'p50', 180))}." for c in ("off", "on")))
    def panel(x, y, w, h, k, title, fs, ts):
        X = lambda v: x + v / 300 * w
        if k == "p50": Y = lambda v: y + h - ((math.log10(max(v, .1)) + 1) / 4.2) * h; ticks = [(.1, "0.1ms"), (1, "1ms"), (10, "10ms"), (100, "100ms"), (1000, "1초")]
        else: Y = lambda v: y + h - v * h; ticks = [(0, "0%"), (.5, "50%"), (1, "100%")]
        b = [t(x - 46, y - 18, title, ts, INK, "bold")]
        for v, l in ticks: b += [f'<path d="M{x:.1f} {Y(v):.1f}H{x + w:.1f}" stroke="{LINE}" stroke-width="1"/>', t(x - 8, Y(v) + 5, l, fs, MUTED, "normal", "end")]
        for v in (0, 60, 120, 180, 240, 300): b.append(t(X(v), y + h + fs * 1.6, f"{v}초" if v in (0, 300) else str(v), fs, MUTED, "normal", "middle"))
        for c in ("off", "on"): b.append(f'<path d="M' + "L".join(f"{X(a):.1f} {Y(v):.1f}" for a, v in P[c, k]) + f'" fill="none" stroke="{col[c]}" stroke-width="3.2" stroke-linejoin="round"{"" if c == "off" else " stroke-dasharray=" + chr(34) + "9 4" + chr(34)}/>')
        return b
    def key(x, y, fs, d): return [f'<path d="M{x + i * d} {y - 5}h30" stroke="{col[c]}" stroke-width="3.6"{"" if c == "off" else " stroke-dasharray=" + chr(34) + "9 4" + chr(34)}/>' for i, c in enumerate(("off", "on"))] + [t(x + 38 + i * d, y, nm[c], fs, col[c], "bold") for i, c in enumerate(("off", "on"))]
    both("cold-cache-series", lambda: (key(660, 42, 17, 136) + panel(78, 106, 370, 200, "hit_table", "표 페이지의 적중률", 15, 17) + panel(552, 106, 370, 200, "p50", "p50 응답 시간 (세로축은 10배씩)", 15, 17), 350),
         lambda: (key(16, 62, 16, 130) + panel(62, 112, 274, 170, "hit_table", "표 페이지의 적중률", 14, 16) + panel(62, 356, 274, 170, "p50", "p50 응답 시간 (세로축은 10배씩)", 14, 16), 566), T, D)


# ---- 4. 켰는데도 비어 있는 경우
def silent():
    M = json.loads((SRC / "mismatch.json").read_text())
    T = "켜져 있는데 비어 있는 리더"
    rows = [("shared_buffers가 다를 때", M["changed_later"], NO), ("shared_buffers가 같을 때", M["same"], OK)]
    D = " ".join(f"{n}: 문서의 warm_percent 식은 {r['warm_percent']:g}%, 리더에 실제로 찬 표는 {r['held_percent']:g}%." for n, r, _ in rows)
    def one(x, y, w, n, r, tone, hs, fs, big, cols, sh):
        b = [box(x, y, w, sh + 168, tone[1], tone[0]), t(x + w / 2, y + 32, n, hs, INK, "bold", "middle")] + shelf(x + 20, y + 50, w - 40, sh, 24, round(24 * r["held_percent"] / 100), tone, cols)
        for i, (l, v, cc) in enumerate((("상태 함수의 답", f"{r['warm_percent']:g}%", INK), ("실제로 찬 표", f"{r['held_percent']:g}%", tone[0]))):
            b += [t(x + 20, y + sh + 90 + i * 44, l, fs, INK), t(x + w - 20, y + sh + 92 + i * 44, v, big, cc, "bold", "end")]
        return b
    both("cold-cache-silent", lambda: (one(28, 66, 440, *rows[0], 18, 17, 26, 12, 90) + one(492, 66, 440, *rows[1], 18, 17, 26, 12, 90), 344),
         lambda: (one(12, 50, 336, *rows[0], 17, 16, 23, 12, 72) + one(12, 306, 336, *rows[1], 17, 16, 23, 12, 72), 562), T, D)


# ---- 5. 리더가 무엇을 하고 있었나
def reader():
    rows = [("off", "끔 · 노는 리더"), ("off+same", "끔 · 같은 표를 읽던 리더"), ("on", "켬 · 노는 리더"), ("on+other", "켬 · 다른 표를 읽던 리더")]
    rows = [(c, f"{n}({C[c]['n']}회)") for c, n in rows if c in C]; tone = lambda c: NO if (m(c, "reader_held") or 0) < .5 else OK if m(c, "reader_held") > .95 else MID
    T = "리더의 캐시는 무엇으로 차 있었나"
    back = lambda c: sec(m(c, "p50_slow_s")) if m(c, "p50_slow_s") is not None else "못 돌아옴"
    D = " ".join(f"{n.replace(' · ', ', ')}: 장애 조치 직전 표가 {pct(m(c, 'reader_held'))} 차 있었고 p50이 평소로 돌아오는 데 {back(c)}." for c, n in rows) + " 값은 모두 중앙값이다."
    def draw(x, w, y, gap, fs, bh, right):
        b = []
        for i, (c, n) in enumerate(rows):
            yy = y + i * gap; h = m(c, "reader_held"); q_ = tone(c)[0]
            b += [t(x, yy, n, fs, INK, "bold"), t(x + w, yy, f"느림 {back(c)}", fs, q_, "bold", "end"), box(x, yy + 12, w, bh, "#ffffff", LINE, 1.5, 5), box(x, yy + 12, max(w * h, 4), bh, q_, rx=5)]
            b.append(t(x + 10 if h > .3 else x + max(w * h, 4) + 8, yy + 12 + bh / 2 + 5.5, f"표 {pct(h)}", 15, "#ffffff" if h > .3 else INK, "bold"))
        return b
    n = len(rows); foot = "괄호는 잰 횟수, 값은 모두 중앙값"
    both("cold-cache-reader", lambda: (draw(28, 904, 86, 78, 18, 34, 0) + [t(28, 86 + 78 * n, foot, 15, MUTED)], 86 + 78 * n + 20),
         lambda: (draw(16, 328, 72, 80, 14.5, 34, 0) + [t(16, 72 + 80 * n, foot, 14, MUTED)], 72 + 80 * n + 18), T, D)


# ---- 6. 켤지 판단하기
def decide():
    T = "CCM을 켤지 정하는 순서"
    Q = [(("자주 읽는 데이터가", "캐시에 들어가나?"), ("아니요", ("다 채우지 못함", "시험 환경에서 켜고 장애 조치해 보기", "빨라지면 2번으로, 그대로면 끔"))), (("지금 리더가", "같은 표를 읽나?"), ("예", ("이미 차 있을 수 있음", "리더에 찬 표의 비율을 확인", "97%쯤이면 그대로, 낮으면 3번으로"))),
         (("몇 분 느린 것이", "문제가 되나?"), ("아니요", ("끔", "느린 시간을 알림에 적어 둠"))), (("같은 크기 리더를", "비워 둘 수 있나?"), ("아니요", ("처음 충격만 줄어들 수 있음", "리더 CPU와 요금 보고 결정")))]
    D = " ".join(f"{i + 1}. {' '.join(q)} {a}: {'. '.join(r)}." for i, (q, (a, r)) in enumerate(Q)) + " 모두 지나면 켬. 두 서버의 shared_buffers를 맞추고 리더의 캐시를 직접 확인한다."
    last = ("CCM 켬", ("두 서버의 shared_buffers를 맞추고", "리더의 캐시를 직접 확인"))
    def wide():
        b = []
        for i, (q, (a, r)) in enumerate(Q):
            y = 64 + i * 84; b += [box(28, y, 390, 60, PANEL, INK, 1.8), t(223, y + 37, f"{i + 1}. {' '.join(q)}", 18, INK, "bold", "middle"), arrow(420, y + 30, 494, y + 30), t(456, y + 21, a, 16, MUTED, "bold", "middle")]
            b += [box(500, y, 432, 60, GRAY[1], LINE, 1.5), *([t(520, y + 25, ". ".join(r[:2]), 16.5, INK), t(520, y + 48, r[2], 16.5, INK)] if len(r) > 2 else [t(520, y + 37, ". ".join(r), 16.5, INK)]), arrow(223, y + 62, 223, y + 82), t(236, y + 78, "예" if a == "아니요" else "아니요", 15, MUTED, "bold")]
        y = 64 + 84 * 4; return b + [box(28, y, 904, 60, OK[1], OK[0]), t(223, y + 38, last[0], 21, OK[0], "bold", "middle"), t(432, y + 37, " ".join(last[1]), 16.5, INK)], y + 80
    def narrow():
        b, y = [], 50
        for i, (q, (a, r)) in enumerate(Q):
            h = 14 + 22 * len(r); tail = y + 52 + h + 28
            b += [box(12, y, 336, 42, PANEL, INK, 1.8), t(180, y + 27, f"{i + 1}. {' '.join(q)}", 16.5, INK, "bold", "middle"), box(76, y + 52, 272, h, GRAY[1], LINE, 1.5), t(88, y + 76, f"{a}: {r[0]}", 15, INK, "bold"), *(t(88, y + 98 + 22 * j, x, 15, INK) for j, x in enumerate(r[1:])), arrow(60, y + 44, 60, tail), t(12, tail - 6, "예" if a == "아니요" else "아니요", 14, MUTED, "bold")]
            y = tail + 4
        return b + [box(12, y, 336, 92, OK[1], OK[0]), t(180, y + 28, last[0], 19, OK[0], "bold", "middle"), t(180, y + 53, last[1][0], 15, INK, "normal", "middle"), t(180, y + 75, last[1][1], 15, INK, "normal", "middle")], y + 108
    both("cold-cache-decide", wide, narrow, T, D)


for f in (split, ccm, series, silent, reader, decide):
    try: f()
    except (KeyError, TypeError, FileNotFoundError) as x:
        if "--draft" not in sys.argv: raise
        print("skip", f.__name__, repr(x), file=sys.stderr)
for n in [n for n in alts if not n.endswith("-mobile.svg")]:
    s = n[:-4]; (w, h, d), (mw, mh, _) = alts[n], alts[f"{s}-mobile.svg"]
    print(f"""<figure class="diagram" id="fig-{s.removeprefix('cold-cache-')}">
  <a href="/assets/{n}"><picture>
    <source media="(max-width: 820px)" srcset="../assets/{s}-mobile.svg" width="{mw}" height="{mh}">
    <img class="cold-cache-figure" src="/assets/{n}" width="{w}" height="{h}" loading="lazy" alt="{e(d)}">
  </picture></a>
  <figcaption style="font-size:14px">CAPTION <a href="/assets/{n}">데스크톱 그림 확대</a> · <a href="/assets/{s}-mobile.svg">모바일 그림 확대</a></figcaption>
</figure>
""")
