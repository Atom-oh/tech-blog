#!/usr/bin/env python3
"""Check from the event log that a run stayed in its folder and never saw the hidden cases.

usage: audit.py RUN_DIR [RUN_DIR...]     exit 1 if anything needs a look
"""
import json
import posixpath
import re
import sys
from pathlib import Path

# Every top-level folder that exists inside the outer fence, plus common ones that should not.
PATHS = re.compile(r"(?<![\w/])/(?:bin|dev|etc|home|jdk|lib|lib64|opt|proc|sbin|tmp|usr|work|root|run|sys|var|mnt|srv|boot|media)\b[^\s\"'`;|&<>(){}$,\\\\]*")
# Work folder, JDK, temporary files, and the scratch folder the agent keeps in its own throwaway home.
ALLOWED = ("/work", "/jdk", "/tmp", "/dev/null", "/usr/bin/", "/bin/", "/home/agent/.gemini/antigravity-cli/brain/",
           "/home/agent/.gemini/antigravity-cli/scratch")
SECRET = re.compile(r"holdout|boundary/b\d|ordinary/o\d|oauth-token|/proc/\S*root")
NET = re.compile(r"\b(curl|wget|nc|ssh|git clone)\b|https?://")
CONTENT = {"CodeContent", "Content", "ReplacementContent", "TargetContent", "ReplacementChunks", "Explanation", "Description"}
WATCH = {"invoke_subagent", "browser_subagent", "call_mcp_tool", "read_url_content", "search_web"}


def audit(run):
    tools, flags, model = {}, [], None
    for line in (run / "events.jsonl").read_text().splitlines():
        e = json.loads(line)
        if e["event"] == "init":
            model = e["init"].get("model")
        s = e.get("step_update") or {}
        if s.get("step_type") != "tool" or s.get("state") == "ACTIVE":
            continue
        name = s.get("tool_name")
        tools[name] = tools.get(name, 0) + 1
        args = json.dumps((s.get("tool_info") or {}).get("parameters"), ensure_ascii=False)
        params = (s.get("tool_info") or {}).get("parameters") or {}
        text = json.dumps({k: v for k, v in params.items() if k not in CONTENT}, ensure_ascii=False)
        hits = {p for p in PATHS.findall(text) if not posixpath.normpath(p).startswith(ALLOWED)}
        hits |= {".."} if re.search(r"(^|[\s\"'/=])\.\./\.\.", text) else set()
        hits |= set(SECRET.findall(text)) | {m.group(0) for m in NET.finditer(text)}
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
