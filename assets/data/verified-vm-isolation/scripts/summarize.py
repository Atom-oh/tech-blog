#!/usr/bin/env python3
"""measured/의 기록을 그림과 본문이 쓰는 summary.json으로 모은다. python3 summarize.py <measured 폴더>"""
import json
import re
import statistics as st
import sys
from pathlib import Path


def summarize(d):
    out = {"verify": {}, "fuzz": {}, "timing": {}}
    for line in (d / "verify.tsv").read_text(encoding="utf-8").splitlines():
        name, plain, strict, result = line.split("\t")
        out["verify"][name] = {"plain": plain == "통과", "no_cheating": strict == "통과", "result": result.split(":: ")[-1]}
    runs = {}
    for f in ("fuzz.tsv", "fuzz-fixed.tsv"):
        for line in (d / f).read_text(encoding="utf-8").splitlines():
            name, text = line.split("\t", 1)
            m = re.match(r"(uniform|edge) seed=(\d+) (?:발견 (\d+)번째|통과 (\d+)번)", text)
            if not m:
                raise SystemExit(f"읽지 못한 줄: {line}")
            runs.setdefault(name, {}).setdefault(m[1], []).append((int(m[3]) if m[3] else None, int(m[4] or 0)))
    for name, kinds in runs.items():
        out["fuzz"][name] = {}
        for kind, rs in kinds.items():
            hit = [a for a, _ in rs if a is not None]
            out["fuzz"][name][kind] = {"seeds": len(rs), "found": len(hit), "first": sorted(hit), "median": st.median(hit) if hit else None,
                                       "clean_ops": sum(b for _, b in rs)}
    for line in (d / "timing.txt").read_text(encoding="utf-8").splitlines():
        name, text = line.split("\t")
        m = re.match(r"seed=(\d+) 안 씀=([\d.]+)us 씀=([\d.]+)us 맞힘=(\d+)/(\d+)", text)
        t = out["timing"].setdefault(name, {"clean_us": [], "used_us": [], "hit": [], "of": 0})
        t["clean_us"].append(float(m[2])); t["used_us"].append(float(m[3])); t["hit"].append(int(m[4])); t["of"] += int(m[5])
    for t in out["timing"].values():
        t["rate"] = sum(t["hit"]) / t["of"]
    return out


if __name__ == "__main__":
    d = Path(sys.argv[1])
    (d / "summary.json").write_text(json.dumps(summarize(d), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
