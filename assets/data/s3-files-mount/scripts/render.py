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


def ms(v):
    return f"{v:.1f}밀리초" if v < 20 else f"{v:,.0f}밀리초" if v < 1000 else f"{v / 1000:.2f}초"


def sec(v):
    return f"{v:.2f}초" if v < 10 else f"{v:.1f}초"


# ---- 1. 고성능 저장소와 S3 버킷
T = "고성능 저장소와 S3 버킷의 경로"
D = ("EC2와 Lambda는 마운트한 폴더로 S3 Files의 고성능 저장소에 저장하고 작은 파일을 읽는다. 고성능 저장소의 새 파일은 고치기를 멈추고 60초 뒤에 S3 버킷으로 복사된다. "
     "S3 버킷에서 바뀐 것은 보통 1~2초 뒤 폴더에 보인다. 1MiB 이상을 읽을 때는 고성능 저장소를 거치지 않고 S3 버킷에서 바로 온다.")
b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "마운트: S3 버킷을 서버의 폴더로 붙이는 일", 16, MUTED)]
b += card(28, 104, 200, 190, GRAY, "EC2, Lambda", ("폴더 열기", "파일 읽고 쓰기"), 20, 16)
b += card(400, 104, 210, 190, OK, "고성능 저장소", ("S3 Files", "작은 파일과 새 파일"), 22, 16) + card(772, 104, 160, 190, MID, "S3 버킷", ("객체 저장소", "모든 파일의 원본"), 22, 16)
b += [arrow(228, 170, 398, 170, OK[0]), t(313, 158, "저장", 17, OK[0], "bold", "middle"), arrow(400, 240, 230, 240, OK[0]), t(315, 228, "작은 읽기", 17, OK[0], "bold", "middle")]
b += [arrow(610, 160, 770, 160, NO[0]), t(690, 148, "멈춘 뒤 60초", 17, NO[0], "bold", "middle"), arrow(772, 240, 612, 240, OK[0]), t(692, 228, "보통 1~2초", 17, OK[0], "bold", "middle")]
b += [f'<path d="M852 294V352H128V306" stroke="{MID[0]}" stroke-width="2.4" fill="none"/>', arrow(128, 330, 128, 296, MID[0]), t(490, 380, "1MiB 이상 읽기는 고성능 저장소를 거치지 않음", 18, MID[0], "bold", "middle")]
save("s3files-shelf.svg", 960, 404, T, D, b)
b = [t(16, 32, T, 19, INK, "bold")]
b += card(76, 52, 268, 70, GRAY, "EC2, Lambda", ("폴더로 읽고 쓰기",), 18) + card(76, 206, 268, 76, OK, "고성능 저장소", ("S3 Files",), 19) + card(76, 366, 268, 76, MID, "S3 버킷", ("모든 파일의 원본",), 19)
b += [arrow(140, 122, 140, 204, OK[0]), t(150, 168, "저장", 16, OK[0], "bold"), arrow(230, 206, 230, 124, OK[0]), t(240, 168, "작은 읽기", 16, OK[0], "bold")]
b += [arrow(140, 282, 140, 364, NO[0]), t(150, 318, "멈춘 뒤", 16, NO[0], "bold"), t(150, 338, "60초", 16, NO[0], "bold"), arrow(230, 366, 230, 284, OK[0]), t(240, 328, "보통 1~2초", 16, OK[0], "bold")]
b += [f'<path d="M76 404H38V87H64" stroke="{MID[0]}" stroke-width="2.4" fill="none"/>', arrow(50, 87, 74, 87, MID[0]), t(180, 474, "왼쪽 경로: 1MiB 이상 읽기는", 16, MID[0], "bold", "middle"), t(180, 496, "고성능 저장소를 거치지 않음", 16, MID[0], "bold", "middle")]
save("s3files-shelf-mobile.svg", 360, 514, T, D, b)

# ---- 2. 크기별 읽기
def rd(size, read, cond="plain"):
    return S["read"][f"{cond} {size} {read}"]["ms"]["median"]


