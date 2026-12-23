#!/usr/bin/env python3
"""Copy results with account-, network- and host-specific values and key material masked.
Usage: ACCOUNT_ID=... WORKDIR=... sanitize.py <src_dir> <dst_dir>"""
import os, pathlib, re, sys

E = os.environ
SUBS = [(re.escape(E["ACCOUNT_ID"]), "<ACCOUNT_ID>"), (re.escape(E["WORKDIR"]) + r"[^\s\"']*", "<WORKDIR>"), (r"/home/[^\s\"']+", "<LOCAL_PATH>"),
        (r"\bi-0[0-9a-f]{16}\b", "<INSTANCE_ID>"), (r"\b(ami|snap|vol|eni|sg|subnet|vpc|key)-0[0-9a-f]{8,17}\b", r"<\1-ID>"),
        (r"\bip-(\d{1,3}-){3}\d{1,3}(\.[a-z0-9-]+\.compute\.internal)?", "<HOSTNAME>"), (r"\b(10|172|192)\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", "<PRIVATE_IP>"),
        (r"AAAA[A-Za-z0-9+/]{20,}={0,2}", "<PUBLIC_KEY>"), (r"SHA256:[A-Za-z0-9+/]{43}", "SHA256:<FINGERPRINT>"),
        (r"(pqssh-lab-\w+\s+)[A-Za-z0-9+/]{43}=", r"\1<FINGERPRINT>")]
src, dst = map(pathlib.Path, sys.argv[1:3]); dst.mkdir(parents=True, exist_ok=True)
for p in sorted(x for x in src.iterdir() if x.is_file()):
    t = p.read_text()
    for a, b in SUBS: t = re.sub(a, b, t)
    (dst / p.name).write_text("\n".join(l.rstrip() for l in t.rstrip().splitlines()) + "\n")
