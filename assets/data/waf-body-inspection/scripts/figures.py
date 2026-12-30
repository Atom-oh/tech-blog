#!/usr/bin/env python3
"""Draw the article's figures from measured/summary.json (desktop 960 and mobile 360 wide)."""
import json
from html import escape
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
ASSETS = LAB.parents[1]
S = json.loads((LAB / "measured/summary.json").read_text(encoding="utf-8"))
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, SUB, PAPER, LINE = "#262724", "#5f615a", "#faf9f6", "#cfcdc4"
GOOD, BAD, NEUTRAL = ("#dcebe2", "#2f5f51"), ("#f6ddd1", "#a53f1c"), ("#ecebe5", "#262724")


def one(phase, case):
    """The single observed outcome of a phase/case; the figures refuse to average a split result."""
    rows = S[phase][case]
    assert len(rows) == 1 and rows[0]["n"] == 5, (phase, case, rows)
    return rows[0]


def t(x, y, text, size=15, fill=INK, anchor="start", bold=False):
    weight = "bold" if bold else "normal"
    return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}">{escape(text)}</text>'


def box(x, y, w, h, colors, lines, size=14):
    fill, ink = colors
    out = [f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}"/>']
    top = y + h / 2 - (len(lines) - 1) * (size + 5) / 2 + size * 0.35
    out += [t(x + w / 2, round(top + i * (size + 5), 1), line, size, ink, "middle", i == 0) for i, line in enumerate(lines)]
    return "".join(out)


def arrow(x1, y1, x2, y2, color=INK, dash=False):
    d = ' stroke-dasharray="6 6"' if dash else ""
    head = (f"M{x2 - 9} {y2 - 6}L{x2} {y2}L{x2 - 9} {y2 + 6}" if y1 == y2 else f"M{x2 - 6} {y2 - 9}L{x2} {y2}L{x2 + 6} {y2 - 9}")
    return (f'<path d="M{x1} {y1}L{x2} {y2}" stroke="{color}" stroke-width="2.5" fill="none"{d}/>'
            f'<path d="{head}" stroke="{color}" stroke-width="2.5" fill="none"/>')


def svg(name, w, h, title, desc, parts):
    (ASSETS / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" font-family="{FONT}"><title>{escape(title)}</title>'
        f'<desc>{escape(desc)}</desc><rect width="{w}" height="{h}" rx="16" fill="{PAPER}"/>\n' + "\n".join(parts) + "\n</svg>\n",
        encoding="utf-8")