SIZES = [(65536, "64KiB"), (131072, "128KiB"), (1048576, "1MiB"), (104857600, "100MiB")]
def bars(size):
    r = [("새 폴더의 첫 읽기", rd(size, "first"), GRAY), ("두 번째 읽기", rd(size, "second"), OK if size < 1 << 20 else MID), ("S3에서 내려받기", rd(size, "s3-get"), NO)]
    return r + ([("S3, 동시에 10개", rd(size, "s3-parallel"), NO)] if size > 8 << 20 else [])


T = "파일 크기별 읽는 시간"
D = "중앙값 20회. " + " ".join(f"{n}: " + ", ".join(f"{a} {ms(v)}" for a, v, _ in bars(s)) + "." for s, n in SIZES) + " 두 번째 읽기는 128KiB까지 고성능 저장소에서, 1MiB부터는 S3에서 왔다."
SRC = {s: ("두 번째: 고성능 저장소" if s < 1 << 20 else "두 번째: S3 버킷") for s, _ in SIZES}
b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "페이지 캐시를 비운 뒤 20회씩 잰 중앙값. 칸마다 눈금이 다름", 16, MUTED)]
for i, (s, n) in enumerate(SIZES):
    x, y = 24 + (i % 2) * 462, 88 + (i // 2) * 196
    r = bars(s); top = max(v for _, v, _ in r)
    b += [box(x, y, 450, 184, PANEL), t(x + 18, y + 32, n, 20, INK, "bold"), t(x + 432, y + 32, SRC[s], 16, (OK if s < 1 << 20 else MID)[0], "bold", "end")]
    for j, (a, v, c) in enumerate(r):
        yy = y + 48 + j * 33
        ln = max(3, 178 * v / top)
        b += [t(x + 156, yy + 19, a, 16, INK, "normal", "end"), box(x + 166, yy + 2, ln, 23, c[0], rx=3), t(x + 174 + ln, yy + 20, ms(v), 16, c[0], "bold")]
save("s3files-read.svg", 960, 490, T, D, b)
b = [t(16, 32, T, 20, INK, "bold"), t(16, 56, "20회 중앙값. 크기마다 눈금이 다름", 15, MUTED)]
y = 72
for s, n in SIZES:
    r = bars(s); top = max(v for _, v, _ in r); h = 50 + 30 * len(r)
    b += [box(8, y, 344, h, PANEL), t(20, y + 27, n, 18, INK, "bold"), t(340, y + 27, SRC[s], 15, (OK if s < 1 << 20 else MID)[0], "bold", "end")]
    for j, (a, v, c) in enumerate(r):
        yy = y + 38 + j * 30
        ln = max(3, 106 * v / top)
        b += [t(20, yy + 18, a, 15), box(144, yy + 2, ln, 21, c[0], rx=3), t(150 + ln, yy + 18, ms(v), 15, c[0], "bold")]
    y += h + 10
save("s3files-read-mobile.svg", 360, y + 4, T, D, b)

# ---- 3. 남에게 보이기까지
im, lk, ex = S["import"], S["lookup"], S["export"]
VIEW = [("폴더에서 덮어씀", "다른 서버의 폴더에", S["pair"]["see_ms"]["median"] / 1000, OK), ("S3에서 덮어씀", "폴더에", im["update 16384 default"]["median"], OK),
        ("S3에 새로 올림", "폴더에, 없는 이름을 먼저 찾았다면", lk["asked"]["median"], NO), ("폴더에 저장", "S3에", ex["16384"]["median"], NO)]
T = "저장한 뒤 남에게 보이기까지"
D = "중앙값. " + " ".join(f"{a}, {w} 보이기까지 {'약 0.01초' if v < .1 else sec(v)}." for a, w, v, _ in VIEW)
b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "발표와 문서가 말한 60초를 세로선으로 함께 표시. 중앙값", 16, MUTED)]
X, W = 330, 480
b += [f'<path d="M{X + W * 60 / 66:.1f} 88V366" stroke="{INK}" stroke-width="2" stroke-dasharray="6 5"/>', t(X + W * 60 / 66, 388, "60초", 16, INK, "bold", "middle"), t(X, 388, "0초", 16, MUTED, "normal", "middle")]
for i, (a, w, v, c) in enumerate(VIEW):
    y = 96 + i * 68
    ln = max(4, W * v / 66)
    b += [t(X - 14, y + 20, a, 18, INK, "bold", "end"), t(X - 14, y + 43, w, 16, MUTED, "normal", "end"), box(X, y + 6, ln, 36, c[0], rx=4), t(X + ln + 10, y + 30, "약 0.01초" if v < .1 else sec(v), 18, c[0], "bold")]
