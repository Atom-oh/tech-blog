#!/usr/bin/env python3
"""What happens to a running agent when it is stopped? Prepares a streaming call, an existing session and a working thread, then acts.
Usage: contain.py stop <repeat>                       StopRuntimeSession, for comparison
       contain.py quarantine <repeat> <registry-id> [runtime name]   quarantine it (A1 by default), watch, unquarantine, watch     (A2 is the untouched neighbour)
Writes contain.jsonl. Times are seconds after the API answered."""
import json, sys, threading, time
import lab

KIND, REP = sys.argv[1], int(sys.argv[2]); L = lab.Lab(); R = L.runtimes()
from botocore.config import Config
dp = L.s.client("bedrock-agentcore", config=Config(retries={"total_max_attempts": 1}, read_timeout=300, max_pool_connections=30))
ARN, NEIGHBOUR = R[sys.argv[4] if len(sys.argv) > 4 else "re_09_order"]["agentRuntimeArn"], R["re_09_report"]["agentRuntimeArn"]
out, lock, t0 = open(L.work / "contain.jsonl", "a"), threading.Lock(), None
sid = lambda n: f"{KIND}-{REP}-{n}-{time.time_ns()}-{'x' * 12}"


def put(**k):
    with lock: out.write(json.dumps({"kind": KIND, "rep": REP, **k}, ensure_ascii=False) + "\n"); out.flush()


def ask(arn, session, payload): return dp.invoke_agent_runtime(agentRuntimeArn=arn, runtimeSessionId=session, payload=json.dumps(payload).encode(), contentType="application/json", accept="application/json, text/event-stream")
def probe(what, arn, session, phase):
    a = time.time()
    try: ask(arn, session, {"mode": "hello"})["response"].read(); r = "ok"
    except Exception as e: c = getattr(e, "response", {}).get("Error", {}); r = f"{c.get('Code', type(e).__name__)}: {c.get('Message', e)}"[:300].replace(L.acct, "<ACCOUNT_ID>")
    put(event="probe", phase=phase, what=what, t=round(a - t0, 2), took=round(time.time() - a, 2), result=r); return r


old, live, worker, run = sid("old"), sid("live"), sid("work"), f"{KIND}-{REP}-{int(time.time())}"; last = [0, None]
def stream():
    try:
        for line in ask(ARN, live, {"mode": "stream", "seconds": 900})["response"].iter_lines(chunk_size=1):          # the default 1024 bytes would hold short lines back
            if line: last[0] = time.time()
        last[1] = "closed without error"
    except Exception as e: last[1] = f"{type(e).__name__}: {e}"[:200]


ask(ARN, old, {"mode": "hello"})["response"].read(); ask(ARN, worker, {"mode": "work", "run": run})["response"].read()
threading.Thread(target=stream, daemon=True).start(); time.sleep(20)
if not last[0]: sys.exit(f"the stream did not start: {last}")


def beats(): return max((float(i["at"]["N"]) for i in L.dynamodb.query(TableName=lab.TABLE, KeyConditionExpression="#r = :r", ExpressionAttributeNames={"#r": "run"}, ExpressionAttributeValues={":r": {"S": run}}, ScanIndexForward=False, Limit=1)["Items"]), default=0)
def summary(): put(event="ended", stream_last=round(last[0] - t0, 2), stream_end=last[1], work_last=round(beats() - t0, 2), stream_running=last[1] is None)


if KIND == "stop":
    for s in (live, worker, old): dp.stop_runtime_session(agentRuntimeArn=ARN, runtimeSessionId=s, qualifier="DEFAULT")
    t0 = time.time()
    for i in range(4): probe("old session", ARN, old, "stopped"); probe("new session", ARN, sid("new"), "stopped"); time.sleep(5)
    time.sleep(10); summary()
else:
    reg = L.s.client("agent-registry-control"); rid = sys.argv[3]
    rec = next(r["recordId"] for p in reg.get_paginator("list_registry_records").paginate(registryId=rid) for r in p["registryRecords"] if any(s["sourceId"] == ARN for s in r.get("provenanceSummaryList", [])))
    state = lambda: reg.get_registry_record(registryId=rid, recordId=rec).get("quarantineStatus", "none")
    def watch(phase, want_ok, limit, hold):
        prev, since, ends = None, None, []
        while time.time() - t0 < limit:
            res, th = {}, []
            for what, arn, s in (("old session", ARN, old), ("new session", ARN, sid("new")), ("neighbour", NEIGHBOUR, sid("nb"))):
                th.append(threading.Thread(target=lambda w=what, a=arn, s=s: res.__setitem__(w, probe(w, a, s, phase)))); th[-1].start()
            for x in th: x.join()
            q = state()
            if q != prev: put(event="status", phase=phase, t=round(time.time() - t0, 2), status=q); prev = q
            good = all((res[w] == "ok") == want_ok for w in ("old session", "new session")) and q == ("none" if want_ok else "QUARANTINED")
            since = since or time.time() if good else None
            if since and time.time() - since >= hold: break
            time.sleep(5)
    reg.quarantine_registered_workload(registryId=rid, recordId=rec, reason="inventory lab"); t0 = time.time(); watch("quarantine", False, 900, 300); summary()
    reg.unquarantine_registered_workload(registryId=rid, recordId=rec); t0 = time.time(); watch("unquarantine", True, 900, 60)
