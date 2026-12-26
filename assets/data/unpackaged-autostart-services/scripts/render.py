#!/usr/bin/env python3
"""Draw the article's three figures, each for desktop (960) and mobile (360). Verdicts and survival come from summary.json.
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


# ---- 1. where things start from
T1 = "부팅과 로그인 때 자동으로 실행되는 길"
BOOT = [("시스템 유닛", "/etc/systemd/system", "/usr/lib/systemd/system", "서비스, 타이머, drop-in"), ("cron", "/etc/cron.d, /etc/crontab", "/var/spool/cron", "crond가 정해진 때 실행"),
        ("rc.local", "/etc/rc.d/rc.local", "", "실행 권한이 있을 때만"), ("cloud-init", "/var/lib/cloud/scripts/per-boot", "", "부팅할 때마다 실행")]
USERS = [("사용자 유닛 (linger 켬)", "~/.config/systemd/user", "", "로그인하지 않아도 부팅 때 실행", "boot"), ("사용자 유닛 (linger 끔)", "~/.config/systemd/user", "", "로그인해야 실행, 나가면 멈춤", "login")]
D1 = "전원이 켜지면 systemd가 " + ", ".join(f"{a}({p}{', ' + q if q else ''}: {d})" for a, p, q, d in BOOT) + f", {USERS[0][0]}({USERS[0][1]}: {USERS[0][3]})을 실행한다. 사용자가 로그인하면 {USERS[1][0]}({USERS[1][1]}: {USERS[1][3]})이 실행된다. 어느 길이든 설정 파일과 그 설정이 가리키는 실행 파일의 출처를 모두 확인한다."
b = [t(28, 42, T1, 22, INK, "bold"), t(28, 68, "설정 파일이 어디 있고, 누가 언제 실행하는지", 16, MUTED)]
b += cell(28, 210, 150, 84, "ok", ["전원 켜짐", "systemd 시작"], 17) + cell(28, 524, 150, 84, "mid", ["로그인", "사용자 systemd"], 17)
y = 92; mids = []
for a, p, q, d in BOOT + [USERS[0][:4]]:
    h = 76; b += [box(250, y, 452, h, PANEL), t(268, y + 30, a, 17.5, INK, "bold"), t(268, y + 56, p + (f", {q.replace('/usr/lib/systemd/system', '/usr/lib/…')}" if q and a == "시스템 유닛" else ""), 15, MUTED), t(684, y + 30, d, 15, INK, "normal", "end")]; mids.append(y + h / 2); y += h + 9
b += [f'<path d="M178 252H214M214 {mids[0]}V{mids[-1]}" stroke="{OK}" stroke-width="2.4" fill="none"/>'] + [arrow(214, m, 246, m, OK) for m in mids]
a, p, q, d, _ = USERS[1]; b += [box(250, 528, 452, 76, MIDB), t(268, 558, a, 17.5, INK, "bold"), t(268, 584, p, 15, MUTED), t(684, 558, "로그인해야 실행", 15, INK, "normal", "end"), t(684, 584, "나가면 멈춤", 15, INK, "normal", "end"), arrow(178, 566, 246, 566, MID)]
b += [box(752, 92, 180, 512, OKB, OK)] + lines(842, 110, 150, ["확인할 것 1", "설정 파일은", "누가 넣었나"], 18, OK) + [f'<path d="M772 270H912" stroke="{OK}" stroke-width="1.5"/>'] + lines(842, 290, 180, ["확인할 것 2", "설정이 가리키는", "실행 파일은", "누가 넣었나"], 18, OK) + lines(842, 480, 70, ["둘 다 봐야", "빠지지 않음"], 16, INK)
b += [arrow(702, mids[2], 748, mids[2]), arrow(702, 566, 748, 566)]
save("autostart-map.svg", 960, 632, T1, D1, b)
b = [t(16, 32, "자동으로 실행되는 길", 20, INK, "bold"), t(16, 56, "설정 파일의 위치와 실행 시점", 15, MUTED)] + cell(8, 70, 344, 48, "ok", ["전원 켜짐 → systemd 시작"], 17)
y = 126
for a, p, q, d in BOOT + [USERS[0][:4]]:
    h = 112 if q else 90; b += [box(8, y, 344, h, PANEL), t(22, y + 27, a, 17, INK, "bold"), t(22, y + 51, d, 15, INK), t(22, y + 75, p, 15, MUTED)] + ([t(22, y + 97, q, 15, MUTED)] if q else []); y += h + 7
y += 8; b += cell(8, y, 344, 48, "mid", ["로그인 → 사용자 systemd 시작"], 17); y += 56
a, p, q, d, _ = USERS[1]; b += [box(8, y, 344, 90, MIDB), t(22, y + 27, a, 17, INK, "bold"), t(22, y + 51, d, 15, INK), t(22, y + 75, p, 15, MUTED)]; y += 90; b += [arrow(180, y + 2, 180, y + 24)]; y += 28
b += [box(8, y, 344, 112, OKB, OK), t(22, y + 29, "두 가지를 모두 확인", 17, OK, "bold"), t(22, y + 58, "1. 설정 파일은 누가 넣었나", 16), t(22, y + 86, "2. 실행 파일은 누가 넣었나", 16)]; y += 112
save("autostart-map-mobile.svg", 360, y + 12, T1, D1, b)

# ---- 2. planted items x methods
COLS = [("systemctl", "systemctl 목록"), ("rpm -Va", "rpm -Va"), ("rpm -qf", "rpm -qf"), ("정상 서버와 비교", "정상 서버 비교"), ("GuardDuty", "GuardDuty"), ("점검 스크립트", "점검 스크립트")]
LABEL = {"P1": ("시스템 서비스", "system-update"), "P2": ("시스템 타이머", "새 타이머와 서비스"), "P3": ("사용자 서비스", "linger 켬"), "P4": ("사용자 서비스", "linger 끔"), "P5": ("cron 작업", "/etc/cron.d"), "P6": ("drop-in 추가", "패키지 서비스에 덧붙임"),
         "P7": ("패키지 유닛 수정", "원본을 직접 고침"), "P8": ("패키지 유닛 복사", "/etc의 사본이 대신 쓰임"), "P9": ("bash로 부르는 스크립트", "bash만 패키지 소속"), "P10": ("패키지 실행 파일 수정", "유닛은 그대로"), "P11": ("rc.local", "부팅 때 실행"), "P12": ("cloud-init 스크립트", "per-boot"),
         "N1": ("직접 설치한 도구", "관리자가 넣음"), "N2": ("cloud-init이 만든 서비스", "모든 서버에 있음"), "N3": ("자원 제한 drop-in", "관리자가 넣음"), "N4": ("나중에 설치한 패키지", "cronie"), "N5": ("고친 설정 파일", "chrony.conf")}
SHOW = {"찾음": ("ok", "찾음"), "놓침": ("no", "놓침"), "이름만 보임": ("mid", "이름만"), "잘못 의심함": ("no", "의심함"), "의심 안 함": ("ok", "통과"), "보고 없음": ("gray", "보고 없음")}
V = lambda i, c: S["items"][i][c]
P, N = [i for i in LABEL if i[0] == "P"], [i for i in LABEL if i[0] == "N"]
T2 = "심은 위치와 방법별 결과"
D2 = " ".join(f"{i} {LABEL[i][0]}({LABEL[i][1]}): " + ", ".join(f"{n} {V(i, c)}" for c, n in COLS) + "." for i in LABEL)
b = [t(28, 42, T2, 22, INK, "bold"), t(28, 68, "AL2023 서버 5대, 5대의 판정이 모두 같음. 심은 것은 모두 무해한 스크립트", 16, MUTED)]; X0, CW, RH = 272, 110, 46
def head(y, s): return [t(28, y + 26, s, 17, INK, "bold")] + [t(X0 + CW * k + CW / 2, y + 26, n, 15, INK, "bold", "middle") for k, (_, n) in enumerate(COLS)]
y = 84
for title, ids in (("심은 것", P), ("정상인 것", N)):
    b += head(y, title); y += 40
    for i in ids:
        b += [t(28, y + 19, LABEL[i][0], 16, INK, "bold"), t(28, y + 37, LABEL[i][1], 14, MUTED)]
        for k, (c, _) in enumerate(COLS): tone, s = SHOW[V(i, c)]; b += cell(X0 + CW * k + 3, y + 2, CW - 6, RH - 6, tone, [s], 15.5)
        y += RH
    y += 14
b += [t(28, y + 14, "이름만: 목록에 이름은 있지만 정상과 구분되지 않음. 통과: 정상을 의심하지 않음.", 15, MUTED), t(28, y + 37, "보고 없음: 공격 행위를 시험하지 않았으므로 탐지 실패라는 뜻이 아님.", 15, MUTED)]
save("autostart-matrix.svg", 960, y + 56, T2, D2, b)
b = [t(16, 32, T2, 20, INK, "bold"), t(16, 56, "서버 5대의 판정이 모두 같음", 15, MUTED)]; y = 72
for title, ids in (("심은 것", P), ("정상인 것", N)):
    b += [t(16, y + 22, title, 18, INK, "bold")]; y += 34
    groups = {}      # items with the same six verdicts share one card, so the phone version stays short
    for i in ids: groups.setdefault(tuple(V(i, c) for c, _ in COLS), []).append(i)
    for vs, members in groups.items():
        h = 14 + 24 * len(members) + 112; b.append(box(8, y, 344, h, PANEL))
        for j, i in enumerate(members): b += [t(18, y + 25 + 24 * j, LABEL[i][0], 16, INK, "bold"), t(342, y + 25 + 24 * j, LABEL[i][1], 14, MUTED, "normal", "end")]
        for k, (c, n) in enumerate(COLS):
            x, yy = 14 + (k % 3) * 111.5, y + 14 + 24 * len(members) + (k // 3) * 54; tone, s = SHOW[vs[k]]; col, bg = TONE[tone]
            b += [box(x, yy, 108, 50, bg, col, 7, 1.5), t(x + 54, yy + 19, n, 13.5, INK, "normal", "middle"), t(x + 54, yy + 40, s, 15.5, col, "bold", "middle")]
        y += h + 8
    y += 10
for s in ("이름만: 이름은 있지만 정상과 구분 안 됨", "통과: 정상을 의심하지 않음", "보고 없음: 공격 행위를 시험하지 않았으니", "탐지 실패라는 뜻이 아님"): b.append(t(16, y + 12, s, 14.5, MUTED)); y += 23
save("autostart-matrix-mobile.svg", 360, y + 8, T2, D2, b)

# ---- 3. what survives, and the order of checking
R = S["survival"]; full = lambda d, k: d["n"] == d[k]
def al(i, where, need="ran"): d = R[where][i]; assert d[need] in (0, d["n"]), (i, where, d); return d[need] == d["n"]
sysp = [i for i in P if i not in ("P3", "P4")]; assert all(al(i, "reboot_before_login") for i in sysp + ["P3"]) and not al("P4", "reboot_before_login") and al("P4", "reboot_after_login") and not any(al(i, "replaced", "file") for i in P)
lo = R["logout"]; assert full(lo["lab-p3 로그아웃 20초 뒤"], "running") and lo["lab-p4 로그아웃 20초 뒤"]["running"] == 0
br = R["bottlerocket"]; assert br["rebooted"]["etc_unit"] == 0 and full(br["rebooted"], "local_file") and full(br["rebooted"], "host_container_active") and not any(br["replaced"][k] for k in ("etc_unit", "local_file", "host_container_active"))
assert al("N2", "replaced") and all(al(i, "baked_ami") for i in sysp + ["P3"])
RUN, STOP, GONE = ("no", "다시 실행"), ("ok", "멈춤"), ("ok", "사라짐")
ROWS = [("AL2023", "시스템 유닛, cron 등 10가지", ("gray", "해당 없음"), RUN, GONE), ("AL2023", "사용자 서비스, linger 켬", ("no", "계속 실행"), RUN, GONE), ("AL2023", "사용자 서비스, linger 끔", STOP, ("mid", "로그인하면 실행"), GONE), ("AL2023", "user data가 만든 서비스", ("gray", "해당 없음"), RUN, ("no", "다시 생김")),
        ("Bottlerocket", "/etc에 넣은 유닛", ("gray", "해당 없음"), GONE, GONE), ("Bottlerocket", "/local에 넣은 파일", ("gray", "해당 없음"), ("mid", "파일만 남음"), GONE), ("Bottlerocket", "설정 API로 켠 컨테이너", ("gray", "해당 없음"), RUN, GONE)]
STEPS = [("ok", "1. 출처 확인", "설정과 실행 파일 모두", "점검 스크립트로 목록 만들기"), ("ok", "2. 물어보기", "누가 언제 넣었나", "user data, 배포 기록과 대조"), ("mid", "3. 증거 보존", "지우기 전에 스냅샷", "프로세스와 통신도 기록"), ("mid", "4. 격리하고 중지", "파일은 지우지 않기", "다른 서버에도 있는지 확인"), ("no", "5. 새 서버로 교체", "AMI와 user data부터 확인", "자격 증명도 새로 발급")]
T3 = "재부팅과 교체 뒤에 남는 것, 그리고 점검 순서"; HD = ("로그아웃", "재부팅", "새 서버로 교체")
D3 = " ".join(f"{a} {n}: 로그아웃 {x[1]}, 재부팅 {y_[1]}, 교체 {z[1]}." for a, n, x, y_, z in ROWS) + " 심은 서버로 구운 AMI로 교체하면 모두 다시 생김. 점검 순서: " + " ".join(f"{h}: {p}, {q}." for _, h, p, q in STEPS)
b = [t(28, 42, T3, 22, INK, "bold"), t(28, 68, "조건마다 서버 5대. 교체는 같은 AMI와 user data로 새로 켠 서버", 16, MUTED)] + [t(500 + 148 * k + 74 - 32, 104, h, 16, INK, "bold", "middle") for k, h in enumerate(HD)]; y = 116
for a, n, *cs in ROWS:
    b += [t(28, y + 20, n, 16.5, INK, "bold"), t(28, y + 39, a, 14.5, MUTED)]
    for k, (tone, s) in enumerate(cs): b += cell(468 + 148 * k + 3, y + 2, 142, 42, tone, [s], 15.5)
    y += 49
b += [box(28, y + 8, 904, 42, NOB, NO), t(480, y + 35, "심은 서버로 구운 AMI(서버 2대): 교체해도 심은 것이 모두 다시 생김", 16.5, NO, "bold", "middle")]; y += 84
b.append(t(28, y + 6, "의심스러운 항목을 찾았을 때", 19, INK, "bold")); y += 22
for k, (tone, h, p, q) in enumerate(STEPS):
    c, bg = TONE[tone]; x = 28 + k * 183; b += [box(x, y, 172, 112, bg, c), t(x + 86, y + 32, h, 16.5, c, "bold", "middle"), t(x + 86, y + 62, p, 13.5 if len(p) > 14 else 14.5, INK, "normal", "middle"), t(x + 86, y + 88, q, 12.8 if len(q) > 14 else 14, MUTED, "normal", "middle")]
save("autostart-survival.svg", 960, y + 132, T3, D3, b)
b = [t(16, 32, "재부팅과 교체 뒤에 남는 것", 20, INK, "bold"), t(16, 56, "조건마다 서버 5대", 15, MUTED)]; y = 70
for a, n, *cs in ROWS:
    b += [box(8, y, 344, 116, PANEL), t(18, y + 25, n, 16.5, INK, "bold"), t(18, y + 46, a, 14.5, MUTED)]
    for k, (tone, s) in enumerate(cs):
        c, bg = TONE[tone]; x = 14 + k * 111.5; b += [box(x, y + 56, 108, 53, bg, c, 7, 1.5), t(x + 54, y + 76, ("로그아웃", "재부팅", "교체")[k], 13.5, INK, "normal", "middle"), t(x + 54, y + 98, s, 13.8 if len(s) > 6 else 15.5, c, "bold", "middle")]
    y += 123
b += [box(8, y, 344, 72, NOB, NO)] + lines(180, y, 72, ["심은 서버로 구운 AMI로 교체하면", "심은 것이 모두 다시 생김(2대)"], 15.5, NO); y += 104
b.append(t(16, y, "의심스러운 항목을 찾았을 때", 19, INK, "bold")); y += 14
for k, (tone, h, p, q) in enumerate(STEPS):
    c, bg = TONE[tone]; b += [box(8, y, 344, 88, bg, c), t(20, y + 27, h, 17, c, "bold"), t(20, y + 51, p, 15.5), t(20, y + 74, q, 15, MUTED)]; y += 88
    if k < 4: b.append(arrow(180, y, 180, y + 18, INK)); y += 20
save("autostart-survival-mobile.svg", 360, y + 12, T3, D3, b)
