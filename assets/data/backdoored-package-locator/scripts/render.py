#!/usr/bin/env python3
"""Draw the article's three figures, each for desktop (960) and mobile (360). Verdicts and times come from summary.json.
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




# ---- 1. timeline (KST). Sources are listed in the article.
T1 = "제보부터 배포판 수정까지"
EV = [("12월 24일 16:59", "제보 공개", "보안 메일링 리스트", "", "no"), ("12월 24일 23:33", "Debian sid 수정판", "2.3-53.1이 저장소에 보임", "+6시간 34분", "ok"),
      ("12월 25일 07:34", "CVE 번호 공개", "CVE-2026-159651", "+14시간 35분", "mid"), ("12월 25일 19:51", "Ubuntu 26.10 수정판", "2.3-50ubuntu1.1", "+26시간 52분", "ok")]
D1 = "한국 시각. " + " ".join(f"{a} {b}({c}){', 제보 뒤 ' + d[1:] if d else ''}." for a, b, c, d, _ in EV) + " 제보부터 CVE 번호가 나올 때까지 14시간 35분은 CVE 번호로 찾을 수 없었음."
H = [0, 6.57, 14.58, 26.87]; X = lambda h: 90 + h / 26.87 * 760
b = [t(28, 40, T1, 21, INK, "bold"), t(28, 66, "2026년, 한국 시각. 간격은 제보 시각부터", 16, MUTED), box(X(0), 88, X(H[2]) - X(0), 34, NOB, NO, rx=6), t((X(0) + X(H[2])) / 2, 111, "CVE 번호 없이 이름과 버전으로 찾아야 하는 14시간 35분", 16.5, NO, "bold", "middle"),
     f'<path d="M{X(0)} 146H{X(H[3])}" stroke="{INK}" stroke-width="3"/>']
for i, ((a, n, s, d, tone), h) in enumerate(zip(EV, H)):
    c = TONE[tone][0]; x = X(h); left = 20 + i * 233; b += [f'<path d="M{x:.1f} 146L{left + 105} 196" stroke="{c}" stroke-width="2" stroke-dasharray="4 4"/>']; b += [f'<circle cx="{x:.1f}" cy="146" r="9" fill="{c}" stroke="{BG}" stroke-width="3"/>', box(left, 196, 221, 122, PANEL, rx=12), t(left + 14, 222, a, 16, MUTED), t(left + 14, 248, n, 17.5, c, "bold"), t(left + 14, 273, s, 15.5), t(left + 14, 301, d or "시작", 16, INK, "bold")]
save("pkgfind-timeline.svg", 960, 336, T1, D1, b)
b = [t(16, 30, T1, 18, INK, "bold"), t(16, 52, "2026년, 한국 시각", 14, MUTED), f'<path d="M26 96V470" stroke="{INK}" stroke-width="3"/>']; y = 68
for i, (a, n, s, d, tone) in enumerate(EV):
    c = TONE[tone][0]; b += [f'<circle cx="26" cy="{y + 28}" r="8" fill="{c}" stroke="{BG}" stroke-width="3"/>', box(46, y, 306, 92, PANEL, rx=12), t(60, y + 25, a, 15, MUTED), t(340, y + 25, d, 15, INK, "bold", "end"), t(60, y + 52, n, 17.5, c, "bold"), t(60, y + 77, s, 15)]; y += 100
    if i == 1: b += [box(46, y - 2, 306, 56, NOB, NO, rx=10), t(199, y + 21, "여기까지 CVE 번호가 없음", 15.5, NO, "bold", "middle"), t(199, y + 43, "이름과 버전으로 찾아야 함", 15, INK, "normal", "middle")]; y += 62
save("pkgfind-timeline-mobile.svg", 360, y + 6, T1, D1, b)

# ---- 2. method x trap
T2 = "방법과 함정별 결과"
SV = [("S1", "Ubuntu 26.10, 영향 버전"), ("S2", "Ubuntu 26.10, 수정판"), ("S3", "Ubuntu 24.04에 첫 영향 버전"), ("S4", "Debian 13에 끝 영향 버전"), ("S5", "Ubuntu 26.04, 안전한 버전"), ("S6", "cronie-anacron, 이름만 비슷"),
      ("S7", "목록 수집 뒤 꺼진 서버"), ("S8", "설치 직후 꺼진 서버"), ("S9", "SSM Agent가 없는 서버")]
IM = [("I1", "Debian sid, 영향 버전"), ("I2", "Ubuntu 26.10, 영향 버전"), ("I3", "Ubuntu 26.10, 수정판"), ("I4", "Debian 13, 안전한 버전"), ("I5", "cronie-anacron, 이름만 비슷"), ("I6", "실행 중, 태그가 옮겨 감"), ("I7", "I6의 태그를 물려받음"),
      ("I8", "같은 태그, 영향 버전"), ("I9", "같은 태그, 패키지 없음"), ("I10", "파일만 복사, DB 있음"), ("I11", "파일만 복사, DB 없음"), ("I12", "ECR에만 있고 실행 안 함"), ("I13", "멀티 아키텍처, 영향 버전")]
SM = [("run-command", "Run Command"), ("inventory", "Inventory"), ("sbom-export", "Inspector SBOM")]; IMM = [("sbom-export", "Inspector SBOM"), ("syft", "Syft"), ("pods", "Pod imageID")]
VT = {"찾음": "ok", "없음 맞음": "gray", "놓침": "no", "잘못 찾음": "no", "볼 수 없음": "mid", "대상 아님": "none"}
def V(m, x):
    c = S["changed_between_repetitions"].get(m, {}); c = c.get("per_release", {}).get(x) if isinstance(c, dict) else None
    return f"{c.index('찾음') + 1}회째부터 찾음" if c else S["verdicts"][m]["per_release"][x]
def vcell(x, y, w, h, v, size):
    if v == "대상 아님": return [t(x + w / 2, y + h / 2 + size * .36, "실행 안 함", size - 1, MUTED, anchor="middle")]
    return cell(x, y, w, h, VT.get(v, "mid"), [v], size - (v not in VT))
D2 = " ".join(f"{k} {n}: " + ", ".join(f"{mn} {V(m, k) if V(m, k) != '대상 아님' else '실행 안 함'}" for m, mn in ms) + "." for rows, ms in ((SV, SM), (IM, IMM)) for k, n in rows)
b = [t(28, 40, T2, 21, INK, "bold"), t(28, 66, "초록 = 찾음, 회색 = 없는 것을 없다고 답함, 빨강 = 놓침, 노랑 = 목록 자체를 볼 수 없음", 16, MUTED)]; y = 84
for title, rows, ms in ((f"서버 {len(SV)}대", SV, SM), (f"이미지 {len(IM)}개", IM, IMM)):
    b += [t(28, y + 26, title, 18, INK, "bold")] + [t(488 + j * 156, y + 26, mn, 16, INK, "bold", "middle") for j, (_, mn) in enumerate(ms)]; y += 38
    for k, n in rows:
        b += [box(20, y, 920, 40, PANEL, rx=8), t(34, y + 26, k, 16, MUTED, "bold"), t(78, y + 26, n, 16.5)]
        for j, (m, _) in enumerate(ms): b += vcell(415 + j * 156, y + 4, 146, 32, V(m, k), 16)
        y += 45
    y += 12
save("pkgfind-matrix.svg", 960, y + 4, T2, D2, b)
b = [t(16, 30, T2, 18, INK, "bold"), t(16, 52, "초록 = 찾음, 회색 = 없는 것을 없다고 답함", 14.5, MUTED), t(16, 72, "빨강 = 놓침, 노랑 = 목록을 볼 수 없음", 14.5, MUTED)]; y = 82
for title, rows, ms in ((f"서버 {len(SV)}대", SV, SM), (f"이미지 {len(IM)}개", IM, IMM)):
    b += [t(16, y + 26, title, 17, INK, "bold")] + [t(66 + j * 114, y + 50, mn, 14, INK, "bold", "middle") for j, (_, mn) in enumerate(ms)]; y += 58
    for k, n in rows:
        b += [box(8, y, 344, 66, PANEL, rx=10), t(18, y + 22, k, 14.5, MUTED, "bold"), t(50, y + 22, n, 15)]
        for j, (m, _) in enumerate(ms): b += vcell(13 + j * 113, y + 31, 108, 30, V(m, k), 14.5)
        y += 72
    y += 8
save("pkgfind-matrix-mobile.svg", 360, y + 2, T2, D2, b)

# ---- 3. time per method and the order to look
T3 = "방법별 시간과 조회 순서"
def sec(v): return f"{v:.1f}초" if v < 10 else f"{v:.0f}초" if v < 90 else f"{int(v // 60)}분 {v % 60:.0f}초"
N = lambda m: S["seconds"][m]["n"]; q = S["seconds"]
TM = [("pods", "Pod imageID 대조", "Pod 11개, SBOM이 이미 있음"), ("run-command", "Run Command", "켜진 서버 6대와 노드 2대"), ("inventory", "Inventory 조회", "서버 9대, 이미 모인 목록"), ("syft", "Syft", "이미지 13개"), ("sbom-export", "Inspector SBOM", "서버와 이미지, 보고서 3개")]
FL = [("1. 실행 중인 Pod", "imageID로 Syft 실행", "태그로 찾지 않음"), ("2. 켜진 서버", "Run Command로 직접 조회", "방금 설치한 것도 보임"), ("3. 답이 없는 서버", "Inventory의 마지막 목록", "꺼진 서버는 '없음'이 아님"), ("4. ECR의 나머지 이미지", "모든 digest에 Syft 실행", "태그 없는 이미지 포함"), ("5. 남은 '확인 불가'", "담당자를 정해 직접 확인", "0이 될 때까지")]
D3 = "찾는 시간 중앙값. " + " ".join(f"{n}({s}) {sec(q[m]['median'])}, 범위 {sec(q[m]['min'])}~{sec(q[m]['max'])}." for m, n, s in TM) + " 조회 순서. " + " ".join(f"{a}: {x}, {y_}." for a, x, y_ in FL)
top = max(q[m]["max"] for m, _, _ in TM)
b = [t(28, 40, T3, 21, INK, "bold"), t(28, 66, f"찾는 시간의 중앙값({'/'.join(sorted({str(N(m)) for m, _, _ in TM}))}회씩)과 범위", 16, MUTED), t(556, 66, "이 순서로 조회", 16, MUTED)]
for i, (m, n, s) in enumerate(TM):
    y = 82 + i * 84; w = max(5, 165 * q[m]["median"] / top); b += [box(20, y, 500, 76, PANEL, rx=12), t(36, y + 31, n, 17, INK, "bold"), t(36, y + 56, s, 15, MUTED), box(248, y + 14, w, 22, OK, rx=4), t(248 + w + 9, y + 31, sec(q[m]["median"]), 17, OK, "bold"), t(248, y + 59, f"{sec(q[m]['min'])}~{sec(q[m]['max'])}", 15, MUTED)]
for i, (a, x, z) in enumerate(FL):
    y = 82 + i * 84; tone = "mid" if i == 4 else "ok"; c, bg = TONE[tone]; b += [box(556, y, 384, 68, bg, c), t(574, y + 28, a, 17, c, "bold"), t(574, y + 53, f"{x} · {z}", 15)]
    if i < 4: b += [arrow(748, y + 68, 748, y + 84, INK)]
save("pkgfind-order.svg", 960, 82 + 5 * 84 + 8, T3, D3, b)
b = [t(16, 30, T3, 18, INK, "bold"), t(16, 52, "찾는 시간의 중앙값과 범위", 14.5, MUTED)]; y = 62
for m, n, s in TM:
    w = max(5, 190 * q[m]["median"] / top); b += [box(8, y, 344, 88, PANEL, rx=12), t(20, y + 25, n, 16.5, INK, "bold"), t(340, y + 25, sec(q[m]["median"]), 17, OK, "bold", "end"), box(20, y + 36, w, 14, OK, rx=4), t(20, y + 75, f"{s} · {sec(q[m]['min'])}~{sec(q[m]['max'])}", 14, MUTED)]; y += 94
b += [t(16, y + 24, "이 순서로 조회", 17, INK, "bold")]; y += 36
for i, (a, x, z) in enumerate(FL):
    c, bg = TONE["mid" if i == 4 else "ok"]; b += [box(8, y, 344, 84, bg, c), t(20, y + 26, a, 16.5, c, "bold"), t(20, y + 50, x, 15), t(20, y + 72, z, 14.5, MUTED)]
    if i < 4: b += [arrow(180, y + 84, 180, y + 102, INK)]
    y += 104
save("pkgfind-order-mobile.svg", 360, y - 10, T3, D3, b)
