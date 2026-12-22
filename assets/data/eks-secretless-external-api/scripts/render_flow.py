#!/usr/bin/env python3
"""Draw the "no stored secret" flow figure (desktop 960 and mobile 360). Usage: render_flow.py <out_dir>
Values are the ones observed in this measurement; analyze.py recomputes them from results/."""
import sys
from xml.sax.saxutils import escape as e

FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG = "#262724", "#686a63", "#faf9f6"
ORANGE, ORANGE_BG = "#b44824", "#f6e7de"
GREEN, GREEN_BG = "#3f6b5f", "#edf2ef"
BLUE, BLUE_BG = "#2f5d8a", "#e6eef6"
RED = "#a33a2a"

def box(x, y, w, h, fill, stroke, rx=12, sw=1.5):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
def text(x, y, s, size=14, color=INK, weight="normal", anchor="start", mono=False):
    fam = ' font-family="ui-monospace, SFMono-Regular, Menlo, monospace"' if mono else ""
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}"{fam}>{e(s)}</text>'
def path(d, color=MUTED, dashed=False):
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2" marker-end="url(#ah)"' + (' stroke-dasharray="5 4"' if dashed else "") + '/>'
def card(x, y, w, color, title, lines):
    h = 36 + 21 * len(lines) + 6
    s = [box(x, y, w, h, "#fff", color, 10, 1.2), text(x + 14, y + 25, title, 15, INK, "bold")]
    for i, l in enumerate(lines):
        c = MUTED
        if l[0] in "!*": c = {"!": RED, "*": INK}[l[0]]; l = l[1:]
        s.append(text(x + 14, y + 48 + 21 * i, l, 13, c))
    return s, h
HEAD = f'<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="{MUTED}"/></marker></defs>'
TITLE = "Pod가 저장된 시크릿 없이 AWS 밖 API를 부르는 흐름"
DESC = "Pod에는 API 키가 없다. Pod는 STS GetWebIdentityToken이나 Pod Identity Agent 소켓에서 JWT-SVID를 받아 외부 API에 보낸다. 외부 API는 AWS 자격 증명 없이 공개 JWKS로 서명을 검증하고 iss, aud, exp와 sub 허용 목록을 확인한다."

POD = ("Pod (시크릿 없음)", ["*API 키도 클라이언트 시크릿도 없음", "IAM 역할 + SPIFFE ID를 받음", "토큰은 메모리에만 둠"])
STS = ("경로 A: STS API", ["*GetWebIdentityToken", "*수명 60~3,600초 중 요청, 기본 300초", "매번 새 jti, 발급 p50 9.3ms"])
SOCK = ("경로 B: 에이전트 소켓", ["*수명 3,600초 고정, 노드가 캐시", "절반쯤 지나면 에이전트가 자동 갱신", "처음 10.0ms, 캐시 1.5ms (p50)"])
JWT = ("JWT-SVID 하나에 든 것", ["*sub: SPIFFE ID (서비스 계정 단위)", "*aud: 이 외부 API 하나", "*iss · exp · iat · jti", "!가진 사람이 쓰는 토큰(bearer)"])
IAM = ("IAM provider", ["서명 키는 IAM이 보관", "*공개 주소: OIDC discovery, JWKS"])
API = ("외부 API (AWS 자격 증명 없음)", ["*① 공개 JWKS로 서명 확인", "*② iss · aud · exp 확인", "*③ sub가 허용 목록에 있나", "검증 0.5ms, 호출 p50 1.2ms"])
NO = ("거절한 것", ["다른 aud · 만료 · 변조", "alg none · HS256", "!유효한 JWT라도 목록에 없으면 403"])

def desktop():
    W, H = 960, 470; s = []
    for x, t, c in ((160, "① 부르는 쪽: EKS Pod", ORANGE), (480, "② 발급: AWS", GREEN), (800, "③ 검증: AWS 밖", BLUE)): s.append(text(x, 40, t, 16, c, "bold", "middle"))
    for x, c, b in ((24, ORANGE, ORANGE_BG), (344, GREEN, GREEN_BG), (664, BLUE, BLUE_BG)): s.append(box(x, 56, 272, 394, b, c))
    def put(x, y, c, k): r, h = card(x, y, 240, c, *k); s.extend(r); return y + h
    put(40, 76, ORANGE, POD); put(40, 284, ORANGE, JWT)
    y = put(360, 76, GREEN, STS); y = put(360, y + 16, GREEN, SOCK); put(360, y + 26, GREEN, IAM)
    y = put(680, 76, BLUE, API); put(680, 284, BLUE, NO)
    s += [path("M280 118H358"), path("M280 140C322 140 318 246 358 246"), text(319, 108, "요청", 12, MUTED, anchor="middle"),
          path("M360 164H336V322H282"), path("M360 280H338"), text(310, 342, "토큰", 12, MUTED, anchor="middle"),
          path("M160 410V440H640V243H800V206"), text(480, 435, "Authorization: Bearer <JWT>", 12, INK, anchor="middle", mono=True),
          path("M600 366H624V130H678", dashed=True), text(641, 122, "JWKS", 12, MUTED, anchor="middle")]
    return "\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}">', f'<title>{TITLE}</title><desc>{DESC}</desc>', HEAD, f'<rect width="{W}" height="{H}" rx="16" fill="{BG}"/>'] + s + ["</svg>"])

def mobile():
    W, y, s = 360, 16, []
    for c, b, t, ks in ((ORANGE, ORANGE_BG, "① 부르는 쪽: EKS Pod", (POD,)), (GREEN, GREEN_BG, "② 발급: AWS", (STS, SOCK, JWT, IAM)), (BLUE, BLUE_BG, "③ 검증: AWS 밖", (API, NO))):
        top, y2, inner = y, y + 40, []
        for k in ks: r, h = card(26, y2, 308, c, *k); inner += r; y2 += h + 10
        s += [box(12, top, 336, y2 - top + 4, b, c), text(28, top + 26, t, 16, c, "bold")] + inner; y = y2 + 4
        if ks[0] is not API: s.append(path(f"M180 {y}V{y + 22}")); y += 24
    H = y + 14
    return "\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}">', f'<title>{TITLE} (모바일)</title><desc>{DESC}</desc>', HEAD, f'<rect width="{W}" height="{H}" rx="14" fill="{BG}"/>'] + s + ["</svg>"]), H

if __name__ == "__main__":
    o = sys.argv[1]; open(f"{o}/eks-jwt-flow.svg", "w").write(desktop() + "\n"); m, h = mobile(); open(f"{o}/eks-jwt-flow-mobile.svg", "w").write(m + "\n"); print("mobile height", h)
