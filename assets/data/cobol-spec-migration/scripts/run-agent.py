#!/usr/bin/env python3
"""One fresh run of one method: new folder, new home, new conversation.

usage: run-agent.py METHOD RUN_DIR SAMPLE_DIR [--docs DIR] [--model ID] [--limit SECONDS]
METHOD is direct, spec, review or docs-only (see kit/prompts.json). change-docs and change-code apply
original/INTPOST-v2.cbl to a finished spec run given with --start, with and without its documents.
"""
import argparse
import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

import safetree

KIT = Path(__file__).resolve().parent.parent / "kit"
BOX = Path(__file__).resolve().parent / "agent-box.sh"
INPUTS, OUTPUTS = ("PARMIN", "RATEIN", "ACCTIN", "TXNIN"), ("ACCTOUT", "REJOUT", "RPTOUT", "RC")


def prepare(ws, method, sample, docs, start):
    ws.mkdir(parents=True)
    docs_only = method == "docs-only"
    shutil.copy(KIT / ("TASK-docs-only.md" if docs_only else "TASK.md"), ws / "TASK.md")
    shutil.copy(KIT / "check.sh", ws / "check.sh")
    if docs_only:
        shutil.copytree(safetree.check(docs), ws / "docs")
    elif start:
        (ws / "original").mkdir()
        shutil.copy(KIT.parent / "original" / "INTPOST-v2.cbl", ws / "original" / "INTPOST.cbl")
        shutil.copy(KIT.parent / "original" / "INTPOST.cbl", ws / "original" / "INTPOST-old.cbl")
        shutil.copytree(safetree.check(start / "ws" / "src"), ws / "src")
        if method == "change-docs":
            shutil.copytree(safetree.check(start / "ws" / "docs"), ws / "docs")
    else:
        (ws / "original").mkdir()
        shutil.copy(KIT.parent / "original" / "INTPOST.cbl", ws / "original")
    (ws / "sample" / "expected").mkdir(parents=True)
    for f in INPUTS:
        shutil.copy(sample / f, ws / "sample" / f)
    for f in OUTPUTS:
        shutil.copy(sample / f, ws / "sample" / "expected" / f)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("method")
    p.add_argument("run", type=Path)
    p.add_argument("sample", type=Path)
    p.add_argument("--docs", type=Path)
    p.add_argument("--start", type=Path)
    p.add_argument("--model", default="claude-sonnet-5-5-medium")
    p.add_argument("--limit", type=int, default=1500)
    a = p.parse_args()
    prompts = json.loads((KIT / "prompts.json").read_text())[a.method]
    ws = a.run / "ws"
    prepare(ws, a.method, a.sample, a.docs, a.start)
    start, turns, status = time.time(), [], "ok"
    proc = subprocess.Popen([BOX, a.run, "--model", a.model, "--input-format", "stream-json",
                             "--output-format", "stream-json"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=(a.run / "stderr.txt").open("w"), text=True)
    timer = threading.Timer(a.limit, proc.terminate)
    timer.start()
    with (a.run / "events.jsonl").open("w") as log:
        for i, text in enumerate(prompts, 1):
            proc.stdin.write(json.dumps({"event": "user", "message": {"content": text}}) + "\n")
            proc.stdin.flush()
            result = None
            for line in proc.stdout:
                log.write(line)
                event = json.loads(line)
                if event["event"] == "result":
                    result = event["result"]
                    break
            if result is None or result["status"] != "SUCCESS":
                status = "time-limit" if time.time() - start >= a.limit else f"turn {i} failed"
                break
            turns.append({"turn": i, "elapsed": round(time.time() - start, 1), "usage": result["usage"]})
            if (ws / "src").exists():
                shutil.copytree(safetree.check(ws / "src"), a.run / f"src-after-turn{i}")
        proc.stdin.close()
        proc.wait(timeout=60)
    timer.cancel()
    info = {"method": a.method, "model": a.model, "status": status, "limit_s": a.limit,
            "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start)),
            "seconds": round(time.time() - start, 1), "turns": turns}
    (a.run / "run.json").write_text(json.dumps(info, indent=1) + "\n")
    print(a.run.name, status, info["seconds"], turns[-1]["usage"] if turns else None)


if __name__ == "__main__":
    main()
