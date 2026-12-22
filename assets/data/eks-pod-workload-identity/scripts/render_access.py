#!/usr/bin/env python3
"""Draw the S3 access matrix (policy x Pod) from the measured JSONL files.
Usage: render_access.py <results_dir> <out_dir>"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from xml.sax.saxutils import escape as e

FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, LINE = "#262724", "#686a63", "#faf9f6", "#d6d6cf"
ORANGE, ORANGE_BG = "#b44824", "#f6e7de"
GREEN, GREEN_BG = "#3f6b5f", "#edf2ef"
BLUE = "#2f5d8a"

ROWS = [  # (file, title, condition)
    ("A0-control.jsonl", "대조군", "ID·버킷 정책 없음"),
    ("A-research-only.jsonl", "SA 하나만 허용", "Subject = …/ns/ep06/sa/research"),
    ("C-ns-wildcard.jsonl", "네임스페이스 와일드카드", "Subject like …/ns/ep06/*"),
    ("P-per-pod-access.jsonl", "Pod 하나만 허용", "Subject = …/sa/worker/pod/worker-a"),
    ("S-session-tag.jsonl", "세션 태그(비교)", "PrincipalTag/kubernetes-pod-name"),
]
COLS = [  # (pod name in data, label, sub label)
    ("research-1", "research-1", "ep06 / research"),
    ("analytics-1", "analytics-1", "ep06 / analytics"),
    ("other-research-1", "other-research-1", "ep06-other / research"),
    ("worker-a", "worker-a", "ep06 / worker"),
    ("worker-b", "worker-b", "ep06 / worker"),
]


def load(rd):
    m = {}
    for f, _, _ in ROWS:
        c = defaultdict(Counter)
        for line in (rd / f).read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                c[r["pod"]][r["result"]] += 1
        m[f] = c
    return m


def t(x, y, s, size=14, color=INK, weight="normal", anchor="start", mono=False):
    fam = ' font-family="ui-monospace, SFMono-Regular, Menlo, monospace"' if mono else ""
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" '
            f'text-anchor="{anchor}"{fam}>{e(s)}</text>')


def cell(counter):
    if not counter:
        return None
    n = sum(counter.values())
    ok = counter.get("ok", 0)
    if ok == n:
        return ("허용", f"{ok}/{n}", GREEN, GREEN_BG)
    if ok == 0:
        return ("거부", f"{n - ok}/{n}", ORANGE, ORANGE_BG)
    return ("섞임", f"ok {ok}/{n}", BLUE, "#e6eef6")


HEAD = ('<title>같은 IAM 역할을 쓰는 다섯 Pod의 S3 접근 결과</title>'
        '<desc>버킷 정책 조건을 바꿔 가며 같은 역할(ep06-wid-pod-role)을 쓰는 Pod마다 ListObjectsV2를 호출한 결과. '
        'ID가 없을 때는 모두 허용, Subject를 research로 고정하면 research-1만 허용, 네임스페이스 와일드카드면 ep06 네임스페이스만 허용, '
        'Pod 단위 template이면 worker-a만 허용, 세션 태그 kubernetes-pod-name 조건으로도 worker-a만 허용되었다.</desc>')


def desktop(m):
    W = 960
    x0, cw = 285, 131
    top, rh = 108, 74
    H = top + rh * len(ROWS) + 56
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}" font-size="14" fill="{INK}">',
         HEAD, f'<rect width="{W}" height="{H}" rx="16" fill="{BG}"/>',
         t(28, 40, "같은 IAM 역할, 다른 결과", 20, INK, "bold"),
         t(28, 64, "S3 ListObjectsV2 · 서울 · 칸 안 숫자는 성공 또는 거부 횟수/시도 횟수", 13, MUTED)]
    for j, (_, lab, sub) in enumerate(COLS):
        cx = x0 + cw * j + cw / 2
        s += [t(cx, top - 22, lab, 14, INK, "bold", "middle"), t(cx, top - 6, sub, 11.5, MUTED, anchor="middle")]
    for i, (f, title, cond) in enumerate(ROWS):
        y = top + rh * i
        s.append(f'<path d="M20 {y}H{W - 20}" stroke="{LINE}"/>')
        s += [t(28, y + 32, title, 15, INK, "bold"), t(28, y + 54, cond, 11.5, MUTED, mono=True)]
        for j, (pod, _, _) in enumerate(COLS):
            c = cell(m[f].get(pod))
            cx = x0 + cw * j
            if c is None:
                s.append(t(cx + cw / 2, y + 44, "—", 16, LINE, "normal", "middle"))
                continue
            word, num, fg, bg = c
            s.append(f'<rect x="{cx + 10}" y="{y + 12}" width="{cw - 20}" height="{rh - 24}" rx="10" fill="{bg}" stroke="{fg}" stroke-width="1.2"/>')
            s += [t(cx + cw / 2, y + 38, word, 17, fg, "bold", "middle"), t(cx + cw / 2, y + 56, num, 12, fg, "normal", "middle")]
    yb = top + rh * len(ROWS)
    s.append(f'<path d="M20 {yb}H{W - 20}" stroke="{LINE}"/>')
    s.append(t(28, yb + 32, "— 는 그 조건에서 재지 않은 조합. 다섯 Pod 모두 IAM 역할은 ep06-wid-pod-role 하나다.", 12.5, MUTED))
    s.append("</svg>")
    return "\n".join(s)


def mobile(m):
    W = 360
    blocks = []
    y = 84
    for f, title, cond in ROWS:
        pods = [(p, lab) for p, lab, _ in COLS if m[f].get(p)]
        h = 64 + 34 * len(pods)
        blocks.append((y, h, f, title, cond, pods))
        y += h + 14
    H = y + 16
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}" font-size="14" fill="{INK}">',
         HEAD, f'<rect width="{W}" height="{H}" rx="16" fill="{BG}"/>',
         t(20, 38, "같은 IAM 역할, 다른 결과", 19, INK, "bold"),
         t(20, 60, "S3 ListObjectsV2 · 서울", 12.5, MUTED)]
    for y, h, f, title, cond, pods in blocks:
        s.append(f'<rect x="12" y="{y}" width="{W - 24}" height="{h}" rx="12" fill="#fff" stroke="{LINE}"/>')
        s += [t(26, y + 26, title, 15, INK, "bold"), t(26, y + 46, cond, 10.5, MUTED, mono=True)]
        for k, (pod, lab) in enumerate(pods):
            word, num, fg, bg = cell(m[f][pod])
            yy = y + 60 + 34 * k
            s.append(t(26, yy + 19, lab, 13.5, INK))
            s.append(f'<rect x="{W - 140}" y="{yy}" width="114" height="27" rx="8" fill="{bg}" stroke="{fg}" stroke-width="1"/>')
            s.append(t(W - 83, yy + 18.5, f"{word} {num}", 13, fg, "bold", "middle"))
    s.append("</svg>")
    return "\n".join(s)


if __name__ == "__main__":
    rd, od = Path(sys.argv[1]), Path(sys.argv[2])
    m = load(rd)
    (od / "eks-pod-wid-access.svg").write_text(desktop(m))
    (od / "eks-pod-wid-access-mobile.svg").write_text(mobile(m))
    print("ok")
