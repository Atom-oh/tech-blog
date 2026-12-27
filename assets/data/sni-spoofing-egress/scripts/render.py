#!/usr/bin/env python3
"""본문 그림을 데스크톱(960)과 모바일(360)로 그린다. 측정한 숫자는 summary.json에서 읽는다.
사용법: render.py <summary.json> <assets 폴더>"""
import json, math, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
MONO = "'JetBrains Mono', 'SFMono-Regular', Consolas, 'Noto Sans Mono CJK KR', monospace"
INK, MUTED, BG, PANEL, LINE = "#262724", "#5f615a", "#faf9f6", "#f1efe9", "#cfcdc4"
OK, NO, MID, BLUE = ("#2f5f51", "#dcebe4"), ("#a03c1c", "#f6e7de"), ("#7a5a00", "#f7edcf"), ("#2b5578", "#e0eaf2")
GRAY = (MUTED, "#eceae3"); alts = {}


def t(x, y, s, size=16, color=INK, weight="normal", anchor="start", mono=False):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}"' + (f' font-family="{MONO}"' if mono else "") + f'>{e(s)}</text>'


def box(x, y, w, h, fill, stroke="none", sw=2, rx=10):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def card(x, y, w, h, tone, head, rest=(), size=17, small=15):
    c, b = tone; lh = small * 1.45; top = y + h / 2 - (size + lh * len(rest)) / 2 + size * .85
    return [box(x, y, w, h, b, c), t(x + w / 2, top, head, size, c, "bold", "middle")] + [t(x + w / 2, top + lh * (i + 1), s, small, INK, "normal", "middle") for i, s in enumerate(rest)]


def line(x1, y1, x2, y2, c=LINE, w=2, dash=""):
    return f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{c}" stroke-width="{w}"' + (f' stroke-dasharray="{dash}"' if dash else "") + "/>"


def arrow(x1, y1, x2, y2, c=MUTED):
    a = math.atan2(y2 - y1, x2 - x1); p = [(x2, y2)] + [(x2 - 11 * math.cos(a + d), y2 - 11 * math.sin(a + d)) for d in (.5, -.5)]
    return line(x1, y1, x2 - 9 * math.cos(a), y2 - 9 * math.sin(a), c, 2.4) + '<path d="M' + "L".join(f"{x:.1f} {y:.1f}" for x, y in p) + f'z" fill="{c}"/>'


