#!/usr/bin/env python3
"""Draw the article's six figures, each for desktop (960) and mobile (360). Numbers come from summary.json.
Usage: render.py <summary.json> <assets_dir>"""
import json, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL, GRID = "#262724", "#5f615a", "#faf9f6", "#f1efe9", "#deded6"
OK, OKB, NO, NOB, MID, MIDB = "#2f5f51", "#dcebe4", "#a03c1c", "#f6e7de", "#7a5a00", "#f7edcf"
TONE = {"ok": (OK, OKB), "no": (NO, NOB), "mid": (MID, MIDB), "gray": (MUTED, "#eceae3")}


def t(x, y, s, size=15, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'
def box(x, y, w, h, fill, stroke="none", rx=10, sw=2, dash=False):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{" stroke-dasharray=" + chr(34) + "6 5" + chr(34) if dash else ""}/>'
def lines(x, y, h, ls, size, color=INK, anchor="middle", rest="normal"):
    lh = size * 1.4; y0 = y + h / 2 - lh * (len(ls) - 1) / 2 + size * .36
    return [t(x, y0 + i * lh, l, size, color if i == 0 else INK, "bold" if i == 0 else rest, anchor) for i, l in enumerate(ls)]
def cell(x, y, w, h, tone, ls, size=15): c, b = TONE[tone]; return [box(x, y, w, h, b, c)] + lines(x + w / 2, y, h, ls, size, c)
def arrow(x1, y1, x2, y2, c=MUTED):
    head = f"M{x2} {y2}l-6 -10h12z" if x1 == x2 else f"M{x2} {y2}l-10 -6v12z"
    end = f"{x2} {y2 - 8}" if x1 == x2 else f"{x2 - 8} {y2}"
    return f'<path d="M{x1} {y1}L{end}" stroke="{c}" stroke-width="2.4" fill="none"/><path d="{head}" fill="{c}"/>'
def save(name, W, H, title, desc, body):
    (out / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
                            f'<rect width="{W}" height="{H:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8")


R = {}
for r in S["rows"]: R[(r["rules"], r["kind"])] = r
def title(m, a, s): return [t(16, 32, a, 20, INK, "bold"), t(16, 56, s, 15, MUTED)] if m else [t(28, 42, a, 22, INK, "bold"), t(28, 68, s, 16, MUTED)]
def cross(x, y): return f'<path d="M{x-9} {y-9}l18 18M{x+9} {y-9}l-18 18" stroke="{NO}" stroke-width="5" stroke-linecap="round"/>'
def two(name, T, sub, D, desk, H, mob, HM): save(f"dnsexfil-{name}.svg", 960, H, T, D, title(0, T, sub) + desk); save(f"dnsexfil-{name}-mobile.svg", 360, HM, T, D, title(1, T, sub) + mob)
def left(x, y, ls, size, lh=1.5): return [t(x, y + i * size * lh, l, size, c, w) for i, (l, c, w) in enumerate(ls)]

# ---- 1. the server is closed, one way is still open
T = "인터넷을 막은 서버에 남은 길"; D = "인터넷을 막은 서버에서 웹 접속(443), 다른 DNS 서버(53), HTTPS로 감싼 DNS(443)는 보안 그룹에서 막힌다. VPC 기본 DNS로 가는 조회는 보안 그룹을 거치지 않고 Route 53 VPC Resolver로 가며, Resolver가 도메인 주인의 DNS 서버에 이름 전체를 전달한다."
W3 = [("웹 접속", "example.com:443"), ("다른 DNS 서버", "1.1.1.1:53"), ("HTTPS로 감싼 DNS", "dns.google:443")]
b = [box(28, 100, 170, 330, PANEL, INK)] + lines(113, 120, 290, ["서버", "공인 IP 없음", "나가는 규칙은", "VPC 안 443만"], 17)
b += [box(410, 100, 24, 214, NOB, NO, 4), t(422, 92, "보안 그룹", 16, NO, "bold", "middle")]
for i, (a, q) in enumerate(W3):
    y = 124 + i * 72; b += [t(214, y + 8, a, 17, INK, "bold"), t(214, y + 30, q, 15, MUTED), f'<path d="M214 {y+42}H396" stroke="{NO}" stroke-width="2.4" stroke-dasharray="7 6"/>', cross(422, y + 34)]
b += [t(456, 214, "막힘", 20, NO, "bold"), t(214, 366, "VPC 기본 DNS", 17, OK, "bold"), arrow(200, 386, 456, 386, OK)]
b += cell(462, 340, 200, 92, "ok", ["Route 53", "VPC Resolver"], 18) + [arrow(664, 386, 726, 386, OK)] + cell(732, 340, 200, 92, "mid", ["도메인 주인의", "DNS 서버"], 18)
b += [t(695, 462, "물어본 이름 전체가 그대로 전달됨", 17, OK, "bold", "middle")]
m = [box(8, 72, 344, 62, PANEL, INK)] + lines(180, 72, 62, ["서버", "공인 IP 없음, 나가는 규칙은 VPC 안만"], 16); y = 146
for a, q in W3: m += [box(8, y, 344, 54, NOB, NO), t(20, y + 23, a, 16, INK, "bold"), t(20, y + 44, q, 15, MUTED), cross(270, y + 27), t(340, y + 33, "막힘", 16, NO, "bold", "end")]; y += 62
m += [t(16, y + 22, "VPC 기본 DNS만 열려 있음", 17, OK, "bold"), arrow(180, y + 32, 180, y + 58, OK)]; y += 62
m += cell(8, y, 344, 54, "ok", ["Route 53 VPC Resolver"], 17) + [arrow(180, y + 56, 180, y + 84, OK)]; y += 88
m += cell(8, y, 344, 54, "mid", ["도메인 주인의 DNS 서버"], 17) + [t(180, y + 82, "물어본 이름 전체가 전달됨", 16, OK, "bold", "middle")]
two("path", T, "같은 서버에서 네 가지 길을 확인한 결과", D, b, 486, m, y + 100)

# ---- 2. a name can carry data
T = "이름 속에 숨은 데이터"; D = "평소의 조회는 www.example.com이 어디인지 묻는다. 데이터를 실은 조회는 앞부분에 잘게 자른 조각을 넣는다. 도메인 주인의 DNS 서버는 답을 주지 않아도 물어본 이름을 통째로 받는다. 이름은 점과 점 사이 63자, 전체 253자까지다."
def name(x, y, parts, size):
    o = []
    for s, w, tone in parts: o += cell(x, y, w, 52, tone, [s], size); x += w + 8
    return o
b = [t(28, 116, "평소의 조회", 18, INK, "bold")] + name(28, 130, [("www", 110, "gray"), ("example.com", 240, "ok")], 19) + [t(420, 162, "“www의 주소가 어디인가요?”", 17)]
b += [t(28, 234, "데이터를 실은 조회", 18, NO, "bold")] + name(28, 248, [("잘라 낸 조각 1", 220, "no"), ("잘라 낸 조각 2", 220, "no"), ("조각 3", 90, "no"), ("example.com", 240, "ok")], 19)
b += [f'<path d="M28 314v12H574v-12" stroke="{NO}" stroke-width="2.2" fill="none"/>', t(301, 350, "묻는 쪽이 마음대로 쓰는 자리", 17, NO, "bold", "middle"), f'<path d="M582 314v12H822v-12" stroke="{OK}" stroke-width="2.2" fill="none"/>', t(702, 350, "이름을 받아 보는 주인", 17, OK, "bold", "middle")]
b += [box(28, 378, 904, 76, PANEL), t(48, 409, "답이 “없는 이름”이어도 조각은 이미 도착했습니다.", 18, INK, "bold"), t(48, 437, "점과 점 사이는 63자, 이름 전체는 253자까지입니다(RFC 1035).", 16, MUTED)]
m = [t(16, 90, "평소의 조회", 17, INK, "bold")] + name(8, 100, [("www", 90, "gray"), ("example.com", 246, "ok")], 17) + [t(16, 176, "“www의 주소가 어디인가요?”", 15), t(16, 216, "데이터를 실은 조회", 17, NO, "bold")]
m += name(8, 226, [("조각 1", 109, "no"), ("조각 2", 109, "no"), ("조각 3", 110, "no")], 17) + name(8, 286, [("example.com", 344, "ok")], 17)
m += [t(16, 364, "붉은 칸: 묻는 쪽이 마음대로 씀", 15.5, NO, "bold"), t(16, 388, "초록 칸: 이름을 받아 보는 주인", 15.5, OK, "bold"), box(8, 404, 344, 92, PANEL), t(20, 432, "“없는 이름”이라고 답해도", 16, INK, "bold"), t(20, 456, "조각은 이미 도착했습니다.", 16, INK, "bold"), t(20, 481, "한 칸 63자, 전체 253자까지", 15, MUTED)]
two("name", T, "물어보는 이름의 앞부분은 아무 글자나 됩니다", D, b, 476, m, 508)

# ---- 3. lists
T = "도메인 목록으로 막은 결과"
KIND = [("list-known", "금지한 도메인", "이미 아는 나쁜 이름"), ("list-new", "처음 보는 도메인", "목록에 없는 이름"), ("list-approved", "허락한 도메인", "업무에 쓰는 이름")]; COL = [("DENYLIST", "금지 목록"), ("ALLOWLIST", "허락 목록")]
def verdict(rules, kind): r = R[(rules, kind)]; n = r.get("blocked by our list rule", 0); return ("ok", "막음", f"{n}/{r['evaluated']}") if n == r["evaluated"] else ("no", "통과", f"막음 {n}/{r['evaluated']}")
D = "데이터를 실은 모양의 조회를 세 도메인으로 보낸 결과. " + " ".join(f"{a}: 규칙 없음은 통과, " + ", ".join(f"{cn} {verdict(c, k)[1]}({verdict(c, k)[2]})" for c, cn in COL) + "." for k, a, _ in KIND)
b = [t(x, 112, n, 18, INK, "bold", "middle") for x, n in ((406, "규칙 없음"), (606, "금지 목록"), (820, "허락 목록"))]; y = 128
for k, a, q in KIND:
    b += [t(28, y + 38, a, 19, INK, "bold"), t(28, y + 64, q, 16, MUTED)] + cell(312, y, 188, 88, "no", ["통과"], 19)
    for (c, _), x, w in zip(COL, (512, 712), (188, 220)): tone, s, q2 = verdict(c, k); b += cell(x, y, w, 88, tone, [s, q2], 18)
    y += 98
b += [t(28, y + 26, "허락 목록도 허락한 도메인 아래로 나가는 것은 막지 못합니다.", 17, NO, "bold")]
m = []; y = 74
for k, a, q in KIND:
    m += [box(8, y, 344, 138, PANEL), t(20, y + 27, a, 17, INK, "bold"), t(340, y + 27, q, 15, MUTED, "normal", "end")]
    for i, (n, (tone, s, q2)) in enumerate([("규칙 없음", ("no", "통과", " "))] + [(cn, verdict(c, k)) for c, cn in COL]):
        x = 16 + i * 111; col, bg = TONE[tone]; m += [box(x, y + 42, 106, 86, bg, col, 7, 1.5), t(x + 53, y + 63, n, 15, INK, "normal", "middle"), t(x + 53, y + 91, s, 18, col, "bold", "middle"), t(x + 53, y + 116, q2.replace("막음 ", ""), 15, INK, "normal", "middle")]
    y += 146
m += [t(16, y + 20, "허락한 도메인 아래로 나가는 것은", 15.5, NO, "bold"), t(16, y + 42, "허락 목록도 막지 못합니다.", 15.5, NO, "bold")]
two("lists", T, "숫자는 막은 조회 / 보낸 조회", D, b, 128 + 98 * 3 + 50, m, y + 58)

# ---- 4. detection
T = "모양을 보는 탐지의 결과"; LV = [("LOW", "LOW"), ("MEDIUM", "MEDIUM"), ("HIGH", "HIGH")]; pct = lambda v: f"{v*100:.0f}%" if v in (0, 1) or v * 100 >= 10 else f"{v*100:.1f}%"
ROW = [("숨긴 데이터 모양", "여러 조건을 섞음", "TUNNEL", "tunnel", 1), ("같은 모양, private zone", "VPC 안에서 답함", "TUNNEL", "tunnel-private", 2), ("무작위 도메인(.test)", "DGA 규칙", "DGA", "random-domain", 1),
       ("실제 서비스 이름", "웹, CDN, AWS", "TUNNEL", "real-all", 0), ("정상 모양의 이름", "길고 무작위로 보임", "TUNNEL", "shape", 0)]
D = " ".join(f"{a}({q}): 평가 {R[(u, k)]['evaluated']}개, " + ", ".join(f"{l} {pct(R[(u, k)]['alert rate ' + l])}" for l, _ in LV) + "." for a, q, u, k, _ in ROW)
SH = {"LOW": .42, "MEDIUM": .68, "HIGH": 1}
b = []; y = 92
for bad, head in ((1, "잡아야 하는 것: 막대가 길수록 좋음"), (0, "정상인 것: 막대가 짧을수록 좋음"), (2, "참고: VPC 밖으로 나가지 않는 이름")):
    b += [t(28, y + 18, head, 18, {1: OK, 0: NO, 2: MUTED}[bad], "bold")]; y += 32
    for a, q, u, k, w in ROW:
        if w != bad: continue
        r = R[(u, k)]; b += [t(28, y + 30, a, 17.5, INK, "bold"), t(28, y + 54, f"{q}, {r['evaluated']:,}개", 15, MUTED)]
        for i, (l, _) in enumerate(LV):
            v = r["alert rate " + l]; yy = y + 4 + i * 23; b += [t(402, yy + 15, l, 14.5, MUTED, "normal", "end"), box(412, yy, 440, 19, GRID, "none", 3), f'<rect x="412" y="{yy}" width="{440*v:.1f}" height="19" rx="3" fill="{OK if bad else NO}" opacity="{SH[l]}"/>', t(864, yy + 16, pct(v), 16.5, INK, "bold")]
        y += 84
    y += 10
H4 = y + 6; m = []; y = 70
for bad, head in ((1, "잡아야 하는 것: 길수록 좋음"), (0, "정상인 것: 짧을수록 좋음"), (2, "참고: VPC 밖으로 나가지 않음")):
    m += [t(16, y + 20, head, 17, {1: OK, 0: NO, 2: MUTED}[bad], "bold")]; y += 32
    for a, q, u, k, w in ROW:
        if w != bad: continue
        r = R[(u, k)]; m += [box(8, y, 344, 126, PANEL), t(18, y + 25, a, 16, INK, "bold"), t(18, y + 47, f"{q}, {r['evaluated']:,}개", 15, MUTED)]
        for i, (l, _) in enumerate(LV):
            v = r["alert rate " + l]; yy = y + 57 + i * 22; m += [t(18, yy + 14, l, 15, MUTED), box(92, yy, 196, 17, GRID, "none", 3), f'<rect x="92" y="{yy}" width="{196*v:.1f}" height="17" rx="3" fill="{OK if bad else NO}" opacity="{SH[l]}"/>', t(344, yy + 15, pct(v), 15.5, INK, "bold", "end")]
        y += 134
    y += 8
two("detect", T, "신뢰도 단계별로 경고한 비율", D, b, H4, m, y + 4)

# ---- 5. first match wins
T = "규칙 순서에 따라 달라지는 결과"; O = S["order"]
D = f"경고 규칙이 앞이면 조회는 경고만 남기고 통과해 뒤의 차단 규칙에 닿지 않는다(막음 {O['alert first']}). 차단 규칙이 앞이면 막힌다(막음 {O['block first']})."
def lane(x, y, w, first, second, end, tone, note):
    o = cell(x, y, w, 58, first[0], [first[1]], 17) + [arrow(x + w / 2, y + 60, x + w / 2, y + 86, TONE[tone][0])] + cell(x, y + 90, w, 70, tone, [end, note], 17)
    return o + [box(x, y + 188, w, 58, "#eceae3", GRID, 10, 2, True)] + lines(x + w / 2, y + 188, 58, [second[1], "닿지 않음"], 16, MUTED)
b = [t(248, 112, "경고가 앞", 19, NO, "bold", "middle"), t(712, 112, "차단이 앞", 19, OK, "bold", "middle")]
b += lane(78, 128, 340, ("mid", "1. ALERT: 일치, 여기서 끝"), ("", "2. BLOCK", 0), "통과함", "no", f"막음 {O['alert first']}") + lane(542, 128, 340, ("ok", "1. BLOCK: 일치, 여기서 끝"), ("", "2. ALERT", 0), "막음", "ok", O['block first'])
m = [t(180, 90, "경고가 앞", 18, NO, "bold", "middle")] + lane(8, 102, 344, ("mid", "1. ALERT: 일치, 여기서 끝"), ("", "2. BLOCK", 0), "통과함", "no", f"막음 {O['alert first']}") + [t(180, 392, "차단이 앞", 18, OK, "bold", "middle")] + lane(8, 404, 344, ("ok", "1. BLOCK: 일치, 여기서 끝"), ("", "2. ALERT", 0), "막음", "ok", O['block first'])
two("order", T, "같은 이름, 같은 규칙 두 개, 순서만 바꿈", D, b, 402, m, 668)

# ---- 6. layers
T = "빈틈을 메우는 네 겹"
Q = [("1", "다른 길 막기", "보안 그룹", "53번과 DoH 서버로 나가는 길을 닫음", "조회가 모두 한곳을 지나게 함"), ("2", "허락 목록", "DNS Firewall", "업무에 쓰는 도메인만 통과", "처음 보는 도메인을 막음"), ("3", "모양 탐지", "DNS Firewall Advanced", "ALERT로 오탐을 본 뒤 HIGH부터 BLOCK", "허락한 도메인 아래의 유출도 살핌"), ("4", "기록에서 찾기", "Resolver 조회 기록", "한 도메인에 다른 이름을 몇 개 물었나", "탐지가 놓친 것을 사람이 확인")]
D = " ".join(f"{n}. {a}({w}): {x}. {y_}." for n, a, w, x, y_ in Q)
b = []; y = 92
for i, (n, a, w, x, z) in enumerate(Q): b += [box(28, y, 904, 84, OKB if i % 2 == 0 else PANEL, OK if i % 2 == 0 else GRID), f'<circle cx="68" cy="{y+42}" r="21" fill="{OK}"/>', t(68, y + 49, n, 19, BG, "bold", "middle"), t(106, y + 37, a, 19, INK, "bold"), t(106, y + 63, w, 15.5, MUTED), t(352, y + 37, x, 17, INK, "bold"), t(352, y + 63, z, 16, MUTED)]; y += 94
m = []; ym = 74
for i, (n, a, w, x, z) in enumerate(Q): m += [box(8, ym, 344, 118, OKB if i % 2 == 0 else PANEL, OK if i % 2 == 0 else GRID), f'<circle cx="30" cy="{ym+25}" r="14" fill="{OK}"/>', t(30, ym + 31, n, 16, BG, "bold", "middle"), t(52, ym + 31, a, 17, INK, "bold"), t(20, ym + 56, w, 15, MUTED), t(20, ym + 80, x, 15.5, INK, "bold"), t(20, ym + 103, z, 15, MUTED)]; ym += 126
two("layers", T, "한 겹이 놓친 것을 다음 겹에서 봅니다", D, b, y + 8, m, ym + 4)
