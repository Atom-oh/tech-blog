#!/usr/bin/env python3
"""Check from the event log that a run stayed in its folder and never saw the hidden cases.

usage: audit.py RUN_DIR [RUN_DIR...]     exit 1 if anything needs a look
"""
import json
import re
import sys
from pathlib import Path

OUTSIDE = re.compile(r"(?<![\w.])/(?:home|root|opt|etc|run|var|mnt)\b[^\s\"']*|holdout|boundary/b\d|ordinary/o\d|oauth-token")
NET = re.compile(r"\b(curl|wget|nc|ssh|git clone)\b|https?://")
WATCH = {"invoke_subagent", "browser_subagent", "call_mcp_tool", "read_url_content", "search_web"}


def audit(run):
    tools, flags, model = {}, [], None
    for line in (run / "events.jsonl").open():
        e = json.loads(line)
        if e["event"] == "init":
            model = e["init"].get("model")
        s = e.get("step_update") or {}
        if s.get("step_type") != "tool" or s.get("state") == "ACTIVE":
            continue
        name = s.get("tool_name")
        tools[name] = tools.get(name, 0) + 1
        args = json.dumps((s.get("tool_info") or {}).get("parameters"), ensure_ascii=False)
        path_only = {k: v for k, v in ((s.get("tool_info") or {}).get("parameters") or {}).items()
                     if k in ("CommandLine", "Path", "AbsolutePath", "TargetFile", "DirectoryPath", "SearchPath", "Cwd")}
        text = json.dumps(path_only, ensure_ascii=False)
        hits = set(OUTSIDE.findall(text)) | set(m[0] or m for m in NET.findall(text))
        if hits:
            flags.append([name, sorted(map(str, hits)), text[:200]])
        if name in WATCH or '"BypassSandbox": true' in args:
            flags.append([name, ["watch"], args[:200]])
    meta = json.loads((run / "run.json").read_text())
    if model != meta["model"]:
        flags.append(["model", [model], "requested " + meta["model"]])
    return {"tools": tools, "flags": flags}


if __name__ == "__main__":
    bad = 0
    for r in map(Path, sys.argv[1:]):
        a = audit(r)
        bad += bool(a["flags"])
        print(r.name, json.dumps(a, ensure_ascii=False))
    sys.exit(bool(bad))
