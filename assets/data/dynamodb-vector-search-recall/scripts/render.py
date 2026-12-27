#!/usr/bin/env python3
"""본문 그림 여섯 장을 데스크톱(960)과 모바일(360)로 그린다. 숫자는 summary.json에서 읽는다. 사용법: render.py <summary.json> <assets 폴더>"""
import json, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL, GRID = "#262724", "#5f615a", "#faf9f6", "#f1efe9", "#d9d6cc"
D, DB, V, VB, NO, NOB, OK, OKB = "#2b5f8a", "#dbe7f1", "#7a5a00", "#f7edcf", "#a03c1c", "#f6e0d6", "#2f5f51", "#dcebe4"
pct = lambda x, n=1: f"{x * 100:.{n}f}%"
usd = lambda x: f"${x:,.2f}" if x < 100 else f"${x:,.0f}"


def t(x, y, s, size=15, color=INK, weight="normal", anchor="start"): return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(str(s))}</text>'
def box(x, y, w, h, fill, stroke="none", rx=8, sw=2): return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
def arrow(x1, y1, x2, y2, c=MUTED):
    v = x1 == x2; return f'<path d="M{x1} {y1}L{x2 if v else x2 - 9} {y2 - 9 if v else y2}" stroke="{c}" stroke-width="2.6"/><path d="M{x2} {y2}{"l-7 -11h14z" if v else "l-11 -7v14z"}" fill="{c}"/>'
def save(name, W, H, title, desc, body):
    (out / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc><rect width="{W}" height="{H:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8")
    print(f'{name}\t{W}x{H:.0f}' + (f'\t{desc}' if W == 960 else ""))
def both(name, title, desc, draw):
    for W, suf in ((960, ""), (360, "-mobile")): b, H = draw(W, W == 360); save(f"{name}{suf}.svg", W, H, title, desc, b)


