#!/usr/bin/env python3
"""Call every target once per round (3 rounds, 3 minutes apart), and time how long each call takes to show up in Event History.
Usage: EXPECTED_ACCOUNT=... WORKDIR=... rounds.py [rounds]   Writes rounds.jsonl. Only re-09- roles are looked at."""
import datetime, json, sys, time
import importlib.util, pathlib
import lab

spec = importlib.util.spec_from_file_location("f", pathlib.Path(__file__).with_name("find-agents.py")); F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
L, N, UTC = lab.Lab(), int(sys.argv[1]) if len(sys.argv) > 1 else 3, datetime.timezone.utc
ct, out, rts, wait = L.s.client("cloudtrail"), open(L.work / "rounds.jsonl", "a"), L.runtimes(), []
SESSION = {"S1": "nightly-report"}


def put(**k): out.write(json.dumps(k, ensure_ascii=False) + "\n"); out.flush()


def check():
    """One look for every call that has not shown up yet."""
    t0 = min(w["started"] for w in wait); found = [e for n in F.CALLS[:1] for e in F.lookup(ct, "EventName", n, t0)]; seen = datetime.datetime.now(UTC)
    for w in list(wait):
        for e in found:
            role, session = F.caller(e); at = datetime.datetime.fromisoformat(e["eventTime"].replace("Z", "+00:00"))
            if role == w["role"] and (w["session"] in (None, session)) and w["started"] - datetime.timedelta(seconds=1) <= at <= w["ended"]:
                put(event="seen", round=w["round"], id=w["id"], seconds=round((seen - w["ended"]).total_seconds(), 1)); wait.remove(w); break


todo = [t for t in lab.TARGETS.values() if t["invoked"] == "yes" and not (t["kind"].startswith("AgentCore R") and t["name"] not in rts)]
for r in range(1, N + 1):
    start = datetime.datetime.now(UTC)
    for t in todo:
        a = datetime.datetime.now(UTC); res = L.call_one(t, rts); b = datetime.datetime.now(UTC)
        put(event="called", round=r, id=t["id"], started=a.isoformat(), ended=b.isoformat(), out=res)
        wait.append({"round": r, "id": t["id"], "role": t["role"], "session": None if t["kind"].startswith("AgentCore") else SESSION.get(t["id"], t["name"]), "started": a, "ended": b})
    put(event="round", round=r, start=start.isoformat(), end=datetime.datetime.now(UTC).isoformat())
    while r < N and (datetime.datetime.now(UTC) - start).total_seconds() < 180: check() if wait else None; time.sleep(10)
last = datetime.datetime.now(UTC)
while wait and (datetime.datetime.now(UTC) - last).total_seconds() < 1800: check(); time.sleep(10)
for w in wait: put(event="not seen", round=w["round"], id=w["id"], waited=round((datetime.datetime.now(UTC) - w["ended"]).total_seconds()))
