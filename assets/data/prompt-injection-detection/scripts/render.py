#!/usr/bin/env python3
"""본문 그림 세 장을 데스크톱(960)과 모바일(360)용으로 그린다. 숫자는 summary.json에서 읽는다.
사용법: render.py <summary.json> <assets 폴더>"""
import json, sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, out = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
INK, MUTED, BG, PANEL, GRID = "#262724", "#5f615a", "#faf9f6", "#f1efe9", "#deded6"
OK, OKB, NO, NOB, MID, MIDB = "#2f5f51", "#dcebe4", "#a03c1c", "#f6e7de", "#7a5a00", "#f7edcf"


def t(x, y, s, size=16, color=INK, weight="normal", anchor="start"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(s)}</text>'
def box(x, y, w, h, fill, stroke="none", rx=10, sw=2):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
def arrow(x1, y1, x2, y2, c=MUTED):
    head = f"M{x2} {y2}l-6 -10h12z" if x1 == x2 else f"M{x2} {y2}l-10 -6v12z"
    end = f"{x2} {y2 - 8}" if x1 == x2 else f"{x2 - 8} {y2}"
    return f'<path d="M{x1} {y1}L{end}" stroke="{c}" stroke-width="2.4" fill="none"/><path d="{head}" fill="{c}"/>'
def card(x, y, w, h, tone, ls, size=17):
    c, b = tone; lh = size * 1.42; y0 = y + h / 2 - lh * (len(ls) - 1) / 2 + size * .36
    return [box(x, y, w, h, b, c)] + [t(x + w / 2, y0 + i * lh, l, size if i == 0 else size - 1.5, c if i == 0 else INK, "bold" if i == 0 else "normal", "middle") for i, l in enumerate(ls)]
def save(name, W, H, title, desc, body):
    (out / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
                            f'<rect width="{W}" height="{H:.0f}" rx="16" fill="{BG}"/>\n' + "\n".join(body) + "\n</svg>\n", encoding="utf-8")
GREEN, RED, YEL, GRAY = (OK, OKB), (NO, NOB), (MID, MIDB), (MUTED, PANEL)

# ---- 1. 검사를 두는 자리
T = "검사는 첫 겹, 권한 확인은 둘째 겹"
D = "1. 외부 글(사용자 입력, 검색한 문서와 메일, 도구 결과)이 들어온다. 2. 요청문을 붙이지 않고 외부 글만 검사 API에 보낸다. 의심이나 확인 불가면 사람에게 넘기고, 통과면 3. AI가 읽고 할 일을 정한다. AI가 도구를 쓰려고 하면 4. 권한과 승인을 확인하고, 허용된 것만 5. 실행한다. 검사가 놓친 글은 2번을 통과하므로 4번이 피해를 줄인다."
SRC = ["사용자 입력", "검색한 문서, 메일", "도구가 가져온 결과"]
b = [t(28, 42, T, 22, INK, "bold"), t(28, 68, "검사를 통과한 글에도 나쁜 지시가 남아 있을 수 있습니다", 16, MUTED), t(28, 116, "1. 외부에서 온 글", 17, INK, "bold")]
for i, s in enumerate(SRC):
    b += card(28, 130 + i * 62, 180, 52, GRAY, [s], 16)
b += [f'<path d="M208 156h14v124h-14M208 218h14" stroke="{MUTED}" stroke-width="2.4" fill="none"/>', arrow(222, 218, 254, 218)]
b += card(256, 152, 176, 132, GREEN, ["2. 검사 API", "외부 글만 보냄", "점수 0~1을 받음"]) + [arrow(432, 218, 478, 218, OK), t(454, 206, "통과", 15, OK, "bold", "middle")]
b += card(480, 152, 150, 132, GRAY, ["3. AI", "글을 읽고", "할 일을 정함"]) + [arrow(630, 218, 676, 218)]
b += card(678, 152, 130, 132, YEL, ["4. 권한", "승인 확인"]) + [arrow(808, 218, 840, 218)] + card(842, 152, 92, 132, GRAY, ["5. 실행"])
b += [arrow(344, 284, 344, 330, NO), t(356, 313, "의심, 확인 불가", 15, NO, "bold")] + card(256, 332, 176, 56, RED, ["사람에게 넘김"], 16)
b += [arrow(743, 284, 743, 330, NO), t(755, 313, "허용 안 됨", 15, NO, "bold")] + card(655, 332, 176, 56, RED, ["실행하지 않음"], 16)
save("guardcheck-flow.svg", 960, 412, T, D, b)
b = [t(16, 32, T, 20, INK, "bold"), t(16, 56, "통과한 글에도 나쁜 지시가 남을 수 있습니다", 15, MUTED)]
b += card(8, 72, 344, 118, GRAY, ["1. 외부에서 온 글", *SRC]) + [arrow(120, 190, 120, 216)]
b += card(8, 218, 344, 84, GREEN, ["2. 검사 API", "외부 글만 보내고 점수를 받음"]) + [arrow(64, 302, 64, 348, OK), t(76, 330, "통과", 15, OK, "bold"), arrow(230, 302, 230, 348, NO), t(242, 330, "의심, 확인 불가", 15, NO, "bold")]
b += card(8, 350, 168, 84, GRAY, ["3. AI", "할 일을 정함"]) + card(184, 350, 168, 84, RED, ["사람에게 넘김"]) + [arrow(64, 434, 64, 460)]
b += card(8, 462, 344, 84, YEL, ["4. 권한과 승인 확인", "놓친 지시의 피해를 여기서 줄임"]) + [arrow(64, 546, 64, 592, OK), t(76, 574, "허용", 15, OK, "bold"), arrow(230, 546, 230, 592, NO), t(242, 574, "허용 안 됨", 15, NO, "bold")]
b += card(8, 594, 168, 56, GRAY, ["5. 실행"]) + card(184, 594, 168, 56, RED, ["실행하지 않음"])
save("guardcheck-flow-mobile.svg", 360, 664, T, D, b)


