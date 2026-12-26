#!/usr/bin/env python3
"""Copy the result files that may be public, masked. Usage: (after env.sh) sanitize.py <out dir> <measured dir>
Only files on this list are copied: rounds/ holds names and per-lookup verdicts and must stay private. Lines for CHECK_ALSO names are dropped."""
import os, pathlib, re, sys

E = os.environ; src, dst = map(pathlib.Path, sys.argv[1:3])
SUBS = [(r"\bns-\d+\.awsdns-\d+\.[a-z.]+[a-z]", "ns-0.awsdns-00.com"), (re.escape(E["PUBLIC_ZONE"]), "lab.my-domain.example"), (re.escape(E["TEST_ZONE"]), "private.my-domain.example"), (re.escape(".".join(E["PUBLIC_ZONE"].split(".")[-2:])), "my-domain.example"), (re.escape(E["EXPECTED_ACCOUNT"]), "<ACCOUNT_ID>"),
        (r"\b(i|vpc|subnet|sg|eni)-0[0-9a-f]{16}\b", r"<\1-ID>"), (r"\b(rslvr-[a-z]+)-[0-9a-z]{14,17}\b", r"<\1-ID>"), (r"\b10\.\d+\.\d+\.\d+\b", "<IP>"), (re.escape(E["WORKDIR"]) + r"\S*", "<WORKDIR>")]
DROP = re.compile("|".join([r"^\s*$"] + [re.escape(n) for n in E.get("CHECK_ALSO", "").split()]))
for n in ("demo.txt", "paths-CLOSED.txt", "paths-OPEN.txt", "hunt-logonly.txt", "article-commands.txt", "health.txt", "teardown.txt"):
    if not (src / n).exists(): continue
    t = "\n".join(l.rstrip() for l in (src / n).read_text().splitlines() if not DROP.search(l))
    if n == "article-commands.txt": t = re.sub(r"(# 1\. what is attached now\n)\d+", r"\1(not kept: shared VPC)", t)
    for a, b in SUBS: t = re.sub(a, b, t)
    dst.mkdir(parents=True, exist_ok=True); (dst / n).write_text(t + "\n")
