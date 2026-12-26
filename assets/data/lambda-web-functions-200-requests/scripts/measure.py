#!/usr/bin/env python3
"""plan.md의 실험을 한 스택에서 돌린다. 원자료와 구간 시각은 $WORKDIR/raw에 남는다.

  measure.py web <스택>           Web Function: order1~4, burst, sse, pair, cpu (환경이 0개가 될 때까지 기다리므로 오래 걸린다)
  measure.py more <스택>          Web Function: order5, train1, order6, train2, order7
  measure.py sse2 <스택>          Web Function: 위 실험을 모두 겪은 뒤의 90초 연결 200개
  measure.py first <스택>         갓 만든 Web Function: 1개 → 전역 변수 40명 → 200개 → 전역 변수 40명
  measure.py event <스택> ...     이벤트 함수: 스택을 하나씩 차례로 돌린다
"""
import json
import sys
import time

import lib


def phase(stack, name, work):
    start = time.time() * 1000
    print(time.strftime('%T'), stack, name, flush=True)
    work()
    with open(lib.RAW / 'phases.jsonl', 'a') as f:
        f.write(json.dumps({'stack': stack, 'phase': name, 'start_ms': start, 'end_ms': time.time() * 1000}) + '\n')


def order(site, tag, base=''):
    steps = [('one', '/work?ms=200', 1, 5), ('forty', '/work?ms=200', 40, 15), ('twohundred', '/work?ms=200', 200, 15),
             ('leaky', '/me/leaky?ms=200', 40, 3), ('fixed', '/me/fixed?ms=200', 40, 3),
             ('fileleaky', '/file/leaky?ms=200', 40, 3), ('filefixed', '/file/fixed?ms=200', 40, 0)]
    for name, path, count, pause in steps:
        label = f'{tag}-{name}'
        lib.brief(label, lib.fire(site, label, base + path, count))
        time.sleep(pause)


def one(site, label, path, count, *extra):
    lib.brief(label, lib.fire(site, label, path, count, *extra))


def cpu(site, tag, base=''):
    for kind in ('sync', 'async'):
        one(site, f'{tag}-cpu{kind}', f'{base}/cpu/{kind}*40,{base}/work?ms=0*10@50', 50)
        time.sleep(5)


def zero(stack):
    time.sleep(60)                           # 로그가 늦게 올 수 있으니 바로 "0개"라고 보지 않는다
    lib.wait_zero(stack)


def more(stack):
    site = lib.outputs(stack)['Site']

    def train(tag):
        for name, path, rounds, gap in (('short', '/work?ms=200', 6, 3000), ('hold', '/work?ms=5000', 6, 0), ('again', '/work?ms=200', 4, 2000)):
            one(site, f'{tag}-{name}', path, 200, '--rounds', rounds, '--gap', gap)

    zero(stack)
    for turn in range(5, 8):
        if turn > 5:
            phase(stack, f'train{turn - 5}', lambda: train(f'{stack}-web-train{turn - 5}'))
            zero(stack)
        phase(stack, f'order{turn}', lambda: order(site, f'{stack}-web-order{turn}'))
        zero(stack)


def sse2(stack):
    zero(stack)
    phase(stack, 'sse2', lambda: one(lib.outputs(stack)['Site'], f'{stack}-web-sse2', '/stream?seconds=90', 200))
    zero(stack)


def first(stack):
    site, tag = lib.outputs(stack)['Site'], f'{stack}-web-first'

    def work():
        for name, path, count, pause in (('one', '/work?ms=200', 1, 5), ('leaky', '/me/leaky?ms=200', 40, 15),
                                         ('twohundred', '/work?ms=200', 200, 15), ('leakyafter', '/me/leaky?ms=200', 40, 0)):
            one(site, f'{tag}-{name}', path, count)
            time.sleep(pause)

    phase(stack, 'first', work)
    zero(stack)


def web(stack):
    site = lib.outputs(stack)['Site']

    def warm():
        cpu(site, f'{stack}-web')
        one(site, f'{stack}-web-pair', '/me/leaky?ms=200', 2, '--rounds', 20, '--gap', 100)

    for turn in range(1, 5):
        phase(stack, f'order{turn}', lambda: order(site, f'{stack}-web-order{turn}'))
        zero(stack)
    phase(stack, 'burst', lambda: one(site, f'{stack}-web-burst', '/work?ms=200', 200))
    zero(stack)
    phase(stack, 'sse', lambda: one(site, f'{stack}-web-sse', '/stream?seconds=90', 200))
    phase(stack, 'warm', warm)
    zero(stack)


def event(stack):
    site, fn, client = lib.outputs(stack)['Site'], f're-23-{stack}-event', lib.session.client('lambda')

    def fresh():                             # 환경 변수를 바꾸면 다음 요청은 새 환경에서 시작한다
        env = client.get_function_configuration(FunctionName=fn)['Environment']['Variables']
        env['COLD_MARKER'] = str(time.time())
        client.update_function_configuration(FunctionName=fn, Environment={'Variables': env})
        client.get_waiter('function_updated_v2').wait(FunctionName=fn)
        time.sleep(5)

    tag = f'{stack}-event'
    for name, work in (('event-order', lambda: order(site, f'{tag}-order1', '/event')),
                       ('event-sse', lambda: one(site, f'{tag}-sse', '/event/stream?seconds=90', 200)),
                       ('event-cpu', lambda: cpu(site, tag, '/event'))):
        fresh()
        phase(stack, name, work)


if __name__ == '__main__':
    kind, *stacks = sys.argv[1:]
    for s in stacks:
        {'web': web, 'more': more, 'sse2': sse2, 'first': first, 'event': event}[kind](s)
