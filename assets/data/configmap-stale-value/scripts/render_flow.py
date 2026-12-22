#!/usr/bin/env python3
"""Draw what each reader points at before and after the change, using values from snapshot.jsonl.
Usage: render_flow.py <snapshot.jsonl> <out_dir>"""
import json, re, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

DASH = ' stroke-dasharray="5 4"'
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, LINE = "#262724", "#5f615a", "#faf9f6", "#b9b9b0"
OLD, OLD_BG, NEW, NEW_BG = "#b44824", "#f6e7de", "#3f6b5f", "#e4eee9"
snap = {r["phase"]: r for r in map(json.loads, Path(sys.argv[1]).read_text().splitlines())}
before, after = snap["before"], snap["after"]
short = lambda link: ".." + "_".join(re.search(r"(\d\d_\d\d_\d\d)\.", link).group(1).split("_"))
fd = after["apps"]["keepfd"]["fds"][0]
sub = after["apps"]["subpath"]
assert (after["apps"]["reopen"]["level"], after["apps"]["keepfd"]["level"], sub["level"], after["apps"]["env"]["level"], after["apps"]["startup"]["level"]) == ("DEBUG", "INFO", "INFO", "INFO", "INFO")
assert fd["inode"] == sub["path_inode"] == before["inode"] != after["inode"] and fd["nlink"] == sub["path_nlink"] == 0


def t(x, y, s, size=14, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'


def box(x, y, w, h, fill, stroke, dash=False):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="9" fill="{fill}" stroke="{stroke}" stroke-width="1.6"{DASH if dash else ""}/>'


def arrow(x1, y1, x2, y2, c):
    return f'<path d="M{x1} {y1}L{x2 - 7} {y2}" stroke="{c}" stroke-width="2" fill="none"/><path d="M{x2} {y2}l-9 -5v10z" fill="{c}"/>'


def panel(ox, oy, w, new):
    lw, px, pw, rw = (148, 160, 50, 116) if w < 400 else (184, 212, 66, 146)
    rx, h, step = w - rw, 58, 72
    f, sm = (13, 13) if w < 400 else (16, 15.5)
    ys = [44 + i * step for i in range(4)]
    s = [f'<g transform="translate({ox} {oy})">', t(0, 20, "변경 후: DEBUG" if new else "변경 전: INFO", 17, INK, "bold")]
    readers = [("경로를 다시 열기", "방식 B"), (f"열어 둔 fd {fd['fd']}", "방식 C"), ("subPath 마운트", "방식 D"), ("환경변수·메모리", "방식 A·E")]
    for i, (a, b) in enumerate(readers):
        good = new and i == 0
        c = NEW if good else (OLD if new else LINE)
        s += [box(0, ys[i], lw, h, "#fff", c), t(12, ys[i] + 25, a, f + 0.5, INK, "bold"), t(12, ys[i] + 45, b, sm, MUTED)]
    mid = lambda i: ys[i] + h / 2
    c0, cx = (NEW if new else MUTED), (OLD if new else MUTED)
    s += [box(px, mid(0) - 15, pw, 30, "#fff", c0), t(px + pw / 2, mid(0) + 5, "..data", sm, INK, "bold", "middle"),
          f'<path d="M{lw} {mid(0)}H{px}" stroke="{c0}" stroke-width="2"/>', arrow(px + pw, mid(0), rx, mid(0), c0)]
    for i in (1, 2): s.append(arrow(lw, mid(i), rx, mid(i), cx))
    s.append(arrow(lw, mid(3), rx, mid(3), cx))
    cxr = rx + rw / 2
    def content(y, h_, level, l1, l2, fill, stroke, dash=False):
        s.append(box(rx, y, rw, h_, fill, stroke, dash)); m = y + h_ / 2
        s.extend([t(cxr, m - 12, level, 17, INK, "bold", "middle"), t(cxr, m + 8, l1, sm, MUTED, "normal", "middle"), t(cxr, m + 24, l2, sm, MUTED, "normal", "middle")])
    if new:
        content(ys[0] - 6, h + 12, "DEBUG", "새 파일", short(after["data_link"]), NEW_BG, NEW)
        content(ys[1], step + h, "INFO", "이름이 지워진", "옛 파일 (링크 0)", OLD_BG, OLD, True)
    else:
        content(ys[0], 2 * step + h, "INFO", "파일", short(before["data_link"]), "#f0f0ea", LINE)
    content(ys[3] - 4, h + 8, "INFO", "프로세스 안의", "사본", OLD_BG if new else "#f0f0ea", OLD if new else LINE)
    return "\n".join(s + ["</g>"])


def svg(W, H, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}"><title>ConfigMap 변경 전후에 각 읽기 방식이 가리키는 대상</title>'
            f'<desc>변경 전에는 모든 방식이 INFO를 본다. 변경 후에는 경로를 다시 여는 방식만 ..data를 따라 새 파일 DEBUG에 닿고, 열어 둔 fd와 subPath 마운트는 이름이 지워진 옛 파일을, 환경변수와 메모리는 프로세스 안의 사본 INFO를 계속 본다.</desc>'
            f'<rect width="{W}" height="{H}" rx="14" fill="{BG}"/>{body}</svg>\n')


out = Path(sys.argv[2])
(out / "configmap-stale-flow.svg").write_text(svg(960, 366, panel(28, 16, 432, False) + panel(500, 16, 432, True)))
(out / "configmap-stale-flow-mobile.svg").write_text(svg(360, 716, panel(10, 12, 340, False) + panel(10, 366, 340, True)))
