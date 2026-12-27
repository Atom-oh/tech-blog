#!/usr/bin/env python3
"""본문의 그림 6장을 데스크톱(960)과 모바일(360)로 그린다. 측정값은 summary.json에서만 읽는다.
python3 render.py <summary.json> <assets 폴더>"""
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, OUT = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL, GRID, WHITE = "#262724", "#5f615a", "#faf9f6", "#f1efe9", "#deded6", "#ffffff"
OK, OKB, BAD, BADB, MID, MIDB = "#2f5f51", "#dcebe4", "#a03c1c", "#f6e7de", "#7a5a00", "#f7edcf"
ALT = {}


def t(x, y, s, size=16, c=INK, w="normal", a="start", mono=False):
    fam = ' font-family="ui-monospace, Menlo, Consolas, monospace"' if mono else ""
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{c}" font-weight="{w}" text-anchor="{a}"{fam}>{e(s)}</text>'


def box(x, y, w, h, fill, stroke="none", rx=10, sw=2, dash=False):
    d = ' stroke-dasharray="6 5"' if dash else ""
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>'


def arrow(x1, y1, x2, y2, c=MUTED):
    if y1 == y2:
        d = 1 if x2 > x1 else -1
        head = f"M{x2:.1f} {y2:.1f}l{-10 * d} -6v12z"
        x2 -= 8 * d
    else:
        d = 1 if y2 > y1 else -1
        head = f"M{x2:.1f} {y2:.1f}l-6 {-10 * d}h12z"
        y2 -= 8 * d
    return f'<path d="M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}" stroke="{c}" stroke-width="2.4" fill="none"/><path d="{head}" fill="{c}"/>'


def mark(x, y, good, r=11):
    c = OK if good else BAD
    p = f"M{x - 5} {y}l4 4l7 -8" if good else f"M{x - 4.5} {y - 4.5}l9 9M{x + 4.5} {y - 4.5}l-9 9"
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/><path d="{p}" stroke="#fff" stroke-width="2.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'


def save(key, title, sub, desc, wide, narrow, short=None):
    ALT[key] = desc
    for name, W, (H, body), x, y in ((f"proof-{key}.svg", 960, wide, 28, 42), (f"proof-{key}-mobile.svg", 360, narrow, 16, 32)):
        big = W == 960
        head = [t(x, y, title if big else short or title, 22 if big else 19.5, INK, "bold"), t(x, y + (26 if big else 24), sub[0] if big else sub[1], 16 if big else 15, MUTED)]
        (OUT / name).write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
            f'<rect width="{W}" height="{H}" rx="16" fill="{BG}"/>\n' + "\n".join(head + body) + "\n</svg>\n", encoding="utf-8")


# ---- 1. 시험이 확인하는 입력과 증명이 다루는 입력
def keys(x, y, w, proof):
    c = OK if proof else BAD
    b = [box(x, y, w, 296, PANEL), t(x + 16, y + 31, "증명: 모형 안의 모든 입력" if proof else "시험: 실행한 입력만", 17.5, c, "bold")]
    n, m = 20, 9
    g = (w - 32) / n
    for i in range(n):
        for j in range(m):
            tried = (i * 7 + j * 11 + i * j * 3) % 6 == 0
            bad = (i, j) == (14, 6)
            fill = OKB if proof else (("#8fb3a6" if tried else WHITE) if not bad else WHITE)
            b.append(box(x + 16 + g * i + 1, y + 48 + j * 17, g - 2, 15, fill, BAD if bad and not proof else GRID, 2, 2.4 if bad and not proof else 1))
    lines = ["모든 입력에서 명세가 성립함을 보인다", "하나라도 어기면 증명이 실패한다"] if proof else ["칠한 입력만 확인했다", "빨간 칸의 결함은 실행해야 드러난다"]
    return b + [t(x + 16, y + 236, lines[0], 16), t(x + 16, y + 264, lines[1], 16)]


