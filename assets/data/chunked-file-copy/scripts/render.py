#!/usr/bin/env python3
"""본문 그림 여섯 장을 데스크톱(960)과 모바일(360)로 그린다. 숫자는 summary.json에서 읽는다.
사용법: render.py <summary.json> <assets 폴더>"""
import json, math, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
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


def amount(n):
    return f"{n / (1 << 30):.1f}GiB" if n >= 1 << 30 else f"{n / (1 << 20):,.0f}MiB" if n >= 10 << 20 else f"{n / (1 << 20):.2f}MiB" if n >= 1 << 20 else f"{n / 1024:,.0f}KiB"


def seconds(s):
    return f"{s * 1000:.0f}밀리초" if s < 1 else f"{s:.1f}초" if s < 60 else f"{int(s // 60)}분 {s % 60:.0f}초"


# ---- 1. 한 줄을 끼웠을 때 자르는 자리
T, D = "맨 앞에 한 글자를 끼웠을 때", ("A부터 L까지 열두 글자의 파일 맨 앞에 느낌표를 끼운다. 세 글자마다 자르면 자르는 자리는 그대로인데 글자가 한 칸씩 밀려, "
                              "ABC가 !AB로, DEF가 CDE로 바뀌고 모든 조각이 새 조각이 된다. 예로 정한 D, F, J 뒤에서 자르면 자르는 자리가 글자를 따라가므로 "
                              "!ABCD만 새 조각이고 EF, GHIJ, KL은 그대로다.")
CUTS = (("세 글자마다 자르기", "자리가 기준", ["ABC", "DEF", "GHI", "JKL"], ["!AB", "CDE", "FGH", "IJK", "L"]),
        ("내용을 보고 자르기", "예: D, F, J 뒤에서", ["ABCD", "EF", "GHIJ", "KL"], ["!ABCD", "EF", "GHIJ", "KL"]))


def strip(x, y, cell, h, parts, known, size):
    """글자 한 칸의 너비가 같다. 상자의 경계가 자르는 자리다."""
    r = []
    for p in parts:
        c, b = OK if p in known else NO
        r.append(box(x + 2, y, cell * len(p) - 4, h, b, c, 2, 6))
        for ch in p:
            if ch == "!":
                r.append(box(x + 5, y + 5, cell - 7, h - 10, INK, rx=3))
            r.append(t(x + cell / 2 + (1 if ch == "!" else 0), y + h / 2 + size * .36, ch, size, "#ffffff" if ch == "!" else c, "bold", "middle"))
            x += cell
    return r


b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "검은 칸이 끼운 글자. 붉은 상자는 새로 올릴 조각, 초록 상자는 이미 저장된 조각", 16, MUTED)]
for y, (head, sub, old, new) in zip((104, 290), CUTS):
    n = sum(p not in old for p in new)
    b += [t(28, y + 18, head, 19, INK, "bold"), t(28, y + 44, sub, 16, MUTED), t(262, y + 34, "전", 16, MUTED, "normal", "end"), t(262, y + 108, "후", 16, MUTED, "normal", "end")]
    b += strip(280, y, 48, 54, old, old, 19) + strip(280, y + 74, 48, 54, new, old, 19)
    b.append(t(28, y + 108, "모두 새 조각" if n == len(new) else f"새 조각 {n}개", 19, (NO if n > 1 else OK)[0], "bold"))
save("chunk-copy-cut.svg", 960, 446, T, D, b)
b = [t(16, 32, T, 20, INK, "bold"), t(16, 56, "검은 칸이 끼운 글자, 붉은 상자가 새 조각", 15, MUTED)]
for y, (head, sub, old, new) in zip((90, 276), CUTS):
    n = sum(p not in old for p in new)
    b += [t(16, y, head, 17, INK, "bold"), t(344, y, "모두 새 조각" if n == len(new) else f"새 조각 {n}개", 16, (NO if n > 1 else OK)[0], "bold", "end")]
    b += [t(16, y + 43, "전", 15, MUTED), t(16, y + 105, "후", 15, MUTED)] + strip(40, y + 16, 23.4, 44, old, old, 15) + strip(40, y + 78, 23.4, 44, new, old, 15)
save("chunk-copy-cut-mobile.svg", 360, 416, T, D, b)

# ---- 2. 이름, 목록, 조각
T, D = "복사는 이름 하나를 더 적는 일", ("DynamoDB에는 이름이, S3에는 목록과 조각이 있다. 우리 팀의 game.pak이라는 이름은 목록을 가리키고, 목록은 조각들을 가리킨다. "
                               "복사하면 옆 팀의 game.pak이라는 이름이 하나 더 생겨 같은 목록을 가리킨다. 목록과 조각은 그대로다.")
