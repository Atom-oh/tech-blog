#!/usr/bin/env python3
"""Draw the revocation timing chart from E1..E4 JSONL (5 reps each).
Usage: render_revoke.py <results_dir> <out_dir>"""
import json
import statistics
import sys
from pathlib import Path
from xml.sax.saxutils import escape as e

FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, LINE = "#262724", "#686a63", "#faf9f6", "#d6d6cf"
ORANGE, ORANGE_BG = "#b44824", "#f6e7de"
GREEN, GREEN_BG = "#3f6b5f", "#edf2ef"
BLUE = "#2f5d8a"

METHODS = [
    ("E1-bucket-deny.jsonl", "버킷 정책에서 거부", "Subject 목록에서 Pod를 뺌"),
    ("E2-attestation.jsonl", "attestation policy 좁히기", "template의 발급 조건을 막음"),
    ("E3-template-delete.jsonl", "template 삭제", "Pod 단위 template을 지움"),
    ("E4-association-disable.jsonl", "association에서 끄기", "workload identity enabled=false"),
]


def kind(p):
    sub = p.get("jwt_sub") or ""
    if sub.startswith("spiffe://"):
        return "id"
    return "nocred" if (p.get("session_token_len") or -1) < 0 else "noid"


def load(rd):
    out = []
    for f, title, how in METHODS:
        reps = [json.loads(l) for l in (rd / f).read_text().splitlines() if l.strip()]
        out.append((title, how, reps))
    return out


def t(x, y, s, size=14.0, color=INK, weight="normal", anchor="start"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" '
            f'text-anchor="{anchor}">{e(s)}</text>')


def marker(x, y, k, r=5.5):
    if k == "id":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{GREEN}"/>'
    if k == "noid":
        return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r - 1}" fill="#fff" stroke="{ORANGE}" stroke-width="2"/>'
    d = r - 0.5
    return (f'<path d="M{x - d:.1f} {y - d:.1f}L{x + d:.1f} {y + d:.1f}M{x - d:.1f} {y + d:.1f}L{x + d:.1f} {y - d:.1f}" '
            f'stroke="{ORANGE}" stroke-width="2.4" stroke-linecap="round"/>')


def running_summary(reps):
    fr = [r["running_fresh"]["first_not_ok_after_s"] for r in reps]
    ca = [r["running_cached"]["first_not_ok_after_s"] for r in reps]
    win = reps[0]["window_s"]
    # a method "blocks" running Pods only if denials become stable (no later success) inside the window
    stable = [r[k]["stable_not_ok_after_s"] for r in reps for k in ("running_fresh", "running_cached")]
    blocked = [v for v in fr + ca if v is not None] if any(v is not None for v in stable) else []
    return fr, ca, win, blocked


HEAD = ('<title>ID를 거두는 네 가지 방법과 막히기까지 걸린 시간</title>'
        '<desc>방법마다 5회 반복. 버킷 정책 거부는 떠 있는 Pod를 약 2초 만에 막았지만 이후 50초가량 성공이 섞였다. '
        'attestation policy 변경, template 삭제, association 끄기는 150초 창 동안 떠 있는 Pod의 S3 접근을 막지 못했고 '
        'S3 접근은 새로 만든 Pod만 영향을 받았다. 새 Pod는 attestation 변경 뒤 5~11초, template 삭제 뒤 6~9초 사이에 만든 것부터 자격 증명을 받지 못했고, '
        'association을 끄면 바로 ID 없는 역할 세션을 받았다.</desc>')


def legend(x, y):
    s = [marker(x, y - 4, "id"), t(x + 12, y, "새 Pod가 ID를 받음", 12.5, MUTED),
         marker(x + 150, y - 4, "noid"), t(x + 162, y, "역할 세션만(ID 없음)", 12.5, MUTED),
         marker(x + 318, y - 4, "nocred"), t(x + 330, y, "자격 증명 자체를 못 받음", 12.5, MUTED)]
    return "\n".join(s)


