#!/usr/bin/env python3
"""본문 그림을 데스크톱(960)과 모바일(360)로 그린다. 측정한 숫자는 summary.json에서 읽는다.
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


def line(x1, y1, x2, y2, c=LINE, w=2, dash=""):
    return f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{c}" stroke-width="{w}"' + (f' stroke-dasharray="{dash}"' if dash else "") + "/>"


def stop(x, y, r=13):
    c = NO[0]
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{NO[1]}" stroke="{c}" stroke-width="2.5"/><path d="M{x-5} {y-5}l10 10M{x+5} {y-5}l-10 10" stroke="{c}" stroke-width="3"/>'


# ---- 1. hop limit: 응답이 갈 수 있는 구간
T = "메타데이터의 응답이 어디까지 가나"
D = ("파드가 메타데이터 서비스에 토큰을 달라고 한다. hop limit이 1이면 응답이 노드에서 멈춰 일반 파드는 받지 못한다. hop limit이 2면 응답이 노드를 지나 파드까지 간다. "
     "hostNetwork 파드는 노드의 네트워크를 그대로 쓰므로 hop limit이 1이어도 받는다.")
CASES = [("hop limit 1", "일반 파드", False, "못 받음", OK), ("hop limit 2", "일반 파드", True, "받음", NO), ("hop limit 1", "hostNetwork 파드", None, "받음", NO)]
b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "파드가 토큰을 달라고 한 뒤, 돌아오는 응답의 경로", 16, MUTED)]
for i, (hop, pod, reach, result, c) in enumerate(CASES):
    y = 92 + i * 122
    b += [box(24, y, 912, 108, PANEL), t(44, y + 48, hop, 20, INK, "bold"), t(44, y + 76, pod, 17, MUTED)]
    b += card(240, y + 20, 150, 68, GRAY, "메타데이터", (), 18)
    if reach is None:
        b += [box(500, y + 12, 210, 84, "#ffffff", MUTED), t(605, y + 34, "노드의 네트워크", 15, MUTED, "normal", "middle")] + card(516, y + 44, 178, 42, c, "파드", (), 18)
        b += [arrow(390, y + 54, 498, y + 54, c[0]), t(446, y + 42, "1구간", 16, c[0], "bold", "middle")]
    else:
        b += card(500, y + 20, 110, 68, GRAY, "노드", (), 18) + [arrow(390, y + 54, 498, y + 54, INK), t(446, y + 42, "1구간", 16, INK, "bold", "middle")]
        b += card(730, y + 20, 80, 68, c, "파드", (), 18)
        b += [arrow(610, y + 54, 728, y + 54, c[0]), t(668, y + 42, "2구간", 16, c[0], "bold", "middle")] if reach else [line(610, y + 54, 728, y + 54, LINE, 2.4, "6 6"), stop(650, y + 54)]
    b.append(t(874, y + 60, result, 19, c[0], "bold", "middle"))
save("node-cred-hop.svg", 960, 472, T, D, b)
b = [t(16, 32, T, 19, INK, "bold"), t(16, 56, "토큰을 담은 응답의 경로", 15, MUTED)]
for i, (hop, pod, reach, result, c) in enumerate(CASES):
    y = 70 + i * 142
    b += [box(8, y, 344, 132, PANEL), t(20, y + 28, f"{hop} · {pod}", 16, INK, "bold"), t(340, y + 28, result, 16, c[0], "bold", "end")]
    b += card(18, y + 50, 98, 60, GRAY, "메타데이터", (), 15)
    if reach is None:
        b += [box(170, y + 42, 172, 80, "#ffffff", MUTED), t(256, y + 62, "노드의 네트워크", 15, MUTED, "normal", "middle")] + card(182, y + 70, 148, 44, c, "파드", (), 16) + [arrow(116, y + 80, 168, y + 80, c[0])]
    else:
        b += card(170, y + 50, 66, 60, GRAY, "노드", (), 16) + [arrow(116, y + 80, 168, y + 80, INK)] + card(284, y + 50, 58, 60, c, "파드", (), 16)
        b += [arrow(236, y + 80, 282, y + 80, c[0])] if reach else [line(236, y + 80, 282, y + 80, LINE, 2.4, "5 5"), stop(259, y + 80)]
save("node-cred-hop-mobile.svg", 360, 500, T, D, b)

# ---- 2. 만든 방법과 기본값
T = "노드를 만든 방법에 따라 다른 기본값"
WAYS = [("EKS API, 시작 템플릿 없음", 1, "실측"), ("EKS API, 값이 없는 시작 템플릿", 1, "실측"), ("eksctl 0.231.0의 기본값", 2, "실측"), ("시작 템플릿에 커스텀 AMI 지정", 2, "문서"), ("Karpenter EC2NodeClass 기본값", 1, "문서"), ("EKS Auto Mode", 1, "문서, 고정")]
D = "AL2023 노드의 hop limit 기본값. " + " ".join(f"{w}: {h}({s})." for w, h, s in WAYS) + " 모두 IMDSv2 필수다."
b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "AL2023 노드의 hop limit. 여섯 가지 모두 IMDSv2 필수", 16, MUTED)]
for i, (w, h, s) in enumerate(WAYS):
    x, y, c = 24 + (i % 2) * 462, 90 + (i // 2) * 96, OK if h == 1 else NO
    b += [box(x, y, 450, 84, c[1], c[0]), t(x + 44, y + 57, str(h), 42, c[0], "bold", "middle"), t(x + 88, y + 36, w, 18, INK, "bold"), t(x + 88, y + 63, ("일반 파드는 닿지 못함" if h == 1 else "일반 파드가 닿음") + f" · {s}", 16, c[0])]
save("node-cred-defaults.svg", 960, 392, T, D, b)
b = [t(16, 32, "만든 방법마다 다른 기본값", 19, INK, "bold"), t(16, 56, "AL2023 노드의 hop limit", 15, MUTED)]
for i, (w, h, s) in enumerate(WAYS):
    y, c = 70 + i * 76, OK if h == 1 else NO
    b += [box(8, y, 344, 68, c[1], c[0]), t(36, y + 47, str(h), 36, c[0], "bold", "middle"), t(64, y + 29, w, 16, INK, "bold"), t(64, y + 53, ("닿지 못함" if h == 1 else "일반 파드가 닿음") + f" · {s}", 15, c[0])]
save("node-cred-defaults-mobile.svg", 360, 532, T, D, b)

# ---- 3. 막는 방법 비교
def cell(way, app):
    """summary.json의 판정을 (글자, 색)으로. 앱은 되면 정상, 파드는 막히면 좋은 것"""
    got = S["matrix"].get(f"required {way} {app}") if isinstance(way, int) else S["policy"].get(f"{way} {app}")
    if not got: return "재지 않음", GRAY
    assert len(got) == 1, (way, app, got)
    fine = next(iter(got)) in ("ok", "True")
    if app in ("plain", "neighbor", "hostnet"): return ("닿음", NO) if fine else ("막힘", OK)
    return ("정상", OK) if fine else ("고장", NO)


COLS = [("none", "그대로", "hop limit 2"), (1, "hop limit 1", "노드 설정"), ("networkpolicy", "NetworkPolicy", "주소 하나만"), ("networkpolicy-too-wide", "NetworkPolicy", "169.254 전체"), ("clusternetworkpolicy", "ClusterNetwork", "Policy")]
ROWS = [("plain", "일반 파드", "정책을 건 네임스페이스"), ("neighbor", "일반 파드", "다른 네임스페이스"), ("hostnet", "hostNetwork 파드", "노드의 네트워크를 씀"), ("withpodid", "Pod Identity 앱", "버킷 읽기"), ("withirsa", "IRSA 앱", "버킷 읽기"), ("image-pull", "노드의 일", "새 이미지 받기")]
if S.get("policy"):
    T = "막는 방법마다 달라지는 것"
    D = "막기 전과 막는 방법 네 가지의 비교. " + " ".join(f"{c}{'(' + s + ')' if s != 'Policy' else 'Policy'}: 메타데이터에 닿는 파드는 " + (", ".join(f"{r}({rs})" if a != "hostnet" else r for a, r, rs in ROWS[:3] if cell(k, a)[0] == "닿음") or "없음") + (", 고장 난 기능은 " + ", ".join(r for a, r, _ in ROWS[3:] if cell(k, a)[0] == "고장") if any(cell(k, a)[0] == "고장" for a, *_ in ROWS[3:]) else "") + "." for k, c, s in COLS)
    b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "위 세 줄은 메타데이터에 닿는지, 아래 세 줄은 정상 기능이 계속 되는지", 16, MUTED)]
    for j, (k, c, s) in enumerate(COLS):
        x = 232 + j * 142; b += [t(x + 68, 104, c, 16, INK, "bold", "middle"), t(x + 68, 125, s, 15, INK if s == "Policy" else MUTED, "bold" if s == "Policy" else "normal", "middle")]
        for i, (a, *_ ) in enumerate(ROWS):
            w, tone = cell(k, a); y = 140 + i * 62 + (14 if i > 2 else 0); b += [box(x, y, 136, 54, tone[1], tone[0], 1.5), t(x + 68, y + 34, w, 18, tone[0], "bold", "middle")]
    for i, (_, r, s) in enumerate(ROWS):
        y = 140 + i * 62 + (14 if i > 2 else 0); b += [t(28, y + 24, r, 17, INK, "bold"), t(28, y + 45, s, 15, MUTED)]
    save("node-cred-block.svg", 960, 540, T, D, b)
    b = [t(16, 32, T, 19, INK, "bold"), t(16, 56, "초록이 바라는 결과", 15, MUTED)]
    for j, (k, c, s) in enumerate(COLS):
        y = 70 + j * 182; b += [box(8, y, 344, 172, PANEL), t(20, y + 27, c + ("" if s == "Policy" else " · ") + s, 16, INK, "bold")]
        for i, (a, *_ ) in enumerate(ROWS):
            w, tone = cell(k, a); x, yy = 16 + (i % 3) * 110, y + 40 + (i // 3) * 64
            b += [box(x, yy, 106, 58, tone[1], tone[0], 1.5), t(x + 53, yy + 23, ("이 네임스페이스", "다른 곳", "hostNetwork", "Pod Identity", "IRSA", "이미지 받기")[i], 14, INK, "normal", "middle"), t(x + 53, yy + 46, w, 16, tone[0], "bold", "middle")]
    save("node-cred-block-mobile.svg", 360, 70 + 182 * 5, T, D, b)

# ---- 4. 세션을 끊은 뒤 옛 자격 증명이 통한 비율
SERIES = [("s3", "S3 읽기(합산)", NO[0], ""), ("ec2", "EC2 조회(연결 유지)", "#2b5d8a", "7 5")]


def curve_plot(x, y, w, h, small):
    px, py = lambda s: x + w * s / 720, lambda f: y + h * (1 - f)
    b = [line(x, py(f), x + w, py(f), LINE, 1) + t(x - 8, py(f) + 5, f"{int(f * 100)}%", small, MUTED, "normal", "end") for f in (0, .5, 1)]
    b += [t(px(m * 60), y + h + 24, f"{m}분", small, MUTED, "normal", "middle") for m in ((0, 2, 4, 6, 8, 10, 12) if w > 400 else (0, 4, 8, 12))]
    for a, _, c, dash in SERIES:
        pts = [(px(s + 15), py(1 - f)) for s, f, _ in S["held"]["denied"][a]]
        b.append(f'<path d="M' + "L".join(f"{p:.1f} {q:.1f}" for p, q in pts) + f'" fill="none" stroke="{c}" stroke-width="3"' + (f' stroke-dasharray="{dash}"' if dash else "") + "/>")
        b += [f'<circle cx="{p:.1f}" cy="{q:.1f}" r="3.5" fill="{c}"/>' for p, q in pts]
    return b


if S.get("held", {}).get("denied"):
    T = "세션을 끊은 뒤에도 통한 호출의 비율"
    ok = lambda a, s: 100 * (1 - next(f for b, f, _ in S["held"]["denied"][a] if b == s))
    D = f"노드 역할에 세션 끊기 정책을 붙인 뒤 옛 자격 증명으로 부른 호출이 성공한 비율. {S['held']['runs']}번, 노드 2대, 30초 묶음. S3는 세 클라이언트 합산, EC2 조회는 연결을 유지한 호출. " + " ".join(f"{n}: " + ", ".join(f"{lab} {ok(a, s):.0f}%" for s, lab in ((0, "처음 30초"), (30, "30초~1분"), (120, "2분~2분 30초"), (300, "5분~5분 30초"), (600, "10분~10분 30초"))) + "." for a, n, *_ in SERIES)
    key = lambda x, y, size: sum(([line(x + i * size * 11, y - 5, x + 30 + i * size * 11, y - 5, c, 3, d), t(x + 38 + i * size * 11, y, n, size)] for i, (_, n, c, d) in enumerate(SERIES)), [])
    save("node-cred-cut.svg", 960, 440, T, D, [t(28, 42, T, 22, INK, "bold"), t(28, 68, "가로는 정책을 붙이는 명령부터 지난 시간. 0%가 돼야 다 끊긴 것", 16, MUTED)] + key(28, 100, 16) + curve_plot(90, 130, 830, 250, 15))
    save("node-cred-cut-mobile.svg", 360, 380, T, D, [t(16, 32, "끊은 뒤에도 통한 호출의 비율", 19, INK, "bold"), t(16, 56, "0%가 돼야 다 끊긴 것", 15, MUTED)] + key(16, 84, 14) + curve_plot(60, 104, 280, 220, 14))

# ---- 5. 끊은 뒤 정상 노드가 회복한 때
FUNCS = [("ready", "노드 상태", "Ready"), ("irsa", "IRSA 앱", "버킷 읽기"), ("fill", "새 파드", "IP 받기"), ("podid", "Pod Identity 앱", "버킷 읽기"), ("eks-image", "이미지 받기", "로그인해 둔 저장소")]
CARE = [("그대로 둠", ("n1", "n2"), None), ("프로파일 재연결", ("n4",), None), ("시스템 파드 재시작", ("n3",), None), ("재부팅", ("n5", "n6"), "reboot"), ("새 노드", ("n7",), "new")]


def span(m): return f"{m:.0f}분" if m < 100 else f"{m / 60:.1f}시간"


def outcome(kind, nodes, act):
    """(글자, 색). 조치한 노드는 조치한 때부터, 나머지는 정책을 붙인 때부터 센다"""
    rs = [r for r in S["impact"] if r["kind"] == kind and r["node"] in nodes and r["n_after"]]
    if act == "new": return ("정상", OK) if kind != "fill" and all(r["bad"] == 0 for r in rs) else ("정상", OK) if kind == "fill" and all(r["bad"] == 0 for r in S["impact"] if r["node"] in nodes and r["kind"] == "podid") else ("실패", NO)
    if not rs: return "재지 않음", GRAY
    if all(r["bad"] == 0 for r in rs): return "계속 정상", OK
    if any(r["ok_from"] is None for r in rs): return "계속 실패", NO
    base = next((a["min"] for a in S["impact_actions"] if a["do"] == act), 0)
    v = sorted(r["ok_from"] - base for r in rs)
    if act: return f"{max(1, math.ceil(v[-1]))}분 안에", OK
    return (f"{span(v[-1])} 뒤" if span(v[0]) == span(v[-1]) else f"{span(v[0])}~{span(v[-1])}"), MID if v[-1] < 100 else NO


if S.get("impact"):
    T = "끊은 뒤 정상 노드의 기능이 돌아온 때"
    G = [[outcome(k, n, a) for _, n, a in CARE] for k, *_ in FUNCS]
    g = lambda f, c: G[[k for k, *_ in FUNCS].index(f)][[n for n, *_ in CARE].index(c)][0]
    D = (f"끊은 뒤 기능이 돌아온 때를 조치 다섯 가지로 견준 표. 그대로 둔 노드는 새 파드 IP {g('fill', '그대로 둠')}, Pod Identity {g('podid', '그대로 둠')}, 이미지 받기 {g('eks-image', '그대로 둠')}. "
         f"프로파일 재연결도 비슷하고, 시스템 파드 재시작은 Pod Identity가 {g('podid', '시스템 파드 재시작')}로 더 늦다(새 파드 IP는 재지 않음). 재부팅은 재부팅한 때부터 세어 모두 {g('fill', '재부팅')} 돌아왔고 새 노드는 처음부터 정상이다. 노드 Ready와 IRSA 앱은 모두 정상이었다.")
    b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "시간은 끊은 때부터. 재부팅만 재부팅한 때부터", 16, MUTED)]
    for j, (c, *_ ) in enumerate(CARE):
        b.append(t(232 + j * 142 + 68, 106, c, 15, INK, "bold", "middle"))
        for i in range(len(FUNCS)):
            w, tone = G[i][j]; b += [box(232 + j * 142, 122 + i * 62, 136, 54, tone[1], tone[0], 1.5), t(300 + j * 142, 156 + i * 62, w, 17, tone[0], "bold", "middle")]
    for i, (_, f, s) in enumerate(FUNCS): b += [t(28, 146 + i * 62, f, 17, INK, "bold"), t(28, 167 + i * 62, s, 15, MUTED)]
    save("node-cred-recover.svg", 960, 446, T, D, b)
    b = [t(16, 32, "끊은 뒤 기능이 돌아온 때", 19, INK, "bold"), t(16, 56, "끊은 때부터 센 시간. 재부팅만 재부팅부터", 15, MUTED)]
    for j, (c, *_ ) in enumerate(CARE):
        y = 70 + j * 172; b += [box(8, y, 344, 162, PANEL), t(20, y + 26, c, 16, INK, "bold")]
        for i in range(len(FUNCS)):
            w, tone = G[i][j]; x, yy = 16 + (i % 3) * 110, y + 38 + (i // 3) * 60
            b += [box(x, yy, 106, 54, tone[1], tone[0], 1.5), t(x + 53, yy + 21, ("노드 Ready", "IRSA", "새 IP", "Pod Identity", "이미지 받기")[i], 14, INK, "normal", "middle"), t(x + 53, yy + 43, w, 15, tone[0], "bold", "middle")]
    save("node-cred-recover-mobile.svg", 360, 70 + 172 * 5, T, D, b)

# ---- 6. 사고 때의 순서
T = "사고 때의 순서"
STEPS = [("1. 막는다", ("켜진 노드와 템플릿을", "hop limit 1로"), "먼저 끊으면 새 자격 증명을 또 받아 감"), ("2. 끊는다", ("노드 역할에", "세션 끊기 정책"), "막기만 하면 가져간 자격 증명이 통함"), ("3. 바꾼다", ("노드를 새것으로", "차례로 교체"), "두면 정상 노드가 오래 고장"), ("4. 좁힌다", ("앱 권한을 노드 역할에서", "파드 역할로"), "다음 사고의 피해가 그대로")]
D = " ".join(f"{h}: {' '.join(m)}. 주의할 점: {w}." for h, m, w in STEPS)
b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "아래 줄은 순서를 바꾸거나 빠뜨렸을 때 생기는 일", 16, MUTED)]
for i, (h, m, w) in enumerate(STEPS):
    x = 24 + i * 232; b += card(x, 92, 206, 120, OK, h, m, 20, 16)
    if i < 3: b.append(arrow(x + 207, 152, x + 231, 152, OK[0]))
    half = w.rfind(" ", 0, len(w) // 2 + 3); b += [box(x, 226, 206, 74, NO[1]), t(x + 103, 257, w[:half], 15, NO[0], "normal", "middle"), t(x + 103, 281, w[half + 1:], 15, NO[0], "normal", "middle")]
save("node-cred-order.svg", 960, 324, T, D, b)
b = [t(16, 32, T, 19, INK, "bold"), t(16, 56, "붉은 줄은 바꾸거나 빠뜨렸을 때 생기는 일", 15, MUTED)]
for i, (h, m, w) in enumerate(STEPS):
    y = 70 + i * 122; b += [box(8, y, 344, 98, OK[1], OK[0]), t(22, y + 28, h, 18, OK[0], "bold"), t(22, y + 53, " ".join(m), 15), t(22, y + 79, w, 15, NO[0])]
    if i < 3: b.append(arrow(180, y + 99, 180, y + 121, OK[0]))
save("node-cred-order-mobile.svg", 360, 70 + 122 * 4 - 12, T, D, b)
