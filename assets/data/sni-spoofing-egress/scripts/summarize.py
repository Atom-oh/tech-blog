#!/usr/bin/env python3
"""원자료(raw/*.jsonl, 방화벽 로그)를 집계한다. 사용법: summarize.py <raw 폴더> [방화벽 로그 폴더] > summary.json"""
import collections, gzip, json, statistics, sys
from datetime import datetime
from pathlib import Path


def rows(p):
    op = gzip.open if p.suffix == ".gz" else open
    with op(p, "rt", encoding="utf-8") as f: return [json.loads(x) for x in f if x.strip()]


def sec(s):
    return datetime.strptime(s[:19] + "+0000", "%Y-%m-%dT%H:%M:%S%z").timestamp()


def table(rs, *keys):
    c = collections.defaultdict(collections.Counter)
    for r in rs: c[" | ".join(str(r.get(k)) for k in keys)][r["out"]] += 1
    return {k: dict(v) for k, v in sorted(c.items())}


raw = Path(sys.argv[1]); R = {p.name.split(".")[0]: rows(p) for p in sorted(raw.glob("*.jsonl*"))}
tls = lambda n: [r for r in R.get(n, []) if r.get("kind") == "tls"]
S = {"rows": {k: len(v) for k, v in R.items()}, "matrix": {}, "certs": {}}
# badssl.com은 막지 않은 조건에서도 응답이 늦거나 끊겨 판정에서 뺀다. 같은 사례는 example.com으로 다시 잰 shared에 있다
bad = [r for n in R if n.startswith("matrix") for r in tls(n) if r["sni"].endswith("badssl.com")]
m = [r for n in R if n.startswith(("matrix", "shared")) for r in tls(n) if not r["sni"].endswith("badssl.com")]
S["excluded_badssl"] = table(bad, "case", "cond")
S["matrix"] = table(m, "case", "cond"); S["matrix_by_dest"] = table([r for r in m if r.get("dest")], "case", "dest", "cond")
S["certs"] = {k: dict(v) for k, v in (lambda c: ([c[f"{r['case']} | {r.get('dest', '')}"].update([r["cert"]]) for r in m if r["out"] == "reached"], c)[1])(collections.defaultdict(collections.Counter)).items()}
# VPC의 DNS가 그 전에 답한 적 있는 IP인지. 여러 실험에 걸쳐 시각 순서로 센다(다른 서버의 조회는 알 수 없다)
first = {}
for r in sorted((r for n in R for r in R[n] if r.get("kind") == "dns" and r.get("server") != "8.8.8.8"), key=lambda r: r["t"]):
    for ip in r["ips"]: first.setdefault(ip, r["t"])
f = [r for n in R if n.startswith("fresh") for r in tls(n)]
for r in f: r["new_ip"] = 0 <= sec(r["t"]) - sec(first[r["ip"]]) <= 1
S["fresh"] = {"by": table(f, "new_ip", "cond"), "ips": len({r["ip"] for r in f}), "min_gap_ms": {c: min(r["gap_ms"] for r in f if r["cond"] == c and r["new_ip"]) for c in ("policy", "rule") if f}}
o = [r for n in R if n.startswith("otherdns") for r in tls(n)]
for r in o: r["known"] = "VPC DNS가 답한 적 있는 IP" if first.get(r["ip"], "9") < r["t"] else "답한 적 없는 IP"
S["otherdns"] = {"by": table(o, "case", "cond"), "by_known": table([r for r in o if r["case"] == "otherdns"], "known", "cond"),
                 "round2_known_only_from_hours_ago": sum(r["cond"] == "policy" and r["out"] == "reached" and r["case"] == "otherdns" and first.get(r["ip"], "9")[11:13] == "03" for r in tls("otherdns-2"))}
x = R.get("race-1", [])
S["race"] = {"first_try": dict(collections.Counter(r["tries"][0][1] for r in x)), "gap_ms": [min(r["tries"][0][0] for r in x), max(r["tries"][0][0] for r in x)] if x else []}
S["switch"] = {n: {"last_reached": max(r["t"] for r in R[n] if r["out"] == "reached"), "first_block": min(r["t"] for r in R[n] if r["out"] == "blocked-syn")} for n in R if n.startswith("switch")}
S["pre_all"] = table([r for n in R if n.startswith("pre") for r in R[n] if r.get("out")], "case", "cond")
h = [r for n in R if n.startswith("hold") for r in tls(n) if r["name"] != "t1-1.hold.re-14.internal"]   # t1-1은 관찰 도중에 손으로 한 번 조회해 뺀다
S["hold"] = {}
for name in sorted({r["name"] for r in h}):
    x = [r for r in h if r["name"] == name]; e = {"ttl": x[0]["ttl"], "every": x[0]["every"], "open": table([r for r in x if r["cond"] == "open"], "cond")}
    for c in ("policy", "iponly"):
        y = [r for r in x if r["cond"] == c]; ok = [r["age"] for r in y if r["out"] == "reached"]; no = [r["age"] for r in y if r["out"].startswith("blocked")]
        e[c] = {"n": len(y), "last_ok_s": max(ok, default=None), "first_block_s": min(no, default=None), "ok_after_block": sum(a > min(no) for a in ok) if no else 0, "out": dict(collections.Counter(r["out"] for r in y))}
    S["hold"][name] = e
for n in R:
    if n.split("-")[0] in ("pre", "far", "cname", "ech", "bucket"): S[n] = table([dict(r, dest=r.get("dest") or r.get("inner") or r.get("ip")) for r in R[n] if r.get("out")], "case", "dest", "cond")
b = raw / "bucket.txt"
if b.exists(): S["bucket_http"] = {f"{x[1]} | {x[0]}": {x[3]: int(x[2])} for x in (l.split() for l in b.read_text(encoding="utf-8").splitlines()) if len(x) == 4}
if len(sys.argv) > 2:   # 탐침의 (출발 IP, 출발 포트)와 방화벽 로그를 맞춘다
    ev = collections.defaultdict(list)
    for p in Path(sys.argv[2]).rglob("*.gz"):
        for x in rows(p): e = x["event"]; ev[(e.get("src_ip"), e.get("src_port"), e.get("dest_ip"))].append(e)
    c = collections.Counter(); g = collections.defaultdict(collections.Counter)
    extra = [r for n in R if n.startswith(("pre", "far", "cname", "otherdns", "ech")) for r in R[n] if r.get("out")]
    for r in m + f + h + extra:
        e = [x for x in ev.get((r["src"], r.get("port"), r["ip"]), []) if abs(sec(r["t"]) - sec(x.get("netflow", {}).get("start") or x["timestamp"])) < 6]
        c["찾음" if e else "없음"] += 1
        v = {y["route53_resolved_ip"] for x in e for y in (x, x.get("netflow", {})) if "route53_resolved_ip" in y}
        g[f"{r['case']} | {r['cond']} | {r['out']}"][f"resolved={sorted(map(str, v))} types={sorted({x['event_type'] for x in e})} sig={sorted({x['alert'].get('signature', '') for x in e if 'alert' in x})}"] += 1
    S["log_match"] = {"count": dict(c), "by": {k: dict(v) for k, v in sorted(g.items())}}
json.dump(S, sys.stdout, ensure_ascii=False, indent=1)
