#!/usr/bin/env python3
"""Dot plot of every measured delay, one row per environment.
Usage: render_latency.py <out_dir> <label|sublabel|latency.jsonl>..."""
import json, math, statistics, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

DASH = ' stroke-dasharray="5 4"'
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, GRID, DOT, ACC = "#262724", "#5f615a", "#faf9f6", "#deded6", "#2f5d8a", "#b44824"
XMAX = 100
rows = []
for a in sys.argv[2:]:
    label, subl, path = a.split("|")
    v = sorted(json.loads(l)["delay_s"] for l in Path(path).read_text().splitlines())
    rows.append((label, subl, v, statistics.median(v), v[math.ceil(.95 * len(v)) - 1]))
assert max(r[2][-1] for r in rows) <= XMAX


def t(x, y, s, size=14, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'


def draw(W, mobile):
    x0, x1 = (18, W - 18) if mobile else (286, W - 34)
    top, rh = (92, 136) if mobile else (96, 92)
    X = lambda s: x0 + (x1 - x0) * s / XMAX
    H = top + rh * len(rows) + 40
    sm = 13 if mobile else 15.5                        # the desktop figure is shown at about 83% size
    s = [t(18 if mobile else 28, 32, "변경 완료부터 새 파일이 보일 때까지", 17 if mobile else 19, INK, "bold"),
         t(18 if mobile else 28, 54, f"점 하나가 1회 · 방식 B · 줄마다 {len(rows[0][2])}회", sm, MUTED)]
    for g in range(0, XMAX + 1, 20):
        s += [f'<path d="M{X(g):.1f} {top - 14}V{H - 34}" stroke="{ACC if g == 60 else GRID}" stroke-width="{1.6 if g == 60 else 1}"{DASH if g == 60 else ""}/>',
              t(X(g), H - 14, f"{g}초" if g else "0", sm, MUTED, anchor="end" if g == XMAX else "middle")]
    s.append(t(X(60), top - 20, "syncFrequency 60초", sm, INK, "bold", "middle"))
    for i, (label, subl, v, med, p95) in enumerate(rows):
        y = top + rh * i
        val = f"중앙값 {med:.1f} · P95 {p95:.1f} · 최대 {v[-1]:.1f}초"
        if mobile:
            s += [f'<rect x="{x0 - 4}" y="{y - 2}" width="{x1 - x0 + 8}" height="46" fill="{BG}"/>', t(x0, y + 15, label, 15, INK, "bold"), t(x0 + 8 + 15 * 0.62 * len(label) + 14, y + 15, subl, 13, MUTED), t(x0, y + 37, val, 13.5)]
            cy = y + 86
        else:
            s += [t(28, y + 22, label, 17, INK, "bold"), t(28, y + 42, subl, sm, MUTED), t(28, y + 62, val.replace(" · 최대", "·최대").replace(" · P95", "·P95"), sm)]
            cy = y + 38
        s.append(f'<path d="M{X(0)} {cy}H{X(XMAX)}" stroke="{GRID}"/>')
        used = []
        for d in v:                                  # stack dots that would overlap, alternating up and down
            k = 0
            while any(abs(X(d) - a) < 8.6 and b == k for a, b in used): k = -k if k > 0 else -k + 1
            used.append((X(d), k)); s.append(f'<circle cx="{X(d):.1f}" cy="{cy + k * 7.5:.1f}" r="4" fill="{DOT}" stroke="{BG}" stroke-width="1"/>')
        s.append(f'<path d="M{X(med):.1f} {cy - 28}V{cy + 28}" stroke="{INK}" stroke-width="2.5"/>')
    alt = " ".join(f"{l}({b}) {len(v)}회: 중앙값 {m:.1f}초, P95 {p:.1f}초, 최소 {v[0]:.1f}초, 최대 {v[-1]:.1f}초." for l, b, v, m, p in rows)
    print(alt)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}"><title>ConfigMap 변경이 Pod 안 파일에 보일 때까지의 지연</title><desc>{e(alt)} 세로 굵은 선은 중앙값.</desc>'
            f'<rect width="{W}" height="{H}" rx="14" fill="{BG}"/>' + "\n".join(s) + "</svg>\n")


out = Path(sys.argv[1])
(out / "configmap-stale-latency.svg").write_text(draw(960, False))
(out / "configmap-stale-latency-mobile.svg").write_text(draw(360, True))
