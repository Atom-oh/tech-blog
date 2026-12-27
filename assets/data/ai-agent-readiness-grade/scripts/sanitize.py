#!/usr/bin/env python3
"""Copy result files with account-specific values masked. The same ID always gets the same placeholder.
Usage: EXPECTED_ACCOUNT=... sanitize.py <src_dir> <dst_dir> <file>..."""
import os, pathlib, re, sys

seen = {}
SECRET = r"""(?i)((?:secret[_-]?(?:access[_-]?)?key|aws[_-]?secret|(?:session|security)[_-]?token|x-amz-(?:signature|credential))\\*["']?\s*[:=]\s*\\*["']?)(?!<SECRET>)[A-Za-z0-9/+=%_-]{16,}"""
# What must not be left after masking: a mixed-case 40-character key, or the start of a session token.
LEFT = r"(?<![A-Za-z0-9/+])(?=[A-Za-z0-9/+]*[a-z])(?=[A-Za-z0-9/+]*[A-Z])(?=[A-Za-z0-9/+]*\d)[A-Za-z0-9+/]{40}(?![A-Za-z0-9/+])|(?:IQoJ|FwoG)[A-Za-z0-9/+=%_-]{20,}"
SUBS = [(SECRET, r"\1<SECRET>"), (re.escape(os.environ["EXPECTED_ACCOUNT"]), "<ACCOUNT_ID>"), (r"\b(?:A[SK]IA|AROA)[A-Z0-9]{16,17}\b", "<KEY_ID>"),
        (r"\b(?:10|172|192)\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", "<PRIVATE_IP>"), (r"/home/[^\s\"']+", "<PATH>"), (r"\b[\w.+-]+@(?!example\.com)[\w-]+(?:\.[\w-]+)+", "<EMAIL>"),
        (r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", lambda m: f"<UUID-{seen.setdefault(m[0], len(seen) + 1)}>"),
        (r"\b01[0-9A-HJKMNP-TV-Z]{24}\b", lambda m: f"<ID-{seen.setdefault(m[0], len(seen) + 1)}>")]  # record IDs of AWS Transform


def clean(t):
    for a, b in SUBS: t = re.sub(a, b, t)
    return t


def copy(src, dst, f):
    root = pathlib.Path(src).resolve(); p = root / f
    if p.resolve() != p or root not in p.parents: raise SystemExit(f"{f}: symbolic link or outside {src}")
    t = clean(p.read_text())
    if re.search(LEFT, t): raise SystemExit(f"{f}: looks like a credential, not copied")
    d = pathlib.Path(dst, f); d.parent.mkdir(parents=True, exist_ok=True); d.write_text(t)


if __name__ == "__main__":
    for f in sys.argv[3:]: copy(sys.argv[1], sys.argv[2], f)
