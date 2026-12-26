#!/usr/bin/env python3
"""From one server's measure.py output to a CPU target for autoscaling.
Usage: pick-target.py r.jsonl --p99-ms 10 --ready-min 5 --growth 5 [--servers 4] [--work web]
  --p99-ms     the latency limit of your service
  --ready-min  minutes from "too busy" to the new server's first answer
  --growth     how fast requests grow meanwhile, percent per minute of the starting rate
  --servers    if given, also survive losing one server out of this many"""
import argparse, json, sys


def levels(path, work): return sorted((r for r in map(json.loads, open(path)) if r["kind"] == "level" and r["work"] == work), key=lambda r: r["offered_rps"])


def cpu_at(rows, rate):
    pts = [(0, 0)] + [(r["offered_rps"], r["server"]["cpu"]) for r in rows]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if rate <= x1: return y0 + (y1 - y0) * (rate - x0) / (x1 - x0)
    return pts[-1][1]


def pick(rows, limit, ready, growth, servers=None):
    ok = None
    for r in rows:                    # stop at the first step over the limit; a later lucky step does not count
        if r["p99_ms"] > limit or r["errors"]: break
        ok = r
    if ok is None: return None
    grow = ok["offered_rps"] / (1 + growth / 100 * ready); lose = ok["offered_rps"] * (servers - 1) / servers if servers else float("inf")
    rate = min(grow, lose)
    return {"max_rps": ok["offered_rps"], "max_cpu": ok["server"]["cpu"], "p99": ok["p99_ms"], "all_ok": ok is rows[-1], "target_rps": rate, "target_cpu": cpu_at(rows, rate), "because": "growth" if grow <= lose else "losing one server"}


def main():
    p = argparse.ArgumentParser(); a = p.add_argument
    a("file"); a("--p99-ms", type=float, required=True); a("--ready-min", type=float, required=True); a("--growth", type=float, required=True); a("--servers", type=int); a("--work", default="web")
    o = p.parse_args()
    if o.servers is not None and o.servers < 2: sys.exit("--servers는 2 이상이어야 합니다")
    rows = levels(o.file, o.work)
    if not rows: sys.exit("단계 측정이 없습니다")
    r = pick(rows, o.p99_ms, o.ready_min, o.growth, o.servers)
    if r is None: sys.exit(f"가장 낮은 단계(CPU {rows[0]['server']['cpu']:.0f}%)에서도 p99가 {rows[0]['p99_ms']:.1f}ms입니다. 확장 기준으로 풀 문제가 아닙니다")
    print(f"지연 한도를 지킨 가장 높은 단계: 초당 {r['max_rps']:,.0f}개, CPU {r['max_cpu']:.0f}%, p99 {r['p99']:.1f}ms" + (" (잰 단계가 모두 한도 안)" if r["all_ok"] else ""))
    why = f"새 서버를 기다리는 {o.ready_min:g}분 동안 분당 {o.growth:g}%씩 늘어남" if r["because"] == "growth" else f"{o.servers}대 중 1대가 멈춤"
    print(f"그 전에 시작해야 하는 지점({why}): 초당 {r['target_rps']:,.0f}개\n확장 기준: CPU {int(r['target_cpu'])}%")


if __name__ == "__main__": main()