save("s3files-visible.svg", 960, 406, T, D, b)
b = [t(16, 32, T, 20, INK, "bold"), t(16, 56, "세로선이 문서의 60초. 중앙값", 15, MUTED)]
X, W = 16, 300
b.append(f'<path d="M{X + W * 60 / 66:.1f} 72V368" stroke="{INK}" stroke-width="2" stroke-dasharray="6 5"/>')
for i, (a, w, v, c) in enumerate(VIEW):
    y = 72 + i * 76
    ln = max(4, W * v / 66)
    lab = "약 0.01초" if v < .1 else sec(v)
    b += [box(X, y + 2, 336 if i == 2 else 200, 24, BG), t(X, y + 20, f"{a} → " + ("S3" if w == "S3에" else "다른 폴더" if i == 0 else "폴더"), 16, INK, "bold"), box(X, y + 30, ln, 28, c[0], rx=4)]
    b.append(t(X + ln - 8, y + 50, lab, 16, "#ffffff", "bold", "end") if ln > 120 else t(X + ln + 8, y + 50, lab, 16, c[0], "bold"))
b += [t(16, 394, "세 번째는 없는 이름을 먼저 찾았을 때", 15, MUTED)]
save("s3files-visible-mobile.svg", 360, 412, T, D, b)

# ---- 4. 계속 고치는 파일
GAPS = (10, 30, 50, 70, 90)
def rep(g):
    r = S["repeat"][f"every {g}"]
    return int(next(iter(r["writes"]))), int(next(iter(r["versions"]))), r["first_version_after"]["median"]


assert all(len(S["repeat"][f"every {g}"]["versions"]) == 1 for g in GAPS)
T = "고치기를 멈추고 60초 뒤에 S3로 나가는 파일"
D = "5분 동안 같은 파일을 고친 결과. " + " ".join(f"{g}초마다 {rep(g)[0]}번 고치면 S3 버전 {rep(g)[1]}개." for g in GAPS) + " 50초 이하 간격에서는 5분 내내 S3에 파일이 없었고, 고치기를 멈추고 약 1분 뒤 마지막 내용만 나타났다."
def lane(x, y, w, g, r):
    """작은 막대가 고친 때, 동그라미가 S3에 버전이 생긴 때"""
    n, v, _ = rep(g); end = 380
    o = [f'<path d="M{x} {y}H{x + w}" stroke="{LINE}" stroke-width="2"/>']
    o += [f'<path d="M{x + w * g * i / end:.1f} {y - 11}v22" stroke="{MUTED}" stroke-width="2.4"/>' for i in range(n)]
    pts = S["repeat"][f"every {g}"]["version_times"]
    return o + [f'<circle cx="{x + w * p / end:.1f}" cy="{y}" r="{r}" fill="{(OK if v == n else NO)[0]}"/>' for p in pts]


b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "5분 동안 같은 파일을 고침. 작은 막대는 고친 때, 동그라미는 S3에 새 버전이 생긴 때(마지막 막대에서 약 1분 뒤)", 16, MUTED)]
for i, g in enumerate(GAPS):
    y = 116 + i * 56
    n, v, _ = rep(g)
    b += [t(28, y + 6, f"{g}초마다", 18, INK, "bold")] + lane(128, y, 610, g, 9) + [t(932, y + 6, f"{n}번 → 버전 {v}개", 18, (OK if v == n else NO)[0], "bold", "end")]
