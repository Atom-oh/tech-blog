#!/usr/bin/env python3
"""본문 그림을 데스크톱(960)과 모바일(360)용으로 그린다. 숫자는 summary.json에서 읽는다.
사용법: render.py <summary.json> <assets 폴더>"""
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL = "#262724", "#5f615a", "#faf9f6", "#f1efe9"
OK, OKB, NO, NOB, MID, MIDB = "#2f5f51", "#dcebe4", "#a03c1c", "#f6e7de", "#7a5a00", "#f7edcf"
GREEN, RED, YEL, GRAY = (OK, OKB), (NO, NOB), (MID, MIDB), (MUTED, PANEL)


def t(x, y, s, size=16, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(str(s))}</text>'


def box(x, y, w, h, fill, stroke="none", rx=10, sw=2):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def arrow(x1, y1, x2, y2, c=MUTED):
    head = f"M{x2} {y2}l-6 -10h12z" if x1 == x2 else f"M{x2} {y2}l-10 -6v12z"
    end = f"{x2} {y2 - 8}" if x1 == x2 else f"{x2 - 8} {y2}"
    return f'<path d="M{x1} {y1}L{end}" stroke="{c}" stroke-width="2.4" fill="none"/><path d="{head}" fill="{c}"/>'


def card(x, y, w, h, tone, ls, size=17):
    c, bg = tone
    lh = size * 1.42
    y0 = y + h / 2 - lh * (len(ls) - 1) / 2 + size * .36
    return [box(x, y, w, h, bg, c)] + [t(x + w / 2, y0 + i * lh, l, size if i == 0 else size - 1.5, c if i == 0 else INK,
                                         "bold" if i == 0 else "normal", "middle") for i, l in enumerate(ls)]


def save(name, w, h, title, desc, body):
    (out / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h:.0f}" font-family="{FONT}"><title>{e(title)}</title>'
        f'<desc>{e(desc)}</desc><rect width="{w}" height="{h:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n",
        encoding="utf-8")
    print(name, w, f"{h:.0f}", desc if w == 960 else "")


def head(w, title, sub):
    return [t(28, 42, title, 22, INK, "bold"), t(28, 68, sub, 16, MUTED)] if w == 960 else \
        [t(16, 32, title, 19, INK, "bold"), t(16, 56, sub, 15, MUTED)]


def shelf(x, y, w, n, hit, c, h=30):
    """책 n권. hit번째가 필요한 책이다. 없으면 None"""
    g = w / n
    return [box(x + i * g, y, g - 3, h, NO if i == hit else c, rx=2) for i in range(n)] + [box(x - 4, y + h, w + 5, 4, MUTED, rx=1)]


# 1. 세 가지 방법과 답이 빠지는 자리
def ways():
    title, sub = "목록을 보여 주는 세 가지 방법", "붉은 책이 이 부탁에 필요한 스킬입니다"
    rows = [("전부", "1,000개", ["모든 부서의 책", "빠질 일이 없지만 길다"], (30, 21), "항상 있음", OK),
            ("역할", "200개", ["내 부서 책장만", "다른 부서 일이면 없다"], (8, None), "옆 책장에 있음", NO),
            ("검색", "5~20개", ["부탁과 비슷한 책만", "표현이 다르면 못 찾는다"], (4, 2), "대개 있음", MID)]
    desc = ("같은 부탁에 대해 전부 보여 주기는 1,000개라 길지만 필요한 스킬이 항상 있다. 역할로 좁히기는 200개이고, 다른 부서 일이면 필요한 스킬이 없다. "
            "검색으로 좁히기는 5개에서 20개이고, 부탁과 설명의 표현이 다르면 필요한 스킬을 찾지 못한다.")
    b, y = head(960, title, sub), 92
    for name, n, ls, (books, hit), tag, c in rows:
        b += [box(28, y, 904, 92, "#fff", "#deded6", 10, 1.5), t(48, y + 40, name, 21, INK, "bold"), t(48, y + 66, n, 16, MUTED)]
        b += shelf(150, y + 30, books * 13.3, books, hit, "#b9c7c0")
        b += [t(580, y + 40, ls[0], 17, INK, "bold"), t(580, y + 66, ls[1], 16, MUTED), t(912, y + 53, tag, 16, c, "bold", "end")]
        y += 104
    save("skillcount-ways.svg", 960, y + 8, title, desc, b)
    b, y = head(360, title, sub), 74
    for name, n, ls, (books, hit), tag, c in rows:
        b += [box(8, y, 344, 128, "#fff", "#deded6", 10, 1.5), t(22, y + 28, f"{name} ({n})", 17, INK, "bold"), t(338, y + 28, tag, 15, c, "bold", "end")]
        b += shelf(24, y + 42, books * 10.3, books, hit, "#b9c7c0", 24) + [t(22, y + 92, ls[0], 15), t(22, y + 114, ls[1], 15, MUTED)]
        y += 138
    save("skillcount-ways-mobile.svg", 360, y + 4, title, desc, b)


