#!/usr/bin/env python3
"""Copy result files with account- and network-specific values masked.
Usage: ACCOUNT_ID=... WORKDIR=... sanitize.py <src_dir> <dst_dir>"""
import os, pathlib, re, sys

E = os.environ
SUBS = [
    (re.escape(E["ACCOUNT_ID"]), "<ACCOUNT_ID>"),
    (re.escape(E["WORKDIR"]) + r"[^\s\"']*", "<WORKDIR>"),
    (r"i-0[0-9a-f]{16}", "<INSTANCE_ID>"),
    (r"(vpc|subnet|sg|lt|nat|vpce|eni|vol)-0[0-9a-f]{8,17}", r"<\1-ID>"),
    (r"[0-9A-F]{32}\.[a-z0-9]{3}\.[a-z0-9-]+\.eks\.amazonaws\.com", "<CLUSTER_ENDPOINT>"),
    (r"\bip-10-\d{1,3}-\d{1,3}-\d{1,3}(\.[a-z0-9-]+\.compute\.internal)?", "<NODE_HOSTNAME>"),
    (r"\b(10|172|192)\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", "<PRIVATE_IP>"),
    (r"/var/lib/docker/volumes/[0-9a-f]{64}/_data", "<KIND_NODE_VOLUME>"),
    (r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", "<POD_UID>"),
]


def clean(t):
    for a, b in SUBS:
        t = re.sub(a, b, t)
    return t


if __name__ == "__main__":
    src, dst = map(pathlib.Path, sys.argv[1:3])
    dst.mkdir(parents=True, exist_ok=True)
    for p in sorted(src.iterdir()):
        (dst / p.name).write_text(clean(p.read_text()))
