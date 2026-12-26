#!/usr/bin/env python3
"""사후 탐색(계획에 없던 계산): 두 신호를 섞은 순서, 공개부터 KEV 등재까지 걸린 날.

사용: python3 -I explore.py <자료 폴더> <결과 폴더>
"""
import gzip, csv, importlib.util, json, statistics, sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from pathlib import Path

spec = importlib.util.spec_from_file_location("analyze", Path(__file__).with_name("analyze.py"))
A = importlib.util.module_from_spec(spec); spec.loader.exec_module(A)


def one(args):
    root, i, kev = args
    root, t = Path(root), A.ROUNDS[i]
    end = A.ROUNDS[i + 1] if i + 1 < len(A.ROUNDS) else A.END
    with gzip.open(root / "epss" / f"{t}.csv.gz", "rt") as f:
        f.readline(); epss = {r["cve"]: float(r["epss"]) for r in csv.DictReader(f)}
    pool = {r["cve"]: (A.pick(r["metrics"]) or -1.0, epss.get(r["cve"], -1.0)) for r in A.snapshot(root, t)
            if not (r["cve"] in kev and kev[r["cve"]] <= t)}
    new = [c for c, d in kev.items() if t < d <= end and c in pool]
    n = len(pool)
    ks = {"1%": round(n * .01), "5%": round(n * .05), "10%": round(n * .1), "crit": sum(v[0] >= 9 for v in pool.values()),
          "high": sum(v[0] >= 7 for v in pool.values())}
    # 동점이 결과를 흔들지 않게 마지막 기준은 CVE 번호로 고정한다
    by_c = sorted(pool, key=lambda c: (-pool[c][0], -pool[c][1], c))
    by_e = sorted(pool, key=lambda c: (-pool[c][1], -pool[c][0], c))
    seen, turns = set(), []
    for a, b in zip(by_c, by_e):
        for c in (a, b):
            if c not in seen: seen.add(c); turns.append(c)
    out = {}
    for name, order in (("cvss_then_epss", by_c), ("epss_then_cvss", by_e), ("take_turns", turns)):
        pos = {c: j for j, c in enumerate(order)}
        out[name] = {b: sum(pos[c] < k for c in new) for b, k in ks.items()}
    return len(new), out


def main():
    root, outdir = Path(sys.argv[1]), Path(sys.argv[2])
    kev = {v["cveID"]: v["dateAdded"] for v in json.loads((root / "kev.json").read_text())["vulnerabilities"]}
    with ProcessPoolExecutor(6) as ex:
        res = list(ex.map(one, [(str(root), i, kev) for i in range(len(A.ROUNDS))]))
    mix = {}
    for _, o in res:
        for name, b in o.items():
            for k, v in b.items(): mix.setdefault(name, {}).setdefault(k, 0); mix[name][k] += v
    pub = {r["cve"]: r["published"][:10] for r in A.snapshot(root, A.FINAL)}
    lag = {c: (date.fromisoformat(d) - date.fromisoformat(pub[c])).days for c, d in kev.items() if A.ROUNDS[0] < d <= A.END and c in pub}
    v = sorted(lag.values())
    late = [lag[r["cve"]] for r in csv.DictReader(open(outdir / "targets.tsv"), delimiter="\t") if r["published"] == "after_cut"]
    dist = lambda x: {"n": len(x), "median_days": statistics.median(x), "le0": sum(d <= 0 for d in x), "le1": sum(d <= 1 for d in x),
                      "le7": sum(d <= 7 for d in x), "le30": sum(d <= 30 for d in x), "gt365": sum(d > 365 for d in x)}
    out = {"note": "사후 탐색. 판정에 쓰지 않는다.", "targets": sum(r[0] for r in res), "mixed_orders": mix,
           "publish_to_kev_days": {"all": dist(v), "published_after_cut": dist(late)}}
    (outdir / "explore.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n"); print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
