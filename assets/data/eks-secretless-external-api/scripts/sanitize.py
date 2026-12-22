#!/usr/bin/env python3
"""Copy files with account-specific values masked. Usage: ACCOUNT_ID=.. VPC_NAME=.. PROVIDER_HOST=.. WORKDIR=.. sanitize.py <dst_dir> <files...>
PROVIDER_HOST is the first label of the provider issuer (https://<PROVIDER_HOST>.workloads.tokens.sts.global.api.aws)."""
import os, pathlib, re, sys
E = os.environ
SUBS = [
    (re.escape(E["VPC_NAME"]), "<VPC_NAME>"), (r"[A-Za-z]+NetworkStack/[A-Za-z]+Vpc/", "<VPC_STACK>/"), (r"\$HOME/\.tmp/[^\s\"'}]*", "aws"),
    (re.escape(E["ACCOUNT_ID"]), "<ACCOUNT_ID>"), (re.escape(E["PROVIDER_HOST"]), "<PROVIDER_ID>"),
    (r"AWPA[A-Z0-9]{17}", "<PROVIDER_RESOURCE_ID>"), (r"AWTA[A-Z0-9]{17}", "<TEMPLATE_RESOURCE_ID>"), (r"AROA[A-Z0-9]{17}", "<ROLE_ID>"), (r"ASIA[A-Z0-9]{16}", "<ACCESS_KEY_ID>"),
    (r"\bi-0[0-9a-f]{16}", "<INSTANCE_ID>"), (r"\b(vpc|subnet|sg|lt|nat|vpce|eni|vol)-0[0-9a-f]{8,17}", r"<\1-ID>"), (r"\ba-[a-z0-9]{17}\b", "<ASSOCIATION_ID>"),
    (r"[0-9A-F]{32}\.[a-z0-9]{3}\.[a-z0-9-]+\.eks\.amazonaws\.com", "<CLUSTER_ENDPOINT>"),
    (r"\bip-10-\d{1,3}-\d{1,3}-\d{1,3}(\.[a-z0-9-]+\.compute\.internal)?", "<NODE_HOSTNAME>"),
    (r"\b10\.0\.\d{1,3}\.\d{1,3}\b", "<PRIVATE_IP>"), (r"\b10\.254\.\d{1,3}\.\d{1,3}\b", "<WORKSTATION_IP>"),
    (re.escape(E["WORKDIR"]) + r"[^\s\"']*", "<WORKDIR>"), (r"/home/[a-z]+/[^\s\"']*", "<WORKDIR>"),
    (r"IQoJb3JpZ2lu[A-Za-z0-9+/=]+(\.\.\.)?", "<SESSION_TOKEN_REDACTED>"),
    (r'("(sessionToken|secretAccessKey|ExtendedRequestId)"\s*:\s*")[^"]+', r"\1<REDACTED>"),
    (r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]*", "<JWT_REDACTED>"), (r"ep07key_[0-9a-f]+", "ep07key_<REDACTED>"),
    (r"(DeletionTaskId[^:]*: *\\*\")[A-Za-z0-9+/=]+", r"\1<DELETION_TASK_ID>"),
    (r"(from container metadata: \[)[0-9a-f-]+\]?", r"\1<REQUEST_ID>]"),
]
def clean(t):
    for a, b in SUBS: t = re.sub(a, b, t)
    return t
if __name__ == "__main__":
    dst = pathlib.Path(sys.argv[1]); dst.mkdir(parents=True, exist_ok=True)
    for p in map(pathlib.Path, sys.argv[2:]): (dst / p.name).write_text(clean(p.read_text()))
