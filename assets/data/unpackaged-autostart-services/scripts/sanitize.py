#!/usr/bin/env python3
"""Copy result files with account- and network-specific values masked. Usage: ACCOUNT_ID=... WORKDIR=... sanitize.py <src_dir> <dst_dir>
Lab servers keep the names used in the article. AGENT_NAMES (a regex) hides the names of the account's own management agents."""
import os, pathlib, re, sys

E = os.environ
NAMES = {v: k for k, v in (l.split("=", 1) for l in pathlib.Path(E["WORKDIR"], "state.env").read_text().split()) if re.fullmatch(r"[A-Z]\d", k)}
SUBS = [(re.escape(E["ACCOUNT_ID"]), "<ACCOUNT_ID>"), (re.escape(E["WORKDIR"]) + r"[^\s\"']*", "<WORKDIR>"), (r"\bip-10-\d{1,3}-\d{1,3}-\d{1,3}(\.[a-z0-9-]+\.compute\.internal)?", "<HOST>"),
        (r"\bi-0[0-9a-f]{16}\b", lambda m: f"<{NAMES.get(m[0], 'OTHER')}>"), (r"\b(vpc|subnet|sg|ami|snap|nat|vpce|eni|vol)-0[0-9a-f]{8,17}\b", r"<\1-ID>"),
        (r"\b(?!127\.|0\.0\.0\.0|169\.254\.)\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?=[:%/\s])", "<IP>"), (r"fe80::[0-9a-f:]+", "<LINK_LOCAL>")]
if E.get("AGENT_NAMES"): SUBS.append((E["AGENT_NAMES"], "account-agent"))


def clean(t):
    for a, b in SUBS: t = re.sub(a, b, t)
    return t


if __name__ == "__main__":
    src, dst = map(pathlib.Path, sys.argv[1:3])
    for p in sorted(src.rglob("*")):
        if p.is_file() and p.stat().st_size: q = dst / p.relative_to(src); q.parent.mkdir(parents=True, exist_ok=True); q.write_text(clean(p.read_text()).rstrip() + "\n")
