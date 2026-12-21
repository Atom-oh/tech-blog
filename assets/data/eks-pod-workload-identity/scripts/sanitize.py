#!/usr/bin/env python3
"""Copy measurement files with account-specific values masked.
Usage: ACCOUNT_ID=... PROVIDER_HOST=... CA_ID=... WORKDIR=... sanitize.py <dst_dir> <files...>
PROVIDER_HOST is the first label of the provider issuer (https://<PROVIDER_HOST>.workloads.tokens.sts.global.api.aws)."""
import os, re, sys, pathlib

E = os.environ
SUBS = [
    (re.escape(E["ACCOUNT_ID"]), "<ACCOUNT_ID>"),
    (re.escape(E["PROVIDER_HOST"]), "<PROVIDER_ID>"),
    (r"AWPA[A-Z0-9]{17}", "<PROVIDER_RESOURCE_ID>"),
    (r"AWTA[A-Z0-9]{17}", "<TEMPLATE_RESOURCE_ID>"),
    (r"AROA[A-Z0-9]{17}", "<ROLE_ID>"),
    (r"ASIA[A-Z0-9]{16}", "<ACCESS_KEY_ID>"),
    (re.escape(E["CA_ID"]), "<CA_ID>"),
    (r"i-0[0-9a-f]{16}", "<INSTANCE_ID>"),
    (r"(vpc|subnet|sg|lt|nat|vpce|eni)-0[0-9a-f]{8,17}", r"<\1-ID>"),
    (r"[0-9A-F]{32}\.[a-z0-9]{3}\.[a-z0-9-]+\.eks\.amazonaws\.com", "<CLUSTER_ENDPOINT>"),
    (r"\b10\.0\.\d{1,3}\.\d{1,3}\b", "<PRIVATE_IP>"),       # cluster VPC range
    (r"\b10\.254\.\d{1,3}\.\d{1,3}\b", "<WORKSTATION_IP>"),  # workstation VPC range
    (re.escape(E["WORKDIR"]) + r"[^\s\"']*", "<WORKDIR>"),
    (r"IQoJb3JpZ2lu[A-Za-z0-9+/=]+(\.\.\.)?", "<SESSION_TOKEN_REDACTED>"),   # STS session token (also CloudTrail-truncated)
    (r'("(sessionToken|secretAccessKey|ExtendedRequestId)"\s*:\s*")[^"]+', r"\1<REDACTED>"),  # whole JSON value
    (r"\bip-10-\d{1,3}-\d{1,3}-\d{1,3}(\.[a-z0-9-]+\.compute\.internal)?", "<NODE_HOSTNAME>"),
    (r"eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", "<JWT_REDACTED>"),
]


def clean(t):
    for a, b in SUBS:
        t = re.sub(a, b, t)
    return t


if __name__ == "__main__":
    dst = pathlib.Path(sys.argv[1])
    for src in sys.argv[2:]:
        p = pathlib.Path(src)
        (dst / p.name).write_text(clean(p.read_text()))
