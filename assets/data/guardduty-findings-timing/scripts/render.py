#!/usr/bin/env python3
"""Draw the article's figures, each for desktop (960) and mobile (360). Numbers come from summary.json.
Usage: render.py <summary.json> <assets_dir>   Prints the alt text of each figure."""
import json, sys
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2]); A = S["actions"]
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL = "#262724", "#5f615a", "#faf9f6", "#f1efe9"
TONE = {"ok": ("#2f5f51", "#dcebe4"), "no": ("#a03c1c", "#f6e7de"), "mid": ("#7a5a00", "#f7edcf"), "gray": (MUTED, "#eceae3"), "blue": ("#2b5278", "#dfe9f2")}
t = lambda x, y, s, size=15, color=INK, weight="normal", anchor="start": f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'
box = lambda x, y, w, h, fill, stroke="none", rx=10, sw=2: f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
line = lambda x1, y1, x2, y2, c=MUTED, w=2.4, dash="": f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{c}" stroke-width="{w}" fill="none"{f" stroke-dasharray={chr(34)}{dash}{chr(34)}" if dash else ""}/>'
dot = lambda x, y, c, r=7: f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{c}" stroke="{BG}" stroke-width="2"/>'
def arrow(x1, y1, x2, y2, c=MUTED): return line(x1, y1, x2 - (8 if y1 == y2 else 0), y2 - (8 if x1 == x2 else 0), c) + f'<path d="M{x2} {y2}{"l-6 -10h12z" if x1 == x2 else "l-10 -6v12z"}" fill="{c}"/>'
def card(x, y, w, h, tone, ls, size=15, anchor="middle"):
    c, b = TONE[tone]; lh = size * 1.4; y0 = y + h / 2 - lh * (len(ls) - 1) / 2 + size * .36; tx = x + w / 2 if anchor == "middle" else x + 14
    return [box(x, y, w, h, b, c)] + [t(tx, y0 + i * lh, l, size if i == 0 else size - 1, c if i == 0 else INK, "bold" if i == 0 else "normal", anchor) for i, l in enumerate(ls)]
def save(name, W, H, title, desc, body): (out / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc><rect width="{W}" height="{H:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8")
def dur(s): return f"{s:.1f}초" if s < 10 else f"{s:.0f}초" if s < 90 else f"{round(s) // 60}분 {round(s) % 60}초"
def both(name, title, desc, wide, narrow):
    for suffix, W, (body, H) in (("", 960, wide), ("-mobile", 360, narrow)): save(f"gdgap-{name}{suffix}.svg", W, H, title, desc, body)
    print(f"{name}\t{desc}\n")
head = lambda W, title, *sub: [t(28 if W > 400 else 16, 40 if W > 400 else 30, title, 21 if W > 400 else 18, INK, "bold")] + [t(28 if W > 400 else 16, (66 if W > 400 else 52) + i * (22 if W > 400 else 20), s, 16 if W > 400 else 14.5, MUTED) for i, s in enumerate(sub)]
utc = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()