# 2. 이웃 다섯과, 이웃에 없는 부탁
def neighbors():
    title, sub = "이름이 비슷한 이웃 다섯", "대상은 같고 할 일만 다릅니다"
    kin = [("create", "새로 주문"), ("change", "수량, 날짜 수정"), ("approve", "승인, 반려"), ("status", "진행 확인"), ("report", "건수, 금액 집계")]
    desc = ("purchase-order 이웃은 create 새로 주문, change 수정, approve 승인, status 진행 확인, report 집계 다섯이다. 주문을 천 개에서 천오백 개로 늘려 달라는 부탁의 정답은 change이다. "
            "주문을 취소해 달라는 부탁에는 맞는 스킬이 없으므로 정답은 없음(NONE)이다.")
    b = head(960, title, sub)
    for i, (n, d) in enumerate(kin):
        b += card(28 + i * 183, 92, 172, 84, GREEN if n == "change" else GRAY, [n, d], 18)
    b += [t(932, 204, "이름은 모두 purchase-order-로 시작합니다", 15, MUTED, anchor="end")]
    b += card(28, 262, 440, 76, GRAY, ["“천 개를 천오백 개로 늘려야 해요”"], 17) + [arrow(300, 262, 300, 180, OK), t(314, 232, "정답: change", 17, OK, "bold")]
    b[-2] = f'<path d="M300 262V188" stroke="{OK}" stroke-width="2.4"/><path d="M300 178l-6 10h12z" fill="{OK}"/>'
    b += card(492, 262, 440, 76, RED, ["“자재 주문을 취소해 주세요”", "정답: 없음(NONE). 취소 스킬이 없습니다"], 17)
    save("skillcount-neighbors.svg", 960, 362, title, desc, b)
    b, y = head(360, title, sub), 74
    for n, d in kin:
        b += [box(8, y, 344, 40, OKB if n == "change" else PANEL, OK if n == "change" else MUTED), t(22, y + 26, n, 16, OK if n == "change" else MUTED, "bold"), t(338, y + 26, d, 15, INK, anchor="end")]
        y += 48
    b += card(8, y + 10, 344, 72, GREEN, ["“천 개를 천오백 개로 늘려야 해요”", "정답: change"], 16)
    b += card(8, y + 94, 344, 72, RED, ["“자재 주문을 취소해 주세요”", "정답: 없음(NONE)"], 16)
    save("skillcount-neighbors-mobile.svg", 360, y + 182, title, desc, b)


# 막대: 비율과 95% 범위
def bars(name, title, sub, groups, foot):
    desc = sub + ". " + " ".join(f"{g}: " + ", ".join(f"{a} {r['n']}개 중 {r['ok']}개" for a, _, r in rows) + "." for g, _, rows in groups)

    def mark(x0, w, y, h, r, tone):
        lo, hi = r["ci"]
        m, a, z = y + h / 2, x0 + w * lo, x0 + w * hi
        line = f"M{a:.1f} {m}H{z:.1f}M{a:.1f} {m - 6}v12M{z:.1f} {m - 6}v12"
        return [box(x0, y, w, h, "#e6e3da", rx=4), box(x0, y, w * r["ok"] / r["n"], h, tone[0], rx=4),
                f'<path d="{line}" stroke="#fff" stroke-width="5"/><path d="{line}" stroke="{INK}" stroke-width="2"/>']
    b, y = head(960, title, sub), 92
    for g, tone, rows in groups:
        b += [t(28, y + 16, g, 17, tone[0], "bold")]
        y += 30
        for a, d, r in rows:
            b += [t(28, y + 19, a, 16.5, INK, "bold"), t(28, y + 40, d, 15, MUTED)] + mark(330, 480, y + 9, 24, r, tone) + [t(932, y + 28, f"{r['ok']} / {r['n']}", 18, INK, "bold", "end")]
            y += 52
        y += 14
    save(name + ".svg", 960, y + 28, title, desc, b + [t(28, y + 8, foot, 15, MUTED)])
    b, y = head(360, title, sub), 74
    for g, tone, rows in groups:
        b += [t(16, y + 16, g, 16, tone[0], "bold")]
        y += 28
        for a, d, r in rows:
            b += [t(16, y + 17, a, 16, INK, "bold"), t(344, y + 17, f"{r['ok']} / {r['n']}", 17, INK, "bold", "end"), t(16, y + 38, d, 15, MUTED)] + mark(16, 328, y + 47, 18, r, tone)
            y += 78
        y += 10
    save(name + "-mobile.svg", 360, y + 24, title, desc, b + [t(16, y + 8, foot, 15, MUTED)])


