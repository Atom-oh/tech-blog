#!/usr/bin/env python3
"""본문 그림 다섯 장을 데스크톱(960)과 모바일(360)용으로 그린다. 숫자는 summary.json에서 읽는다.
사용법: render.py <summary.json> <assets 폴더>"""
import json
import sys
from pathlib import Path
from xml.sax.saxutils import escape as e

S, OUT = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')), Path(sys.argv[2])
FONT = "Pretendard, 'Apple SD Gothic Neo', 'Noto Sans KR', 'Noto Sans CJK KR', 'Malgun Gothic', sans-serif"
SOFT = '#40423c'     # 색 있는 칸 위의 작은 글자. 다크 모드에서 그림이 어두워져도 읽히게 MUTED보다 진하다
INK, MUTED, BG, PANEL, WHITE = '#262724', '#5f615a', '#faf9f6', '#f1efe9', '#ffffff'
GREEN, RED, YEL, GRAY = ('#2f5f51', '#dcebe4'), ('#a03c1c', '#f6e7de'), ('#7a5a00', '#f7edcf'), (MUTED, PANEL)


def t(x, y, s, size=16, color=INK, weight='normal', anchor='start'):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{e(str(s))}</text>'


def box(x, y, w, h, fill, stroke='none', rx=10, sw=2):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'


def arrow(x1, y1, x2, y2, c=MUTED):
    if x1 == x2:
        s = 1 if y2 > y1 else -1
        return f'<path d="M{x1} {y1}V{y2 - 8 * s}" stroke="{c}" stroke-width="2.4"/><path d="M{x2} {y2}l-6 {-10 * s}h12z" fill="{c}"/>'
    return f'<path d="M{x1} {y1}H{x2 - 8}" stroke="{c}" stroke-width="2.4"/><path d="M{x2} {y2}l-10 -6v12z" fill="{c}"/>'


def card(x, y, w, h, tone, lines, size=16):
    c, b = tone
    lh = size * 1.42
    y0 = y + h / 2 - lh * (len(lines) - 1) / 2 + size * .36
    return [box(x, y, w, h, b, c)] + [t(x + w / 2, y0 + i * lh, s, size if i == 0 else size - 1.5, c if i == 0 else INK, 'bold' if i == 0 else 'normal', 'middle') for i, s in enumerate(lines)]


def save(name, w, h, title, desc, body):
    (OUT / name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h:.0f}" font-family="{FONT}"><title>{e(title)}</title><desc>{e(desc)}</desc>'
                            f'<rect width="{w}" height="{h:.0f}" rx="16" fill="{BG}"/>\n' + '\n'.join(body) + '\n</svg>\n', encoding='utf-8')


def head(title, sub, mobile, c=MUTED):
    return [t(16, 32, title, 19, INK, 'bold'), t(16, 56, sub, 14.5, c)] if mobile else [t(28, 42, title, 22, INK, 'bold'), t(28, 68, sub, 16, c)]


def between(d, digits=0, scale=1):
    lo, hi = (f'{d[k] * scale:,.{digits}f}' for k in ('min', 'max'))
    return lo if lo == hi else f'{lo}~{hi}'


# ---- 1. 식당 비유
def cook(x, y, c):
    return [f'<circle cx="{x}" cy="{y}" r="11" fill="{WHITE}" stroke="{c}" stroke-width="2.4"/>', f'<path d="M{x - 11} {y - 9}q-3 -15 11 -14q14 -1 11 14z" fill="{WHITE}" stroke="{c}" stroke-width="2.4"/>',
            f'<path d="M{x - 15} {y + 34}q0 -21 15 -21t15 21z" fill="{c}"/>']


def pot(x, y, c):
    return [f'<path d="M{x - 13} {y}h26v10q0 6 -6 6h-14q-6 0 -6 -6z" fill="{c}"/><path d="M{x - 17} {y + 4}h4M{x + 13} {y + 4}h4M{x - 14} {y - 4}h28" stroke="{c}" stroke-width="3"/>']