def desktop(data):
    W = 960
    lx, rx0, rx1 = 28, 250, 560   # running panel x range
    nx0, nx1, nmax = 600, 930, 45.0  # new-pod panel
    top, rh = 120, 128
    H = top + rh * len(data) + 70
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}" font-size="14" fill="{INK}">',
         HEAD, f'<rect width="{W}" height="{H}" rx="16" fill="{BG}"/>',
         t(28, 40, "ID를 거두면 언제 막히나", 20, INK, "bold"),
         t(28, 64, "방법마다 5회 · 떠 있는 Pod는 약 1.2~1.4초 간격으로 S3를 호출 · 동작 API가 돌아온 시각이 0초", 13, MUTED),
         t(rx0, top - 18, "떠 있는 Pod: 처음 거부까지(초)", 14, INK, "bold"),
         t(nx0, top - 18, "동작 뒤 새로 만든 Pod(만든 시각, 초)", 14, INK, "bold")]
    rmax = float(data[0][2][0]["window_s"])

    def rxpos(v):
        return rx0 + (rx1 - rx0) * min(v, rmax) / rmax

    def nxpos(v):
        return nx0 + (nx1 - nx0) * min(v, nmax) / nmax

    for i, (title, how, reps) in enumerate(data):
        y = top + rh * i
        s.append(f'<path d="M20 {y}H{W - 20}" stroke="{LINE}"/>')
        s += [t(lx, y + 34, title, 15, INK, "bold"), t(lx, y + 56, how, 12, MUTED)]
        fr, ca, win, blocked = running_summary(reps)
        rmax = float(win)
        # running panel
        base = y + rh - 26
        s.append(f'<path d="M{rx0} {base}H{rx1}" stroke="{MUTED}" stroke-width="1"/>')
        for v in (0, 30, 60, 90, 120, 150):
            if v <= rmax:
                s.append(f'<path d="M{rxpos(v):.1f} {base}v4" stroke="{MUTED}"/>')
                s.append(t(rxpos(v), base + 16, str(v), 10.5, MUTED, anchor="middle"))
        if blocked:
            for k, r in enumerate(reps):
                yy = y + 20 + k * 14
                for v, col in ((r["running_fresh"]["first_not_ok_after_s"], ORANGE),
                               (r["running_cached"]["first_not_ok_after_s"], BLUE)):
                    if v is not None:
                        s.append(f'<circle cx="{rxpos(v):.1f}" cy="{yy}" r="4" fill="{col}"/>')
                for v, col in ((r["running_fresh"]["stable_not_ok_after_s"], ORANGE),
                               (r["running_cached"]["stable_not_ok_after_s"], BLUE)):
                    if v is not None:
                        s.append(f'<circle cx="{rxpos(v):.1f}" cy="{yy}" r="4" fill="none" stroke="{col}" stroke-width="1.5"/>')
            med = statistics.median([v for v in fr + ca if v is not None])
            s.append(t(lx, y + 82, f"처음 거부 중앙값 {med:.1f}초", 13, ORANGE, "bold"))
            s.append(t(lx, y + 100, "속 빈 점: 성공이 다시 안 나온 시각", 11.5, MUTED))
        else:
            s.append(f'<rect x="{rx0}" y="{y + 30}" width="{rx1 - rx0}" height="26" rx="6" fill="{GREEN_BG}" stroke="{GREEN}"/>')
            s.append(t((rx0 + rx1) / 2, y + 48, f"{int(rmax)}초 동안 계속 허용 · fresh·cached 각 5회", 12.5, GREEN, "bold", "middle"))
            stray = sum(r[k]["n_not_ok_after"] for r in reps for k in ("running_fresh", "running_cached"))
            if stray:
                s.append(t((rx0 + rx1) / 2, y + 74, f"일시 거부 {stray}건(직후 다시 성공)", 11.5, MUTED, anchor="middle"))
        # new-pod panel
        s.append(f'<path d="M{nx0} {base}H{nx1}" stroke="{MUTED}" stroke-width="1"/>')
        for v in (0, 10, 20, 30, 40):
            s.append(f'<path d="M{nxpos(v):.1f} {base}v4" stroke="{MUTED}"/>')
            s.append(t(nxpos(v), base + 16, str(v), 10.5, MUTED, anchor="middle"))
        for k, r in enumerate(reps):
            yy = y + 20 + k * 14
            s.append(t(nx0 - 8, yy + 4, f"{r['rep']}", 10, MUTED, anchor="end"))
            for p in r["new_pods_after_action"]:
                s.append(marker(nxpos(p["created_after_action_s"]), yy, kind(p), 4.5))
    yb = top + rh * len(data)
    s.append(f'<path d="M20 {yb}H{W - 20}" stroke="{LINE}"/>')
    s.append(f'<circle cx="34" cy="{yb + 26}" r="4" fill="{ORANGE}"/>' + t(44, yb + 30, "fresh(매번 새 자격 증명)", 12.5, MUTED))
    s.append(f'<circle cx="214" cy="{yb + 26}" r="4" fill="{BLUE}"/>' + t(224, yb + 30, "cached(한 번 받은 세션 재사용)", 12.5, MUTED))
    s.append(legend(nx0 - 150, yb + 30))
    s.append(t(28, yb + 54, "새 Pod 판정: Pod 안에서 sts get-web-identity-token으로 JWT-SVID를 받으면 ID 있음, 역할 세션은 있는데 JWT가 거부되면 ID 없음.", 11.5, MUTED))
    s.append("</svg>")
    return "\n".join(s)


