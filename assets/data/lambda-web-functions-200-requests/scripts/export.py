#!/usr/bin/env python3
"""$WORKDIR/raw의 원자료와 함수 쪽 로그를 공개용 CSV로 옮긴다. 요청 ID, 환경 ID, 리비전 ID는 순번으로 바꾼다.

  export.py a b c d e     measured/requests.csv.gz, environments.csv, event-reports.csv, canary-steps.csv
  export.py --add f g         이미 있는 CSV 뒤에 새 스택을 덧붙인다
"""
import csv
import gzip
import io
import json
import sys

import lib

OUT = lib.HERE.parent / 'measured'
ADD = '--add' in sys.argv


def write(name, columns, rows):
    f = io.StringIO(newline='')
    w = csv.writer(f, lineterminator='\n')
    if ADD:
        old = (OUT / name).read_bytes()
        f.write((gzip.decompress(old) if name.endswith('.gz') else old).decode())
    else:
        w.writerow(columns)
    w.writerows([row.get(c, '') if row.get(c) is not None else '' for c in columns] for row in rows)
    data = f.getvalue().encode()
    (OUT / name).write_bytes(gzip.compress(data, mtime=0) if name.endswith('.gz') else data)
    print(name, len(rows))


def phase_of(phases, stack, t, kinds):
    """그 시각보다 먼저 시작한 마지막 구간. 구간이 끝나고 1분 넘게 지난 것은 실험 밖의 요청이다."""
    found = [p for p in phases if p['stack'] == stack and p['phase'].startswith('event') == kinds and p['start_ms'] - 500 <= t]
    last = max(found, key=lambda p: p['start_ms']) if found else None
    return last if last and t <= last['end_ms'] + 60000 else None


def main(stacks):
    OUT.mkdir(exist_ok=True)
    phases = [json.loads(line) for line in open(lib.RAW / 'phases.jsonl')]
    requests, environments, reports, steps = [], [], [], []
    for s in stacks:
        names = {}
        for path in sorted(lib.RAW.glob(f'{s}-*.jsonl')):
            for r in map(json.loads, open(path)):
                kind, _, step = r['label'].split('-', 1)[1].partition('-')
                env = r.get('env')
                requests.append({**r, 'stack': s, 'function': kind, 'step': step, 'at_ms': r['t0'] + r['sent_ms'],
                                 'env': names.setdefault((kind, env), f'{kind}-{len(names) + 1:04d}') if env else ''})
        seen = {}
        for e in lib.events(lib.web_log(s)):
            rec, kind = e.get('record') or {}, e.get('type', '')
            if 'instanceId' not in rec:
                continue
            row = seen.setdefault(rec['instanceId'], {'stack': s, 'instance': f'i{len(seen) + 1:04d}'})
            m = rec.get('metrics', {})
            if kind == 'platform.initStart':
                row['init_start_ms'] = round(e['t'])
            elif kind == 'platform.initReport':
                row.update(init_ms=m['totalDurationMs'], init_cpu_ms=m['totalCpuTimeMs'], init_mb=m['maxMemoryUsageMb'])
            elif kind == 'platform.invokeReport':
                row.update(active_ms=m['totalDurationMs'], cpu_ms=m['totalCpuTimeMs'], requests=m['totalRequests'],
                           peak_concurrent=m['concurrentRequests'], max_mb=m['maxMemoryUsageMb'])
            elif kind == 'platform.spinDownReport':
                row.update(end_ms=round(e['t']), down_cpu_ms=m.get('totalCpuTimeMs'), down_ms=m.get('totalDurationMs'))
        for row in seen.values():
            p = phase_of(phases, s, row.get('init_start_ms', 0), False)
            if p:
                environments.append({**row, 'phase': p['phase'], 'init_after_ms': round(row['init_start_ms'] - p['start_ms'])})
        for e in lib.events(f'/aws/lambda/re-23-{s}-event'):
            if e.get('type') == 'platform.report':
                m = e['record']['metrics']
                p = phase_of(phases, s, e['t'] - m['durationMs'] - m.get('initDurationMs', 0), True)
                if p:
                    reports.append({'stack': s, 'phase': p['phase'], 'duration_ms': m['durationMs'], 'billed_ms': m['billedDurationMs'],
                                    'init_ms': m.get('initDurationMs'), 'max_mb': m['maxMemoryUsedMB'], 'memory_mb': m['memorySizeMB']})
        found = lib.RAW / f'{s}-web-canary-steps.json'
        if found.exists():
            d = json.loads(found.read_text())
            steps += [{'stack': s, 'step': k, 'call_ms': round(d[k]['call_ms']), 'successful_ms': round(d[k]['successful_ms']),
                       'revision_active_ms': round(d['active_ms'])} for k in ('ten', 'full', 'back')]
    write('requests.csv.gz', ['stack', 'function', 'step', 'round', 'i', 'path', 'at_ms', 'sent_ms', 'first_ms', 'end_ms', 'status', 'env',
                           'version', 'nth', 'open', 'asked', 'answered', 'events', 'cut', 'error'], requests)
    write('environments.csv', ['stack', 'phase', 'instance', 'init_start_ms', 'init_after_ms', 'init_ms', 'init_cpu_ms', 'init_mb', 'active_ms',
                               'cpu_ms', 'requests', 'peak_concurrent', 'max_mb', 'down_ms', 'down_cpu_ms', 'end_ms'], environments)
    write('event-reports.csv', ['stack', 'phase', 'duration_ms', 'billed_ms', 'init_ms', 'max_mb', 'memory_mb'], reports)
    write('canary-steps.csv', ['stack', 'step', 'call_ms', 'successful_ms', 'revision_active_ms'], steps)


if __name__ == '__main__':
    main([a for a in sys.argv[1:] if a != '--add'])
