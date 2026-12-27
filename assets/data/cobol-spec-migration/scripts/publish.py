#!/usr/bin/env python3
"""Copy what can be published from the run folders: code, documents, and the tool calls without their content.

usage: publish.py OUT_DIR NAME=RUNS_DIR [NAME=RUNS_DIR...]     e.g. low=main-low medium=main-med change=change
"""
import json
import re
import sys
from pathlib import Path

import safetree
from audit import CONTENT

ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
# Anything here means the file must not be published as it is.
LEAK = re.compile(r"/home/(?!agent)\w+|[\w.+-]+@[\w-]+\.\w|\bya29\.|\b\d{12}\b(?=.*aws)|\b(?:10|172|192)\.\d+\.\d+\.\d+\b", re.I)


def calls(run):
    for line in (run / "events.jsonl").read_text().splitlines():
        s = json.loads(line).get("step_update") or {}
        if s.get("step_type") != "tool" or s.get("state") == "ACTIVE":
            continue
        params = (s.get("tool_info") or {}).get("parameters") or {}
        yield {"tool": s.get("tool_name"), **{k: ("(omitted)" if k in CONTENT else v) for k, v in params.items()}}


def put(path, text):
    text = ID.sub("(id)", text)
    leak = LEAK.search(text)
    if leak:
        sys.exit(f"{path}: refusing to publish {leak.group(0)!r}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def main():
    out = Path(sys.argv[1])
    log = []
    for arg in sys.argv[2:]:
        name, root = arg.split("=", 1)
        for run in sorted(p.parent for p in Path(root).glob("*/score.json")):
            for part, ext in (("src", "*.java"), ("docs", "*.md")):
                if (run / "ws" / part).exists():
                    for f in sorted(safetree.check(run / "ws" / part).rglob(ext)):
                        put(out / "runs" / name / run.name / f.name, f.read_text())
            log += [json.dumps({"run": f"{name}/{run.name}", **c}, ensure_ascii=False) for c in calls(run)]
    put(out / "tool-calls.jsonl", "\n".join(log) + "\n")


if __name__ == "__main__":
    main()
