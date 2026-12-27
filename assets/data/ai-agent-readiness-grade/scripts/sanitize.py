#!/usr/bin/env python3
"""Copy result files with account-specific values masked. The same ID always gets the same placeholder.
Usage: EXPECTED_ACCOUNT=... sanitize.py <src_dir> <dst_dir> <file>..."""
import os, pathlib, re, sys

seen = {}
SUBS = [(re.escape(os.environ["EXPECTED_ACCOUNT"]), "<ACCOUNT_ID>"), (r"\b(?:A[SK]IA|AROA)[A-Z0-9]{16,17}\b", "<KEY_ID>"),
        (r"\b(?:10|172|192)\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", "<PRIVATE_IP>"), (r"/home/[^\s\"']+", "<PATH>"), (r"\b[\w.+-]+@(?!example\.com)[\w-]+(?:\.[\w-]+)+", "<EMAIL>"),
        (r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", lambda m: f"<UUID-{seen.setdefault(m[0], len(seen) + 1)}>")]


def clean(t):
    for a, b in SUBS: t = re.sub(a, b, t)
    return t


if __name__ == "__main__":
    src, dst, *files = sys.argv[1:]
    for f in files: d = pathlib.Path(dst, f); d.parent.mkdir(parents=True, exist_ok=True); d.write_text(clean(pathlib.Path(src, f).read_text()))
