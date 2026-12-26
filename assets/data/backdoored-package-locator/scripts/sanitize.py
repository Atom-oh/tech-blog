#!/usr/bin/env python3
"""Copy result files with account- and network-specific values masked, including the file names.
Usage: ACCOUNT_ID=... WORKDIR=... sanitize.py <src_dir> <dst_dir>   The same value always gets the same placeholder."""
import os, pathlib, re, sys

E, seen = os.environ, {}


def number(kind):
    def f(m):
        ids = seen.setdefault(kind, {}); return f"<{kind}-{ids.setdefault(m[0], len(ids) + 1)}>"
    return f


NAMES = {v: k for k, v in (l.split("=", 1) for l in pathlib.Path(E["WORKDIR"], "state.env").read_text().split()) if re.fullmatch(r"S\d", k)}      # servers keep the names used in the article


def server(m): return f"<{NAMES[m[0]]}>" if m[0] in NAMES else number("INSTANCE")(m)


SUBS = [(re.escape(E["ACCOUNT_ID"]), "<ACCOUNT_ID>"), (re.escape(E["WORKDIR"]) + r"[^\s\"']*", "<WORKDIR>"),
        (r"\bip-10-\d{1,3}-\d{1,3}-\d{1,3}(\.[a-z0-9-]+\.compute\.internal)?", number("NODE")), (r"\bip-172-\d{1,3}-\d{1,3}-\d{1,3}\b", "<BUILD_HOST>"),
        (r"\bi-0[0-9a-f]{16}\b", server), (r"arn:aws:kms:[^\s\"']+", "<KMS_KEY>"), (r"\b(vpc|subnet|sg|lt|nat|vpce|eni|vol)-0[0-9a-f]{8,17}\b", r"<\1-ID>"),
        (r"\b(10|172|192)\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", "<PRIVATE_IP>"), (r"UUID=[0-9a-f-]{36}", "UUID=<UUID>")]


def clean(t):
    for a, b in SUBS: t = re.sub(a, b, t)
    return t


if __name__ == "__main__":
    src, dst = map(pathlib.Path, sys.argv[1:3])
    for p in sorted(src.rglob("*")):
        if p.is_file() and p.stat().st_size:
            q = dst / re.sub(r"<([^>]+)>", lambda m: m[1].lower(), clean(str(p.relative_to(src)))); q.parent.mkdir(parents=True, exist_ok=True); q.write_text(clean(p.read_text()))