def kitchen(x, y, w, tone, title, note, solo):
    c, b = tone
    out = [box(x, y, w, 196, b, c), t(x + w / 2, y + 30, title, 17, c, 'bold', 'middle')]
    step = w / 7
    for i in range(6):
        px = x + step * (i + 1)
        out += pot(px, y + 122, c)
        if solo:
            out += cook(px, y + 74, c)
    if not solo:
        out += cook(x + w / 2, y + 66, c)
        out += [f'<path d="M{x + step} {y + 112}H{x + step * 6}" stroke="{c}" stroke-width="2" stroke-dasharray="4 5"/>']
    return out + [t(x + w / 2, y + 164, note[0], 15.5, INK, 'bold', 'middle'), t(x + w / 2, y + 185, note[1], 14.5, MUTED, 'normal', 'middle')]


T = '손님 6명, 요리사는 몇 명?'
D = '왼쪽은 이벤트 함수다. 손님마다 요리사 한 명이 붙어 냄비 6개에 요리사 6명이 있고, 물이 끓기를 기다리는 동안에도 다른 냄비를 보지 않는다. 오른쪽은 Web Function이다. 요리사 한 명이 냄비 6개를 함께 보며, 한 냄비가 끓기를 기다리는 동안 다른 냄비를 살핀다.'
A = ('이벤트 함수', ('냄비 6개에 요리사 6명', '끓는 동안 서서 기다린다'))
B = ('Web Function', ('냄비 6개에 요리사 1명', '끓는 동안 다른 냄비를 본다'))
SUB = '손님 = 요청, 요리사 = 실행 환경'
save('webfn-kitchen.svg', 960, 300, T, D, head(T, SUB, False) + kitchen(28, 88, 440, RED, *A, True) + kitchen(492, 88, 440, GREEN, *B, False))
save('webfn-kitchen-mobile.svg', 360, 490, T, D, head(T, SUB, True) + kitchen(8, 72, 344, RED, *A, True) + kitchen(8, 280, 344, GREEN, *B, False))


