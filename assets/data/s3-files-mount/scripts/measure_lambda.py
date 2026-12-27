#!/usr/bin/env python3
"""Lambda에서 1GiB 파일을 읽는 방법들. 사용법: measure_lambda.py <스택> <반복> [copy|mount 메모리] > lambda.jsonl
함수마다 요청을 하나씩 차례로 보낸다. 호출마다 다른 파일을 읽어 앞 호출의 캐시가 섞이지 않게 한다."""
import base64, json, random, re, sys, time
from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config

stack, n = sys.argv[1], int(sys.argv[2])
lam = boto3.client("lambda", config=Config(read_timeout=320, retries={"max_attempts": 0}, max_pool_connections=10))
GIB, MIB = 1 << 30, 1 << 20


def call(fn, event):
    r = lam.invoke(FunctionName=fn, Payload=json.dumps(event), LogType="Tail")
    log, body = base64.b64decode(r["LogResult"]).decode(), json.loads(r["Payload"].read())
    if "FunctionError" in r:
        return {"error": str(body)[:300]}
    g = lambda p: (lambda m: float(m[1]) if m else None)(re.search(p, log))
    return {**body, "duration_ms": g(r"\sDuration: ([\d.]+) ms"), "billed_ms": g(r"Billed Duration: ([\d.]+) ms"), "init_ms": g(r"Init Duration: ([\d.]+) ms"), "max_mb": g(r"Max Memory Used: ([\d.]+) MB")}


def fresh(fn, tag):
    """환경 변수를 바꾸면 다음 호출은 새 실행 환경에서 시작한다."""
    v = lam.get_function_configuration(FunctionName=fn)["Environment"]["Variables"]
    lam.update_function_configuration(FunctionName=fn, Environment={"Variables": {**v, "FRESH": tag}})
    lam.get_waiter("function_updated_v2").wait(FunctionName=fn)


def job(kind, mem):
    fn, rng = f"{stack}-{kind}-{mem}", random.Random(mem)
    ways = ["tmp", "range"] if kind == "copy" else ["mount", "mount8"]
    todo = [(w, p, i) for w in ways for p in (0, MIB) for i in range(n) if (w, p) != ("mount8", MIB)]
    rng.shuffle(todo)
    fresh(fn, str(time.time()))
    call(fn, {"way": ways[0], "key": "lambda/warm.bin", "warm": True})
    for w, part, i in todo:
        at = rng.randrange(GIB // MIB) * MIB if part else 0
        # 전체, 일부, 나눠 읽기는 서로 다른 파일을 쓴다. 마운트는 앞서 읽은 내용이 메모리에 남기 때문이다
        r = call(fn, {"way": w, "key": f"lambda/{'part' if part else 'eight' if w == 'mount8' else 'full'}-{i}.bin", "part": part, "at": at})
        print(json.dumps({"kind": "warm", "mem": mem, "way": w, "part": part, "i": i, **r}), flush=True)
    for i in range(5):                  # 콜드: 새 실행 환경에서 일부만 읽기
        for w in ways[:2 if kind == "copy" else 1]:
            fresh(fn, f"{time.time()}")
            r = call(fn, {"way": w, "key": f"lambda/part-{i}.bin", "part": MIB, "at": rng.randrange(GIB // MIB) * MIB})
            print(json.dumps({"kind": "cold", "mem": mem, "way": w, "part": MIB, "i": i, **r}), flush=True)


with ThreadPoolExecutor(6) as ex:
    for f in [ex.submit(job, k, m) for k in ("copy", "mount") for m in (512, 1769, 3008) if sys.argv[3:] in ([], [k, str(m)])]:
        f.result()
