"""측정 스크립트가 함께 쓰는 도구: 스택 출력, 부하, 함수 쪽 로그, 환경이 모두 내려갈 때까지 기다리기."""
import collections
import datetime
import json
import os
import pathlib
import subprocess
import time

import boto3

REGION = os.environ.get('AWS_REGION', 'ap-northeast-2')
WORKDIR = pathlib.Path(os.environ['WORKDIR'])
RAW = WORKDIR / 'raw'
RAW.mkdir(parents=True, exist_ok=True)
HERE = pathlib.Path(__file__).parent
session = boto3.Session(region_name=REGION)
logs, web = session.client('logs'), session.client('lambda-web')


def outputs(stack):
    found = session.client('cloudformation').describe_stacks(StackName=f're-23-{stack}')['Stacks'][0]['Outputs']
    return {o['OutputKey']: o['OutputValue'] for o in found}


def fire(site, label, path, count, *extra):
    """부하를 보내고 응답 한 줄씩을 돌려준다. 원자료는 raw/<label>.jsonl에 남긴다."""
    text = subprocess.run(['node', str(HERE / 'load.mjs'), site, path, str(count), '--label', label, *map(str, extra)],
                          capture_output=True, text=True, check=True).stdout
    (RAW / f'{label}.jsonl').write_text(text)
    return [json.loads(line) for line in text.splitlines()]


def brief(label, rows):
    envs = collections.Counter(r.get('env') for r in rows)
    ends = sorted(r['end_ms'] for r in rows)
    print(label, 'answered', len(rows), 'bad', sum(r.get('status') != 200 for r in rows), 'envs', len(envs),
          'top', [v for _, v in envs.most_common(4)], 'p50', ends[len(ends) // 2], 'max', ends[-1],
          'send_spread', max(r['sent_ms'] for r in rows), flush=True)


def events(group, start_ms=0):
    """로그 그룹에서 JSON 줄만 읽는다."""
    out = []
    for page in logs.get_paginator('filter_log_events').paginate(logGroupName=group, startTime=int(start_ms)):
        for e in page['events']:
            if e['message'].startswith('{'):
                row = json.loads(e['message'])
                row['t'] = datetime.datetime.fromisoformat(row['timestamp']).timestamp() * 1000 if 'timestamp' in row else e['timestamp']
                out.append(row)
    return out


def web_log(stack):
    return f'/aws/lambda/web/re-23-{stack}-web.local'


def alive(rows):
    """시작했지만 아직 종료 기록(spinDownReport)이 없는 환경."""
    ids = lambda kind: {r['record']['instanceId'] for r in rows if r.get('type') == kind}
    return ids('platform.initStart') - ids('platform.spinDownReport')


def wait_zero(stack, start_ms=0, limit_s=2700):
    began = time.time()
    while time.time() - began < limit_s:
        left = alive(events(web_log(stack), start_ms))
        if not left:
            print(stack, 'zero after', round(time.time() - began), 's', flush=True)
            return True
        time.sleep(20)
    raise TimeoutError(f'{stack}: {len(left)} environments still have no spinDownReport')