def ask(x, y, w, two):
    b = [box(x, y, w, 60 if not two else 84, MIDB, MID)]
    s = ["남는 질문: 모형이 실제 코드, 하드웨어와 같은가?", "시간처럼 모형에 없는 통로는?"]
    return b + ([t(x + 14, y + 33, "남는 질문: 모형이 실제와 같은가?", 15.5, INK, "bold"), t(x + 14, y + 61, s[1], 15.5, INK, "bold")] if two
                else [t(x + 20, y + 37, " ".join(s), 17, INK, "bold")])


save("keys", "시험이 확인하는 입력과 증명이 다루는 입력", ("칸 하나가 입력 하나. 원리를 그린 것이고 잰 결과가 아니다", "칸 하나가 입력 하나. 원리 그림"),
     "칸 하나가 입력 하나인 원리 그림. 왼쪽은 시험이다. 실행한 입력만 확인하므로, 실행하지 않은 입력 하나에 결함이 있어도 드러나지 않는다. 오른쪽은 증명이다. 모형 안의 모든 입력에서 명세가 성립함을 보이고, 하나라도 어기면 증명이 실패한다. 증명은 모형이 실제 코드, 하드웨어와 같다고 가정하며, 시간처럼 모형에 없는 통로는 다루지 않는다.",
     (476, keys(28, 86, 440, False) + keys(492, 86, 440, True) + ask(28, 396, 904, False)),
     (766, keys(8, 70, 344, False) + keys(8, 374, 344, True) + ask(8, 678, 344, True)), "시험의 입력과 증명의 입력")

# ---- 2. 모형: 페이지 한 장의 할당과 반납
STEPS = [("받기", "alloc", "빈 페이지가 VM A의 것이 된다", 0, "A", ["0", "0", "0", "0"]),
         ("쓰기", "write", "VM A가 비밀을 적는다", 1, "A", ["비", "밀", "번", "호"]),
         ("돌려주기", "release", "0으로 지운 뒤 빈 페이지로 바꾼다", 2, "빈 페이지", ["0", "0", "0", "0"]),
         ("다시 받기", "alloc", "VM B가 받는다. 0만 보인다", 3, "B", ["0", "0", "0", "0"])]


def step(x, y, w, i):
    name, fn, note, _, who, cells = STEPS[i]
    c, cb = {"A": (BAD, BADB), "B": (OK, OKB), "빈 페이지": (MID, MIDB)}[who]
    b = [box(x, y, w, 168, PANEL), t(x + 14, y + 29, f"{i + 1}. {name}", 17, INK, "bold"), t(x + w - 14, y + 29, fn, 14.5, MUTED, "normal", "end", True)]
    g = (w - 28) / 4
    b += [box(x + 14, y + 44, w - 28, 72, cb, c, 8), t(x + w / 2, y + 64, "주인: " + (f"VM {who}" if who != "빈 페이지" else "없음(owner = 0)"), 15, c, "bold", "middle")]
    for k, s in enumerate(cells):
        b += [box(x + 14 + g * k + 5, y + 74, g - 10, 34, WHITE, c, 5, 1.4), t(x + 14 + g * (k + .5), y + 97, s, 16, INK, "bold", "middle")]
    words = note.split(" ")
    if w < 300:
        cut = len(words) // 2 + (len(words) % 2)
        return b + [t(x + 14, y + 138, " ".join(words[:cut]), 15), t(x + 14, y + 158, " ".join(words[cut:]), 15)]
    return b + [t(x + 14, y + 146, note, 15.5)]


