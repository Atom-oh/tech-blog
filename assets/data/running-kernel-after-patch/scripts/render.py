#!/usr/bin/env python3
"""Draw the article's three figures, each for desktop (960) and mobile (360). Times come from summary.json.
Usage: render.py <summary.json> <assets_dir>"""
import json, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL, GRID = "#262724", "#5f615a", "#faf9f6", "#f1efe9", "#deded6"
OK, OKB, NO, NOB, MID, MIDB = "#2f5f51", "#dcebe4", "#a03c1c", "#f6e7de", "#7a5a00", "#f7edcf"
TONE = {"ok": (OK, OKB), "no": (NO, NOB), "mid": (MID, MIDB), "gray": (MUTED, "#eceae3")}


def t(x, y, s, size=15, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'
def box(x, y, w, h, fill, stroke="none", rx=10, sw=2, dash=False):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{" stroke-dasharray=" + chr(34) + "6 5" + chr(34) if dash else ""}/>'
def lines(x, y, h, ls, size, color=INK, anchor="middle", rest="normal"):
    lh = size * 1.4; y0 = y + h / 2 - lh * (len(ls) - 1) / 2 + size * .36
    return [t(x, y0 + i * lh, l, size, color if i == 0 else INK, "bold" if i == 0 else rest, anchor) for i, l in enumerate(ls)]
def cell(x, y, w, h, tone, ls, size=15): c, b = TONE[tone]; return [box(x, y, w, h, b, c)] + lines(x + w / 2, y, h, ls, size, c)
def arrow(x1, y1, x2, y2, c=MUTED):
    head = f"M{x2} {y2}l-6 -10h12z" if x1 == x2 else f"M{x2} {y2}l-10 -6v12z"
    end = f"{x2} {y2 - 8}" if x1 == x2 else f"{x2 - 8} {y2}"
    return f'<path d="M{x1} {y1}L{end}" stroke="{c}" stroke-width="2.4" fill="none"/><path d="{head}" fill="{c}"/>'
def save(name, W, H, title, desc, body):
    (out / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
                            f'<rect width="{W}" height="{H:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8")


# ---- 1. installed kernel and running kernel
T1 = "디스크의 커널과 메모리의 커널"
D1 = ("업데이트 전에는 디스크와 메모리에 모두 옛 빌드 244.421이 있음. 업데이트 뒤에는 디스크에 새 빌드 244.422가 추가되지만 메모리에서는 244.421이 계속 실행됨. "
      "재부팅하면 메모리의 커널이 244.422로 바뀜.")
STAGES = [("업데이트 전", ["244.421"], "244.421", ("no", ["업데이트 필요"])), ("업데이트 후", ["244.421", "244.422"], "244.421", ("mid", ["재부팅 필요"])),
          ("재부팅 후", ["244.421", "244.422"], "244.422", ("ok", ["수정됨"]))]


def stage(x, y, w, i, fs):
    n, disk, mem, v = STAGES[i]; o = [box(x, y, w, 330, PANEL, rx=12), t(x + 16, y + 30, f"{i + 1}. {n}", fs + 3, INK, "bold"), t(x + 16, y + 60, "디스크 (/boot)", fs, MUTED)]
    for j, d in enumerate(disk): o += cell(x + 16, y + 72 + j * 44, w - 32, 36, "ok" if d == "244.422" else "gray", [f"6.1.193-{d}"], fs)
    if len(disk) == 1: o += [box(x + 16, y + 116, w - 32, 36, "none", GRID, dash=True), t(x + w / 2, y + 139, "새 빌드 없음", fs, MUTED, anchor="middle")]
    o += [t(x + 16, y + 192, "메모리 (실행 중)", fs, MUTED)] + cell(x + 16, y + 204, w - 32, 50, "ok" if mem == "244.422" else "no", [f"6.1.193-{mem}"], fs + 1)
    return o + cell(x + 16, y + 278, w - 32, 38, *v, fs + 1)
b = [t(28, 40, T1, 21, INK, "bold"), t(28, 66, "Amazon Linux 2023, 6.1 계열의 실제 빌드 번호", 16, MUTED)]
for i in range(3): b += stage(20 + i * 320, 84, 280, i, 16)
for i in range(2): b += [arrow(304 + i * 320, 313, 336 + i * 320, 313, INK)]
save("running-kernel-disk-memory.svg", 960, 432, T1, D1, b)
b = [t(16, 30, T1, 18, INK, "bold"), t(16, 52, "Amazon Linux 2023, 6.1 계열의 실제 빌드", 14, MUTED)]; y = 66
for i in range(3):
    b += stage(8, y, 344, i, 15); y += 330
    if i < 2: b += [arrow(150, y + 4, 150, y + 36, INK), t(166, y + 26, ("dnf upgrade", "reboot")[i], 15, INK, "bold")]; y += 40
save("running-kernel-disk-memory-mobile.svg", 360, y + 10, T1, D1, b)

# ---- 2. time to the fixed kernel and outage per condition
def sec(v): return f"{v:.1f}초" if v < 10 else f"{v:.0f}초" if v < 90 else f"{int(v // 60)}분 {v % 60:.0f}초" if round(v % 60) else f"{int(v // 60)}분"
def rng(s): return f"{sec(s['min'])}~{sec(s['max'])}"
B, C2, E = S["ab"], S["c2"], S["eks"]; nb, ne = B["total_s"]["n"], E["update_finished"]["n"]
c1n, c2n = len(S["c1"]["runs"]), len(C2["runs"]); failed = lambda k: sum(r["failed_requests"] for r in S[k]["runs"])
assert all(r["after_reboot"]["verdict"] == "수정됨" for r in B["runs"]) and all(r["after_upgrade"]["verdict"] == "재부팅 필요" for r in B["runs"])
assert failed("c1") == failed("c2") == 0 and all(r["after_livepatch"]["verdict"] == "업데이트 필요" for r in S["c1"]["runs"] + C2["runs"])
web, single = E["web_outage_total_s"], E["single_outage_total_s"]
none_ = lambda s: s["max"] == 0
ROWS = [("A", "업데이트만", f"EC2 {nb}대", None, "수정 커널로 바뀌지 않음", ["중단 없음"], "no"),
        ("B", "업데이트 + 재부팅", f"EC2 {nb}대", B["total_s"], None, [f"중단 {sec(B['outage_s']['median'])}", f"범위 {rng(B['outage_s'])}"], "ok"),
        ("C", "라이브 패치", f"EC2 {c1n}대", None, "이 CVE용 패치가 없음", ["중단 없음"], "no"),
        ("D", "EKS 노드 교체", f"{ne}번, 노드 2대씩", E["last_seen_old_node"], None,
         [f"복제본 2개: {'실패 0건' if none_(web) else sec(web['median'])}", f"복제본 1개: {'중단 없음' if none_(single) else sec(single['median'])}"], "ok"),
        ("E", "이미지만 새로 배포", f"{ne}번, 노드 2대씩", None, "수정 커널로 바뀌지 않음", ["중단은 재지 않음"], "no")]
T2 = "조건별 적용 시간과 중단 시간"
ready, done = E["first_fixed_node_ready"], E["update_finished"]
EVENT = {"B": "수정 커널로 바뀌기까지", "D": "마지막 옛 노드 관측까지"}
MORE = [f"첫 수정 노드 Ready까지 {sec(ready['median'])}", f"업데이트 완료까지 {sec(done['median'])}"]
D2 = " ".join(f"{k} {n}: {EVENT[k] + ' 중앙값 ' + sec(s['median']) + ', 범위 ' + rng(s) if s else why}. " + (", ".join(MORE) + ". " if k == "D" else "") + f"{', '.join(o)}." for k, n, _, s, why, o, _ in ROWS)
top = max(r[3]["max"] for r in ROWS if r[3])
b = [t(28, 40, T2, 21, INK, "bold"), t(28, 66, "막대: B는 수정 커널의 첫 응답, D는 마지막 옛 노드 관측까지(중앙값)", 16, MUTED), t(714, 66, "서비스 중단", 16, MUTED)]
for i, (k, n, sub, s, why, o, tone) in enumerate(ROWS):
    y = 84 + i * 82 + (24 if k == "E" else 0); c, h = TONE[tone][0], 98 if k == "D" else 74; b += [box(20, y, 924, h, PANEL, rx=12), t(38, y + 44, k, 22, c, "bold"), t(70, y + 32, n, 17, INK, "bold"), t(70, y + 56, sub, 15.5, MUTED)]
    if s: w = max(6, 260 * s["median"] / top); b += [box(262, y + 14, w, 22, c, rx=4), t(262 + w + 10, y + 31, sec(s["median"]), 17, c, "bold"), t(262, y + 58, f"{EVENT[k]} · 범위 {rng(s)}", 15.5, MUTED)]
    else: b += [t(262, y + 43, why, 17, c, "bold")]
    if k == "D": b += [t(262, y + 82, " · ".join(MORE), 15.5, MUTED)]
    b += lines(714, y, 74, o, 16.5, INK, "start")
save("running-kernel-times.svg", 960, 84 + 5 * 82 + 36, T2, D2, b)
b = [t(16, 30, T2, 18, INK, "bold"), t(16, 52, "막대: B는 첫 응답, D는 마지막 옛 노드까지(중앙값)", 14, MUTED)]; y = 66
for k, n, sub, s, why, o, tone in ROWS:
    c, h = TONE[tone][0], (182 if k == "D" else 134) if s else 104; b += [box(8, y, 344, h, PANEL, rx=12), t(20, y + 29, k, 19, c, "bold"), t(44, y + 28, n, 16.5, INK, "bold"), t(340, y + 28, sub, 14, MUTED, anchor="end")]
    if s: w = max(6, 200 * s["median"] / top); b += [box(20, y + 42, w, 20, c, rx=4), t(20 + w + 8, y + 58, sec(s["median"]), 16, c, "bold"), t(20, y + 84, f"{EVENT[k]} · 범위 {rng(s)}", 13.5, MUTED)] + ([t(20, y + 108 + j * 22, m, 14, MUTED) for j, m in enumerate(MORE)] if k == "D" else []) + [t(20, y + h - 20, " · ".join(o) if k == "D" else f"{o[0]} ({o[1]})", 15, INK, "bold")]
    else: b += [t(20, y + 58, why, 16, c, "bold"), t(20, y + 84, o[0], 15, INK, "bold")]
    y += h + 8
save("running-kernel-times-mobile.svg", 360, y + 4, T2, D2, b)

# ---- 3. decision flow
T3 = "내 서버는 수정됐나"
Q = [(["공지에서 내 커널 패키지의", "수정 빌드를 찾았나?"], "아니오", ("gray", ["판단 불가", "공지와 패키지부터 확인"])), (["실행 중인 커널(uname -r)이", "수정 빌드 이상인가?"], "예", ("ok", ["수정됨"])),
     (["이 CVE의 라이브 패치가", "지금 커널에 걸려 있나?"], "예", ("ok", ["수정됨", "라이브 패치로"])), (["수정 빌드가", "디스크에 설치돼 있나?"], "예", ("mid", ["재부팅 필요"]))]
LAST = ("no", ["업데이트 필요", "EC2는 저장소 버전 지정, EKS는 AMI 교체"])
D3 = " ".join(f"{i + 1}. {' '.join(q)} {a}이면 {', '.join(r[1])}." for i, (q, a, r) in enumerate(Q)) + f" 모두 아니면 {LAST[1][0]}."
b = [t(28, 40, T3, 21, INK, "bold"), t(28, 66, "위에서부터 차례로 답합니다", 16, MUTED)]
for i, (q, a, r) in enumerate(Q):
    y = 86 + i * 108; other = "예" if a == "아니오" else "아니오"
    b += [box(28, y, 440, 74, "#fff", INK)] + [t(48, y + 45, str(i + 1), 22, MUTED, "bold")] + lines(268, y, 74, q, 17.5, rest="bold") + [arrow(470, y + 37, 598, y + 37), t(530, y + 28, a, 16.5, INK, "bold", "middle")] + cell(600, y + 4, 332, 66, *r, 17.5)
    b += [arrow(248, y + 76, 248, y + 106), t(262, y + 97, other, 16.5, INK, "bold")]
b += cell(28, 86 + 4 * 108, 440, 74, *LAST, 17.5)
save("running-kernel-decision.svg", 960, 86 + 4 * 108 + 92, T3, D3, b)
b = [t(16, 30, T3, 18, INK, "bold"), t(16, 52, "위에서부터 차례로 답합니다", 14, MUTED)]; y = 66
for i, (q, a, r) in enumerate(Q):
    other = "예" if a == "아니오" else "아니오"
    b += [box(8, y, 344, 64, "#fff", INK), t(22, y + 39, str(i + 1), 19, MUTED, "bold")] + lines(190, y, 64, q, 16, rest="bold")
    b += [t(76, y + 98, a, 15.5, INK, "bold", "end"), arrow(80, y + 93, 104, y + 93)] + cell(106, y + 72, 246, 44, r[0], [" · ".join(r[1])], 15) + [arrow(20, y + 66, 20, y + 148), t(32, y + 140, other, 15.5, INK, "bold")]; y += 150
b += cell(8, y, 344, 78, LAST[0], [LAST[1][0], "EC2는 저장소 버전 지정", "EKS는 AMI 교체"], 15.5)
save("running-kernel-decision-mobile.svg", 360, y + 90, T3, D3, b)