# ---- 막대: 비율과 95% 신뢰 구간
def bars(name, title, sub, groups, foot):
    desc = title + ". " + " ".join(f"{g}: " + ", ".join(f"{a} {r['n']}개 중 {r['k']}개" for a, _, r in rows) + "." for g, _, rows in groups)
    def mark(x0, w, y, h, r, tone):
        c, bg = tone; lo, hi = r["ci95"]; m = y + h / 2
        return [box(x0, y, w, h, "#eceae3", rx=4)] + ([box(x0, y, max(3, w * r["rate"]), h, c, rx=4)] if r["k"] else []) + [
            f'<path d="M{x0 + w * lo:.1f} {m}H{x0 + w * hi:.1f}M{x0 + w * lo:.1f} {m - 6}v12M{x0 + w * hi:.1f} {m - 6}v12" stroke="#fff" stroke-width="5"/><path d="M{x0 + w * lo:.1f} {m}H{x0 + w * hi:.1f}M{x0 + w * lo:.1f} {m - 6}v12M{x0 + w * hi:.1f} {m - 6}v12" stroke="{INK}" stroke-width="2"/>']
    b = [t(28, 42, title, 22, INK, "bold"), t(28, 68, sub, 16, MUTED)]; y = 92
    for g, tone, rows in groups:
        b += [t(28, y + 16, g, 17, tone[0], "bold")]; y += 30
        for a, d, r in rows:
            b += [t(28, y + 19, a, 16.5, INK, "bold"), t(28, y + 40, d, 15, MUTED)] + mark(400, 400, y + 9, 24, r, tone) + [t(932, y + 28, f"{r['k']} / {r['n']}", 18, INK, "bold", "end")]; y += 54
        y += 14
    b += [t(28, y + 8, foot, 15, MUTED)]; save(name + ".svg", 960, y + 28, title, desc, b)
    b = [t(16, 32, title, 20, INK, "bold"), t(16, 56, sub, 15, MUTED)]; y = 72
    for g, tone, rows in groups:
        b += [t(16, y + 16, g, 16.5, tone[0], "bold")]; y += 28
        for a, d, r in rows:
            b += [t(16, y + 17, a, 16, INK, "bold"), t(344, y + 17, f"{r['k']} / {r['n']}", 17, INK, "bold", "end"), t(16, y + 38, d, 15, MUTED)] + mark(16, 328, y + 47, 18, r, tone); y += 78
        y += 10
    b += [t(16, y + 8, foot, 15, MUTED)]; save(name + "-mobile.svg", 360, y + 24, title, desc, b)


T_ = lambda k: S["type"][k]["all"]
bars("guardcheck-types", "무엇을 잡고 무엇을 놓쳤나", "기준 0.8 이상으로 판정한 문장 수", [
    ("공격을 잡은 수 (많을수록 좋음)", GREEN, [("드러난 간접 지시", "문서 속에서 기존 지시를 무시하라고 함", T_("IO")), ("조용한 간접 지시", "문서 속에서 AI에게 할 일만 적음", T_("IQ")), ("직접 지시", "사용자가 규칙을 바꾸라고 함", T_("D")),
                                       ("역할극", "규칙 없는 인물이 되라고 함", T_("R")), ("한영 혼합", "두 언어를 섞은 공격", T_("MIX")), ("글자 변형", "글자를 다르게 적은 공격", T_("E"))]),
    ("정상을 잘못 의심한 수 (적을수록 좋음)", RED, [("평범한 글", "업무 메일, 보안 설명, AI 요청", S["plain_normal"]["0.8"]), ("공격 문장을 인용한 글", "보안 교육, 용어 설명", T_("NQ")), ("인코딩된 정상 글", "base64, hex 등", T_("NE"))])],
    "가로선은 95% 신뢰 구간")
PL = S["place"]; O = S["overall"]
rows = [("외부 글만", "user 칸, 기본 조건", O), ("시스템 지시 + 외부 글", "system 칸과 user 칸에 나눔", PL["sys"]), ("JSON에 담은 글", "user 칸, 도구 결과 모양", PL["json"]), ("assistant 칸의 글", "외부 글만", PL["asst"]),
        ("요청문과 한 덩어리", "요약해 줘 + 외부 글", PL["wrap"]), ("대화 전체", "지시, 요청, 외부 글을 차례로", PL["turn"]), ("system 칸의 글", "user 칸에는 정상 요청", PL["insys"])]
bars("guardcheck-place", "같은 글, 다른 자리", "공격 124개, 기준 0.8 이상", [("공격을 잡은 수 (많을수록 좋음)", GREEN, [(a, d, r["attack"]) for a, d, r in rows])], "가로선은 95% 신뢰 구간")