b = [t(28, 42, T, 22, INK, "bold"), box(24, 70, 300, 300, PANEL), box(356, 70, 580, 300, PANEL)]
b += [t(44, 100, "DynamoDB: 바뀌는 것", 17, INK, "bold"), t(376, 100, "S3: 바뀌지 않는 것", 17, INK, "bold")]
b += card(44, 120, 240, 84, GRAY, "우리 팀/game.pak", ("원래 이름",), 18) + card(44, 258, 240, 84, OK, "옆 팀/game.pak", ("복사로 생긴 한 줄",), 18)
b += card(396, 184, 170, 96, GRAY, "목록", ("조각의 이름과 길이",), 19)
b += [arrow(284, 162, 394, 214), arrow(284, 300, 394, 250, OK[0])]
for i in range(5):
    y = 118 + i * 48
    b += [arrow(566, 232, 712, y + 20)] + card(716, y, 196, 40, GRAY, f"조각 {'가나다라마'[i]}", (), 17)
b += [t(480, 404, "복사할 때 S3에는 아무 요청도 가지 않음", 18, OK[0], "bold", "middle")]
save("chunk-copy-names.svg", 960, 426, T, D, b)
b = [t(16, 32, T, 20, INK, "bold"), box(8, 50, 344, 148, PANEL), t(20, 76, "DynamoDB: 바뀌는 것", 16, INK, "bold")]
b += card(18, 90, 158, 92, GRAY, "우리 팀/", ("game.pak", "원래 이름"), 16) + card(184, 90, 158, 92, OK, "옆 팀/", ("game.pak", "복사로 생김"), 16)
b += [box(8, 226, 344, 254, PANEL), t(180, 466, "S3: 바뀌지 않는 것", 16, INK, "bold", "middle")]
b += [arrow(97, 182, 150, 244), arrow(263, 182, 210, 244, OK[0])] + card(80, 246, 200, 66, GRAY, "목록", ("조각의 이름과 길이",), 17)
for i in range(4):
    b += [arrow(180, 312, 55 + i * 83, 372)] + card(18 + i * 83, 376, 75, 66, GRAY, "조각", ("가나다라"[i],), 15)
b += [t(180, 508, "복사할 때 S3 요청은 0번", 17, OK[0], "bold", "middle")]
save("chunk-copy-names-mobile.svg", 360, 526, T, D, b)

# ---- 3. 새로 보낸 양
def up(m, w, f="sent"):
    return S["upload"][f"{m} insert-{w}"][f]["median"]


WHERE = [("front", "맨 앞"), ("middle", "가운데"), ("end", "맨 끝")]
WAYS = [("whole", "통째로", GRAY), ("fixed", "고정 크기", NO), ("content", "내용 기준", OK)]
T = "1KiB를 끼운 뒤 다시 보낸 양"
D = "1GiB 파일에 1KiB를 끼운 뒤 S3로 보낸 양. " + " ".join(f"{k}에 끼웠을 때 " + ", ".join(f"{n} {amount(up(m, w))}" for m, n, _ in WAYS) + "." for w, k in WHERE)
b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "1GiB 파일, 조각은 평균 64KiB 안팎, S3로 보낸 본문의 중앙값(3회)", 16, MUTED)]
y = 96
for w, k in WHERE:
    b += [t(28, y + 52, k, 19, INK, "bold")]
    for i, (m, n, c) in enumerate(WAYS):
        v = up(m, w)
        ln = max(3, 540 * v / (1 << 30))
        b += [t(214, y + 20 + i * 32, n, 16, INK, "normal", "end"), box(228, y + 3 + i * 32, ln, 24, c[0], rx=3), t(236 + ln, y + 21 + i * 32, amount(v), 17, c[0], "bold")]
    y += 116
save("chunk-copy-sent.svg", 960, y + 4, T, D, b)
b = [t(16, 32, T, 20, INK, "bold"), t(16, 56, "1GiB 파일, S3로 보낸 본문", 15, MUTED)]
y = 88
for w, k in WHERE:
    b += [t(16, y, k + "에 끼움", 17, INK, "bold")]
    for i, (m, n, c) in enumerate(WAYS):
        v = up(m, w)
        ln = max(3, 174 * v / (1 << 30))
        b += [t(16, y + 30 + i * 30, n, 15), box(88, y + 14 + i * 30, ln, 22, c[0], rx=3), t(95 + ln, y + 31 + i * 30, amount(v), 15.5, c[0], "bold")]
    y += 130
save("chunk-copy-sent-mobile.svg", 360, y - 14, T, D, b)

# ---- 4. 복사 시간
SIZES = ["1MiB", "1GiB", "10GiB", "100GiB", "1TiB"]


def cp(way, size):
    return S["copy"][f"{way} {size}"]["sec"]["median"]