# ---- 1. data path and the three clocks
T = "행동이 알림이 되기까지"
SRC = [("CloudTrail 관리 이벤트", "버킷 설정 변경", "항상 봄"), ("CloudTrail S3 데이터 이벤트", "객체 읽기·쓰기·삭제", "S3 보호를 켜야"), ("Lambda 네트워크 로그", "함수의 연결", "Lambda 보호를 켜야"), ("새 객체의 내용 검사", "파일 속 악성 코드", "버킷마다 플랜을 켜야")]
STEP = [("GuardDuty detector", "리전마다 하나"), ("탐지(finding)", "CreatedAt"), ("EventBridge 규칙", "조건에 맞으면"), ("SQS · SNS · Lambda", "사람이나 자동화")]
D = "네 가지 입력이 리전의 GuardDuty detector로 들어간다. " + ", ".join(f"{a}({b}, {c})" for a, b, c in SRC) + ". detector가 탐지(finding)를 만들고, EventBridge 규칙의 조건에 맞으면 SQS, SNS, Lambda로 간다. 잰 시각은 세 개다. ① 행동의 API 응답, ② 탐지의 CreatedAt, ③ 큐 도착."
m = head(360, T, "①②③은 이 글에서 잰 시각") + [t(16, 84, "① 행동", 15.5, TONE["no"][0], "bold")]; yy = 94
for i, (a, s, c) in enumerate(SRC): m += card(16, yy, 328, 58, "ok" if i == 0 else "mid", [a, f"{s} · {c}"], 15.5); yy += 64
for a, s, tone, mark in (("GuardDuty detector", "리전마다 하나", "blue", ""), ("탐지(finding)", "② CreatedAt", "ok", ""), ("EventBridge 규칙", "조건에 맞는 탐지만 통과", "blue", ""), ("SQS · SNS · Lambda", "③ 알림 도착", "ok", "")): m += [arrow(180, yy, 180, yy + 24)] + card(50, yy + 26, 260, 56, tone, [a, s], 15.5); yy += 84
b = head(960, T, "초록은 GuardDuty를 켜면 항상, 노랑은 따로 켜야 보는 입력"); b += [t(28, 104, "① 행동: API 응답을 받은 시각", 16, TONE["no"][0], "bold")]
for i, (a, s, c) in enumerate(SRC): b += card(28 + i * 229, 118, 217, 88, "ok" if i == 0 else "mid", [["CloudTrail 관리 이벤트", "S3 데이터 이벤트", "Lambda 네트워크 로그", "새 객체의 내용 검사"][i], s, c], 16) + [line(136 + i * 229, 206, 136 + i * 229, 228)]
b += [line(136, 228, 823, 228), arrow(136, 228, 136, 252)]
for i, (a, s) in enumerate(STEP): b += card(28 + i * 229, 254, 217, 74, "blue" if i in (0, 2) else "ok", [a, s], 16) + ([arrow(245 + i * 229, 291, 257 + i * 229, 291)] if i < 3 else [])
b += [t(365, 354, "② 탐지 생성: CreatedAt", 16, TONE["ok"][0], "bold", "middle"), t(823, 354, "③ 알림 도착: 큐에 들어온 시각", 16, TONE["ok"][0], "bold", "middle")]
both("path", T, D, (b, 376), (m, yy + 8))

# ---- 2. result matrix
T = "행동 11가지의 결과"; EXP = {"A": "잡힘", "B": "안 잡힘", "C": "모름"}
GROUP = {"A": "잡힐 것으로 예상", "B": "안 잡힐 것으로 예상(짝 비교와 정상 대조)", "C": "모름"}
def res(k):
    a = A[k]; n = int(a["caught"].split("/")[0]); tone = "ok" if n else "gray"
    return (tone, f"{a['caught']} 탐지"), ((("ok" if a["new_alerts"] == len(a["rounds"]) else "no"), f"새 알림 {a['new_alerts']}번") if n else ("gray", "알림 없음"))
D = f"행동마다 5회. 행동 뒤 180분까지의 결과. " + " ".join(f"{k} {a['what']}: 예상 {EXP[k[0]]}, {res(k)[0][1]}, {res(k)[1][1]}." for k, a in A.items())
b = head(960, T, "5회 중 탐지에 반영된 횟수와 새로 온 알림. 행동 뒤 180분까지"); y = 84; m = head(360, T, "5회 중 탐지에 반영된 횟수와", "새로 온 알림. 행동 뒤 180분까지"); yy = 84; g = ""
for k, a in A.items():
    r1, r2 = res(k)
    if k[0] != g: g = k[0]; b += [t(28, y + 26, GROUP[g], 17.5, INK, "bold")]; y += 38; m += [t(16, yy + 24, GROUP[g].split("(")[0], 16, INK, "bold")]; yy += 34
    b += [box(20, y, 920, 42, PANEL, rx=8), t(34, y + 27, k, 16, MUTED, "bold"), t(76, y + 27, a["what"], 16.5)] + card(610, y + 5, 154, 32, r1[0], [r1[1]], 16) + card(774, y + 5, 156, 32, r2[0], [r2[1]], 16); y += 47
    m += [box(10, yy, 340, 78, PANEL, rx=8), t(20, yy + 25, k, 14.5, MUTED, "bold"), t(50, yy + 25, a["what"].replace("Lambda가 내 위협 목록의 주소로 연결 시도", "Lambda가 내 위협 목록 주소로 연결"), 15)] + card(20, yy + 38, 155, 32, r1[0], [r1[1]], 15) + card(185, yy + 38, 155, 32, r2[0], [r2[1]], 15); yy += 84
both("matrix", T, D, (b, y + 10), (m, yy + 6))