def rules(x, y, w, two):
    a = ("약속 1", "한 페이지의 주인은 언제나 하나"), ("약속 2", "돌려준 페이지는 지워진 뒤에만 다른 VM에 간다")
    if two:
        return [box(x, y, w, 134, OKB, OK), t(x + 14, y + 30, a[0][0], 16, OK, "bold"), t(x + 74, y + 30, a[0][1], 15.5),
                t(x + 14, y + 66, a[1][0], 16, OK, "bold"), t(x + 74, y + 66, "돌려준 페이지는 지워진 뒤에만", 15.5), t(x + 74, y + 90, "다른 VM에 간다", 15.5),
                t(x + 14, y + 120, "VM과 페이지가 몇 개든, 순서가 어떻든", 15, MUTED)]
    return [box(x, y, w, 92, OKB, OK), t(x + 20, y + 36, a[0][0], 17, OK, "bold"), t(x + 88, y + 36, a[0][1], 17), t(x + 20, y + 70, a[1][0], 17, OK, "bold"), t(x + 88, y + 70, a[1][1], 17),
            t(x + w - 20, y + 36, "VM과 페이지가 몇 개든, 순서가 어떻든", 16, MUTED, "normal", "end")]


g = 215
save("model", "페이지 한 장의 할당과 반납", ("VM이 메모리를 받고 돌려주는 작은 모형", "VM이 메모리를 받고 돌려주는 모형"),
     "페이지 한 장이 네 단계를 거친다. 1 받기: 빈 페이지가 VM A의 것이 된다. 2 쓰기: VM A가 비밀을 적는다. 3 돌려주기: 0으로 지운 뒤 주인이 없는(owner = 0) 빈 페이지로 바꾼다. 4 다시 받기: VM B가 받으면 0만 보인다. 증명할 약속은 둘이다. 한 페이지의 주인은 언제나 하나이고, 돌려준 페이지는 지워진 뒤에만 다른 VM에 간다.",
     (380, [z for i in range(4) for z in step(28 + i * 229.6, 86, g, i)] + [arrow(28 + i * 229.6 + g + 1, 166, 28 + (i + 1) * 229.6 - 1, 166) for i in range(3)] + rules(28, 270, 904, False)),
     (952, [z for i in range(4) for z in step(8, 70 + i * 184, 344, i)] + [arrow(180, 70 + i * 184 + 168, 180, 70 + (i + 1) * 184) for i in range(3)] + rules(8, 806, 344, True)))

# ---- 3. 결함 10개와 세 방법
NAMES = ["지우지 않음", "마지막 칸을 안 지움", "찬 자리에 덮어씀", "빈 자리에서 정리를 멈춤", "이전 매핑을 남김", "방금 지운 페이지는 건너뜀",
         "아래 32비트만 보고 건너뜀", "주인 번호가 256에서 0", "쓰기 횟수가 256에서 0", "모자란 직후엔 안 지움"]
SHORT = ["안 지움", "마지막 칸 남김", "찬 자리 덮어씀", "정리를 멈춤", "이전 매핑 남음", "방금 지움 건너뜀", "32비트만 봄", "주인 번호 넘침", "쓰기 횟수 넘침", "모자란 직후"]


def human(v):
    return f"{v / 10000:,.0f}만" if v >= 100000 else f"{v / 10000:.1f}만" if v >= 10000 else f"{v:,.0f}"


def cell(name, kind):
    f = S["fuzz"][name][kind]
    if f["found"] == f["seeds"]:
        n = human(f['median'])
        return f"{n}{' ' if n.endswith('만') else ''}번째", True
    return ("못 잡음", False) if f["found"] == 0 else (f"{f['found']}/{f['seeds']}만 잡음", False)


rows = []
for i in range(10):
    n = f"{i + 1:02d}-bug"
    rows.append((i, cell(n, "uniform"), cell(n, "edge"), not S["verify"][n]["plain"]))