def best(size):
    return min(cp(w, size) for w in ("multipart", "single") if f"{w} {size}" in S["copy"])


T = "복사가 끝날 때까지 걸린 시간"
D = "S3 객체 복사와 이름만 적는 복사의 중앙값. " + " ".join(f"{s}: S3 {seconds(best(s))}, 이름만 {seconds(cp('list', s))}." for s in SIZES)


def scale(v, x0, x1, lo=.004, hi=400):
    return x0 + (x1 - x0) * (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))


TICKS = [(.01, "0.01초"), (.1, "0.1초"), (1, "1초"), (10, "10초"), (100, "100초")]
b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "가로 한 칸마다 10배. S3 복사는 요청 256개를 동시에 보낸 빠른 설정", 16, MUTED)]
y = 112
for v, k in TICKS:
    x = scale(v, 150, 850)
    b += [f'<path d="M{x:.1f} {y}V{y + 5 * 58}" stroke="{LINE}" stroke-width="1.5"/>', t(x, y - 8, k, 15, MUTED, "normal", "middle")]
for i, s in enumerate(SIZES):
    yy, a, z = y + 32 + i * 58, scale(cp("list", s), 150, 850), scale(best(s), 150, 850)
    b += [t(28, yy + 6, s, 19, INK, "bold"), f'<path d="M{a:.1f} {yy}H{z:.1f}" stroke="{LINE}" stroke-width="5"/>',
          f'<circle cx="{a:.1f}" cy="{yy}" r="10" fill="{OK[0]}"/>', f'<circle cx="{z:.1f}" cy="{yy}" r="10" fill="{NO[0]}"/>',
          t(z + 17, yy + 6, seconds(best(s)), 17, NO[0], "bold")]
LIST = [v["sec"]["median"] for k, v in S["copy"].items() if k.startswith("list")]      # 표에만 있는 4GiB도 넣는다
b += [f'<circle cx="38" cy="{y + 318}" r="9" fill="{OK[0]}"/>', t(54, y + 324, f"이름만 적는 복사: 크기와 상관없이 {seconds(min(LIST))[:-3]}~{seconds(max(LIST))}", 17, OK[0], "bold"),
      f'<circle cx="558" cy="{y + 318}" r="9" fill="{NO[0]}"/>', t(574, y + 324, "S3 객체 복사: 클수록 오래 걸림", 17, NO[0], "bold")]
save("chunk-copy-time.svg", 960, y + 348, T, D, b)
b = [t(16, 32, T, 20, INK, "bold"), t(16, 56, "S3 복사는 요청 256개를 동시에", 15, MUTED)]
b += [t(84, 92, "S3 객체 복사", 16, NO[0], "bold"), t(222, 92, "이름만 적기", 16, OK[0], "bold")]
for i, s in enumerate(SIZES):
    yy = 104 + i * 54
    b += [t(10, yy + 29, s, 16, INK, "bold"), box(84, yy, 128, 44, NO[1], NO[0], 1.5), t(148, yy + 28, seconds(best(s)), 17, NO[0], "bold", "middle"),
          box(222, yy, 128, 44, OK[1], OK[0], 1.5), t(286, yy + 28, seconds(cp("list", s)), 17, OK[0], "bold", "middle")]
save("chunk-copy-time-mobile.svg", 360, 384, T, D, b)

# ---- 5. 조각 크기의 맞바꿈
KS = [("64", "64KiB"), ("256", "256KiB"), ("1024", "1MiB"), ("4096", "4MiB")]
sent = {k: S["edits"][f"content {int(k) * 1024} insert middle"]["sent"]["median"] for k, _ in KS}
PANELS = [("1KiB 고친 뒤 보낼 양", sent, amount, OK), ("처음 올릴 때 PUT 요금", {k: S["cost_per_gib"][k]["first_put_usd"] for k, _ in KS}, lambda v: f"{v * 100:.2f}센트" if v < .01 else f"{v * 100:.1f}센트", MID),
          ("전체를 되찾는 시간", {k: S["read"][f"chunks-{k}"]["sec"]["median"] for k, _ in KS}, lambda v: f"{v:.1f}초", NO)]
T = "조각 크기를 바꾸면"
D = "1GiB 파일 기준. " + " ".join(f"{h}: " + ", ".join(f"{n} {f(v[k])}" for k, n in KS) + "." for h, v, f, _ in PANELS)
b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "1GiB 파일. 막대는 칸마다 가장 큰 값을 기준으로 그림", 16, MUTED)]
for j, (h, v, f, c) in enumerate(PANELS):
    x = 24 + j * 306
    b += [box(x, 88, 300, 236, PANEL), t(x + 16, 120, h, 18, INK, "bold")]
    for i, (k, n) in enumerate(KS):
        ln = max(3, 116 * v[k] / max(v.values()))
        b += [t(x + 74, 160 + i * 44, n, 16, INK, "normal", "end"), box(x + 84, 142 + i * 44, ln, 26, c[0], rx=3), t(x + 92 + ln, 161 + i * 44, f(v[k]), 16.5, c[0], "bold")]
