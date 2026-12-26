#!/usr/bin/env python3
"""Copy result files with account-specific values masked. The same value always gets the same placeholder.
Usage: EXPECTED_ACCOUNT=... sanitize.py <src_dir> <dst_dir> <file>..."""
import os, pathlib, re, sys

seen = {}
def number(kind): return lambda m: f"<{kind}-{seen.setdefault(kind, {}).setdefault(m[0], len(seen[kind]) + 1)}>"
SUBS = [(r', "workloadIdentityDetails": \{"workloadIdentityArn": "[^"]*"\}', ""),          # not used in the article
        (re.escape(os.environ["EXPECTED_ACCOUNT"]), "<ACCOUNT_ID>"), (r"\bi-0[0-9a-f]{16}\b", "<INSTANCE_ID>"), (r"(re_09_[a-z0-9]+|re-09-tools)-[A-Za-z0-9]{10}\b", r"\1-<ID>"),
        (r"\bA[SK]IA[A-Z0-9]{16}\b|\bAROA[A-Z0-9]{17}\b", "<KEY_ID>"), (r"\b(10|172|192)\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", "<PRIVATE_IP>"), (r"/home/[^\s\"']+", "<PATH>"),
        (r"(registry/|registryId\": \")[A-Za-z0-9-]{8,}", r"\1<REGISTRY_ID>"), (r"(record/|recordId\": \")[A-Za-z0-9-]{8,}", r"\1<RECORD_ID>"),
        (r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", number("UUID"))]
def clean(t):
    for a, b in SUBS: t = re.sub(a, b, t)
    return t


if __name__ == "__main__":
    src, dst, *files = sys.argv[1:]; pathlib.Path(dst).mkdir(parents=True, exist_ok=True)
    for f in files: pathlib.Path(dst, f).write_text(clean(pathlib.Path(src, f).read_text()))