def matrix(x, y, w, narrow):
    cx = [x + w * p for p in ((.40, .62, .87) if narrow else (.42, .63, .87))]
    h = 40 if narrow else 36
    b = [box(x, y, w, 42 + h * 10 + 8, PANEL)]
    heads = ("고르게", "경계값", "증명") if narrow else ("무작위(고르게)", "무작위(경계값 섞음)", "증명(Verus)")
    b += [t(c + (6 if narrow else 0), y + 27, s, 15 if narrow else 16, MUTED, "bold", "middle") for c, s in zip(cx, heads)] if not narrow else [
        t(x + w * .52, y + 27, heads[0], 15, MUTED, "bold", "middle"), t(x + w * .74, y + 27, heads[1], 15, MUTED, "bold", "middle"), t(x + w * .92, y + 27, heads[2], 15, MUTED, "bold", "middle")]
    if narrow:
        cx = [x + w * .52, x + w * .74, x + w * .92]
    for i, u, d, p in rows:
        yy = y + 42 + h * i
        if i % 2 == 0:
            b.append(box(x + 6, yy, w - 12, h, WHITE, rx=6))
        b.append(t(x + 14, yy + h / 2 + 6, f"{i + 1} {SHORT[i]}" if narrow else f"{i + 1}. {NAMES[i]}", 14.5 if narrow else 16))
        for c, (s, good) in ((cx[0], u), (cx[1], d)):
            if not good:
                b.append(box(c - (35 if narrow else 48), yy + 5, 70 if narrow else 96, h - 10, BADB, BAD, 6, 1.6))
            b.append(t(c, yy + h / 2 + 6, s, 14.5 if narrow else 16, OK if good else BAD, "bold", "middle"))
        b.append(t(cx[2], yy + h / 2 + 6, "거부" if p else "통과", 14.5 if narrow else 16, OK if p else BAD, "bold", "middle"))
    return b


desc = "결함마다 무작위 시험이 처음 잡은 동작의 순번(시드 5개의 중앙값)과 증명 결과. " + " ".join(
    f"{i + 1} {NAMES[i]}: 고른 무작위 {u[0]}, 경계값을 섞은 무작위 {d[0]}, 증명은 {'거부' if p else '통과'}." for i, u, d, p in rows)
save("matrix", "심어 둔 결함 10개", ("시험은 처음 잡은 동작의 순번(시드 5개의 중앙값). 못 잡음은 시드마다 2억 번을 모두 통과", "처음 잡은 순번(시드 5개의 중앙값)"),
     desc, (524, matrix(28, 86, 904, False)), (532, matrix(8, 70, 344, True)))


# ---- 4. 통과했는데 새는 세 가지
CASES = [("A. 명세에 없다", "0이라고 약속하지 않았다", ["지워져 있다는 약속을", "명세에서 뺐다"], "VM0-secret-key-…", "VM B가 전부 읽음", "찾아냄"),
         ("B. 믿은 것이 틀렸다", "하드웨어를 잘못 믿었다", ["16칸을 지운다고 믿은 명령이", "실제로는 8칸만 지웠다"], "········et-key-0…", "VM B가 절반을 읽음", "크기가 작아 놓침"),
         ("C. 모형에 없다", "처리 시간은 다루지 않는다", ["쓴 적 없는 페이지는", "지우기를 건너뛴다"], None, None, "못 잡음")]