def flow():
    title = "WAF가 보는 범위와 origin이 받는 범위"
    desc = ("Client가 보낸 body 중 CloudFront 16KB, ALB 8KB까지의 앞부분만 host service가 AWS WAF에 전달한다. "
            "WAF가 허용하면 host service는 body 전체를 origin에 보낸다.")
    head = [t(28, 42, title, 22, bold=True), t(28, 68, "24KB body를 보낸 경우 (CloudFront 기본 한도)", 15, SUB)]
    wide = head + [
        box(28, 150, 190, 90, NEUTRAL, ["Client", "24KB body"], 16),
        box(330, 150, 250, 90, NEUTRAL, ["Host service", "CloudFront · ALB"], 16),
        box(330, 300, 250, 80, BAD, ["AWS WAF", "앞 16KB만 검사"], 16),
        box(720, 150, 212, 90, NEUTRAL, ["Origin", "24KB 전부 수신"], 16),
        arrow(218, 195, 328, 195), arrow(430, 240, 430, 298), t(422, 275, "앞 16KB", 14, SUB, "end"),
        '<path d="M520 300L520 244" stroke="#262724" stroke-width="2.5" fill="none"/><path d="M514 253L520 244L526 253" stroke="#262724" stroke-width="2.5" fill="none"/>',
        t(530, 275, "Allow / Block", 14, SUB), arrow(580, 195, 718, 195), t(650, 184, "Allow면 전체", 14, SUB, "middle"),
        # the body bar
        t(28, 424, "body 24KB", 14, SUB),
        '<rect x="130" y="406" width="535" height="28" fill="#dcebe2"/><rect x="665" y="406" width="267" height="28" fill="#f6ddd1"/>',
        t(397, 425, "검사함: 0 ~ 16,383 byte", 14, GOOD[1], "middle", True), t(798, 425, "검사 안 함: 8KB", 14, BAD[1], "middle", True),
    ]
    svg("waf-body-flow.svg", 960, 460, title, desc, wide)
    narrow = [t(18, 34, "WAF가 보는 범위와", 19, bold=True), t(18, 58, "origin이 받는 범위", 19, bold=True),
              t(18, 82, "24KB body, CloudFront 기본 한도", 14, SUB),
              box(60, 100, 240, 58, NEUTRAL, ["Client", "24KB body"]), arrow(93, 158, 93, 188),
              box(18, 190, 150, 70, NEUTRAL, ["Host service", "CloudFront · ALB"]),
              box(222, 190, 120, 70, BAD, ["AWS WAF", "앞 16KB만"]),
              arrow(168, 212, 220, 212), t(195, 204, "16KB", 12, SUB, "middle"),
              '<path d="M222 240L170 240" stroke="#262724" stroke-width="2.5" fill="none"/><path d="M179 234L170 240L179 246" stroke="#262724" stroke-width="2.5" fill="none"/>',
              t(195, 260, "Allow", 12, SUB, "middle"),
              arrow(93, 260, 93, 404), t(103, 336, "Allow면 24KB 전부", 13, SUB),
              box(18, 406, 150, 58, NEUTRAL, ["Origin", "24KB 전부 수신"]),
              '<rect x="18" y="486" width="216" height="30" fill="#dcebe2"/><rect x="234" y="486" width="108" height="30" fill="#f6ddd1"/>',
              t(126, 506, "검사 16KB", 13, GOOD[1], "middle", True), t(288, 506, "미검사 8KB", 13, BAD[1], "middle", True)]
    svg("waf-body-flow-mobile.svg", 360, 536, title, desc, narrow)


ROWS = [("marker-ends-at-limit", "표식이 한도 직전에 끝남", "oversize body, 표식은 검사 범위 안"),
        ("marker-straddles-limit", "표식이 한도에 걸침", "앞 절반만 검사 범위"),
        ("marker-starts-at-limit", "표식이 한도에서 시작", "검사 범위 밖"),
        ("marker-past-limit", "표식이 한도 + 4KB", "검사 범위 밖"),
        ("oversize-no-marker", "표식 없는 oversize body", "정상 요청에 해당")]
COLS = [("cont", "CONTINUE"), ("match", "MATCH"), ("nomatch", "NO_MATCH")]


def cell(case, handling):
    out = []
    for phase in (f"cf16-block-{handling}", f"alb8-block-{handling}"):
        r = one(phase, case)
        out.append((r["status"], r["origin_len"] is not None))
    assert out[0] == out[1], (case, handling, out)  # CloudFront and ALB agreed in every cell
    blocked = out[0][0] == 403
    if case == "oversize-no-marker":
        return (BAD, ["차단", "정상 요청 오탐"]) if blocked else (GOOD, ["통과", "원하는 결과"])
    return (GOOD, ["차단", "403"]) if blocked else (BAD, ["통과", "origin 도달"])


