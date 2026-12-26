#!/usr/bin/env python3
"""Copy result files with account- and network-specific values masked. Usage: ACCOUNT_ID=... AGENT_NAMES=<regex> sanitize.py <src_dir> <dst_dir>"""
import os, pathlib, re, sys

E = os.environ
SUBS = [(re.escape(E["ACCOUNT_ID"]), "<ACCOUNT_ID>"), (r"\bip-10-\d{1,3}-\d{1,3}-\d{1,3}(\.[a-z0-9-]+\.compute\.internal)?", "<HOST>"), (r"re-25-lab-[0-9a-f]{12}\b", "<BUCKET>"),
        (r"\b(i|vpc|subnet|sg|ami|lt|vol|eni|mc|pg)-0[0-9a-f]{8,17}\b", "<ID>"), (r"\b(AlarmHigh|AlarmLow)-[0-9a-f-]{36}", r"\1"), (r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", "<IP>"), (r"/home/[^\s\"']+", "<PATH>")]
if E.get("AGENT_NAMES"): SUBS.append((E["AGENT_NAMES"], "account-agent"))


def clean(t):
    for a, b in SUBS: t = re.sub(a, b, t)
    return t


if __name__ == "__main__":
    src, dst = map(pathlib.Path, sys.argv[1:3]); dst.mkdir(parents=True, exist_ok=True)
    for p in sorted(src.iterdir()):
        if p.is_file() and p.stat().st_size and not p.name.startswith("p") and not p.name.endswith("run.log"): (dst / p.name).write_text(clean(p.read_text()).rstrip() + "\n")
