#!/usr/bin/env python3
"""새 리비전을 10% → 100% → 되돌리기로 옮기며 초당 10개 요청이 어느 버전에서 답을 받는지 잰다.

  canary.py <스택> ...            v1 100 → v2 10 → v2 100 → v1 100
  canary.py --one <스택> ...      환경당 동시 요청을 1로 둔 리비전에서 전역 변수 경로와 200개 요청
"""
import json
import subprocess
import sys
import time

import lib
from measure import phase


def now():
    return time.time() * 1000


def revision(stack, version, limit):
    """지금 리비전의 코드와 설정을 그대로 옮긴 새 리비전. 설정은 자동으로 이어지지 않으므로 모두 적는다."""
    fn, base = f're-23-{stack}-web', lib.outputs(stack)['RevisionId']
    old = lib.web.get_web_function_revision(functionName=fn, revisionId=base)
    service = old['serviceConfig']
    service['environmentVariables']['APP_VERSION'] = version
    service['maxConcurrencyPerEnvironment'] = limit
    start = now()
    new = lib.web.create_web_function_revision(functionName=fn, buildConfig=old['buildConfig'], serviceConfig=service)['revisionId']
    lib.web.get_waiter('web_function_revision_active').wait(functionName=fn, revisionId=new, WaiterConfig={'Delay': 1, 'MaxAttempts': 300})
    return fn, base, new, now() - start


def shift(fn, weights):
    """비율을 바꾸고 updateStatus가 Successful이 될 때까지 걸린 시간을 돌려준다."""
    start = now()
    lib.web.update_web_function_endpoint(functionName=fn, endpointName='prod', autoDeploymentMode='Disabled',
                                         revisionWeights=[{'revisionId': r, 'weight': w} for r, w in weights])
    while True:
        status = lib.web.get_web_function_endpoint(functionName=fn, endpointName='prod')['updateStatus']
        if status == 'Successful':
            return {'call_ms': start, 'successful_ms': now() - start}
        if status == 'Failed':
            raise RuntimeError('endpoint update failed')
        time.sleep(0.3)


def canary(stack):
    site = lib.outputs(stack)['Site']
    fn, v1, v2, active_ms = revision(stack, 'v2', 64)
    tag, spec = f'{stack}-web-canary', ','.join(f'/work?ms=0*1@{i * 100}' for i in range(50))
    with open(lib.RAW / f'{tag}.jsonl', 'w') as f:
        load = subprocess.Popen(['node', str(lib.HERE / 'load.mjs'), site, spec, '1', '--label', tag, '--rounds', '26'], stdout=f)
        time.sleep(10)
        steps = {'active_ms': active_ms}
        for name, weights, watch in (('ten', [(v1, 90), (v2, 10)], 50), ('full', [(v2, 100)], 30), ('back', [(v1, 100)], 30)):
            steps[name] = shift(fn, weights)
            time.sleep(watch)
            if name == 'full':               # 새 리비전으로 옮긴 직후의 200개
                lib.brief(f'{tag}-burst', lib.fire(site, f'{tag}-burst', '/work?ms=200', 200))
        load.wait()
    (lib.RAW / f'{tag}-steps.json').write_text(json.dumps({'stack': stack, **steps}))
    print(stack, steps, flush=True)


def limit_one(stack):
    site = lib.outputs(stack)['Site']
    fn, v1, new, _ = revision(stack, 'one', 1)
    shift(fn, [(new, 100)])
    time.sleep(20)
    for name, path, count in (('leaky', '/me/leaky?ms=200', 40), ('twohundred', '/work?ms=200', 200)):
        lib.brief(f'{stack}-web-one-{name}', lib.fire(site, f'{stack}-web-one-{name}', path, count))
        time.sleep(5)
    shift(fn, [(v1, 100)])


if __name__ == '__main__':
    args = sys.argv[1:]
    work = limit_one if '--one' in args else canary
    for s in (a for a in args if a != '--one'):
        phase(s, 'one' if work is limit_one else 'canary', lambda: work(s))
