#!/usr/bin/env python3
"""measured의 CSV만 읽어 measured/summary.json을 만든다. AWS 자격 증명 없이 다시 계산할 수 있다."""
import collections
import csv
import gzip
import json
import math
import pathlib
import statistics

DATA = pathlib.Path(__file__).parent.parent / 'measured'
# 2026-12-26 서울 공개 단가(USD). 첫 구간, 무료 사용량 제외
WEB = {'request': 0.30 / 1e6, 'vcpu_s': 0.0000345542, 'gb_s': 0.0000045749}
EVENT = {'request': 0.20 / 1e6, 'gb_s': 0.0000133334}


def rows(name):
    def number(v):
        try:
            return float(v) if '.' in v else int(v)
        except ValueError:
            return v
    with (gzip.open if name.endswith('.gz') else open)(DATA / name, 'rt', newline='') as f:
        return [{k: number(v) for k, v in r.items()} for r in csv.DictReader(f)]


def rounded(x):
    """읽기 쉽게 유효숫자 일곱 자리로 줄인다. 합은 파이썬 버전과 무관하게 같도록 fsum으로 구한다."""
    if isinstance(x, dict):
        return {k: rounded(v) for k, v in x.items()}
    return [rounded(v) for v in x] if isinstance(x, list) else float(f'{x:.7g}') if isinstance(x, float) else x


def spread(values):
    """반복별 값과 가운데값, 최소, 최대."""
    v = list(values)
    return {'each': v, 'median': statistics.median(v), 'min': min(v), 'max': max(v)} if v else None


def group(items, *keys):
    out = collections.defaultdict(list)
    for r in items:
        out[tuple(r[k] for k in keys)].append(r)
    return out


def mixed(items):
    return sum(r['asked'] != r['answered'] for r in items)


def web_use(envs, requests):
    """한 구간의 사용량과 요금 추정. 종료 기록이 없는 환경이 있으면 세지 않는다."""
    if not envs or any(e['active_ms'] == '' or e['end_ms'] == '' for e in envs):
        return None
    cpu = math.fsum(e['cpu_ms'] + (e['init_cpu_ms'] or 0) + (e['down_cpu_ms'] or 0) for e in envs) / 1000
    alive = math.fsum(e['active_ms'] + (e['init_ms'] or 0) + (e['down_ms'] or 0) for e in envs) / 1000
    gb_s = math.fsum((e['active_ms'] + (e['init_ms'] or 0) + (e['down_ms'] or 0)) / 1000 * e['max_mb'] / 1024 for e in envs)
    parts = {'requests': requests * WEB['request'], 'cpu': cpu * WEB['vcpu_s'], 'memory': gb_s * WEB['gb_s']}
    return {'cpu_s': cpu, 'environment_s': alive, 'gb_s': gb_s, 'usd': parts, 'usd_total': math.fsum(parts.values())}


def event_use(reports):
    gb_s = math.fsum(r['billed_ms'] / 1000 * r['memory_mb'] / 1024 for r in reports)
    parts = {'requests': len(reports) * EVENT['request'], 'duration': gb_s * EVENT['gb_s']}
    return {'billed_s': math.fsum(r['billed_ms'] for r in reports) / 1000, 'gb_s': gb_s, 'usd': parts, 'usd_total': math.fsum(parts.values())}


