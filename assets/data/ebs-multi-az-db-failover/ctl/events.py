import json, os, socket, time

PATH = os.environ.get("BENCH_EVENTS", "/var/log/bench/events.jsonl")


def emit(phase: str, **kw):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    rec = {"ts": time.time(), "phase": phase, "host": socket.gethostname(), **kw}
    with open(PATH, "a") as f:
        f.write(json.dumps(rec) + "\n")