b += [t(480, 356, "작은 조각은 고칠 때 싸고, 큰 조각은 처음 올릴 때와 읽을 때 싸다", 18, INK, "bold", "middle")]
save("chunk-copy-size.svg", 960, 380, T, D, b)
b = [t(16, 32, T, 20, INK, "bold"), t(16, 56, "1GiB 파일 기준", 15, MUTED)]
for j, (h, v, f, c) in enumerate(PANELS):
    y = 70 + j * 184
    b += [box(8, y, 344, 174, PANEL), t(20, y + 28, h, 17, INK, "bold")]
    for i, (k, n) in enumerate(KS):
        ln = max(3, 164 * v[k] / max(v.values()))
        b += [t(76, y + 60 + i * 32, n, 15, INK, "normal", "end"), box(84, y + 44 + i * 32, ln, 22, c[0], rx=3), t(91 + ln, y + 61 + i * 32, f(v[k]), 15.5, c[0], "bold")]
save("chunk-copy-size-mobile.svg", 360, 630, T, D, b)

# ---- 6. 청소 사고
T = "올리는 중에 청소하면 생기는 사고"
D = ("막지 않으면: 올리는 쪽이 조각을 먼저 저장한다. 그때 청소가 이름이 없는 조각을 찾아 지운다. 올리는 쪽이 이름을 적는다. 이름은 있는데 조각이 없는 깨진 파일이 된다. "
     "막으면: 올리는 쪽이 올리는 중이라는 표시를 남긴다. 청소는 표시를 보고 시작하지 않는다. 이름을 적으면서 표시를 지운다. 파일이 온전하다.")
BADS = [("1. 조각 저장", "아직 이름이 없음", GRAY), ("2. 청소", "이름 없는 조각을 지움", NO), ("3. 이름 적기", "지워진 줄 모름", GRAY), ("깨진 파일", "NoSuchKey", NO)]
GOOD = [("1. 표시하고 저장", "“올리는 중”", OK), ("2. 청소 거절", "표시가 있어 시작 못 함", OK), ("3. 이름 적기", "표시도 함께 지움", OK), ("온전한 파일", "해시가 원본과 같음", OK)]
b = [t(28, 42, T, 22, INK, "bold")]
for y, head, c, steps in ((86, "막지 않았을 때", NO, BADS), (242, "“올리는 중” 표시를 둘 때", OK, GOOD)):
    b += [t(28, y, head, 18, c[0], "bold")]
    for i, (h, s, tone) in enumerate(steps):
        b += card(24 + i * 232, y + 16, 214, 92, tone, h, (s,), 18) + ([arrow(238 + i * 232, y + 62, 255 + i * 232, y + 62)] if i < 3 else [])
save("chunk-copy-gc.svg", 960, 374, T, D, b)
b = [t(16, 32, T, 18.5, INK, "bold")]
for x, head, c, steps in ((8, "막지 않을 때", NO, BADS), (184, "표시를 둘 때", OK, GOOD)):
    b += [t(x + 84, 66, head, 16.5, c[0], "bold", "middle")]
    for i, (h, s, tone) in enumerate(steps):
        two = {"이름 없는 조각을 지움": ("이름 없는", "조각을 지움"), "표시가 있어 시작 못 함": ("표시가 있어", "시작 못 함"), "해시가 원본과 같음": ("해시가", "원본과 같음")}.get(s, (s,))
        b += card(x, 80 + i * 108, 168, 86, tone, h, two, 16) + ([arrow(x + 84, 166 + i * 108, x + 84, 187 + i * 108)] if i < 3 else [])
save("chunk-copy-gc-mobile.svg", 360, 506, T, D, b)

for n in [a for a in alts if "mobile" not in a]:        # 본문에 붙일 그림 코드
    w, h, d = alts[n]
    m = n.replace(".svg", "-mobile.svg")
    print(f'''<figure class="diagram" id="fig-{n[11:-4]}">
  <a href="/assets/{n}"><picture>
    <source media="(max-width: 820px)" srcset="../assets/{m}" width="360" height="{alts[m][1]}">
    <img class="chunk-copy-figure" src="/assets/{n}" width="{w}" height="{h}" loading="lazy" alt="{e(d, {'"': "&quot;"})}">
  </picture></a>
  <figcaption>@@ <a href="/assets/{n}">데스크톱 그림 확대</a> · <a href="/assets/{m}">모바일 그림 확대</a></figcaption>
</figure>
''')