# ---- 2. 200개를 받은 환경 수
def grid(x, y, w, n, c, cell):
    per = int(w // cell)
    return [''.join(f'<rect x="{x + i % per * cell:.1f}" y="{y + i // per * cell:.1f}" width="{cell - 3}" height="{cell - 3}" rx="2" fill="{c}"/>' for i in range(int(n)))], (int(n) - 1) // per + 1


def burst():
    st = S['steps']
    ro = [('이벤트 함수', '한 번에 요청 하나씩', st['event-order1-twohundred'], RED[0], {'min': 1, 'max': 1}),
          ('Web Function, 처음', '갓 만들어 첫 부하를 받을 때', st['web-order1-twohundred'], YEL[0], S['phases']['order1']['peak_concurrent']),
          ('Web Function, 부하를 겪은 뒤', '분 단위로 이어진 부하 다음', st['web-order7-twohundred'], GREEN[0], S['phases']['order7']['peak_concurrent'])]
    title, sub = '동시 요청 200개를 받은 환경', '네모 하나 = 실행 환경 하나(가운데값만큼 그림)'
    desc = title + '. ' + ' '.join(f'{a}: 가운데값 {d["environments"]["median"]:.0f}개(스택별 {between(d["environments"])}), 한 환경이 동시에 받은 요청 최대 {between(k)}개.' for a, _, d, _, k in ro)
    for mobile in (False, True):
        b, y = head(title, sub, mobile), 72 if mobile else 92
        for a, n, d, c, k in ro:
            v = d['environments']
            if mobile:
                b += [t(16, y + 18, a, 16, c, 'bold'), t(344, y + 18, f'{between(v)}개', 18, INK, 'bold', 'end'), t(16, y + 39, f'{n} · 동시에 최대 {between(k)}개', 13.5, MUTED)]
                g, lines = grid(16, y + 50, 330, v['median'], c, 11)
                b += g
                y += 50 + lines * 11 + 20
            else:
                b += [t(28, y + 20, a, 17, c, 'bold'), t(28, y + 43, n, 15, MUTED), t(28, y + 65, f'한 환경이 동시에 최대 {between(k)}개', 15, MUTED), t(932, y + 28, f'{between(v)}개', 21, INK, 'bold', 'end')]
                g, lines = grid(330, y + 4, 480, v['median'], c, 12)
                b += g
                y += max(84, lines * 12 + 24)
        save(f'webfn-burst{"-mobile" * mobile}.svg', 360 if mobile else 960, y + 4, title, desc, b)


# ---- 3. 전역 변수가 섞이는 순서
def leak():
    title = '전역 변수 하나를 두 요청이 함께 쓰면'
    sub = '같은 실행 환경에서 0.2초 사이에 일어나는 일'
    steps = [('1', '제인의 요청', 'currentUser = 제인', '제인', GREEN), ('2', '제인은 DB를 기다림', '(그동안 다음 요청을 받음)', '제인', GRAY),
             ('3', '카를로스의 요청', 'currentUser = 카를로스', '카를로스', YEL), ('4', '제인에게 답함', 'currentUser를 읽어 보냄', '카를로스', RED)]
    desc = '1. 제인의 요청이 전역 변수 currentUser에 제인을 적는다. 2. 제인의 요청이 DB를 기다리는 동안 같은 환경이 다음 요청을 받는다. 3. 카를로스의 요청이 같은 변수에 카를로스를 덮어쓴다. 4. 기다림이 끝난 제인의 요청이 변수를 읽어 카를로스의 정보를 제인에게 보낸다. 고치려면 값을 요청 안의 변수에 둔다.'
    b = head(title, sub, False)
    for i, (n, a, c, v, tone) in enumerate(steps):
        x = 28 + i * 232
        b += card(x, 92, 208, 92, tone, [f'{n}. {a}', c], 16.5) + [arrow(x + 104, 184, x + 104, 216, tone[0])]
        b += [box(x, 218, 208, 58, WHITE, tone[0], sw=3 if n == '4' else 1.6), t(x + 104, 243, '전역 변수에 든 값', 14, MUTED, 'normal', 'middle'), t(x + 104, 265, v, 17, tone[0], 'bold', 'middle')]
        if i < 3:
            b += [arrow(x + 210, 138, x + 231, 138)]
    b += [box(28, 296, 904, 48, GREEN[1], GREEN[0]), t(480, 326, '고치기: 값을 요청 안의 변수(const user)에 두면 요청마다 따로 생겨 덮어쓰지 않는다', 17, GREEN[0], 'bold', 'middle')]
    save('webfn-leak.svg', 960, 364, title, desc, b)
    b, y = head(title, sub, True), 72
    for n, a, c, v, tone in steps:
        b += [box(8, y, 344, 78, tone[1], tone[0]), t(20, y + 31, f'{n}. {a}', 16, tone[0], 'bold'), t(20, y + 56, c, 14.5), box(236, y + 10, 106, 58, WHITE, tone[0], sw=1.6),
              t(289, y + 33, '전역 변수', 13.5, MUTED, 'normal', 'middle'), t(289, y + 55, v, 16, tone[0], 'bold', 'middle')]
        y += 78
        if n != '4':
            b += [arrow(60, y, 60, y + 20)]
            y += 22
    y += 14
    b += [box(8, y, 344, 66, GREEN[1], GREEN[0]), t(180, y + 28, '고치기: 요청 안의 변수(const user)에', 15.5, GREEN[0], 'bold', 'middle'), t(180, y + 51, '두면 요청마다 따로 생긴다', 15.5, GREEN[0], 'bold', 'middle')]
    save('webfn-leak-mobile.svg', 360, y + 80, title, desc, b)


# ---- 4. 요금
def cost():
    web, ev = S['phases'], S['event_phases']
    title, sub = '같은 일을 시켰을 때의 함수 요금', '공개 단가로 계산한 추정(미국 센트), 다섯 번의 가운데값'
    groups = [('짧은 요청 몰림, 한 번', '0.2초 요청 401개를 1분 안에', ev['event-order'], web['order1'], web['order7']),
              ('긴 연결 200개', '90초 동안 열어 둠', ev['event-sse'], web['sse'], web['sse2'])]
    desc, data = title + '. ', []
    for g, note, a, w, w2 in groups:
        ro = [('이벤트 함수', a['usd_total']['median'], RED[0]), ('Web Function, 처음', w['usd_total']['median'], YEL[0]), ('Web Function, 겪은 뒤', w2['usd_total']['median'], GREEN[0])]
        data.append((g, note, ro))
        desc += f'{g}({note}): ' + ', '.join(f'{n} {v * 100:.2f}센트' for n, v, _ in ro) + '. '
    for mobile in (False, True):
        b, y = head(title, '공개 단가로 계산한 추정(미국 센트), 가운데값' if mobile else sub, mobile), 72 if mobile else 92
        for g, note, ro in data:
            top = max(v for _, v, _ in ro)
            b += [t(16 if mobile else 28, y + 20, g, 17, INK, 'bold'), t(344 if mobile else 932, y + 20, note, 13.5 if mobile else 15, MUTED, 'normal', 'end')]
            y += 34
            for n, v, c in ro:
                if mobile:
                    b += [t(16, y + 15, n, 14.5), t(344, y + 15, f'{v * 100:.2f}센트', 16, INK, 'bold', 'end'), box(16, y + 23, max(3, 328 * v / top), 14, c, rx=3)]
                    y += 48
                else:
                    b += [t(28, y + 19, n, 16), box(230, y + 3, max(3, 580 * v / top), 22, c, rx=3), t(932, y + 20, f'{v * 100:.2f}센트', 18, INK, 'bold', 'end')]
                    y += 36
            y += 16
        save(f'webfn-cost{"-mobile" * mobile}.svg', 360 if mobile else 960, y + 2, title, desc, b)


# ---- 5. 10% 배포와 되돌리기
def canary():
    title, sub = '10% 배포와 되돌리기에 걸린 시간', '초당 10개 요청을 보내며 답한 버전을 기록 (스택 5개의 최소~최대)'
    def sec(step, key):
        v = [c[step][key] / 1000 for c in S['canary'] if c[step][key] is not None]
        return f'{min(v):.1f}~{max(v):.1f}초'
    share = [c['ten']['new_share_after_15s'] * 100 for c in S['canary']]
    ro = [('v2를 10%로', YEL, sec('ten', 'first_new_ms'), '뒤 첫 v2 응답', f'15초 뒤부터 v2가 {min(share):.0f}~{max(share):.0f}%'),
          ('v2를 100%로', GREEN, sec('full', 'last_old_ms'), '뒤 마지막 v1 응답', '그 뒤로는 모두 v2'),
          ('v1로 되돌리기', RED, sec('back', 'last_old_ms'), '뒤 마지막 v2 응답', '그 뒤로는 모두 v1')]
    desc = title + '. ' + ' '.join(f'{a}: 명령 {v} {n}. {x}.' for a, _, v, n, x in ro)
    b = head(title, sub, False, SOFT)
    for i, (a, tone, v, n, x) in enumerate(ro):
        q = 28 + i * 310
        b += [box(q, 92, 284, 152, tone[1], tone[0]), t(q + 142, 122, f'{i + 1}. {a}', 17, tone[0], 'bold', 'middle'), t(q + 142, 164, v, 26, INK, 'bold', 'middle'), t(q + 142, 192, n, 15.5, INK, 'normal', 'middle'), t(q + 142, 224, x, 15, SOFT, 'normal', 'middle')]
        if i < 2:
            b += [arrow(q + 286, 168, q + 309, 168)]
    save('webfn-canary.svg', 960, 264, title, desc, b)
    b, y = head(title, '초당 10개 요청, 스택 5개의 최소~최대', True, SOFT), 72
    for i, (a, tone, v, n, x) in enumerate(ro):
        b += [box(8, y, 344, 112, tone[1], tone[0]), t(22, y + 29, f'{i + 1}. {a}', 16.5, tone[0], 'bold'), t(22, y + 64, v, 23, INK, 'bold'), t(338, y + 63, n, 15, INK, 'normal', 'end'), t(22, y + 94, x, 14.5, SOFT)]
        y += 112
        if i < 2:
            b += [arrow(60, y, 60, y + 20)]
            y += 22
    save('webfn-canary-mobile.svg', 360, y + 14, title, desc, b)


burst()
leak()
cost()
canary()