b += [f'<path d="M{128 + 610 * 300 / 380:.1f} 92V356" stroke="{INK}" stroke-width="1.6" stroke-dasharray="6 5"/>', t(128, 380, "0분", 16, MUTED, "normal", "middle"), t(128 + 610 * 300 / 380, 380, "5분", 16, INK, "normal", "middle")]
save("s3files-quiet.svg", 960, 400, T, D, b)
b = [t(16, 32, "멈추고 60초 뒤 S3로 나가는 파일", 20, INK, "bold"), t(16, 56, "막대: 고친 때, 동그라미: S3에 새 버전", 15, MUTED),
     f'<path d="M{20 + 320 * 300 / 380:.1f} 96V384" stroke="{INK}" stroke-width="1.4" stroke-dasharray="5 5" opacity=".55"/>']
for i, g in enumerate(GAPS):
    y = 88 + i * 64
    n, v, _ = rep(g)
    b += [box(180, y - 16, 170, 22, BG), t(16, y, f"{g}초마다", 16, INK, "bold"), t(344, y, f"{n}번 → 버전 {v}개", 16, (OK if v == n else NO)[0], "bold", "end")] + lane(20, y + 24, 320, g, 7)
b += [t(20 + 320 * 300 / 380, 404, "5분", 15, INK, "normal", "middle"), t(20, 404, "0분", 15, MUTED)]
save("s3files-quiet-mobile.svg", 360, 420, "멈추고 60초 뒤 S3로 나가는 파일", D, b)

# ---- 5. 둘이 함께 고치면
def conf(c):
    r = S["conflict"][c]
    assert len(r) == 1, c
    return json.loads(next(iter(r))), next(iter(r.values()))


c1, n1 = conf("folder-then-s3")
(c2, n2), = S["pair"]["both"].items(); c2 = json.loads(c2)
assert c1["folder_end"] == "S3" and c1["lost_found"] == ["폴더"] and c2["folder_end"] == "second" and c2["lost_found"] == [] and "first" not in c2["s3_history"] and n1 == n2 == 10
T = "함께 고친 파일에 남는 내용"
D = ("폴더와 S3에서 같은 파일을 1분 안에 고치면 S3의 것이 남고 폴더의 것은 lost+found 폴더로 간다. 10번 중 10번. "
     "폴더를 마운트한 서버 두 대가 2초 간격으로 고치면 나중 것만 남고 먼저 것은 폴더, S3의 옛 버전, lost+found 어디에도 없다. 10번 중 10번.")
ROWS = [("폴더와 S3에서", "폴더에서 고침", "S3에서 고침", "S3의 것", "폴더의 것", "lost+found 폴더", MID, "옮겨짐"), ("서버 두 대의 폴더에서", "서버 1이 고침", "2초 뒤 서버 2가 고침", "서버 2의 것", "서버 1의 것", "어디에도 없음", NO, "덮어씀")]
b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "왼쪽부터 고친 순서, 남은 것, 나머지 내용이 간 곳. 10번씩 모두 같은 결과", 16, MUTED)]
for i, (h, a, a2, win, lose, where, c, moved) in enumerate(ROWS):
    y = 88 + i * 168
    b += [box(24, y, 912, 154, PANEL), t(42, y + 30, h, 18, INK, "bold")]
    b += card(42, y + 46, 210, 42, GRAY, a, (), 16) + card(42, y + 98, 210, 42, GRAY, a2, (), 16) + [arrow(252, y + 93, 336, y + 93)]
    b += card(340, y + 52, 220, 82, OK, win, ("폴더와 S3에 남음",), 19, 16) + card(664, y + 52, 250, 82, c, where, (lose,), 19, 16) + [arrow(560, y + 93, 660, y + 93, c[0]), t(610, y + 80, moved, 16, c[0], "bold", "middle")]