def mobile(data):
    W = 360
    nx0, nx1, nmax = 40, 336, 45.0
    y = 92
    s_body = []
    for title, how, reps in data:
        fr, ca, win, blocked = running_summary(reps)
        h = 196
        s_body.append(f'<rect x="12" y="{y}" width="{W - 24}" height="{h}" rx="12" fill="#fff" stroke="{LINE}"/>')
        s_body += [t(26, y + 26, title, 15, INK, "bold"), t(26, y + 45, how, 11.5, MUTED)]
        if blocked:
            med = statistics.median(blocked)
            stable = [v for r in reps for v in (r["running_fresh"]["stable_not_ok_after_s"], r["running_cached"]["stable_not_ok_after_s"]) if v is not None]
            s_body.append(t(26, y + 70, f"떠 있는 Pod: 처음 거부 {med:.1f}초(중앙값)", 13, ORANGE, "bold"))
            s_body.append(t(26, y + 88, f"성공이 사라진 시각 최대 {max(stable):.0f}초", 12, MUTED))
        else:
            s_body.append(t(26, y + 70, f"떠 있는 Pod: {int(win)}초 동안 계속 허용", 13, GREEN, "bold"))
            s_body.append(t(26, y + 88, "S3 접근 기준, 새로 만드는 Pod부터 적용", 12, MUTED))
        s_body.append(t(26, y + 112, "새 Pod(만든 시각, 초)", 12, INK, "bold"))
        base = y + 112 + 14 + 5 * 11 + 4
        for k, r in enumerate(reps):
            yy = y + 126 + k * 11
            for p in r["new_pods_after_action"]:
                x = nx0 + (nx1 - nx0) * min(p["created_after_action_s"], nmax) / nmax
                s_body.append(marker(x, yy, kind(p), 3.8))
        s_body.append(f'<path d="M{nx0} {base}H{nx1}" stroke="{MUTED}"/>')
        for v in (0, 10, 20, 30, 40):
            x = nx0 + (nx1 - nx0) * v / nmax
            s_body.append(t(x, base + 13, str(v), 10, MUTED, anchor="middle"))
        y += h + 14
    H = y + 70
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}" font-size="14" fill="{INK}">',
         HEAD, f'<rect width="{W}" height="{H}" rx="16" fill="{BG}"/>',
         t(20, 38, "ID를 거두면 언제 막히나", 19, INK, "bold"),
         t(20, 60, "방법마다 5회 · 동작 API 응답 시각이 0초", 12.5, MUTED)]
    s += s_body
    s += [marker(28, y + 6, "id", 4.5), t(40, y + 10, "ID 받음", 12, MUTED),
          marker(110, y + 6, "noid", 4.5), t(122, y + 10, "ID 없는 역할 세션", 12, MUTED),
          marker(28, y + 30, "nocred", 4.5), t(40, y + 34, "자격 증명 자체를 못 받음", 12, MUTED)]
    s.append("</svg>")
    return "\n".join(s)


if __name__ == "__main__":
    rd, od = Path(sys.argv[1]), Path(sys.argv[2])
    d = load(rd)
    (od / "eks-pod-wid-revoke.svg").write_text(desktop(d))
    (od / "eks-pod-wid-revoke-mobile.svg").write_text(mobile(d))
    print("ok")
