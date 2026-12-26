#!/usr/bin/env python3
"""매달 1일의 CVSS 순서와 EPSS 순서를 그 뒤 KEV에 오른 CVE로 채점한다. 규칙은 plan.md.

사용: python3 -I analyze.py <자료 폴더> <결과 폴더>
자료 폴더: kev.json, epss/<날짜>.csv.gz, snap/<날짜>.tsv.gz (fetch.sh가 만든다)
"""
import csv, gzip, json, math, random, re, sys
from bisect import bisect_left, bisect_right
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROUNDS = [f"{y}-{m:02d}-01" for y, m in [(2025, m) for m in range(7, 13)] + [(2026, m) for m in range(1, 13)]]
FINAL = "2026-12-26"
END = "2026-12-23"          # KEV 2026.12.23판의 마지막 등재일
RANK = {("V31", "Primary"): 6, ("V31", "Secondary"): 5, ("V30", "Primary"): 4, ("V30", "Secondary"): 3}
GEN = {"V40": 2, "V2": 1}


def pick(metrics, how="rule"):
    """CVSS 하나 고르기. rule: 계획의 우선순위, max: 모든 출처의 최댓값."""
    best = None
    for m in filter(None, metrics.split(";")):
        ver, typ, _, score = m.split("|")
        key = (RANK.get((ver, typ), GEN.get(ver, 0)) if how == "rule" else 0, float(score))
        best = max(best, key) if best else key
    return best[1] if best else None


def band(s):
    return "none" if s is None else "9.0-10" if s >= 9 else "7.0-8.9" if s >= 7 else "4.0-6.9" if s >= 4 else "0.0-3.9"


def snapshot(root, day):
    with gzip.open(root / "snap" / f"{day}.tsv.gz", "rt") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if r["status"] != "Rejected":
                yield r


def caught(score, neg_sorted, k):
    """score를 가진 CVE가 상위 k개에 들어갈 확률(동점은 무작위)."""
    lo, hi = bisect_left(neg_sorted, -score), bisect_right(neg_sorted, -score)
    return min(1.0, max(0.0, (k - lo) / (hi - lo)))


def one_round(args):
    root, i, kev = args
    root, t = Path(root), ROUNDS[i]
    end = ROUNDS[i + 1] if i + 1 < len(ROUNDS) else END
    with gzip.open(root / "epss" / f"{t}.csv.gz", "rt") as f:
        model = f.readline().strip().lstrip("#")
        epss = {r["cve"]: float(r["epss"]) for r in csv.DictReader(f)}
    known = {c for c, d in kev.items() if d <= t}
    new = {c: d for c, d in kev.items() if t < d <= end}
    recent = (date.fromisoformat(t) - timedelta(days=365)).isoformat()
    pool = {r["cve"]: (pick(r["metrics"]), pick(r["metrics"], "max"), epss.get(r["cve"]), r["published"][:10])
            for r in snapshot(root, t) if r["cve"] not in known}
    targets, rounds = {}, {}
    for view, col, keep in (("main", 0, lambda v: True), ("recent365", 0, lambda v: v[3] >= recent), ("cvssmax", 1, lambda v: True)):
        rows = {c: v for c, v in pool.items() if keep(v)}
        cv = {c: -1.0 if v[col] is None else v[col] for c, v in rows.items()}
        ep = {c: -1.0 if v[2] is None else v[2] for c, v in rows.items()}
        cs, es, n = sorted(-x for x in cv.values()), sorted(-x for x in ep.values()), len(rows)
        budgets = {"crit": sum(x >= 9 for x in cv.values()), "high": sum(x >= 7 for x in cv.values()),
                   **{f"{p}%": round(n * p / 100) for p in (1, 5, 10, 20)}}
        rounds[view] = {"n": n, "budgets": budgets, "no_cvss": sum(x < 0 for x in cv.values()),
                        "no_epss": sum(x < 0 for x in ep.values()), "targets": sum(c in rows for c in new)}
        for c in new:
            if c in rows:
                targets.setdefault(c, {"cve": c, "round": t, "added": new[c], "published": rows[c][3],
                                       "cvss": rows[c][0], "epss": rows[c][2]})[view] = {
                    b: (caught(cv[c], cs, k), caught(ep[c], es, k), k / n) for b, k in budgets.items()}
    late = [{"cve": c, "round": t, "added": d} for c, d in new.items() if c not in pool]
    return {"round": t, "until": end, "model": model, "new_kev": len(new), "views": rounds}, list(targets.values()), late


def mcnemar(b, c):
    n, k = b + c, min(b, c)
    return 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def boot(rows, idx, view, budget, seed=20261226, reps=10000):
    """월 단위 부트스트랩 95% 구간."""
    by = {}
    for r in rows:
        a = by.setdefault(r["round"], [0.0, 0]); a[0] += idx(r[view][budget]); a[1] += 1
    cells, rng, out = list(by.values()), random.Random(seed), []
    for _ in range(reps):
        s = rng.choices(cells, k=len(cells)); out.append(sum(x[0] for x in s) / sum(x[1] for x in s))
    out.sort()
    return [round(out[int(reps * .025)], 4), round(out[int(reps * .975)], 4)]


