#!/usr/bin/env python3
"""Let a second model grade the documents of one run against cases/rules.json, then check its quotes.

usage: judge-docs.py DOCS_DIR WORK_DIR OUT.json [--model gemini-helium-high]
"""
import argparse
import json
import re
import shutil
import subprocess
from pathlib import Path

import safetree

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = {"type": "object", "required": ["verdicts"], "properties": {"verdicts": {"type": "array", "items": {
    "type": "object", "required": ["id", "verdict", "quote", "reason"], "properties": {
        "id": {"type": "string"}, "verdict": {"type": "string", "enum": ["right", "wrong", "missing"]},
        "quote": {"type": "string"}, "reason": {"type": "string"}}}}}}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("docs", type=Path)
    p.add_argument("work", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--model", default="gemini-helium-high")
    a = p.parse_args()
    ws = a.work / "ws"
    ws.mkdir(parents=True)
    shutil.copytree(safetree.check(a.docs), ws / "docs")
    shutil.copytree(ROOT / "original", ws / "original", ignore=shutil.ignore_patterns("*v2*"))
    rules = json.loads((ROOT / "cases" / "rules.json").read_text())
    (ws / "rules.json").write_text(json.dumps([{k: r[k] for k in ("id", "rule", "where")} for r in rules], ensure_ascii=False, indent=1))
    r = subprocess.run([ROOT / "scripts" / "agent-box.sh", a.work, "--model", a.model, "--output-format", "json",
                        "--json-schema", json.dumps(SCHEMA), "-p", (ROOT / "kit" / "judge-prompt.txt").read_text()],
                       stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=900)
    got = json.loads(r.stdout)["structured_output"]["verdicts"]
    squash = lambda s: re.sub(r"[\s`*|\\]+", "", s)
    text = squash("".join(f.read_text() for f in sorted(a.docs.rglob("*.md"))))
    for v in got:
        v["quote_found"] = bool(v["quote"]) and squash(v["quote"]) in text
    assert sorted(v["id"] for v in got) == [r["id"] for r in rules], "every rule needs one verdict"
    a.out.write_text(json.dumps(got, ensure_ascii=False, indent=1) + "\n")
    n = {k: sum(v["verdict"] == k for v in got) for k in ("right", "wrong", "missing")}
    print(a.docs.parent.parent.name, n, "quotes not found:", [v["id"] for v in got if v["verdict"] != "missing" and not v["quote_found"]],
          [v["id"] + ":" + v["verdict"] for v in got if v["verdict"] != "right"])


if __name__ == "__main__":
    main()