def save(name, w, h, title, desc, body):
    flat = []
    for b in body: flat += b if isinstance(b, list) else [b]
    (out / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
                            f'<rect width="{w}" height="{h:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(flat) + "\n</svg>\n", encoding="utf-8")
    alts[name] = (w, round(h), desc)


# ---- 1. 실험 구성: 경로와 라우팅 테이블
T = "나가는 길과 돌아오는 길이 모두 방화벽을 지나는 구성"
D = ("한 VPC 안에 새로 만든 서브넷 세 개. 시험 서버 서브넷의 라우팅 테이블은 0.0.0.0/0을 방화벽 엔드포인트로 보낸다. 방화벽 서브넷은 0.0.0.0/0을 NAT 게이트웨이로 보낸다. "
     "NAT 서브넷은 0.0.0.0/0을 인터넷 게이트웨이로 보내고, 시험 서버의 대역은 방화벽 엔드포인트로 되돌린다. DNS 조회는 방화벽을 지나지 않고 Route 53 Resolver로 가며, 방화벽은 Resolver의 답을 참조한다.")
NODES = [("시험 서버 서브넷", "출발 IP 5개", "0.0.0.0/0 → 방화벽", GRAY), ("방화벽 서브넷", "Network Firewall", "0.0.0.0/0 → NAT", BLUE), ("NAT 서브넷", "NAT 게이트웨이", "", GRAY)]
b = [t(28, 42, T, 22, INK, "bold"), t(28, 69, "새 서브넷과 새 라우팅 테이블만 사용. 기존 라우팅은 그대로", 16, MUTED)]
for i, (n, w, r, c) in enumerate(NODES):
    x = 28 + i * 262
    b += [box(x, 200, 216, 178, "#ffffff", c[0]), t(x + 108, 228, n, 16, MUTED, "normal", "middle"), card(x + 16, 242, 184, 52, c, w, (), 17)]
    if r: b += [t(x + 108, 322, "라우팅 테이블", 14, MUTED, "normal", "middle"), t(x + 108, 346, r, 15, INK, "bold", "middle")]
b += [t(660, 318, "0.0.0.0/0 → 인터넷", 15, INK, "bold", "middle"), t(660, 341, "서버 대역 → 방화벽", 15, OK[0], "bold", "middle"), t(660, 363, "돌아오는 길", 14, MUTED, "normal", "middle")]
b += [card(826, 236, 110, 64, GRAY, "목적지", ("443",), 17)] + [arrow(244, 262, 288, 262, INK), arrow(506, 262, 550, 262, INK), arrow(768, 262, 824, 262, INK), arrow(550, 282, 506, 282, OK[0]), arrow(288, 282, 244, 282, OK[0]), arrow(824, 282, 768, 282, OK[0])]
b += [card(28, 96, 216, 58, MID, "Route 53 Resolver", (), 17), arrow(136, 200, 136, 156, MID[0]), t(150, 184, "DNS 조회", 15, MID[0], "bold"),
      box(330, 96, 176, 58, MID[1], MID[0]), t(418, 121, "조회된 IP 기록", 17, MID[0], "bold", "middle"), t(418, 142, "이름 → IP, AZ별", 14, INK, "normal", "middle"), arrow(244, 125, 328, 125, MID[0]), arrow(418, 154, 418, 198, MID[0]), t(430, 184, "참조", 15, MID[0], "bold")]
save("sniegress-path.svg", 960, 400, T, D, b)
b = [t(16, 32, "왕복이 방화벽을 지나는 구성", 19, INK, "bold"), t(16, 56, "새 서브넷과 새 라우팅 테이블만 사용", 15, MUTED)]
b += [card(16, 74, 150, 56, MID, "Resolver", ("DNS 답",), 16, 14), card(202, 74, 142, 56, MID, "조회된 IP 기록", ("이름 → IP, AZ별",), 16, 14), arrow(166, 102, 200, 102, MID[0])]
for i, (n, w, r, c) in enumerate(NODES):
    y = 160 + i * 116
    b += [box(16, y, 328 if i else 244, 88, "#ffffff", c[0]), t(30, y + 26, w, 17, c[0] if c is BLUE else INK, "bold"), t(330, y + 26, n, 14, MUTED, "normal", "end") if i else t(30, y + 76, n, 14, MUTED)]
    b += [t(30, y + 54, r, 15)] if r else [t(30, y + 52, "0.0.0.0/0 → 인터넷", 15), t(30, y + 75, "서버 대역 → 방화벽 (돌아오는 길)", 15, OK[0], "bold")]
    b += [arrow(150, y + 88, 150, y + 114, INK), arrow(210, y + 114, 210, y + 88, OK[0])]
b += [arrow(60, 160, 60, 132, MID[0]), arrow(300, 130, 300, 274, MID[0]), t(293, 208, "참조", 14, MID[0], "bold", "end"), card(16, 508, 328, 44, GRAY, "목적지 443", (), 16)]
save("sniegress-path-mobile.svg", 360, 568, T, D, b)

# ---- 2. 연결 하나에서 검사가 일어나는 두 시점
T = "연결 하나를 막을 수 있는 두 시점"
D = ("첫 패킷 SYN에서는 목적지 IP만 보인다. 정책의 Resolved IP Validation이 이때, 그 IP가 어떤 이름으로든 조회된 적이 있는지 본다. TCP 연결 뒤 ClientHello에서 SNI가 보인다. "
     "SNI 규칙은 이름만 비교하고, aws_route_53_resolved_domain을 더한 규칙은 목적지 IP가 그 이름으로 조회됐는지까지 본다.")
b = [t(28, 42, T, 22, INK, "bold"), line(150, 92, 150, 372, INK, 3), line(810, 92, 810, 372, INK, 3), t(150, 80, "시험 서버", 17, INK, "bold", "middle"), t(810, 80, "목적지", 17, INK, "bold", "middle"), box(330, 66, 300, 320, BLUE[1], BLUE[0]), t(480, 90, "Network Firewall", 16, BLUE[0], "bold", "middle")]
b += [arrow(152, 134, 328, 134, INK), t(240, 124, "SYN", 16, INK, "bold", "middle"), t(240, 156, "목적지 IP", 15, MUTED, "normal", "middle"), arrow(630, 134, 808, 134, INK),
      card(346, 102, 268, 74, OK, "① 정책: IP 검증", ("아무 이름으로든 조회된 IP인가?",), 17, 15), arrow(808, 208, 152, 208, MUTED), box(420, 194, 120, 28, BLUE[1], "none"), t(480, 214, "SYN-ACK", 15, MUTED, "normal", "middle"),
      arrow(152, 282, 328, 282, INK), t(240, 272, "ClientHello", 16, INK, "bold", "middle"), t(240, 304, "SNI", 15, MUTED, "normal", "middle"), arrow(630, 282, 808, 282, INK),
      card(346, 236, 268, 60, MID, "② 규칙: SNI", ("허용한 이름인가?",), 17, 15), card(346, 304, 268, 70, OK, "② 규칙: SNI + 조회 이름", ("이 IP가 그 이름으로 조회됐나?",), 17, 15)]
save("sniegress-checks.svg", 960, 404, T, D, b)
b = [t(16, 32, T, 19, INK, "bold"), box(8, 50, 344, 142, PANEL), t(22, 78, "SYN", 18, INK, "bold"), t(338, 78, "보이는 것: 목적지 IP", 15, MUTED, "normal", "end"), card(20, 92, 320, 86, OK, "① 정책: IP 검증", ("아무 이름으로든", "조회된 적이 있는 IP인가?"), 17, 15)]
b += [arrow(180, 192, 180, 216, INK), box(8, 218, 344, 226, PANEL), t(22, 246, "ClientHello", 18, INK, "bold"), t(338, 246, "보이는 것: SNI", 15, MUTED, "normal", "end"), card(20, 260, 320, 66, MID, "② 규칙: SNI", ("허용한 이름인가?",), 17, 15), card(20, 338, 320, 92, OK, "② 규칙: SNI + 조회 이름", ("허용한 이름이고,", "이 IP가 그 이름으로 조회됐나?"), 17, 15)]
save("sniegress-checks-mobile.svg", 360, 460, T, D, b)

# ---- 3. 정답표: 측정한 통과와 막힘
M = S["matrix"]
def cell(case, cond):
    """(통과 수, 막힌 수, 막힌 시점)"""
    r = M[f"{case} | {cond}"]; b = {k: v for k, v in r.items() if k.startswith("blocked")}
    assert len(b) <= 1 and sum(r.values()) == r.get("reached", 0) + sum(b.values()), (case, cond, r)
    return r.get("reached", 0), sum(b.values()), {"blocked-syn": "SYN", "blocked-hello": "ClientHello"}.get(next(iter(b), ""), "")
CASES = [("1 허용한 이름", "허용한 이름, 정상 연결", "example.com → 그 이름의 IP", True), ("2 허용하지 않은 이름", "허용하지 않은 이름", "example.org → 그 이름의 IP", False),
         ("3 다른 서버, 조회 없음", "SNI 위조, 조회 안 된 IP", "example.com → 다른 서버 3곳", False), ("4 다른 서버, 조회한 뒤", "SNI 위조, 조회된 IP", "같은 서버의 진짜 이름을 먼저 조회", False),
         ("5b 같은 IP의 다른 이름", "같은 IP의 다른 이름", "www.example.com → 같은 IP", False)]
COLS = [("sni", "SNI만", "규칙"), ("policy", "SNI + 정책 검증", "정책 설정"), ("rule", "SNI + 조회 이름", "정책 설정 + 규칙")]
def verdict(case, cond, want):
    p, n, at = cell(case, cond); good = (p > 0) == want and not (p and n)
    return (OK if good else NO), ("통과" if p else "막음") + ("" if good else " · 샘"), f"{p or n}/{p + n}" + (f" · {at}" if n else "")
T = "같은 연결을 세 가지 규칙으로 거른 결과"
D = "조건별 결과. " + " ".join(f"{h}: " + ", ".join(f"{c} {verdict(k, i, w)[1]} {verdict(k, i, w)[2]}" for i, c, _ in COLS) + "." for k, h, _, w in CASES) + " 막지 않는 대조군에서는 모두 통과했다."
b = [t(28, 42, T, 22, INK, "bold"), t(28, 69, "초록 = 원하는 결과, 빨강 = 막아야 하는데 통과", 16, MUTED)]
for j, (_, c, s) in enumerate(COLS): b += [t(456 + j * 188, 106, c, 17, INK, "bold", "middle"), t(456 + j * 188, 128, s, 14, MUTED, "normal", "middle")]
for i, (k, h, s, w) in enumerate(CASES):
    y = 142 + i * 74
    b += [line(28, y, 932, y), t(28, y + 32, h, 17, INK, "bold"), t(28, y + 56, s, 15, MUTED)] + [card(368 + j * 188, y + 7, 176, 60, *verdict(k, c, w)[:2], (verdict(k, c, w)[2],), 17, 15) for j, (c, _, _) in enumerate(COLS)]
save("sniegress-matrix.svg", 960, 142 + 74 * 5 + 18, T, D, b)
b = [t(16, 32, "세 가지 규칙의 결과", 19, INK, "bold"), t(16, 56, "빨강 = 막아야 하는데 통과", 15, MUTED)]
for i, (k, h, s, w) in enumerate(CASES):
    y = 72 + i * 162; b += [box(8, y, 344, 152, PANEL), t(20, y + 26, h, 17, INK, "bold"), t(20, y + 48, s, 14, MUTED)]
    for j, (c, n, _) in enumerate(COLS): v = verdict(k, c, w); b += [t(68 + j * 112, y + 72, ("SNI만", "+ 정책 검증", "+ 조회 이름")[j], 14, INK, "normal", "middle"), card(16 + j * 112, y + 80, 104, 64, v[0], v[1], v[2].split(" · "), 15, 13)]
save("sniegress-matrix-mobile.svg", 360, 72 + 162 * 5 + 6, T, D, b)

# ---- 4. 조회 기록 한 줄이 바꾸는 판정
T = "조회 한 번이 바꾸는 판정"
D = ("SNI는 example.com, 목적지는 www.howsmyssl.com의 IP 34.71.45.200인 같은 연결. 조회 기록에 이 IP가 없을 때는 정책 검증과 이름별 규칙이 모두 막는다. "
     "VPC의 누군가 www.howsmyssl.com을 조회하면 기록에 한 줄이 생긴다. 정책 검증은 기록에 있는 IP라 통과시키고, 이름별 규칙은 example.com으로 조회된 IP가 아니라 막는다.")
STEPS = [("1. 아무도 조회하지 않음", [("example.com", "104.20.23.154")], ("막음", OK, "기록에 없는 IP"), ("막음", OK, "기록에 없는 IP")),
         ("2. 누군가 진짜 이름을 조회함", [("example.com", "104.20.23.154"), ("www.howsmyssl.com", "34.71.45.200")], ("통과 · 샘", NO, "기록에 있는 IP"), ("막음", OK, "example.com의 IP가 아님"))]
b = [t(28, 42, T, 22, INK, "bold"), t(28, 69, "같은 연결: SNI example.com → 34.71.45.200 (www.howsmyssl.com의 서버)", 16, MUTED)]
for i, (h, rows_, p, r) in enumerate(STEPS):
    x = 28 + i * 462; b += [box(x, 88, 442, 304, "#ffffff", LINE), t(x + 18, 118, h, 18, INK, "bold"), t(x + 18, 146, "조회된 IP 기록", 15, MID[0], "bold"), box(x + 18, 156, 406, 74, MID[1])]
    for j, (n, ip) in enumerate(rows_): hot = j == 1; b += [t(x + 32, 183 + j * 30, n, 15, NO[0] if hot else INK, "bold" if hot else "normal", "start", True), t(x + 410, 183 + j * 30, ip, 15, NO[0] if hot else INK, "bold" if hot else "normal", "end", True)]
    b += [t(x + 116, 258, "정책 검증", 16, INK, "bold", "middle"), t(x + 116, 280, "기록에 있나?", 15, MUTED, "normal", "middle"), card(x + 18, 294, 196, 80, p[1], p[0], (p[2],), 18, 15),
          t(x + 326, 258, "이름별 규칙", 16, INK, "bold", "middle"), t(x + 326, 280, "그 이름으로 있나?", 15, MUTED, "normal", "middle"), card(x + 228, 294, 196, 80, r[1], r[0], (r[2],), 18, 15)]
save("sniegress-record.svg", 960, 412, T, D, b)
b = [t(16, 32, T, 19, INK, "bold"), t(16, 56, "SNI example.com → 34.71.45.200", 15, MUTED)]
for i, (h, rows_, p, r) in enumerate(STEPS):
    y = 72 + i * 274; b += [box(8, y, 344, 264, "#ffffff", LINE), t(20, y + 28, h, 17, INK, "bold"), t(20, y + 54, "조회된 IP 기록", 14, MID[0], "bold"), box(18, y + 62, 324, 64, MID[1])]
    for j, (n, ip) in enumerate(rows_): hot = j == 1; b += [t(26, y + 86 + j * 27, n, 13.5, NO[0] if hot else INK, "bold" if hot else "normal", "start", True), t(334, y + 86 + j * 27, ip, 13.5, NO[0] if hot else INK, "bold" if hot else "normal", "end", True)]
    b += [t(98, y + 150, "정책 검증", 16, INK, "bold", "middle"), t(98, y + 171, "기록에 있나?", 14, MUTED, "normal", "middle"), card(18, y + 182, 158, 68, p[1], p[0], (p[2],), 16, 14),
          t(262, y + 150, "이름별 규칙", 16, INK, "bold", "middle"), t(262, y + 171, "그 이름으로 있나?", 14, MUTED, "normal", "middle"), card(184, y + 182, 158, 68, r[1], r[0], (r[2].replace("example.com의 IP가 아님", "다른 이름의 IP"),), 16, 14)]
save("sniegress-record-mobile.svg", 360, 626, T, D, b)

# ---- 5. ECH: 방화벽이 보는 이름과 실제로 가는 곳
def ech(run, case, cond):
    r = {}
    for k, v in S[run].items():
        c, _, d = k.split(" | ")
        if c == case and d == cond:
            for o, n in v.items(): r[o] = r.get(o, 0) + n
    (o, n), = r.items(); return ("통과" if o == "reached" else "막음"), f"{n}/{n}"
A1, A2 = ech("ech-2", "바깥 이름만 허용, ECH", "rule"), ech("ech-3", "바깥 이름만 허용, ECH", "rule")
T = "ECH를 쓸 때 방화벽이 보는 이름"
SIDE = [("바깥 이름만 허용한 목록", "public.tls-ech.dev", "tls-ech.dev", "막아야 하는 안쪽 이름이 나감", NO, [("SNI만", ech("ech-3", "바깥 이름만 허용, ECH", "sni")), ("정책 검증", ech("ech-3", "바깥 이름만 허용, ECH", "policy")), ("이름별 규칙", A2)]),
        ("안쪽 이름만 허용한 목록", "cloudflare-ech.com", "crypto.cloudflare.com", "허용한 이름인데 막힘", MID, [("SNI만", ech("ech-3", "안쪽 이름만 허용, ECH", "sni")), ("정책 검증", ech("ech-3", "안쪽 이름만 허용, ECH", "policy")), ("이름별 규칙", ech("ech-3", "안쪽 이름만 허용, ECH", "rule"))])]
D = " ".join(f"{h}: 방화벽에 보이는 이름은 {o}이고 실제로는 {i}에 닿으려 한다. {w}. " + ", ".join(f"{n} {v[0]} {v[1]}" for n, v in rs) + "." for h, o, i, w, _, rs in SIDE) + f" 바깥 이름을 아무도 조회하지 않았을 때 이름별 규칙은 {A1[0]} {A1[1]}."
b = [t(28, 42, T, 22, INK, "bold"), t(28, 69, "안쪽 이름은 암호화되고 바깥 이름만 평문으로 나감", 16, MUTED)]
for i, (h, o, n, w, c, rs) in enumerate(SIDE):
    x = 28 + i * 462; b += [box(x, 88, 442, 298, "#ffffff", LINE), t(x + 18, 118, h, 18, INK, "bold"), box(x + 18, 132, 406, 104, PANEL), t(x + 32, 158, "방화벽이 보는 SNI (바깥)", 14, MUTED), t(x + 32, 181, o, 17, BLUE[0], "bold", "start", True), box(x + 28, 192, 386, 36, "#e3e1d9", MUTED, 1.5, 6), t(x + 38, 215, "암호화됨:", 14, MUTED), t(x + 108, 215, n, 16, INK, "bold", "start", True), t(x + 221, 264, w, 17, c[0], "bold", "middle")]
    b += [card(x + 18 + j * 138, 280, 130, 88, c, v[0], (v[1], k), 18, 15) for j, (k, v) in enumerate(rs)]
save("sniegress-ech.svg", 960, 406, T, D, b)
b = [t(16, 32, T, 19, INK, "bold"), t(16, 56, "바깥 이름만 평문으로 나감", 15, MUTED)]
for i, (h, o, n, w, c, rs) in enumerate(SIDE):
    y = 72 + i * 278; b += [box(8, y, 344, 268, "#ffffff", LINE), t(20, y + 28, h, 17, INK, "bold"), box(18, y + 40, 324, 102, PANEL), t(28, y + 63, "방화벽이 보는 SNI (바깥)", 14, MUTED), t(28, y + 85, o, 16, BLUE[0], "bold", "start", True), box(24, y + 98, 312, 36, "#e3e1d9", MUTED, 1.5, 6), t(32, y + 121, "암호화됨:", 13, MUTED), t(94, y + 121, n, 15, INK, "bold", "start", True), t(180, y + 168, w, 16, c[0], "bold", "middle")]
    b += [card(18 + j * 110, y + 180, 104, 78, c, v[0], (v[1], k), 16, 14) for j, (k, v) in enumerate(rs)]
save("sniegress-ech-mobile.svg", 360, 628, T, D, b)

# ---- 6. 도입 순서
T = "오탐을 고치며 켜는 순서"
ORDER = [("준비", "빈 DNS Firewall 규칙 그룹 연결", "조회를 막지 않음. 기록은 아직 없음", GRAY, "위조 통과"), ("ALERT", "정책 검증을 기록만", "조회 기록 시작. 로그의 false를 고침", MID, "위조 통과, 로그에 false"),
         ("규칙", "허용 목록에 조회 이름 조건", "이름과 IP가 맞지 않으면 막힘", BLUE, "TLS 위조 막음"), ("REJECT", "정책 검증으로 막기", "첫 패킷에서, TLS가 아니어도 막힘", OK, "조회 안 된 IP 모두 막음")]
D = "네 단계. " + " ".join(f"{i + 1}. {h}: {a}. {s}. 상태: {r}." for i, (h, a, s, _, r) in enumerate(ORDER))
b = [t(28, 42, T, 22, INK, "bold"), t(28, 69, "단계마다 위조 연결이 어떻게 되는지 확인하며 진행", 16, MUTED)]
for i, (h, a, s, c, r) in enumerate(ORDER):
    y = 88 + i * 76; b += [card(28, y, 150, 60, c, f"{i + 1}. {h}", (), 18), t(200, y + 26, a, 17, INK, "bold"), t(200, y + 50, s, 15, MUTED), box(660, y + 6, 272, 48, PANEL), t(796, y + 36, r, 15, INK, "bold", "middle")]
    if i < 3: b += [arrow(103, y + 60, 103, y + 75, MUTED)]
save("sniegress-order.svg", 960, 88 + 76 * 4 + 6, T, D, b)
b = [t(16, 32, "오탐을 고치며 켜는 순서", 19, INK, "bold")]
for i, (h, a, s, c, r) in enumerate(ORDER):
    y = 50 + i * 130; b += [box(8, y, 344, 116, "#ffffff", c[0]), t(20, y + 28, f"{i + 1}. {h}", 17, c[0], "bold"), t(20, y + 53, a, 16, INK, "bold"), t(20, y + 76, s, 14.5, MUTED), t(20, y + 101, "→ " + r, 15, INK, "bold")]
    if i < 3: b += [arrow(180, y + 116, 180, y + 129, MUTED)]
save("sniegress-order-mobile.svg", 360, 50 + 130 * 4 - 4, T, D, b)

(out / "data/sni-spoofing-egress/figures.json").write_text(json.dumps(alts, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