TC, TB = S["timing"]["C-skip-clean"], S["timing"]["base"]
med = lambda v: sorted(v)[len(v) // 2]


def case(x, y, w, i):
    head, sub, why, leak, who, test = CASES[i]
    b = [box(x, y, w, 300, PANEL), t(x + 16, y + 32, head, 18, INK, "bold"), t(x + 16, y + 58, sub, 15.5, MUTED)]
    b += [box(x + 16, y + 72, w - 32, 36, OKB, OK, 7, 1.6), mark(x + 36, y + 90, True), t(x + 54, y + 96, "13 verified, 0 errors", 15, OK, "bold", mono=True)]
    b += [t(x + 16, y + 134, why[0], 15.5), t(x + 16, y + 157, why[1], 15.5)]
    b.append(box(x + 16, y + 172, w - 32, 76, BADB, BAD, 7, 1.6))
    if leak:
        b += [t(x + 28, y + 202, leak, 15.5, BAD, "bold", mono=True), t(x + 28, y + 232, who, 15.5, BAD, "bold")]
    else:
        b += [t(x + 28, y + 202, f"정리 {med(TC['clean_us']):.1f}µs / {med(TC['used_us']):.1f}µs", 15.5, BAD, "bold"), t(x + 28, y + 232, f"{TC['of']:,}번 중 {sum(TC['hit']):,}번 맞힘", 15.5, BAD, "bold")]
    return b + [t(x + 16, y + 278, "무작위 시험: " + test, 15.5, OK if i == 0 else BAD, "bold")]


save("gaps", "증명은 통과, 비밀은 샘", ("세 코드 모두 같은 증명 도구를 통과했다. B는 기본 옵션에서만", "세 코드 모두 검증 통과(B는 기본 옵션만)"),
     f"증명을 통과했는데 비밀이 새는 세 경우. A 명세에 없다: 페이지가 지워져 있다는 약속을 명세에서 빼니 VM B가 비밀을 전부 읽었다. 무작위 시험은 잡는다. B 믿은 것이 틀렸다: 16칸을 지운다고 믿은 명령이 8칸만 지워 VM B가 절반을 읽었다. 무작위 시험은 페이지가 8칸 이하라 놓쳤다. B는 기본 옵션에서만 통과한다. C 모형에 없다: 쓴 적 없는 페이지의 지우기를 건너뛰니 정리 시간이 {med(TC['clean_us']):.1f}과 {med(TC['used_us']):.1f}마이크로초로 갈려 비밀 1비트를 {sum(TC['hit']):,}/{TC['of']:,}번 맞혔다. 무작위 시험은 잡지 못했다.",
     (406, [z for i in range(3) for z in case(28 + i * 307, 86, 290, i)]), (1000, [z for i in range(3) for z in case(8, 70 + i * 310, 344, i)]))


# ---- 5. 시간으로 새는 비밀
def bars(x, y, w, tm, title, note, c, good):
    rate = f"{tm['rate'] * 100:.1f}%" if good else f"{sum(tm['hit']):,}/{tm['of']:,}"
    a, u = med(tm["clean_us"]), med(tm["used_us"])
    top = max(med(TC["used_us"]), med(TB["used_us"]))
    full = w - 32 - 158
    b = [box(x, y, w, 226, PANEL), t(x + 16, y + 32, title, 17.5, c, "bold")]
    for i, (n, v) in enumerate((("비밀 0: 안 씀", a), ("비밀 1: 씀", u))):
        yy = y + 52 + i * 44
        b += [t(x + 16, yy + 22, n, 15.5), box(x + 118, yy + 4, max(3, full * v / top), 26, c, rx=4), t(x + 118 + max(3, full * v / top) + 8, yy + 23, f"{v:.1f}µs", 15.5, c, "bold")]
    return b + [box(x + 16, y + 146, w - 32, 64, OKB if good else BADB, c, 8, 1.8), t(x + 30, y + 185, note, 15.5), t(x + w - 30, y + 187, rate, 21, c, "bold", "end")]


save("timing", "정리에 걸린 시간만 본 관찰자", ("256페이지를 정리하는 시간. 막대는 시드별 중앙값의 가운데 값", "256페이지를 정리하는 시간"),
     f"쓴 적 없는 페이지를 건너뛰는 코드는 비밀이 0일 때 {med(TC['clean_us']):.1f}마이크로초, 1일 때 {med(TC['used_us']):.1f}마이크로초가 걸려, 시간만 보고 {TC['of']:,}번 중 {sum(TC['hit']):,}번 맞혔다. 늘 지우는 코드는 {med(TB['clean_us']):.1f}와 {med(TB['used_us']):.1f}마이크로초로 거의 같아 {TB['rate'] * 100:.1f}%였다. 무작위로 답하면 50%다.",
     (332, bars(28, 86, 440, TC, "쓴 적 없으면 건너뛰는 코드", "비밀을 맞힌 횟수", BAD, False) + bars(492, 86, 440, TB, "늘 지우는 코드", "맞힌 비율(무작위면 50%)", OK, True)),
     (540, bars(8, 70, 344, TC, "쓴 적 없으면 건너뛰는 코드", "비밀을 맞힌 횟수", BAD, False) + bars(8, 306, 344, TB, "늘 지우는 코드", "맞힌 비율(무작위면 50%)", OK, True)))

# ---- 6. 엔진의 증명 범위
LAY = [("증명한 것", OK, OKB, ["VM 만들기와 설정, vCPU와 메모리 관리(백서), VM 전원 관리와 보조 하이퍼콜(ITP 초록)", "기밀성과 무결성, 명세대로 동작, 실행 오류 없음, 메모리 안전"], ["VM 만들기, vCPU, 메모리, 전원 관리와", "보조 하이퍼콜의 기밀성과 무결성,", "명세대로 동작, 실행 오류 없음, 메모리 안전"]),
       ("믿는 것", MID, MIDB, ["Rust 컴파일러, CPU, 부트로더와 펌웨어, 증명 도구", "손으로 옮긴 모형과 단순화한 페이지 테이블이 실제와 같다는 것(시험으로 보완)"], ["Rust 컴파일러, CPU, 부트로더, 펌웨어,", "증명 도구, 손으로 옮긴 모형과 단순화한", "페이지 테이블이 실제와 같음"]),
       ("아직 증명하지 않은 것", MID, MIDB, ["장치(I/O) 관리, 가상 인터럽트, 실행 중 업데이트와 이동(live migration)", "메모리 접근 오류 같은 중단 처리의 일부"], ["장치(I/O) 관리, 가상 인터럽트,", "실행 중 업데이트와 이동,", "중단(접근 오류 등) 처리의 일부"]),
       ("모형에 없는 것", BAD, BADB, ["캐시, 분기 예측, 추측 실행으로 새는 통로(설계로 막는다)", "여러 CPU의 동시 실행(잠금 규칙으로 보완, 잠금 장치만 따로 증명)"], ["캐시, 분기 예측, 추측 실행의 통로", "(설계로 막음), 여러 CPU의 동시 실행", "(잠금 장치만 따로 증명)"])]


def layers(x, y, w, narrow):
    b = []
    for i, (n, c, cb, wide, thin) in enumerate(LAY):
        if narrow:
            yy = y + i * 128
            b += [box(x, yy, w, 118, cb, c), t(x + 14, yy + 29, n, 17, c, "bold")] + [t(x + 14, yy + 55 + 23 * k, s, 15.5) for k, s in enumerate(thin)]
        else:
            yy = y + i * 86
            b += [box(x, yy, w, 76, cb, c), t(x + 18, yy + 45, n, 18, c, "bold")] + [t(x + 230, yy + 32 + 27 * k, s, 16) for k, s in enumerate(wide)]
    return b


save("scope", "Nitro Isolation Engine에서 증명한 범위", ("AWS 백서(2026년 6월)와 ITP 2026 초록을 정리한 것. 직접 시험하지 않았다", "AWS 백서와 ITP 2026 초록 정리"),
     "AWS 문서를 정리한 그림. 증명한 것: 백서의 VM 만들기와 설정, vCPU 관리, 메모리 관리와 ITP 초록이 더 적은 VM 전원 관리와 여러 보조(유틸리티) 하이퍼콜. 성질은 기밀성과 무결성, 명세대로 동작, 실행 오류 없음, 메모리 안전. 믿는 것: Rust 컴파일러, CPU, 부트로더와 펌웨어, 증명 도구, 손으로 옮긴 모형과 단순화한 페이지 테이블이 실제와 같다는 것(시험으로 보완). 아직 증명하지 않은 것: 장치(I/O) 관리, 가상 인터럽트, 실행 중 업데이트와 이동, 중단 처리의 일부. 모형에 없는 것: 캐시, 분기 예측, 추측 실행의 통로(설계로 막는다), 여러 CPU의 동시 실행(잠금 규칙으로 보완하고 잠금 장치만 따로 증명).",
     (442, layers(28, 86, 904, False)), (590, layers(8, 70, 344, True)), "엔진에서 증명한 범위")

if __name__ == "__main__":
    print(json.dumps(ALT, ensure_ascii=False, indent=1))