def score(rows, view, budget):
    rows = [r for r in rows if view in r]
    if not rows: return None
    v = [r[view][budget] for r in rows]
    n = len(v); sharp = all(x in (0, 1) for a in v for x in a[:2])
    out = {"targets": n, "cvss": round(sum(a[0] for a in v), 2), "epss": round(sum(a[1] for a in v), 2),
           "random": round(sum(a[2] for a in v), 2)}
    if sharp:
        b, c = sum(a[0] > a[1] for a in v), sum(a[1] > a[0] for a in v)
        out |= {"both": sum(a[0] == a[1] == 1 for a in v), "only_cvss": b, "only_epss": c,
                "neither": sum(a[0] == a[1] == 0 for a in v), "mcnemar_p": mcnemar(b, c)}
    out["ci95"] = {"cvss": boot(rows, lambda a: a[0], view, budget), "epss": boot(rows, lambda a: a[1], view, budget),
                   "diff": boot(rows, lambda a: a[1] - a[0], view, budget)}
    return out


def main():
    root, outdir = Path(sys.argv[1]), Path(sys.argv[2])
    catalog = json.loads((root / "kev.json").read_text())
    entries = {v["cveID"]: v for v in catalog["vulnerabilities"]}
    kev = {c: v["dateAdded"] for c, v in entries.items()}
    with ProcessPoolExecutor(6) as ex:
        res = list(ex.map(one_round, [(str(root), i, kev) for i in range(len(ROUNDS))]))
    rounds, rows, late = [r[0] for r in res], [x for r in res for x in r[1]], [x for r in res for x in r[2]]
    buds = list(rounds[0]["views"]["main"]["budgets"])
    main_ = {b: score(rows, "main", b) for b in buds}
    crit_miss = [r for r in rows if r["main"]["crit"][0] == 0]
    summary = {
        "kev_version": catalog["catalogVersion"], "kev_count": len(kev),
        "rounds": len(rounds), "new_kev_in_rounds": sum(r["new_kev"] for r in rounds),
        "published_after_cut": len(late), "scored_targets": len(rows),
        "targets_no_epss": sum(r["epss"] is None for r in rows), "targets_cvss_band": Counter(band(r["cvss"]) for r in rows),
        "main": main_,
        "cvss_missed_at_crit": {"no_score": sum(r["cvss"] is None for r in crit_miss), "lower_score": sum(r["cvss"] is not None for r in crit_miss)},
        "recent365": {b: score(rows, "recent365", b) for b in buds}, "cvssmax": {b: score(rows, "cvssmax", b) for b in buds},
        "epss_v4": {b: score([r for r in rows if r["round"] < "2026-07"], "main", b) for b in buds},
        "epss_v5": {b: score([r for r in rows if r["round"] >= "2026-07"], "main", b) for b in buds},
        "below7": {b: score([r for r in rows if r["cvss"] is not None and r["cvss"] < 7], "main", b) for b in buds},
    }
    now, everyone = {}, Counter()
    for r in snapshot(root, FINAL):
        s = pick(r["metrics"]); everyone[band(s)] += 1
        if r["cve"] in kev: now[r["cve"]] = s
    years = {}
    for c, d in kev.items():
        years.setdefault(d[:4], Counter())[band(now.get(c))] += 1
    chain = {}
    for c, v in entries.items():
        text = v["shortDescription"].replace("\u2011", "-")
        mates = sorted(set(re.findall(r"CVE-\d{4}-\d{4,}", text)) - {c})
        if mates and re.search(r"chain|conjunction|combined with", text, re.I): chain[c] = mates
    summary["severity_now"] = {"kev": Counter(band(now.get(c)) for c in kev), "kev_missing_in_nvd": sum(c not in now for c in kev),
                               "all_cve": everyone, "kev_by_year": dict(sorted(years.items())),
                               "kev_chain_text": Counter(band(now.get(c)) for c in chain)}
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n")
    (outdir / "rounds.json").write_text(json.dumps(rounds, ensure_ascii=False, indent=1) + "\n")
    with open(outdir / "targets.tsv", "w") as f:
        f.write("round\tcve\tkev_added\tpublished\tcvss_at_cut\tepss_at_cut\tcvss_top_crit\tepss_top_crit\n")
        for r in sorted(rows, key=lambda r: (r["round"], r["cve"])):
            a = r["main"]["crit"]
            f.write("\t".join(str("" if x is None else x) for x in (r["round"], r["cve"], r["added"], r["published"], r["cvss"], r["epss"], int(a[0]), int(a[1]))) + "\n")
        for r in sorted(late, key=lambda r: (r["round"], r["cve"])):
            f.write(f"{r['round']}\t{r['cve']}\t{r['added']}\tafter_cut\t\t\t\t\n")
    with open(outdir / "kev-chain.tsv", "w") as f:
        f.write("cve\tcvss_now\tpartners\n")
        for c in sorted(chain): f.write(f"{c}\t{'' if now.get(c) is None else now[c]}\t{','.join(chain[c])}\n")


if __name__ == "__main__":
    main()