def main():
    req, env, rep, steps = rows('requests.csv.gz'), rows('environments.csv'), rows('event-reports.csv'), rows('canary-steps.csv')
    stacks = sorted({r['stack'] for r in req})
    out = {'stacks': stacks, 'answered': len(req), 'not_200': sum(r['status'] != 200 for r in req), 'cut': sum(r['cut'] != '' for r in req),
           'price': {'web': WEB, 'event': EVENT}, 'steps': {}, 'phases': {}, 'event_phases': {}}

    for (fn, step), items in sorted(group(req, 'function', 'step').items()):
        if step == 'canary':
            continue
        by = group(items, 'stack')
        d = {'requests': len(items) // len(by), 'environments': spread(len({r['env'] for r in v} - {''}) for v in by.values()),
             'busiest': spread(max(collections.Counter(r['env'] for r in v if r['env']).values()) for v in by.values()),
             'new_environments': spread(len({r['env'] for r in v if r['nth'] == 1}) for v in by.values()),
             'median_ms': spread(statistics.median(r['end_ms'] for r in v) for v in by.values()),
             'slowest_ms': spread(max(r['end_ms'] for r in v) for v in by.values()),
             'send_spread_ms': spread(max(r['sent_ms'] for r in v) for v in by.values())}
        if any(r['answered'] != '' for r in items):
            d['mixed'] = spread(mixed(v) for v in by.values())
        if any(r['events'] != '' for r in items) and 'sse' in step:
            d['lines'] = spread(min(r['events'] for r in v) for v in by.values())
        if step.startswith('cpu'):
            light = [r for r in items if '/work' in r['path']]
            d['light_ms'] = spread(statistics.median(r['end_ms'] for r in v) for v in group(light, 'stack').values())
            d['light_slowest_ms'] = spread(max(r['end_ms'] for r in v) for v in group(light, 'stack').values())
        out['steps'][f'{fn}-{step}'] = d

    for (phase,), items in sorted(group(env, 'phase').items()):
        by = group(items, 'stack')
        prefix = {'warm': ('cpu', 'pair'), 'one': ('one-',)}.get(phase, (phase,))
        use = []
        for (s,), v in by.items():
            n = sum(r['stack'] == s and r['function'] == 'web' and (r['step'] == phase if phase.startswith('sse') else str(r['step']).startswith(prefix)) for r in req)
            if phase == 'sse':                # sse에서 켜진 환경이 바로 뒤의 warm 요청도 받는다
                n += sum(r['stack'] == s and r['function'] == 'web' and str(r['step']).startswith(('cpu', 'pair')) for r in req)
            use.append(web_use(v, n))
        done = [u for u in use if u]
        out['phases'][phase] = {'started': spread(len(v) for v in by.values()), 'complete_stacks': len(done),
                                'peak_concurrent': spread(max((e['peak_concurrent'] or 0) for e in v) for v in by.values()),
                                'init_ms': spread(statistics.median(e['init_ms'] for e in v if e['init_ms'] != '') for v in by.values()),
                                **({k: spread(u[k] for u in done) for k in ('cpu_s', 'environment_s', 'gb_s', 'usd_total')} if done else {}),
                                'usd_parts': {k: statistics.median(u['usd'][k] for u in done) for k in ('requests', 'cpu', 'memory')} if done else None}
    for (phase,), items in sorted(group(rep, 'phase').items()):
        by = group(items, 'stack')
        use = [event_use(v) for v in by.values()]
        out['event_phases'][phase] = {'invocations': spread(len(v) for v in by.values()),
                                      'cold': spread(sum(r['init_ms'] != '' for r in v) for v in by.values()),
                                      'max_mb': spread(max(r['max_mb'] for r in v) for v in by.values()),
                                      **{k: spread(u[k] for u in use) for k in ('billed_s', 'gb_s', 'usd_total')}}

    canary = []
    for (s,), st in group(steps, 'stack').items():
        at = {x['step']: x for x in st}
        mine = sorted((r for r in req if r['stack'] == s and r['step'] == 'canary'), key=lambda r: r['at_ms'])
        edges = [at['ten']['call_ms'], at['full']['call_ms'], at['back']['call_ms'], float('inf')]
        one = {'stack': s, 'revision_active_ms': at['ten']['revision_active_ms'], 'requests': len(mine), 'not_200': sum(r['status'] != 200 for r in mine)}
        for n, (name, new, old) in enumerate((('ten', 'v2', 'v1'), ('full', 'v2', 'v1'), ('back', 'v1', 'v2'))):
            t = edges[n]
            w = [r for r in mine if t <= r['at_ms'] < edges[n + 1]]
            first = [r['at_ms'] - t for r in w if r['version'] == new]
            last = [r['at_ms'] - t for r in w if r['version'] == old]
            settled = [r for r in w if r['at_ms'] - t > 15000]
            one[name] = {'successful_ms': at[name]['successful_ms'], 'first_new_ms': min(first, default=None), 'last_old_ms': max(last, default=None),
                         'new_share_after_15s': sum(r['version'] == new for r in settled) / len(settled) if settled else None}
        canary.append(one)
    out['canary'] = canary
    (DATA / 'summary.json').write_text(json.dumps(rounded(out), ensure_ascii=False, indent=1) + '\n')
    return out


if __name__ == '__main__':
    d = main()
    print(d['answered'], 'requests,', d['not_200'], 'not 200')