def matrix():
    title = "표식 위치와 oversize handling별 Block rule 결과"
    desc = "body에 표식 문자열이 있으면 Block하는 rule. CloudFront 16KB와 ALB 8KB 기본 한도에서 결과가 같았고 칸마다 5번씩 쟀다. "
    desc += " / ".join(f"{label}: " + ", ".join(f"{n} {cell(c, h)[1][0]}" for h, n in COLS) for c, label, _ in ROWS)
    wide = [t(28, 42, title, 22, bold=True), t(28, 68, "CloudFront 16KB와 ALB 8KB에서 같은 결과, 칸마다 5/5", 15, SUB)]
    for i, (_, name) in enumerate(COLS):
        wide.append(t(470 + i * 176, 108, name, 17, anchor="middle", bold=True))
    for j, (case, label, note) in enumerate(ROWS):
        y = 126 + j * 74
        wide += [t(28, y + 28, label, 17, bold=True), t(28, y + 52, note, 14, SUB)]
        for i, (h, _) in enumerate(COLS):
            colors, lines = cell(case, h)
            wide.append(box(386 + i * 176, y, 168, 66, colors, lines, 14))
    svg("waf-body-matrix.svg", 960, 512, title, desc, wide)
    narrow = [t(18, 34, "표식 위치 × oversize handling", 19, bold=True), t(18, 58, "Block rule 결과, CF 16KB = ALB 8KB", 13, SUB)]
    for j, (case, label, _) in enumerate(ROWS):
        y = 74 + j * 108
        narrow.append(t(18, y + 18, label, 15, bold=True))
        for i, (h, name) in enumerate(COLS):
            colors, lines = cell(case, h)
            narrow.append(t(18 + i * 110 + 52, y + 38, name, 12, SUB, "middle"))
            narrow.append(box(18 + i * 110, y + 46, 104, 52, colors, [lines[0], lines[1].replace("정상 요청 ", "")], 12))
    svg("waf-body-matrix-mobile.svg", 360, 620, title, desc, narrow)


SIZES = [("len-limit+1", "한도 + 1B"), ("len-limit+8k", "한도 + 8KB"), ("len-limit*3", "한도 × 3"), ("len-limit*8", "한도 × 8")]
THRESH = [("gt-mid", "GT 한도+4KB"), ("gt-high", "GT 한도×4")]


def size_cell(size, thresh, handling):
    a, b = (f"{thresh}-{handling}" in one(f"{p}-sizeprobe", size)["matched"] for p in ("cf16", "alb8"))
    assert a == b, (size, thresh, handling)
    return a


def size():
    title = "body 크기 rule의 oversize handling별 match 여부"
    desc = "SizeConstraint GT threshold. CloudFront 16KB, ALB 8KB에서 같은 결과. " + " / ".join(
        f"{tl}, body {sl}: " + ", ".join(f"{n} {'match' if size_cell(s, th, h) else 'no match'}" for h, n in COLS)
        for th, tl in THRESH for s, sl in SIZES)
    wide = [t(28, 42, title, 22, bold=True), t(28, 68, "threshold를 검사 한도보다 크게 잡은 SizeConstraint, CloudFront = ALB, 칸마다 5/5", 15, SUB)]
    narrow = [t(18, 34, "body 크기 rule의 match 여부", 19, bold=True), t(18, 58, "threshold > 검사 한도", 13, SUB)]
    y, ny = 92, 74
    for th, tl in THRESH:
        wide.append(t(28, y + 20, f"SizeConstraint {tl}", 17, bold=True))
        narrow.append(t(18, ny + 18, tl, 16, bold=True))
        for i, (_, sl) in enumerate(SIZES):
            wide.append(t(300 + i * 164, y + 46, f"body {sl}", 14, SUB, "middle"))
        for i, (h, name) in enumerate(COLS):
            narrow.append(t(146 + i * 72, ny + 42, name, 11, SUB, "middle"))
            wide.append(t(28, y + 82 + i * 40, name, 15))
            for j, (s, sl) in enumerate(SIZES):
                m = size_cell(s, th, h)
                style = (("#d9e3f0", "#1f4a7a"), ["match"]) if m else (NEUTRAL, ["no match"])
                wide.append(box(224 + j * 164, y + 60 + i * 40, 152, 34, *style))
                narrow.append(box(112 + i * 72, ny + 52 + j * 34, 68, 30, style[0], ["match" if m else "–"], 12))
        for j, (_, sl) in enumerate(SIZES):
            narrow.append(t(18, ny + 72 + j * 34, sl, 13))
        y += 200
        ny += 206
    svg("waf-body-size.svg", 960, y + 10, title, desc, wide)
    svg("waf-body-size-mobile.svg", 360, ny + 6, title, desc, narrow)


if __name__ == "__main__":
    flow()
    matrix()
    size()
