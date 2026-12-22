#!/usr/bin/env python3
"""Draw how long tokens keep working after each revocation. Usage: render_revoke.py <analysis.json> <out_dir>  (analysis.json = analyze.py output)"""
import json, math, sys
from render_flow import FONT, INK, MUTED, BG, ORANGE, BLUE, RED, text
A, O = json.load(open(sys.argv[1])), sys.argv[2]; L = A["long"]
def span(s): return f"{s*1000:.0f}ms" if s < 1 else f"{s:.0f}초" if s < 120 else f"{s/60:.0f}분" if s < 7200 else f"{s/3600:.1f}시간"
al = max(A["allowlist_remove_first_403_ms"]) / 1000
td = max(max(r["last_ok_s"], r["first_refused_s"]) for r in A["template_delete"]); rd = max(x["last_ok_s"] for v in A["role_deny"].values() for x in v if x["act"] == "put")
def mint(g): s = L[g]["sts"]; return (s["last_ok_s"], s["first_not_ok_s"] is None)
at, as_ = mint("attest"), mint("assoc"); held = lambda g: L[g]["held3600"]["last_ok_s"]
# (title, how, new-token seconds or None, still going, accepted seconds, still going)
KEYEND = 12 * 3600
ROWS = [("외부 API 허용 목록에서 제거", "시험용 서버, 바로 다음 호출부터 403", None, False, al, False),
        ("template 삭제", "IAM에서 ID 발급 규칙을 지움", td, False, held("tpl"), False),
        ("Pod 역할에 Deny", "sts:GetWebIdentityToken 거부", rd, False, held("role"), False),
        ("attestation 정책 변경", "이 클러스터를 발급 대상에서 뺌", at[0], at[1], L["attest"]["socket"]["last_ok_s"], L["attest"]["socket"]["first_not_ok_s"] is None),
        ("association에서 ID 끄기", "enabled=false", as_[0], as_[1], L["assoc"]["socket"]["last_ok_s"], L["assoc"]["socket"]["first_not_ok_s"] is None),
        ("비교: API 키 Secret 삭제", "키 자체는 만료가 없음", None, False, KEYEND, True)]
TICK = [(.01, "10ms"), (1, "1초"), (60, "1분"), (600, "10분"), (3600, "1시간")]
def label(v, more, key): return "외부 API가 키를 폐기할 때까지" if key else f"{span(v)} 넘게 계속" if more else span(v)
def bars(x0, pw, y, r, fs, gap):
    X = lambda s: x0 + pw * (math.log10(max(s, .01)) + 2) / (math.log10(KEYEND) + 2); s = []
    for k, (v, more, c, b) in enumerate(((r[2], r[3], BLUE, "새 토큰"), (r[4], r[5], ORANGE, "통하는 토큰"))):
        yy = y + k * gap
        if v is None: s.append(text(x0 + 6, yy + 13, "발급은 그대로 계속" if "허용" in r[0] else "해당 없음", fs, MUTED)); continue
        x1 = X(v); s.append(f'<rect x="{x0}" y="{yy}" width="{x1-x0:.1f}" height="18" rx="4" fill="{c}"/>')
        if more: s.append(f'<path d="M{x1:.1f} {yy-3}l12 12l-12 12z" fill="{c}"/>')
        t = label(v, more, "API 키" in r[0]); inside = x1 - x0 > 8.5 * len(t) + 16
        s.append(text(round(x1 - 8 if inside else x1 + 8, 1), yy + 14, t, fs, "#fff" if inside else c, "bold", "end" if inside else "start"))
    return s, X
DESC = "회수 방법별로 떠 있는 Pod가 새 토큰을 받은 마지막 시각과 외부 API가 토큰을 받아 준 마지막 시각. " + " ".join(f"{r[0]}: 새 토큰 {('계속 발급' if '허용' in r[0] else '해당 없음') if r[2] is None else label(r[2], r[3], False)}, 통하는 토큰 {label(r[4], r[5], 'API 키' in r[0])}." for r in ROWS) + " 허용 목록은 시험용 서버의 메모리 목록 기준이고, 발급을 막은 뒤의 통하는 토큰 시간과 attestation·association의 값은 Pod 한 개에서 한 번 관찰했습니다."
def wrap(W, H, b, m): return "\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}">', f'<title>회수한 뒤 토큰이 통하는 시간{" (모바일)" if m else ""}</title><desc>{DESC}</desc>', f'<rect width="{W}" height="{H}" rx="14" fill="{BG}"/>'] + b + ["</svg>"]) + "\n"
def legend(x, y, fs, col):
    return [f'<rect x="{x}" y="{y-11}" width="14" height="12" rx="3" fill="{BLUE}"/>', text(x + 20, y, "떠 있는 Pod가 새 토큰을 받은 시간", fs), f'<rect x="{x+col[0]}" y="{y-11+col[1]}" width="14" height="12" rx="3" fill="{ORANGE}"/>', text(x + col[0] + 20, y + col[1], "외부 API가 이 Pod의 토큰을 받아 준 시간", fs)]
def grid(X, y0, y1, fs): return [z for v, n in TICK for z in (f'<line x1="{X(v):.1f}" y1="{y0}" x2="{X(v):.1f}" y2="{y1}" stroke="#e2e1da"/>', text(round(X(v), 1), y1 + 18, n, fs, MUTED, anchor="middle"))]
NOTE = ("허용 목록과 template·Deny의 파란 막대는 반복 측정의 최댓값,", "나머지 JWT 막대는 Pod 1개, 1회 관찰.")
def desktop():
    s, g = [text(28, 38, "거둔 뒤 언제까지 통하나", 18, INK, "bold")] + legend(28, 64, 14, (270, 0)) + [text(28, 86, NOTE[0] + " " + NOTE[1], 13, MUTED)], []; y = 114
    for r in ROWS:
        b, X = bars(290, 630, y, r, 13, 23); g += [text(28, y + 15, r[0], 15, INK, "bold"), text(28, y + 36, r[1], 13, MUTED)] + b; y += 64
    return wrap(960, y + 34, s + grid(X, 106, y - 8, 13) + g + [text(932, y + 28, "로그 눈금, 0초 = 회수 API가 응답한 시각", 12, MUTED, anchor="end")], False)
def mobile():
    s, g = [text(18, 32, "거둔 뒤 언제까지 통하나", 16, INK, "bold")] + legend(18, 56, 13, (0, 22)) + [text(18, 100, NOTE[0], 12, MUTED), text(18, 118, NOTE[1], 12, MUTED)], []; y = 138
    for r in ROWS:
        b, X = bars(18, 312, y + 42, r, 12, 22); g += [text(18, y + 14, r[0], 14, INK, "bold"), text(18, y + 32, r[1], 12, MUTED)] + b; y += 98
    return wrap(360, y + 38, s + grid(X, 174, y - 8, 11) + g + [text(342, y + 28, "로그 눈금, 0초 = 회수한 시각", 11, MUTED, anchor="end")], True)
open(f"{O}/eks-jwt-revoke.svg", "w").write(desktop()); open(f"{O}/eks-jwt-revoke-mobile.svg", "w").write(mobile()); print(DESC)
