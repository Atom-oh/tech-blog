#!/usr/bin/env python3
"""Draw the article's three figures, each for desktop (960) and mobile (360).
Usage: render.py <results_dir> <assets_dir>    Sizes and times are read from measured/bench.jsonl."""
import json, math, statistics, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

res, out = Path(sys.argv[1]), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL, GRID = "#262724", "#5f615a", "#faf9f6", "#f1efe9", "#deded6"
OK, OKB, NO, NOB, MID, MIDB = "#2f5f51", "#dcebe4", "#a03c1c", "#f6e7de", "#7a5a00", "#f7edcf"
TONE = {"ok": (OK, OKB), "no": (NO, NOB), "mid": (MID, MIDB)}


def t(x, y, s, size=15, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'
def box(x, y, w, h, fill, stroke="none", rx=10, sw=2):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
def cell(x, y, w, h, tone, lines, size=15):
    c, b = TONE[tone]; o = [box(x, y, w, h, b, c)]; lh = size * 1.38; y0 = y + h / 2 - lh * (len(lines) - 1) / 2 + size * .36
    for i, l in enumerate(lines): o.append(t(x + w / 2, y0 + i * lh, l, size if i == 0 else size - 1, c if i == 0 else INK, "bold" if i == 0 else "normal", "middle"))
    return o
def save(name, W, H, title, desc, body):
    (out / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
                            f'<rect width="{W}" height="{H:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8")


# ---- 1. three parts of an SSH connection x three servers
SRV = [("Amazon Linux 2023", "OpenSSH 9.9p1"), ("Fedora 45", "OpenSSH 10.6p1"), ("Ubuntu 27.04 개발판", "OpenSSH 10.6p2")]
PARTS = [("키 교환", "대화 내용을 감춘다", "저장 후 해독 위험: 먼저", [("no", ["고전", "PQ 정책으로 켬"]), ("ok", ["양자내성", "기본값"]), ("ok", ["양자내성", "기본값"])]),
         ("호스트 키", "서버가 진짜임을 증명", "접속하는 순간의 위조만 위험", [("no", ["미지원"]), ("no", ["키 없음", "정책에서도 빠짐"]), ("mid", ["키 없음", "만들면 동작"])]),
         ("사용자 키", "내가 나임을 증명", "접속하는 순간의 위조만 위험", [("no", ["미지원"]), ("mid", ["정책이 막음", "설정 추가로 켬"]), ("ok", ["로그인됨", "기본값"])])]
T1 = "SSH 연결의 세 부분과 기본 상태의 양자내성"
D1 = "기본 AMI의 첫 부팅 상태. 키 교환: Amazon Linux 2023은 고전, Fedora 45와 Ubuntu 27.04 개발판은 양자내성. 호스트 키: 세 서버 모두 양자내성 호스트 키가 없음. 사용자 키: Amazon Linux 2023은 미지원, Fedora 45는 암호화 정책이 막음, Ubuntu 27.04 개발판은 로그인됨."
b = [t(28, 40, T1, 21, INK, "bold"), t(28, 66, "기본 AMI로 처음 부팅한 상태에서 측정", 16, MUTED)]
cx, cw = [330, 536, 742], 194
for (n, v), x in zip(SRV, cx): b += [t(x + cw / 2, 104, n, 17, INK, "bold", "middle"), t(x + cw / 2, 126, v, 15.5, MUTED, anchor="middle")]
for i, (n, what, when, cells) in enumerate(PARTS):
    y = 142 + i * 108; b += [box(20, y, 924, 98, PANEL, rx=12), t(38, y + 34, n, 19, INK, "bold"), t(38, y + 60, what, 16), t(38, y + 82, when, 15.5, NO if i == 0 else MUTED)]
    for (tone, l), x in zip(cells, cx): b += cell(x, y + 14, cw, 70, tone, l, 17)
save("pq-ssh-parts.svg", 960, 480, T1, D1, b)
b = [t(16, 30, "SSH의 세 부분과 양자내성", 18, INK, "bold"), t(16, 52, "기본 AMI로 처음 부팅한 상태에서 측정", 14, MUTED)]; y = 66
for i, (n, what, when, cells) in enumerate(PARTS):
    b += [box(8, y, 344, 236, PANEL, rx=12), t(20, y + 28, n, 17, INK, "bold"), t(20 + 17 * len(n) + 8, y + 28, what, 14.5), t(20, y + 50, when, 14, NO if i == 0 else MUTED)]
    for j, ((tone, l), (s, v)) in enumerate(zip(cells, SRV)):
        yy = y + 62 + j * 57; b += [t(20, yy + 21, s, 14.5, INK, "bold"), t(20, yy + 40, v, 14, MUTED)] + cell(190, yy, 152, 50, tone, l, 15)
    y += 246
save("pq-ssh-parts-mobile.svg", 360, y + 2, T1, D1, b)

# ---- 2. four registration routes x two key types
ROUTES = [("키 페어 가져오기", "import-key-pair", ("no", ["API가 거부", "길이 한도 2048 초과"])),
          ("EC2 Instance Connect", "SendSSHPublicKey", ("no", ["API가 거부", "SSH Public key is invalid"])),
          ("user data", "ssh_authorized_keys", ("no", ["경고 없이 버려짐", "cloud-init이 모르는 형식"])),
          ("직접 추가", "authorized_keys에 한 줄", ("mid", ["파일에는 들어감", "sshd가 허용하면 로그인됨"]))]
T2 = "등록 경로 4개와 키 2종의 결과"
D2 = "ED25519는 네 경로 모두 등록되고 로그인됨(Fedora 45의 EC2 Instance Connect만 실패, SELinux 차단 기록 있음). mldsa44-ed25519는 키 페어 가져오기와 EC2 Instance Connect에서 API가 거부하고, user data의 ssh_authorized_keys에서는 경고 없이 버려지며, authorized_keys에 직접 추가하면 sshd가 허용하는 서버에서 로그인됨."
edl = lambda i: ["등록, 로그인됨"] + (["Fedora 45만 실패*"] if i == 1 else [])
b = [t(28, 40, T2, 21, INK, "bold"), t(476, 82, "ED25519", 18, INK, "bold", "middle"), t(770, 82, "mldsa44-ed25519 (양자내성)", 18, INK, "bold", "middle")]
for i, (n, api, pq) in enumerate(ROUTES):
    y = 98 + i * 86; b += [box(20, y, 924, 76, PANEL, rx=12), t(38, y + 33, n, 18, INK, "bold"), t(38, y + 57, api, 15.5, MUTED)]
    b += cell(366, y + 9, 220, 58, "ok", edl(i), 16.5) + cell(606, y + 9, 326, 58, *pq, 16.5)
b.append(t(28, 98 + 4 * 86 + 18, "* ED25519인데도 실패. 서버 로그에 SELinux가 도우미의 ssh-keygen 실행을 막은 기록", 15.5, MUTED))
save("pq-ssh-routes.svg", 960, 98 + 4 * 86 + 38, T2, D2, b)
b = [t(16, 30, T2, 17.5, INK, "bold")]; y = 44
for i, (n, api, pq) in enumerate(ROUTES):
    b += [box(8, y, 344, 164, PANEL, rx=12), t(20, y + 26, f"{i + 1}. {n}", 16, INK, "bold"), t(20, y + 46, api, 14, MUTED), t(20, y + 86, "ED25519", 14.5, INK, "bold"), t(20, y + 132, "mldsa44", 14.5, INK, "bold"), t(20, y + 149, "-ed25519", 14.5, INK, "bold")]
    b += cell(104, y + 58, 238, 44, "ok", edl(i), 15) + cell(104, y + 110, 238, 46, *pq, 15); y += 172
b += [t(16, y + 16, "* ED25519인데도 실패. SELinux가 도우미의", 14, MUTED), t(16, y + 35, "  ssh-keygen 실행을 막은 기록이 있음", 14, MUTED)]
save("pq-ssh-routes-mobile.svg", 360, y + 48, T2, D2, b)

# ---- 3. sizes and login time
R = [json.loads(l) for l in (res / "bench.jsonl").read_text().splitlines()]
S = {r["key"]: r for r in R if "signature_raw" in r}; C = {(r["server"], r["key"]): r for r in R if r.get("kind") == "check"}
ED, PQ = "ed25519", "mldsa44-ed25519"; COL = {ED: "#2f5d8a", PQ: "#b44824"}
SIZES = [("공개 키 한 줄", "글자", S[ED]["public_key_line_no_comment"], S[PQ]["public_key_line_no_comment"]),
         ("서명", "바이트", S[ED]["signature_raw"], S[PQ]["signature_raw"]),
         ("접속 1회 보낸 양", "바이트", C["ubuntu27.04", ED]["sent"], C["ubuntu27.04", PQ]["sent"])]
G = []
for s, lab in (("ubuntu27.04", "Ubuntu 27.04 개발판"), ("al2023+10.6", "AL2023 + 직접 빌드한 10.6p2")):
    for k in (ED, PQ):
        v = sorted(r["ms"] for r in R if r.get("kind") == "sample" and r["server"] == s and r["key"] == k)
        G.append((lab, k, v, statistics.median(v), v[math.ceil(.95 * len(v)) - 1]))
N = len(G[0][2]); lo, hi = 180, 270; assert all(lo <= x <= hi for g in G for x in g[2])
T3 = "키 크기와 접속 시간"
D3 = " ".join(f"{n}: ED25519 {a:,}{u}, mldsa44-ed25519 {c:,}{u}." for n, u, a, c in SIZES) + " " + " ".join(f"{l} {k} {N}회: 중앙값 {m:.1f}, P95 {p:.1f}, 최소 {v[0]:.1f}, 최대 {v[-1]:.1f}밀리초." for l, k, v, m, p in G)
def fig3(W, mob):
    m = 16 if mob else 28; fs = 14 if mob else 16; b = [t(m, 32 if mob else 40, T3, 17.5 if mob else 21, INK, "bold")]; y = 52 if mob else 66
    for k, x in ((ED, m), (PQ, m + 90)): b += [box(x, y - 11, 13, 13, COL[k], rx=3), t(x + 19, y, k, fs, COL[k], "bold")]
    b.append(t(m, y + 22, "막대 길이는 항목별 비율입니다", fs, MUTED)); y += 52; x0 = m if mob else 250; full = W - m - x0 - (62 if mob else 80)
    for n, u, a, c in SIZES:
        b.append(t(m, y if mob else y + 26, f"{n} ({u})", fs + .5, INK, "bold")); yy = y + 8 if mob else y
        for i, (v, k) in enumerate(((a, ED), (c, PQ))): w = max(3, full * v / c); b += [box(x0, yy + i * 21, w, 16, COL[k], rx=3), t(x0 + w + 7, yy + i * 21 + 13.5, f"{v:,}", fs, INK, "bold" if i else "normal")]
        y += 74 if mob else 58
    b += [f'<path d="M{m} {y - 4}H{W - m}" stroke="{GRID}" stroke-width="1.5"/>', t(m, y + 24, f"접속 시간 (ms) · 점 하나가 1회 · {N}회씩", fs + .5, INK, "bold")]
    y += 44; x0 = m + 4 if mob else 330; x1 = W - m - 6; X = lambda v: x0 + (x1 - x0) * (v - lo) / (hi - lo); top = y; o = []
    last = None
    for l, k, v, md, p in G:
        if l != last: o.append(t(m, y + 16, l, fs, INK, "bold")); y += 24 if mob else 26; last = l
        o.append(t(m, y + 15, f"중앙값 {md:.1f} · P95 {p:.1f}", fs, COL[k])); cy = y + (46 if mob else 12); used = []
        o.append(f'<path d="M{X(lo):.1f} {cy}H{X(hi):.1f}" stroke="{GRID}"/>')
        for d in v:
            q = 0
            while any(abs(X(d) - a) < 7.6 and c == q for a, c in used): q = -q if q > 0 else -q + 1
            used.append((X(d), q)); o.append(f'<circle cx="{X(d):.1f}" cy="{cy + q * 6:.1f}" r="3.6" fill="{COL[k]}" stroke="{BG}" stroke-width=".8"/>')
        o.append(f'<path d="M{X(md):.1f} {cy - 19}V{cy + 19}" stroke="{INK}" stroke-width="2.4"/>'); y += 78 if mob else 48
    for g in range(lo, hi + 1, 30): b += [f'<path d="M{X(g):.1f} {top + 22}V{y}" stroke="{GRID}" stroke-dasharray="3 4"/>', t(X(g), y + 18, str(g), fs, MUTED, anchor="end" if g == hi else "start" if g == lo else "middle")]
    save(f"pq-ssh-cost{'-mobile' if mob else ''}.svg", W, y + 32, T3, D3, b + o)
fig3(960, False); fig3(360, True); print(D3)
