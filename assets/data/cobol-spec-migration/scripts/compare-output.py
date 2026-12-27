#!/usr/bin/env python3
"""Compare fixed-length record files written by an old program and its replacement.

usage: compare-output.py OLD NEW --lrecl 80 [--fields NO:1:8,BALANCE:21:11] [--max 10]
Positions start at 1, as in a COBOL record layout. Exit code: 0 same, 1 different, 2 cannot compare.
"""
import argparse
import sys
from pathlib import Path


def fields(text):
    out = []
    for part in filter(None, (text or "").split(",")):
        name, start, length = part.split(":")
        if int(start) < 1 or int(length) < 1:
            raise ValueError(part)
        out.append((name, int(start) - 1, int(length)))
    return out


def show(b):
    return "[" + "".join(chr(c) if 32 <= c < 127 else f"\\x{c:02x}" for c in b) + "]"


def differences(old, new, lrecl, layout=()):
    """Yield (record number, what, old bytes, new bytes); a missing record is None."""
    n = max(-(-len(old) // lrecl), -(-len(new) // lrecl))
    for i in range(n):
        a, b = old[i * lrecl:(i + 1) * lrecl], new[i * lrecl:(i + 1) * lrecl]
        if a == b:
            continue
        if not a or not b:
            yield i + 1, "record", a or None, b or None
            continue
        named, covered = False, set()
        for name, s, w in layout:
            covered.update(range(s, s + w))
            if a[s:s + w] != b[s:s + w]:
                named = True
                yield i + 1, name, a[s:s + w], b[s:s + w]
        rest = [k for k in range(max(len(a), len(b))) if a[k:k + 1] != b[k:k + 1] and k not in covered]
        if rest or not named:
            lo, hi = rest[0], rest[-1] + 1
            yield i + 1, f"bytes {lo + 1}-{hi}", a[lo:hi], b[lo:hi]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("old", type=Path)
    p.add_argument("new", type=Path)
    p.add_argument("--lrecl", type=int, required=True)
    p.add_argument("--fields", default="")
    p.add_argument("--max", type=int, default=10)
    a = p.parse_args()
    try:
        old, new, layout = a.old.read_bytes(), a.new.read_bytes(), fields(a.fields)
        if a.lrecl < 1:
            raise ValueError("--lrecl must be 1 or more")
    except (OSError, ValueError) as e:
        print(f"cannot compare: {e}", file=sys.stderr)
        return 2
    if len(old) % a.lrecl:
        print(f"cannot compare: {a.old} is {len(old)} bytes, not a multiple of {a.lrecl}", file=sys.stderr)
        return 2
    found = list(differences(old, new, a.lrecl, layout))
    total = max(-(-len(old) // a.lrecl), -(-len(new) // a.lrecl))
    for rec, what, x, y in found[:a.max]:
        print(f"record {rec} {what}: old {show(x) if x is not None else 'missing'}"
              f" new {show(y) if y is not None else 'missing'}")
    bad = len({f[0] for f in found})
    print(f"{total - bad} of {total} records same")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
