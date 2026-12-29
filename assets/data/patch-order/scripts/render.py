#!/usr/bin/env python3
"""본문 그림 세 장을 데스크톱(960)과 모바일(360) 크기로 그린다. 숫자는 summary.json에서 읽는다.
사용: render.py <summary.json> <assets 폴더>"""
import json, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL = "#262724", "#5f615a", "#faf9f6", "#f1efe9"
GREEN, GREENB, RED, REDB, GOLD, GOLDB = "#2f5f51", "#dcebe4", "#a03c1c", "#f6e7de", "#7a5a00", "#f7edcf"


def t(x, y, s, size=16, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'
def box(x, y, w, h, fill, stroke="none", rx=12, sw=2):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
def arrow(x1, y1, x2, y2, c=INK):
    head = f"M{x2} {y2}l-6 -10h12z" if x1 == x2 else f"M{x2} {y2}l-10 -6v12z"
    end = f"{x2} {y2 - 8}" if x1 == x2 else f"{x2 - 8} {y2}"
    return f'<path d="M{x1} {y1}L{end}" stroke="{c}" stroke-width="2.6" fill="none"/><path d="{head}" fill="{c}"/>'
def card(x, y, w, h, fill, stroke, rows, step=27):
    """rows: (글, 크기, 색, 굵기). 상자 가운데에 줄을 쌓는다."""
    y0 = y + h / 2 - step * (len(rows) - 1) / 2 + 6
    return [box(x, y, w, h, fill, stroke)] + [t(x + w / 2, y0 + i * step, s, z, c, wt, "middle") for i, (s, z, c, wt) in enumerate(rows)]
def save(name, W, H, title, desc, body):
    (out / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
                            f'<rect width="{W}" height="{H:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8")


# 1. 이어 쓰면 달라지는 두 취약점
T1 = "하나씩 보면 '심각'이 아닌 두 취약점"
A = [("CVE-2025-49706", 17, INK, "bold"), ("CVSS 6.5 보통", 20, GOLD, "bold"), ("정상 사용자인 척하기", 16, INK, "normal")]
B = [("CVE-2025-49704", 17, INK, "bold"), ("CVSS 8.8 높음", 20, GOLD, "bold"), ("권한 있는 사용자의 코드 실행", 16, INK, "normal")]
C = [("둘을 이으면", 17, INK, "bold"), ("로그인 없이", 20, RED, "bold"), ("서버에서 코드 실행", 20, RED, "bold")]
D1 = "CVE-2025-49706은 CVSS 6.5 보통이고 정상 사용자인 척하는 취약점. CVE-2025-49704는 CVSS 8.8 높음이고 권한 있는 사용자가 코드를 실행하는 취약점. 둘을 이으면 로그인 없이 서버에서 코드를 실행. 9.0 이상만 급히 고치면 둘 다 다음 달로 밀림."
F1 = "9.0 이상만 급히 고치면 둘 다 다음 달로 밀립니다"
b = [t(28, 42, T1, 22, INK, "bold"), t(28, 69, "2025년 7월 SharePoint 서버 공격(CISA 경보)", 16, MUTED)]
b += card(24, 92, 264, 130, GOLDB, GOLD, A) + [t(312, 164, "+", 30, INK, "bold", "middle")] + card(336, 92, 264, 130, GOLDB, GOLD, B)
b += [arrow(610, 157, 660, 157)] + card(668, 92, 268, 130, REDB, RED, C) + [box(24, 242, 912, 48, PANEL), t(480, 272, F1, 18, INK, "bold", "middle")]
save("patchorder-chain.svg", 960, 310, T1, D1, b)
b = [t(16, 32, T1, 18, INK, "bold"), t(16, 56, "2025년 7월 SharePoint 서버 공격(CISA)", 15, MUTED)]
b += card(16, 72, 328, 112, GOLDB, GOLD, A) + [t(180, 212, "+", 28, INK, "bold", "middle")] + card(16, 222, 328, 112, GOLDB, GOLD, B)
b += [arrow(180, 340, 180, 368)] + card(16, 374, 328, 112, REDB, RED, C) + [box(16, 500, 328, 66, PANEL), t(180, 527, "9.0 이상만 급히 고치면", 16, INK, "bold", "middle"), t(180, 551, "둘 다 다음 달로 밀립니다", 16, INK, "bold", "middle")]
save("patchorder-chain-mobile.svg", 360, 582, T1, D1, b)

# 2. 같은 수를 고쳤을 때 미리 고친 개수
N, M = S["scored_targets"], S["main"]
R = [("1%", "전체의 1%만", "EPSS가 많음"), ("5%", "전체의 5%", "EPSS가 많음"),
     ("crit", "'심각'과 같은 수(약 14%)", "차이를 말할 수 없음"), ("high", "'높음' 이상과 같은 수(약 51%)", "CVSS가 많음")]
T2 = "같은 수를 고쳤을 때 미리 고친 개수"
v = lambda k, c: round(M[k][c])
D2 = f"1일의 NVD 스냅샷에 있었고 그 뒤 KEV에 새로 오른 {N}개 가운데. " + " ".join(f"{n}: CVSS 순서 {v(k, 'cvss')}개, EPSS 순서 {v(k, 'epss')}개, 무작위 기대치 {v(k, 'random')}개, {j}." for k, n, j in R)
def bars(x0, y, W, k, size):
    o = []
    for j, (c, name, col) in enumerate((("cvss", "CVSS", GOLD), ("epss", "EPSS", GREEN))):
        yy = y + j * 30; w = W * M[k][c] / N
        o += [t(x0, yy + 17, name, size, col, "bold"), box(x0 + 54, yy, W, 22, "#e6e3da", rx=4), box(x0 + 54, yy, w, 22, col, rx=4), t(x0 + 54 + W + 8, yy + 17, f"{v(k, c)}개", size, col, "bold")]
    rx = x0 + 54 + W * M[k]["random"] / N
    return o + [f'<path d="M{rx:.1f} {y - 4}V{y + 56}" stroke="{RED}" stroke-width="2.4" stroke-dasharray="5 4"/>']
b = [t(28, 42, T2, 22, INK, "bold"), t(28, 69, f"1일의 NVD 스냅샷에 있었고 그 뒤 KEV에 오른 {N}개 가운데(18개월 합계). 붉은 점선은 무작위 기대치", 16, MUTED)]
for i, (k, n, j) in enumerate(R):
    y = 86 + i * 88; b += [box(20, y, 920, 80, PANEL), t(36, y + 35, n, 17, INK, "bold"), t(36, y + 60, j, 16, MUTED)] + bars(330, y + 14, 480, k, 16)
save("patchorder-budget.svg", 960, 446, T2, D2, b)
b = [t(16, 32, T2, 18, INK, "bold"), t(16, 56, f"1일 목록에 있다가 KEV에 오른 {N}개 가운데", 15, MUTED), t(16, 78, "붉은 점선은 무작위로 골랐을 때의 기대치", 15, MUTED)]
for i, (k, n, j) in enumerate(R):
    y = 92 + i * 130; b += [box(12, y, 336, 122, PANEL), t(24, y + 27, n, 16, INK, "bold"), t(24, y + 49, j, 15, MUTED)] + bars(24, y + 60, 206, k, 15)
save("patchorder-budget-mobile.svg", 360, 616, T2, D2, b)

# 3. 새로 오른 KEV가 정렬 목록의 어디에 있었나
A_, L, m = S["new_kev_in_rounds"], S["published_after_cut"], M["crit"]
T3 = f"KEV에 새로 오른 {A_}개의 분류"
P = [(m["both"] + m["only_cvss"] + m["only_epss"], "하나 이상의 순서가 선택", f"둘 다 {m['both']}, CVSS만 {m['only_cvss']}, EPSS만 {m['only_epss']}", GREEN, GREENB, "두 순서를 함께 보기"),
     (m["neither"], "두 순서 모두 미선택", "점수로는 급해 보이지 않던 것", GOLD, GOLDB, "KEV에 오르면 바로 우선 대상"),
     (L, "정렬 목록에 없었음", "기준일 NVD 스냅샷에 없던 것", RED, REDB, "매달이 아니라 매일 보기")]
assert sum(p[0] for p in P) == A_
D3 = f"18개월 동안 매달 1일에 '심각'과 같은 수를 고른 결과. " + " ".join(f"{n}개: {a}({s}). 할 일: {w}." for n, a, s, _, _, w in P)
b = [t(28, 42, T3, 22, INK, "bold"), t(28, 69, "18개월 동안 매달 1일에 '심각'과 같은 수만 골랐을 때", 16, MUTED)]; x = 24
for n, a, s, c, f, w in P:
    wd = 912 * n / A_; b += [box(x, 88, wd - 4, 58, c, rx=6), t(x + wd / 2, 125, f"{n}개", 22, "#ffffff", "bold", "middle")]; x += wd
for i, (n, a, s, c, f, w) in enumerate(P):
    x = 24 + i * 308; b += card(x, 164, 296, 92, f, c, [(f"{n}개: {a}", 17, c, "bold"), (s, 16, INK, "normal")]) + [arrow(x + 148, 260, x + 148, 284, c), box(x, 290, 296, 46, PANEL), t(x + 148, 319, w, 17, INK, "bold", "middle")]
save("patchorder-split.svg", 960, 356, T3, D3, b)
b = [t(16, 32, T3, 18, INK, "bold"), t(16, 56, "매달 1일에 '심각'과 같은 수만 골랐을 때", 15, MUTED)]; y = 72
for n, a, s, c, f, w in P:
    h = 470 * n / A_; b += [box(16, y, 62, h - 6, c, rx=6), t(47, y + h / 2 + 3, f"{n}", 19, "#ffffff", "bold", "middle")]
    b += [t(92, y + 22, a, 17, c, "bold"), t(92, y + 46, s, 15), t(92, y + 70, "→ " + w, 15.5, INK, "bold")]; y += h
save("patchorder-split-mobile.svg", 360, y + 10, T3, D3, b)