# ---- 3. how long each detection took
T = "행동부터 탐지, 알림까지 걸린 시간"; L = [("A3", "EICAR 업로드"), ("A1", "퍼블릭 액세스 차단 끄기"), ("A2", "로깅 끄기")]
pts = {k: [(f["created_s"], f["alert_s"] if f["new_finding"] else None) for r in A[k]["rounds"] for f in r["findings"] if f["within_limit"]] for k, _ in L}
D = "회차별 값. " + " ".join(f"{n}: 탐지 {'생성 또는 갱신' if any(not f['new_finding'] for r in A[k]['rounds'] for f in r['findings'] if f['within_limit']) else '생성'} 중앙값 {dur(A[k]['created_s']['median'])}({dur(A[k]['created_s']['min'])}~{dur(A[k]['created_s']['max'])}), 알림 도착 {'중앙값 ' if A[k]['alert_s']['n'] > 1 else ''}{dur(A[k]['alert_s']['median'])}, 새 알림이 온 회차 {A[k]['alert_s']['n']}번{', 갱신 알림 %d번' % A[k]['update_alerts'] if A[k]['update_alerts'] else ''}." for k, n in L)
def chart(x0, x1, y, gap, size, wide):
    r = []; X = lambda s: x0 + s / 660 * (x1 - x0)
    for k, n in L:
        c = A[k]; n1 = c["alert_s"]["n"]; note = f"탐지 {dur(c['created_s']['median'])} · 알림 {dur(c['alert_s']['median'])}" + ("(1회차만)" if n1 == 1 else ""); r += [t(x0, y, n, size + 1, INK, "bold")]
        if wide: r += [t(x1, y, "중앙값: " + note, size, MUTED, "normal", "end")]
        else: y += 21; r += [t(x0, y, note, size, MUTED)]
        r += [box(x0, y + 14, x1 - x0, 50, PANEL, rx=8)]
        for i, (a, z) in enumerate(pts[k]):
            yi = y + 21 + i * 9
            if not wide:      # five seconds are 2.5 units here, so small marks and the alert on top
                r += [f'<circle cx="{X(a):.1f}" cy="{yi}" r="3" fill="{TONE["ok"][0]}"/>'] + ([line(X(a), yi, X(z), yi, TONE["blue"][0], 1.5), f'<rect x="{X(z) - 2.5:.1f}" y="{yi - 3}" width="6" height="6" fill="{TONE["blue"][0]}"/>'] if z is not None and z <= 660 else []); continue
            if z is not None and z <= 660: r += [line(X(a), yi, X(z), yi, TONE["blue"][0], 2), f'<rect x="{X(z) - 4:.1f}" y="{yi - 4}" width="8" height="8" fill="{TONE["blue"][0]}"/>']
            r += [dot(X(a), yi, TONE["ok"][0], 5)]
        y += gap
    for s in (0, 180, 360, 540): r += [line(X(s), y - gap + 68, X(s), y - gap + 76, MUTED, 1.5), t(X(s), y - gap + 94, f"{s // 60}분", size - .5, MUTED, "normal", "start" if s == 0 else "middle")]
    return r, y - gap + 104
b1, h1 = chart(28, 932, 104, 100, 16, True); m1, h2 = chart(16, 344, 98, 112, 14.5, False)
both("time", T, D, (head(960, T, "동그라미 = 탐지 생성 또는 갱신, 네모 = 알림 도착. 네모가 없는 회차는 새 알림이 오지 않음") + b1, h1), (head(360, T, "동그라미 = 탐지 생성·갱신, 네모 = 새 알림", "숫자는 중앙값") + m1, h2))

# ---- 4. aggregation
T = "버킷 5개의 변경과 알림에 적힌 버킷"; Z = ("A1", "퍼블릭 액세스 차단 끄기", "Policy:S3/BucketBlockPublicAccessDisabled"), ("A2", "서버 액세스 로깅 끄기", "Stealth:S3/ServerAccessLoggingDisabled")
def info(k):
    fs = [next((f for f in r["findings"]), None) for r in A[k]["rounds"]]; ids = list(dict.fromkeys(f["finding"] for f in fs if f)); return fs, ids