# ---- 1. 전부 비교, 일부만 비교, 채점 (점은 원리를 보이는 예시. 서비스 내부 구조가 아니다)
import random
GX, GY, PW, PH = 4, 3, 256, 210
def scatter():
    """일부 칸만 살폈을 때 상위 10개 중 정확히 하나를 놓치는 배치를 찾는다."""
    for seed in range(10000):
        g = random.Random(seed); P = []
        while len(P) < 60:
            p = (g.uniform(8, PW - 8), g.uniform(8, PH - 8))
            if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 > 260 for q in P + [(118, 98)]): P.append(p)
        d = lambda i: (P[i][0] - 118) ** 2 + (P[i][1] - 98) ** 2
        cell = lambda i: (int(P[i][0] // (PW / GX)), int(P[i][1] // (PH / GY)))
        seen = [i for i in range(60) if cell(i) in SEEN]; true, got = sorted(range(60), key=d)[:10], sorted(seen, key=d)[:10]
        if len(set(true) - set(got)) == 1: return P, set(seen), set(true), set(got)
SEEN = {(1, 0), (1, 1), (2, 1), (0, 1), (1, 2)}
P, LOOK, TRUE, GOT = scatter(); LOST = "#fdf3ee"; DASH = f' stroke="{NO}" stroke-width="2.4" stroke-dasharray="4 3"'
def dots(x, y, k):
    o = [box(x, y, PW, PH, "#ffffff", GRID, 6, 1.4)]
    if k == 1: o += [box(x + c * PW / GX, y + r * PH / GY, PW / GX, PH / GY, DB, "#b7cde0", 0, 1) for c, r in sorted(SEEN)]
    for i, (px, py) in enumerate(P):
        X, Y = x + px, y + py; fill, rad = "#b9b4a5", 4.5
        if k == 0 and i in TRUE: fill, rad = OK, 7
        if k == 1: fill, rad = (D, 7) if i in GOT else ("#8f8a7c", 4.5) if i in LOOK else ("#dedacd", 4.5)
        if k == 2:
            fill, rad = (OK, 7) if i in TRUE & GOT else (NO, 7) if i in GOT else (LOST, 7) if i in TRUE else ("#dedacd", 4.5)
        o.append(f'<circle cx="{X:.1f}" cy="{Y:.1f}" r="{rad}" fill="{fill}"{DASH if fill == LOST else ""}/>')
        if fill == NO: o.append(f'<path d="M{X - 3:.1f} {Y - 3:.1f}l6 6m0 -6l-6 6" stroke="#fff" stroke-width="2"/>')
    return o + [f'<path d="M{x + 118} {y + 89}l9 9l-9 9l-9 -9z" fill="{INK}"/>']
def f1(W, m):
    st = [("정답", "저장한 벡터를 전부 비교", "가장 가까운 10개"), ("벡터 검색", "가까울 법한 구역만 비교", "받은 10개"), ("채점", "받은 10개를 정답과 대조", "10개 중 9개 = recall 90%")]
    b = [t(16 if m else 28, 34 if m else 42, "전부 비교한 답으로 채점하기", 18 if m else 22, INK, "bold")]; pw = 328 if m else 292; y = 52 if m else 64
    for i, (a, s, r) in enumerate(st):
        x = 16 if m else 28 + i * 306; h = 334
        b += [box(x, y, pw, h, PANEL, rx=12), f'<circle cx="{x + 26}" cy="{y + 30}" r="15" fill="{INK}"/>', t(x + 26, y + 36, i + 1, 17, "#fff", "bold", "middle"), t(x + 50, y + 37, a, 19, INK, "bold"), t(x + 16, y + 68, s, 16, MUTED)]
        b += dots(x + (pw - PW) / 2, y + 82, i) + [t(x + pw / 2, y + 318, r, 17, (OK, D, INK)[i], "bold", "middle")]
        if m: y += h + 10
    if not m: y += 346
    y += 12; x = 24 if m else 560; b += [f'<path d="M{x + 7} {y}l9 9l-9 9l-9 -9z" fill="{INK}"/>', t(x + 21, y + 15, "질문", 15)]; x += 66 if m else 88
    for c, s in ((OK, "맞힘"), (NO, "틀림"), (LOST, "놓침")): b += [f'<circle cx="{x + 7}" cy="{y + 9}" r="7" fill="{c}"{DASH if c == LOST else ""}/>', f'<path d="M{x + 4} {y + 6}l6 6m0 -6l-6 6" stroke="#fff" stroke-width="2"/>' if c == NO else "", t(x + 21, y + 15, s, 15)]; x += 72 if m else 88
    return b, y + 34
both("vsearch-shelf", "전부 비교한 답으로 채점하기", "점 하나가 벡터 하나인 원리 그림. 1. 정답: 질문과 저장한 벡터를 전부 비교해 가장 가까운 10개를 고른다. 2. 벡터 검색: 가까울 법한 구역의 벡터만 비교해 10개를 받는다. 3. 채점: 받은 10개를 정답과 대조한다. 10개 중 9개가 맞으면 recall 90%다. 살피지 않은 구역에 있던 하나를 놓쳤고 그 자리에 더 먼 벡터가 들어왔다.", f1)

# ---- 2. 실제 질문 하나
EX = [("1", "동유럽 혁명과 장벽의 끝"), ("2", "1989년, 장벽이 무너지다"), ("3", "베를린 장벽이란"), ("4", "검문소로 몰려든 동독 시민"), ("5", "1987년 데이비드 보위의 공연"), ("6", "동독의 탄생"), ("7", "헝가리 국경의 소풍"), ("8", "레이건의 연설"), ("9", "1961년 베를린 위기 자료"), ("10", "장벽의 첫 희생자")]
def f2(W, m):
    x0, w = (16, 328) if m else (28, 904); b = [t(x0, 32 if m else 42, "질문: 베를린 장벽은 언제 무너졌나?", 18 if m else 22, INK, "bold"), t(x0, 57 if m else 70, "진짜 가까운 순서와 두 서비스의 답", 15 if m else 16, MUTED)]
    cx = (x0 + w - 92, x0 + w - 32) if m else (690, 850); y = 72 if m else 88; rh = 34
    b += [t(cx[0], y + 16, "Dynamo" if m else "DynamoDB", 14 if m else 16, D, "bold", "middle"), t(cx[1], y + 16, "S3" if m else "S3 Vectors", 14 if m else 16, V, "bold", "middle")]; y += 26
    for n, s in EX + [("11", "1988년 스프링스틴의 공연")]:
        if n == "11": b.append(f'<path d="M{x0} {y + 4}H{x0 + w}" stroke="{INK}" stroke-width="2" stroke-dasharray="6 5"/>'); y += 10
        miss, extra = n == "5", n == "11"
        b += [box(x0, y, w, rh - 4, NOB if miss or extra else PANEL, rx=6), t(x0 + 26, y + 21, n, 15.5, INK, "bold", "end"), t(x0 + 36, y + 21, s, 14 if m else 16.5)]
        for i, c in enumerate(cx):
            on = (not extra) if i == 0 else (not miss); col = NO if (i and extra) else (D, V)[i]
            b.append(f'<circle cx="{c}" cy="{y + 15}" r="8" fill="{col if on else "none"}" stroke="{col if on else MUTED}" stroke-width="2"/>')
        y += rh
    b += [t(x0, y + 22, "S3 Vectors는 5위를 놓치고 11위를 넣었습니다.", 15 if m else 17, NO, "bold")]
    b += [t(x0, y + 46, "둘의 거리 차이는 0.016입니다.", 15 if m else 17)]
    return b, y + 64
both("vsearch-example", "실제 질문 하나의 채점", "질문은 베를린 장벽은 언제 무너졌나. 진짜 가까운 순서로 1위부터 10위까지 문단이 있다. DynamoDB는 10개를 모두 찾았다. S3 Vectors는 5위인 1987년 데이비드 보위의 공연을 놓치고 11위인 1988년 스프링스틴의 공연을 넣어 10개 중 9개를 맞혔다.", f2)

# ---- 3. 정확도
A = [("문단으로 물었을 때", S["main"]), ("사람의 질문으로 물었을 때", S["question"])]
def f3(W, m):
    x0, w = (16, 328) if m else (28, 904); b = [t(x0, 32 if m else 42, "질문 100개 중 10개를 모두 맞힌 질문", 18 if m else 22, INK, "bold"), t(x0, 57 if m else 70, "네모 하나가 질문 하나입니다. 진한 색이 만점", 15 if m else 16, MUTED)]; y = 74 if m else 92
    for i, (name, d) in enumerate(A):
        b.append(t(x0, y + 20, f"{name} ({d['ddb']['n']:,}개)", 16.5 if m else 18, INK, "bold")); y += 32
        for j, (k, lab, c, cb) in enumerate((("ddb", "DynamoDB", D, DB), ("s3", "S3 Vectors", V, VB))):
            p = d[k]["perfect_share"]; n = round(p * 100); s = 12.4 if m else 17; X = x0 if m or not j else 500; per = 25
            Y = y + (j * 104 if m else 0); b += [t(X, Y + 16, lab, 15.5 if m else 17, c, "bold"), t(X + (per * s if not m else 310), Y + 16, f"{pct(p)} 만점, recall {pct(d[k]['recall'])}", 15 if m else 16, INK, "bold", "end")]
            b += [box(X + (q % per) * s, Y + 26 + q // per * s, s - 2.4, s - 2.4, c if q < n else cb, rx=2) for q in range(100)]
        y += 214 if m else 114
    return b, y + 4
both("vsearch-recall", "질문 100개 중 10개를 모두 맞힌 질문", "; ".join(f"{n}: DynamoDB {pct(d['ddb']['perfect_share'])} 만점, recall {pct(d['ddb']['recall'], 2)}. S3 Vectors {pct(d['s3']['perfect_share'])} 만점, recall {pct(d['s3']['recall'], 2)}" for n, d in A) + ".", f3)

# ---- 4. 조건을 걸었을 때
exact = lambda x: "100%" if x == 1 else pct(x, 1 if x < .9995 else 2)
F = S["filter"]; mean = lambda x: sum(int(k) * v for k, v in x["returned"].items()) / x["n"]
ROWS = [("g5", "5개", 5), ("g100", "100개", 10), ("g1k", "1,000개", 10), ("g10k", "1만 개", 10), ("g50k", "5만 개", 10)]
def f4(W, m):
    x0, w = (16, 328) if m else (28, 904); b = [t(x0, 32 if m else 42, "조건을 걸면 몇 개를 돌려주나", 18 if m else 22, INK, "bold"), t(x0, 57 if m else 70, "줄은 맞는 문단의 수, 작은 글씨는 recall" if m else "10개를 달라고 했을 때 돌려받은 개수의 평균. 작은 글씨는 recall. 줄은 10만 개 중 조건에 맞는 문단의 수", 15 if m else 16, MUTED)]; y = 72 if m else 90
    cols = [("inline", ["DynamoDB", "인라인 필터"], D), ("hash", ["DynamoDB", "파티션 키"], D), ("s3", ["S3 Vectors", "필터"], V)]; lw = 62 if m else 150; cw = (w - lw) / 3
    for j, (_, l, c) in enumerate(cols): b += [t(x0 + lw + cw * (j + .5), y + 16 + i * 19, s, 14 if m else 16.5, c, "bold", "middle") for i, s in enumerate(l)]
    y += 46
    for g, lab, want in ROWS:
        b.append(t(x0, y + 34, lab, 16 if m else 18, INK, "bold"))
        for j, (k, _, _) in enumerate(cols):
            v = F[g][f"{k}-{g}"]; r = mean(v); bad = r < want - .05; low = not bad and v["recall"] < .9; X = x0 + lw + cw * j + 3
            b += [box(X, y, cw - 6, 56, NOB if bad else VB if low else OKB), t(X + cw / 2 - 3, y + 25, (f"평균 {r:.1f}개" if m else f"{want}개 중 {r:.1f}개") if bad else f"{want}개 모두", 14.5 if m else 17.5, NO if bad else V if low else OK, "bold", "middle"), t(X + cw / 2 - 3, y + 46, exact(v["recall"]), 14.5 if m else 15, INK, "normal", "middle")]
        y += 62
    X = x0
    for c, k, s in ((NOB, NO, "덜 돌려줌"), (VB, V, "recall 90% 미만"), (OKB, OK, "recall 90% 이상")): b += [box(X, y + 4, 16, 16, c, k, 3), t(X + 22, y + 17, s, 14)]; X += (86 if m else 92) if s[0] == "덜" else (122 if m else 134)
    return b, y + 34
both("vsearch-filter", "조건을 걸면 몇 개를 돌려주나", "10개를 달라고 했을 때. " + " ".join(f"맞는 문단 {l}: 인라인 필터 평균 {mean(F[g]['inline-' + g]):.1f}개(recall {exact(F[g]['inline-' + g]['recall'])}), 파티션 키 {mean(F[g]['hash-' + g]):.1f}개(recall {exact(F[g]['hash-' + g]['recall'])}), S3 Vectors {mean(F[g]['s3-' + g]):.1f}개(recall {exact(F[g]['s3-' + g]['recall'])})." for g, l, _ in ROWS), f4)

# ---- 5. 속도와 새 글이 보이는 때
def f5(W, m):
    x0, w = (16, 328) if m else (28, 904); L = [(s, S["main"][k]["latency"], c) for k, s, c in (("ddb", "DynamoDB", D), ("s3", "S3 Vectors", V))]; R = [(s, S["fresh"][k], c) for k, s, c in (("ddb", "DynamoDB", D), ("s3", "S3 Vectors", V))]
    b = [t(x0, 32 if m else 42, "검색 한 번과 새 글이 보이기까지", 18 if m else 22, INK, "bold")]; y = 48 if m else 60
    for title, sub, rows in (("검색 한 번에 걸린 시간", "절반: 두 번 중 한 번은 이 안에. 99%: 100번 중 99번이 이 안에" if not m else "99%는 100번 중 99번이 이 안에 끝난 시간", [(s, v["p50"], v["p99"], c) for s, v, c in L]), ("쓰기 시작부터 검색에 나올 때까지", "막대의 눈금은 위와 다릅니다", [(s, v["write_start_to_visible_ms"]["p50"], v["write_start_to_visible_ms"]["p99"], c) for s, v, c in R])):
        b += [t(x0, y + 24, title, 17 if m else 19, INK, "bold"), t(x0, y + 47, sub, 14 if m else 15.5, MUTED)]; y += 60; mx = max(r[2] for r in rows); lw = 0 if m else 130; full = w - lw - (0 if m else 130)
        for s, a, z, c in rows:
            if m: b.append(t(x0, y + 14, s, 15.5, c, "bold")); y += 20
            else: b.append(t(x0, y + 32, s, 17, c, "bold"))
            for v, o, lab in ((a, 1, "절반"), (z, .45, "99%")):
                bw = max(v / mx * (full - (90 if m else 0)), 3); b += [f'<rect x="{x0 + lw}" y="{y}" width="{bw:.1f}" height="20" rx="4" fill="{c}" opacity="{o}"/>', t(x0 + lw + bw + 8, y + 15.5, f"{lab} {v:,.0f}ms", 15, INK, "bold")]; y += 24
            y += 10
        y += 8
    return b, y + 2
both("vsearch-speed", "검색 한 번과 새 글이 보이기까지", " ".join(f"{s} 검색은 절반이 {v['p50']}ms, 99%가 {v['p99']}ms 안에 끝났다." for s, v in (("DynamoDB", S["main"]["ddb"]["latency"]), ("S3 Vectors", S["main"]["s3"]["latency"]))) + " 쓰기 시작부터 검색에 나올 때까지: " + " ".join(f"{s} 절반 {S['fresh'][k]['write_start_to_visible_ms']['p50']:.0f}ms, 99% {S['fresh'][k]['write_start_to_visible_ms']['p99']:.0f}ms." for k, s in (("ddb", "DynamoDB"), ("s3", "S3 Vectors"))), f5)

# ---- 6. 한 달 비용
C = S["cost"]["scale"]; Q = [("10000", "1만 번"), ("100000", "10만 번"), ("1000000", "100만 번"), ("10000000", "1,000만 번")]; N = [("100000", "10만 개"), ("1000000", "100만 개"), ("10000000", "1,000만 개")]
def f6(W, m):
    x0, w = (16, 328) if m else (28, 904); b = [t(x0, 32 if m else 42, "한 달 비용이 더 적은 쪽", 18 if m else 22, INK, "bold"), t(x0, 57 if m else 70, "보관과 검색만. 위가 DynamoDB, 아래가 S3 Vectors" if not m else "보관+검색. 위 DynamoDB, 아래 S3 Vectors", 14.5 if m else 16, MUTED)]; y = 72 if m else 88
    lw = 76 if m else 170; cw = (w - lw) / 3; b += [t(x0, y + 18, "월 검색", 14.5 if m else 16.5, MUTED, "bold")] + [t(x0 + lw + cw * (j + .5), y + 18, n, 14.5 if m else 17, INK, "bold", "middle") for j, (_, n) in enumerate(N)]; y += 30
    for q, ql in Q:
        b.append(t(x0, y + 38, ql, 15 if m else 18, INK, "bold"))
        for j, (n, _) in enumerate(N):
            d, s = C[n]["total_month"][q]; dw = d < s; X = x0 + lw + cw * j + 3; b += [box(X, y, cw - 6, 60, DB if dw else VB, D if dw else V)]
            for yy, v, c, win in ((25, d, D, dw), (48, s, V, not dw)): b.append(t(X + cw / 2 - 3, y + yy, usd(v), 15 if m else 17, c if win else MUTED, "bold" if win else "normal", "middle"))
        y += 66
    X = x0; b += [box(X, y + 4, 16, 16, DB, D, 3), t(X + 23, y + 17, "DynamoDB가 적음", 14.5), box(X + 158, y + 4, 16, 16, VB, V, 3), t(X + 181, y + 17, "S3 Vectors가 적음", 14.5)]
    return b, y + 34
both("vsearch-cost", "한 달 비용이 더 적은 쪽", "보관과 검색 비용의 합. " + " ".join(f"벡터 {nl}, 월 검색 {ql}: DynamoDB {usd(C[n]['total_month'][q][0])}, S3 Vectors {usd(C[n]['total_month'][q][1])}." for q, ql in Q for n, nl in N), f6)