save("s3files-conflict.svg", 960, 440, T, D, b)
b = [t(16, 32, T, 20, INK, "bold"), t(16, 56, "10번씩 모두 같은 결과", 15, MUTED)]
for i, (h, a, a2, win, lose, where, c, _) in enumerate(ROWS):
    y = 72 + i * 232
    b += [box(8, y, 344, 220, PANEL), t(20, y + 28, h, 17, INK, "bold")]
    b += card(18, y + 42, 158, 50, GRAY, a, (), 15) + card(184, y + 42, 158, 50, GRAY, a2 if len(a2) < 10 else "2초 뒤 서버 2", (), 15)
    b += [arrow(97, y + 92, 97, y + 128, c[0]), arrow(263, y + 92, 263, y + 128, OK[0])] + card(18, y + 130, 158, 76, c, where, (lose,), 17) + card(184, y + 130, 158, 76, OK, win, ("남음",), 17)
save("s3files-conflict-mobile.svg", 360, 544, T, D, b)

# ---- 6. Lambda
def lam(way, part, mem=1769):
    return S["lambda"][f"warm {mem} {way} {part}"]


WAYS = [("tmp", "/tmp로 내려받기", GRAY), ("range", "S3에서 바로 읽기", MID), ("mount", "폴더, 순서대로", NO), ("mount8", "폴더, 8개로 나눠", OK)]
PART = [("tmp", "/tmp로 내려받기", GRAY), ("range", "S3에서 그 부분만", MID), ("mount", "폴더에서 그 부분만", OK)]
M1 = 1 << 20
def usd(v):
    return f"{v:.2f}달러" if v >= .01 else f"{v:.4f}달러"


T = "Lambda가 1GiB 파일을 읽는 방법"
D = ("메모리 1,769MB, 10회 중앙값, 괄호는 1,000번 실행의 Lambda 요금. 전체 읽기: " + ", ".join(f"{n} {sec(lam(w, 0)['sec']['median'])}({usd(lam(w, 0)['usd_per_1000'])})" for w, n, _ in WAYS) +
     ". 1MiB만 읽기: " + ", ".join(f"{n} {sec(lam(w, M1)['sec']['median'])}({usd(lam(w, M1)['usd_per_1000'])})" for w, n, _ in PART) + ".")
GRP = [("파일 전체 1GiB", WAYS, 0), ("그중 1MiB만", PART, M1)]
b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "메모리 1,769MB, 10회 중앙값. 오른쪽은 1,000번 실행의 Lambda 요금", 16, MUTED)]
y = 88
for h, ws, p in GRP:
    b += [box(24, y, 912, 50 + 36 * len(ws), PANEL), t(42, y + 30, h, 19, INK, "bold")]
    for j, (w, n, c) in enumerate(ws):
        v = lam(w, p); yy = y + 42 + j * 36; ln = max(3, 440 * v["sec"]["median"] / 33)
        b += [t(222, yy + 20, n, 17, INK, "normal", "end"), box(236, yy + 2, ln, 26, c[0], rx=3), t(246 + ln, yy + 21, sec(v["sec"]["median"]), 17, c[0], "bold"), t(918, yy + 21, usd(v["usd_per_1000"]), 17, INK, "normal", "end")]
    y += 62 + 36 * len(ws)
save("s3files-lambda.svg", 960, y + 6, T, D, b)
b = [t(16, 32, T, 20, INK, "bold"), t(16, 56, "1,769MB. 오른쪽은 1,000번의 Lambda 요금", 15, MUTED)]
y = 72
for h, ws, p in GRP:
    b += [box(8, y, 344, 40 + 50 * len(ws), PANEL), t(20, y + 27, h, 17, INK, "bold")]
    for j, (w, n, c) in enumerate(ws):
        v = lam(w, p); yy = y + 36 + j * 50; ln = max(3, 210 * v["sec"]["median"] / 33)
        b += [t(20, yy + 17, n, 15), t(340, yy + 17, usd(v["usd_per_1000"]), 15, INK, "normal", "end"), box(20, yy + 23, ln, 20, c[0], rx=3), t(28 + ln, yy + 39, sec(v["sec"]["median"]), 15.5, c[0], "bold")]
    y += 50 + 50 * len(ws)
save("s3files-lambda-mobile.svg", 360, y + 4, T, D, b)

print(json.dumps(alts, ensure_ascii=False, indent=1))
