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


# ---- 1. CCM이 하는 일
T, D = "CCM이 켜졌을 때 오가는 것", ("라이터의 캐시는 자주 쓰는 페이지로 차 있고 리더의 캐시는 비어 있다. 1. 리더가 자기가 가진 페이지의 목록을 라이터에 보낸다. "
                               "2. 라이터가 목록에 없는 페이지 가운데 자주 쓴 것만 골라 보낸다. 3. 리더의 캐시가 라이터와 비슷해진다. 이 일이 계속 되풀이된다.")
b = [t(28, 42, T, 22, INK, "bold"), box(24, 66, 270, 262, PANEL), box(666, 66, 270, 262, PANEL)]
b += [t(159, 98, "라이터", 19, INK, "bold", "middle"), t(159, 122, "단골을 외우는 점원", 16, MUTED, "normal", "middle"), t(801, 98, "지정 리더", 19, INK, "bold", "middle"), t(801, 122, "교대할 점원", 16, MUTED, "normal", "middle")]
b += shelf(48, 142, 222, 132, 24, 22, OK, 6) + shelf(690, 142, 222, 132, 24, 13, OK, 6)
b += [t(159, 306, "자주 쓰는 페이지로 참", 16, INK, "normal", "middle"), t(801, 306, "받은 만큼 차오름", 16, INK, "normal", "middle")]
b += [arrow(656, 140, 304, 140), t(480, 104, "1. 내가 가진 페이지 목록", 18, INK, "bold", "middle"), t(480, 126, "목록을 줄인 요약(블룸 필터)", 15, MUTED, "normal", "middle")]
b += [arrow(304, 236, 656, 236, OK[0]), t(480, 200, "2. 없는 것 중 자주 쓴 페이지", 18, OK[0], "bold", "middle"), t(480, 222, "기본값은 사용 횟수 3 초과", 15, MUTED, "normal", "middle")]
b += [t(480, 292, "계속 되풀이", 17, INK, "bold", "middle")]
save("cold-cache-ccm.svg", 960, 350, T, D, b)
b = [t(16, 32, T, 19, INK, "bold"), box(8, 50, 344, 128, PANEL), t(20, 78, "라이터", 17, INK, "bold"), t(340, 78, "단골을 외우는 점원", 15, MUTED, "normal", "end")] + shelf(18, 90, 324, 76, 24, 22, OK, 12)
b += [arrow(70, 318, 70, 188), t(88, 212, "1. 내가 가진", 16, INK, "bold"), t(88, 234, "페이지 목록", 16, INK, "bold")]
b += [arrow(206, 188, 206, 318, OK[0]), t(222, 262, "2. 없는 것 중", 16, OK[0], "bold"), t(222, 284, "자주 쓴 페이지", 16, OK[0], "bold"), t(222, 306, "사용 횟수 3 초과", 15, MUTED)]
b += [box(8, 328, 344, 128, PANEL), t(20, 356, "지정 리더", 17, INK, "bold"), t(340, 356, "교대할 점원", 15, MUTED, "normal", "end")] + shelf(18, 368, 324, 76, 24, 13, OK, 12)
save("cold-cache-ccm-mobile.svg", 360, 472, T, D, b)