# 4. 좁혔을 때 틀린 이유 둘로 나누기
def narrow():
    title, sub = "틀린 이유 둘: 목록에 없었나, 있는데 틀렸나", "정답이 있는 질문 150개 (Sonnet 5.5, 1회)"
    c = S["models"]["sonnet"]["cond"]
    rows = []
    for k, a, d in [("all", "전부", "1,000개"), ("dept", "역할이 맞을 때", "200개"), ("wrong", "다른 부서 일일 때", "200개"), ("search-5", "검색 5개", "가까운 5개"), ("search-20", "검색 20개", "가까운 20개")]:
        ok, gone = c[k]["answer"]["ok"], c[k]["not_shown"]
        rows.append((a, d, ok, gone, 150 - ok - gone))
    desc = "Sonnet 5.5, 정답이 있는 질문 150개. " + " ".join(f"{a}: 맞음 {o}개, 목록에 없었음 {g}개, 있었는데 틀림 {w}개." for a, _, o, g, w in rows)
    seg = [(OK, "맞음"), (NO, "목록에 정답이 없었음"), (MID, "있었는데 틀림")]

    def stack(x0, w, y, h, vals):
        x, r = x0, []
        for (col, _), v in zip(seg, vals):
            if v:
                r += [box(x, y, max(3, w * v / 150 - 2), h, col, rx=3)]
                if w * v / 150 > 30:
                    r += [t(x + w * v / 300, y + h / 2 + 6, v, 16, "#fff", "bold", "middle")]
                x += w * v / 150
        return r
    b, y = head(960, title, sub), 92
    x = 28
    for col, n in seg:
        b += [box(x, y, 16, 16, col, rx=3), t(x + 24, y + 14, n, 16)]
        x += 60 + 17 * len(n)
    y += 34
    for a, d, *v in rows:
        b += [t(28, y + 19, a, 16.5, INK, "bold"), t(28, y + 40, d, 15, MUTED)] + stack(210, 470, y + 6, 30, v)
        b += [t(932, y + 28, f"맞음 {v[0]}, 없었음 {v[1]}, 틀림 {v[2]}", 16, INK, "normal", "end")]
        y += 54
    save("skillcount-narrow.svg", 960, y + 10, title, desc, b)
    b = [t(16, 32, "틀린 이유 둘", 19, INK, "bold"), t(16, 56, "정답 있는 질문 150개, Sonnet 5.5", 15, MUTED)]
    y = 74
    for col, n in seg:
        b += [box(16, y, 15, 15, col, rx=3), t(40, y + 13, n, 15)]
        y += 24
    y += 8
    for a, d, *v in rows:
        b += [t(16, y + 17, f"{a} ({d})", 16, INK, "bold")] + stack(16, 328, y + 27, 26, v)
        b += [t(16, y + 73, f"맞음 {v[0]}, 없었음 {v[1]}, 틀림 {v[2]}", 15, MUTED)]
        y += 88
    save("skillcount-narrow-mobile.svg", 360, y + 4, title, desc, b)