D = "같은 역할이 서로 다른 버킷 5개에서 같은 행동을 한 번씩 했다. " + " ".join(f"{n}: 탐지 {len(info(k)[1])}개, 새 알림 {A[k]['new_alerts']}번, 갱신 알림 {A[k]['update_alerts']}번." for k, n, _ in Z) + " 로깅 끄기는 첫 탐지의 Count가 5까지 늘고 표시되는 버킷은 마지막 것으로 바뀐다. 갱신 알림은 06:00 UTC에 왔고 버킷 5만 적혀 있다. 버킷 2, 3, 4는 어느 알림에도 나오지 않았다."
b = head(960, T, "같은 역할이 서로 다른 버킷에서 12분 간격으로 한 번씩"); y = 88; m = head(360, T, "같은 역할, 서로 다른 버킷, 12분 간격"); yy = 70
for k, n, typ in Z:
    fs, ids = info(k); one = len(ids) == 1
    b += [t(28, y + 22, n, 17.5, INK, "bold"), t(932, y + 22, typ, 15, MUTED, "normal", "end")]; m += [t(16, yy + 22, n, 16.5, INK, "bold")]; y += 34; yy += 32
    for i, f in enumerate(fs):
        x = 28 + i * 184; al = "" if not f or f["alert_s"] is None or f["alert_s"] > 10800 else "새 알림" if f["new_finding"] else "갱신 알림"; tone = {"새 알림": "blue", "갱신 알림": "mid", "": "no"}[al]; b += card(x, y, 168, 38, "gray", [f"버킷 {i + 1}"], 15.5) + [arrow(x + 84, y + 38, x + 84, y + 60)]
        if not one: b += card(x, y + 62, 168, 58, "ok", [f"탐지 {i + 1}", "Count 1"], 15.5)
        b += [arrow(x + 84, y + 120, x + 84, y + 142)] if al else []; b += card(x, y + 144, 168, 36, tone, [{"새 알림": "새 알림", "갱신 알림": "갱신 알림(06:00)", "": "알림에 없음"}[al]], 15.5)
        m += card(16, yy + i * 42, 84, 36, "gray", [f"버킷 {i + 1}"], 14.5) + [arrow(100, yy + i * 42 + 18, 116, yy + i * 42 + 18)] + ([] if one else card(118, yy + i * 42, 100, 36, "ok", [f"탐지 {i + 1}"], 14.5)) + card(236, yy + i * 42, 108, 36, tone, [{"갱신 알림": "갱신(06:00)"}.get(al, al) or "알림에 없음"], 14.5) + ([arrow(219, yy + i * 42 + 18, 235, yy + i * 42 + 18)] if al else [])
    if one: b += card(28, y + 62, 904, 58, "mid", [f"탐지 1개: Count 1 → {fs[-1]['count'] if fs[-1] else '?'}", "표시되는 버킷은 마지막 버킷으로 바뀜"], 16); m += card(118, yy, 100, 204, "mid", ["탐지 1개", f"Count {fs[-1]['count'] if fs[-1] else '?'}", "버킷 이름은", "마지막 것"], 14.5)
    y += 204; yy += 226
both("merge", T, D, (b, y), (m, yy))

# ---- 5. severity filter
T = "심각도 4 이상 규칙이 거르는 탐지"; R = [("퍼블릭 액세스 차단 끄기", "2.0 Low", "A1"), ("로깅 끄기", "2.0 Low", "A2"), ("EICAR 업로드", "8.0 High", "A3")]
passed = {k: any(f["severity4_rule"] for r in A[k]["rounds"] for f in r["findings"]) for _, _, k in R}
D = "같은 탐지를 두 규칙에 연결했다. 모든 탐지를 받는 규칙에는 세 유형이 모두 왔다. 심각도 4 이상만 받는 규칙에는 " + ", ".join(f"{n}({s}) {'옴' if passed[k] else '오지 않음'}" for n, s, k in R) + "."
b = head(960, T, "같은 탐지를 두 EventBridge 규칙에 연결한 결과") + [t(640, 100, "모든 탐지", 16, INK, "bold", "middle"), t(836, 100, "severity ≥ 4", 16, INK, "bold", "middle")]; m = head(360, T, "같은 탐지를 두 규칙에 연결한 결과"); y, yy = 112, 66
for n, s, k in R:
    p = ("ok", "알림 옴") if passed[k] else ("no", "오지 않음"); b += [box(20, y, 920, 50, PANEL, rx=8), t(34, y + 31, n, 17), t(420, y + 31, s, 16, MUTED, "bold")] + card(552, y + 7, 176, 36, "ok", ["알림 옴"], 16) + card(748, y + 7, 176, 36, p[0], [p[1]], 16); y += 56
    m += [box(10, yy, 340, 100, PANEL, rx=8), t(20, yy + 25, n, 15.5, INK, "bold"), t(340, yy + 25, s, 15, MUTED, "bold", "end"), t(97, yy + 50, "모든 탐지", 14.5, MUTED, "normal", "middle"), t(262, yy + 50, "severity ≥ 4", 14.5, MUTED, "normal", "middle")] + card(20, yy + 58, 155, 34, "ok", ["알림 옴"], 15) + card(185, yy + 58, 155, 34, p[0], [p[1]], 15); yy += 108
both("severity", T, D, (b, y + 10), (m, yy + 4))
