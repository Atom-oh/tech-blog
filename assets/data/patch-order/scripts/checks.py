#!/usr/bin/env python3
"""본문의 확인용 숫자 두 가지: 회차별 9.8점 CVE 수, 미러와 NVD 공식 2026년 파일의 CVSS 비교.

사용: python3 -I checks.py <자료 폴더> <nvdcve-2.0-2026.json.gz> <결과 폴더>
공식 파일: https://nvd.nist.gov/feeds/json/cve/2.0/nvdcve-2.0-2026.json.gz
"""
import gzip, importlib.util, json, sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("analyze", Path(__file__).with_name("analyze.py"))
A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)
root, official, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
kev = {v["cveID"]: v["dateAdded"] for v in json.loads((root / "kev.json").read_text())["vulnerabilities"]}
top = {t: sum(A.pick(r["metrics"]) == 9.8 for r in A.snapshot(root, t) if kev.get(r["cve"], "9999") > t) for t in A.ROUNDS}
with gzip.open(official) as f:
    feed = json.load(f)
mirror = {}
with gzip.open(root / "snap" / f"{A.FINAL}.tsv.gz", "rt") as f:
    next(f)
    for line in f:
        c, _, _, m = line.rstrip("\n").split("\t"); mirror[c] = sorted(x.split("|")[0] + x.split("|")[1] + str(float(x.split("|")[3])) for x in m.split(";") if x)
diff = []
for v in feed["vulnerabilities"]:
    c = v["cve"]
    mine = sorted(k[10:] + x["type"] + str(float(x["cvssData"]["baseScore"])) for k, xs in c.get("metrics", {}).items() if k.startswith("cvss") for x in xs)
    if mirror.get(c["id"]) != mine: diff.append(c["id"])
(out / "checks.json").write_text(json.dumps({"cvss_9_8_by_round": top, "official_feed_timestamp": feed["timestamp"], "official_2026_cves": len(feed["vulnerabilities"]),
                                             "mirror_differs": diff}, indent=1) + "\n")
print((out / "checks.json").read_text())