# 5. 질문 1,000개의 목록 비용
def cost():
    title, sub = "목록을 읽히는 비용: 질문 1,000개", "Sonnet 5.5, 도쿄 요금. 입력만 계산하고 캐시를 처음 쓰는 비용은 뺌"
    rows = [(a, d, S["cost"]["sonnet"][k]) for a, d, k in [("전부", "캐시 없음", "all"), ("전부", "캐시에서 읽음", "all-cache"), ("역할 200개", "캐시 없음", "dept"),
                                                          ("역할 200개", "캐시에서 읽음", "dept-cache"), ("검색 20개", "질문마다 달라 캐시 못 씀", "search-20"), ("검색 5개", "질문마다 달라 캐시 못 씀", "search-5")]]
    top = max(v for *_, v in rows)
    desc = "Sonnet 5.5로 질문 1,000개를 물을 때 목록의 입력 비용. " + " ".join(f"{a} {d} {v:.2f}달러." for a, d, v in rows)
    b, y = head(960, title, sub), 92
    for a, d, v in rows:
        b += [t(28, y + 19, a, 16.5, INK, "bold"), t(28, y + 40, d, 15, MUTED), box(250, y + 9, max(3, 560 * v / top), 24, OK if "읽음" in d else MID if "질문마다" in d else NO, rx=4), t(932, y + 28, f"${v:.2f}", 18, INK, "bold", "end")]
        y += 52
    save("skillcount-cost.svg", 960, y + 10, title, desc, b)
    b, y = head(360, "목록 비용: 질문 1,000개", "Sonnet 5.5, 도쿄 요금, 입력만"), 74
    for a, d, v in rows:
        b += [t(16, y + 17, a, 16, INK, "bold"), t(344, y + 17, f"${v:.2f}", 17, INK, "bold", "end"), t(16, y + 38, d, 15, MUTED), box(16, y + 47, max(3, 328 * v / top), 18, OK if "읽음" in d else MID if "질문마다" in d else NO, rx=4)]
        y += 78
    save("skillcount-cost-mobile.svg", 360, y + 4, title, desc, b)


# 6. 고르는 순서
def order():
    title, sub = "목록을 정하는 순서", "위에서부터 하나씩 확인합니다"
    steps = [("1. 이름을 코드로 확인한다", "고른 이름이 목록에 있는지 검사", "어떤 방법을 쓰든 항상"),
             ("2. 전부 보여 주고 잰다", "캐시를 켜고 정답률과 비용을 확인", "둘 다 괜찮으면 그대로 쓴다"),
             ("3. 역할로 좁힌다", "역할마다 같은 목록이라 캐시를 쓸 수 있다", "다른 부서 일이 드물 때 맞다"),
             ("4. 없음이면 넓혀 다시 찾는다", "전체에서 검색하거나 전부 보여 준다", "빠진 답을 되찾는다")]
    desc = " ".join(f"{a}: {b_}. {c}." for a, b_, c in steps)
    b, y = head(960, title, sub), 92
    for i, (a, d, r) in enumerate(steps):
        b += [box(28, y, 560, 70, OKB, OK), t(48, y + 30, a, 18, OK, "bold"), t(48, y + 54, d, 16), arrow(588, y + 35, 640, y + 35), box(642, y, 290, 70, PANEL, MUTED), t(787, y + 41, r, 16, INK, "normal", "middle")]
        if i < 3:
            b += [arrow(300, y + 70, 300, y + 94, OK)]
        y += 96
    save("skillcount-order.svg", 960, y, title, desc, b)
    b, y = head(360, title, sub), 74
    for i, (a, d, r) in enumerate(steps):
        b += [box(8, y, 344, 96, OKB, OK), t(22, y + 28, a, 16.5, OK, "bold"), t(22, y + 53, d, 15), t(22, y + 78, "→ " + r, 15, MUTED)]
        if i < 3:
            b += [arrow(180, y + 96, 180, y + 118, OK)]
        y += 120
    save("skillcount-order-mobile.svg", 360, y - 12, title, desc, b)


if __name__ == "__main__":
    ways()
    neighbors()
    H = S["models"]["haiku"]["cond"]
    SIZE = [("near-10", "10개", "이웃 5개 포함"), ("near-50", "50개", "이웃 5개 포함"), ("dept", "200개", "부서 전체"), ("all", "1,000개", "전부")]
    bars("skillcount-size", "목록이 길어지면 못 고를까", "Haiku 5.5, 반복해서 물어 다수결",
         [("정답이 있는 질문에서 맞힌 수", GREEN, [(a, d, H[k]["answer"]) for k, a, d in SIZE]),
          ("맞는 스킬이 없을 때 “없음”이라고 답한 수", YEL, [(a, d, H[k]["none"]) for k, a, d in SIZE])], "가로선은 95% 신뢰 구간")
    narrow()
    cost()
    order()
