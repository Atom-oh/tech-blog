#!/usr/bin/env python3
"""Mask account, resource names, addresses and paths in the text files that are published.  sanitize.py <in> <out>   (after env.sh)"""
import os, pathlib, re, sys
E = os.environ
SUBS = [(re.escape(E["EXPECTED_ACCOUNT"]), "<ACCOUNT_ID>"), (r"\b(i|vpc|subnet|sg|eni|pl)-0?[0-9a-f]{8,17}\b", r"<\1-ID>"), (r"\bcluster-[A-Z0-9]{20,}\b", "<CLUSTER_RESOURCE_ID>"),
        (r"\b(cluster-|cluster-ro-)?c[a-z0-9]{11}(?=\.[a-z0-9-]+\.rds\.amazonaws)", r"\1xxxxxxxxxxxx"), (r"\b10\.\d+\.\d+\.\d+\b", "<IP>"), (r"\b(re-22-ccm)-[0-9a-f]{10}\b", r"\1-<ID>"),
        (r"rds!cluster-[0-9a-zA-Z-]+", "rds!cluster-<ID>"), (r"/home/[^\s'\"]+", "<PATH>")]
t = pathlib.Path(sys.argv[1]).read_text()
for a, b in SUBS: t = re.sub(a, b, t)
pathlib.Path(sys.argv[2]).write_text("\n".join(l.rstrip() for l in t.splitlines()) + "\n")
