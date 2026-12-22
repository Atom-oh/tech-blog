#!/usr/bin/env python3
"""Draw remaining lifetime of the token a running Pod gets, over time. Usage: render_renew.py <results_dir> <out_dir>"""
import gzip, json, os, sys
from render_flow import FONT, INK, MUTED, BG, ORANGE, GREEN, BLUE, RED, text
R, O = sys.argv[1:3]
p = f"{R}/2-watch-main.jsonl"
rows = [json.loads(l) for l in (open(p) if os.path.exists(p) else gzip.open(p + ".gz", "rt"))]; t0 = rows[0]["t"]
def series(src): return [(r["t"] - t0, r["exp"] - r["t"], r["jti"]) for r in rows if r["src"] == src and r.get("got")]
sock, sts = series("socket"), series("sts"); end = sock[-1][0]
sw = [(b[0], a[1], b[1]) for a, b in zip(sock, sock[1:]) if a[2] != b[2]]     # time, remaining before and after

def draw(W, H, L, T, PW, PH, fs, tick, mob):
    X = lambda s: L + PW * s / end; Y = lambda v: T + PH * (1 - v / 3900); s = []
    for v in (0, 15, 30, 45, 60): s += [f'<line x1="{L}" y1="{Y(v*60):.1f}" x2="{L+PW}" y2="{Y(v*60):.1f}" stroke="#e2e1da"/>', text(L - 8, round(Y(v * 60) + 4, 1), f"{v}분", fs, MUTED, anchor="end")]
    m = 0
    while m * 60 <= end: s.append(text(round(X(m * 60), 1), T + PH + 20, f"{m // 60}시간" if m and m % 60 == 0 else f"{m}분" if m else "0", fs, MUTED, anchor="middle")); m += tick
    segs, cur = [], [sock[0]]
    for a, b in zip(sock, sock[1:]):
        if a[2] != b[2]: segs.append(cur); cur = []
        cur.append(b)
    segs.append(cur)
    for g in segs: s.append(f'<path d="M{X(g[0][0]):.1f} {Y(g[0][1]):.1f}L{X(g[-1][0]):.1f} {Y(g[-1][1]):.1f}" stroke="{BLUE}" stroke-width="3" stroke-linecap="round"/>')
    for a, b in zip(segs, segs[1:]): s.append(f'<path d="M{X(a[-1][0]):.1f} {Y(a[-1][1]):.1f}L{X(b[0][0]):.1f} {Y(b[0][1]):.1f}" stroke="{BLUE}" stroke-width="1.5" stroke-dasharray="3 4"/><circle cx="{X(b[0][0]):.1f}" cy="{Y(b[0][1]):.1f}" r="4.5" fill="{BLUE}"/>')
    s.append(f'<path d="M{X(0):.1f} {Y(300):.1f}H{X(end):.1f}" stroke="{ORANGE}" stroke-width="3" stroke-linecap="round"/>')
    s.append(text(L + PW, round(Y(300) - 9, 1), "경로 A(STS): 부를 때마다 새 토큰, 항상 약 5분" if not mob else "경로 A(STS): 늘 약 5분", fs + 1, ORANGE, "bold", "end"))
    return s
def svg(W, H, body, mob):
    lo, hi = min(b for _, b, _ in sw) / 60, max(b for _, b, _ in sw) / 60
    d = f"가로축은 관찰 시간, 세로축은 받은 토큰의 남은 수명. 소켓이 준 토큰은 60분에서 줄다가 {lo:.0f}~{hi:.0f}분 남았을 때 새 토큰으로 바뀌기를 {len(sw)}번 반복했고, STS로 받은 토큰은 늘 약 5분이었다."
    return "\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}">', f'<title>떠 있는 Pod가 받은 JWT의 남은 수명{" (모바일)" if mob else ""}</title><desc>{d}</desc>', f'<rect width="{W}" height="{H}" rx="14" fill="{BG}"/>'] + body + ["</svg>"]), d
D = [text(28, 36, "떠 있는 Pod가 그 순간 받은 토큰의 남은 수명", 17, INK, "bold"), text(28, 60, f"경로 B(소켓): 60분짜리를 돌려 쓰다가 만료 전에 저절로 교체 (●, {len(sw)}번)", 14, BLUE, "bold")]
M = [text(18, 32, "그 순간 받은 토큰의 남은 수명", 16, INK, "bold"), text(18, 54, f"경로 B(소켓): 만료 전 자동 교체 (●, {len(sw)}번)", 13, BLUE, "bold")]
a, d = svg(960, 390, D + draw(960, 390, 76, 82, 850, 262, 13, 30, False), False); open(f"{O}/eks-jwt-renew.svg", "w").write(a + "\n")
b, _ = svg(360, 330, M + draw(360, 330, 50, 74, 292, 220, 12, 60 if end > 5400 else 15, True), True); open(f"{O}/eks-jwt-renew-mobile.svg", "w").write(b + "\n"); print(d)
