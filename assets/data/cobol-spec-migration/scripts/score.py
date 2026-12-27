#!/usr/bin/env python3
"""Compile one Java port, run it on every hidden case, and compare with the original's output.

usage: score.py SRC_DIR CASES_DIR OUT_JSON
The generated Java runs in a container with no network that sees copies of the inputs only.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import safetree

JDK = "eclipse-temurin@sha256:a23dfdaf46f0fed2a5332565fe504fc02cfe0149ca68f6a58722ab96020cf68d"
INPUTS, OUTPUTS = ("PARMIN", "RATEIN", "ACCTIN", "TXNIN"), ("ACCTOUT", "REJOUT", "RPTOUT")
JOB = r"""
mkdir /tmp/out && javac -encoding UTF-8 -d /tmp/out $(find /src -name '*.java') >/cases/javac.txt 2>&1 || { echo fail >/cases/COMPILE; exit; }
echo ok >/cases/COMPILE
find /cases -name PARMIN | sort | xargs -P 8 -I{} sh -c 'd=$(dirname {}); timeout 20 java -Xshare:auto -cp /tmp/out Intpost $d >$d/log.txt 2>&1; echo $? >$d/RC'
"""


def score(src, cases):
    safetree.check(src)
    names = sorted(str(p.parent.relative_to(cases)) for p in cases.rglob("PARMIN"))
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        for n in names:
            (tmp / n).mkdir(parents=True)
            for f in INPUTS:
                shutil.copy(cases / n / f, tmp / n / f)
        subprocess.run(["docker", "run", "--rm", "--network", "none", "--cap-drop", "ALL", "--memory", "2g",
                        "-u", f"{shutil.os.getuid()}:{shutil.os.getgid()}", "-v", f"{src.resolve()}:/src:ro",
                        "-v", f"{tmp}:/cases", JDK, "sh", "-c", JOB], check=True)
        compiled = (safetree.read(tmp / "COMPILE") or b"").strip() == b"ok"
        result = {}
        for n in names:
            got, bad = tmp / n, []
            if not compiled:
                result[n] = ["compile"]
                continue
            if safetree.read(got / "RC") != (cases / n / "RC").read_bytes():
                bad.append("RC")
            for f in OUTPUTS:
                want = (cases / n / f).read_bytes() if (cases / n / f).exists() else None
                have = safetree.read(got / f)
                # A run that stops before writing leaves an empty file; treat missing and empty alike.
                if (want or b"") != (have or b""):
                    bad.append(f)
            result[n] = bad
    groups = {}
    for n, bad in result.items():
        g = groups.setdefault(n.split("/")[0], [0, 0])
        g[0] += not bad
        g[1] += 1
    return {"compiled": compiled, "same": {k: f"{a}/{b}" for k, (a, b) in groups.items()},
            "different": {n: b for n, b in result.items() if b}}


if __name__ == "__main__":
    r = score(Path(sys.argv[1]), Path(sys.argv[2]))
    Path(sys.argv[3]).write_text(json.dumps(r, indent=1) + "\n")
    print(json.dumps(r["same"]), " ".join(r["different"]))
