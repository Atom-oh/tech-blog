#!/usr/bin/env python3
"""점수와 정답이 있는 CSV에서 우리 손해액에 맞는 기준값을 고른다. Python 3.9 이상, 설치할 것 없음.

  python3 threshold.py 지난달.csv --miss 100 --block 1
  python3 threshold.py 지난달.csv --check 이번달.csv --miss 100 --block 1 --review 0.5

CSV에는 score(높을수록 의심)와 label(사기 1, 정상 0) 열이 있어야 한다. .gz도 읽는다.
기준값은 첫 파일에서만 고르고, --check 파일에는 그대로 적용한다. 손해액의 단위는 셋이 같으면 무엇이든 된다.
"""
import argparse
import csv
import gzip
import math
import sys


def read(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    rows = []
    with opener(path, "rt", encoding="utf-8-sig", newline="") as f:
        for n, r in enumerate(csv.DictReader(f), 2):
            try:
                s, y = float(r["score"]), int(float(r["label"]))
            except (KeyError, TypeError, ValueError):
                sys.exit(f"{path} {n}번째 줄: score와 label 열에 숫자가 있어야 합니다")
            if not math.isfinite(s) or y not in (0, 1):
                sys.exit(f"{path} {n}번째 줄: score는 유한한 수, label은 0이나 1이어야 합니다")
            rows.append((s, y))
    if not any(y for _, y in rows) or all(y for _, y in rows):
        sys.exit(f"{path}: 사기와 정상이 모두 있어야 기준값을 고를 수 있습니다")
    return rows


def choose(rows, miss, block, review=None, human=1.0):
    """(거절 기준, 확인 기준)을 돌려준다. 점수가 거절 기준 이상이면 거절, 확인 기준 이상이면 사람이 확인, 나머지는 통과.

    review가 None이면 두 갈래라서 두 기준이 같다. 점수가 높은 거래부터 거절 → 확인 → 통과로 칸을 옮기며 손해의 합을 가장 작게 한다."""
    ordered = sorted(rows, reverse=True)
    look = (lambda y: math.inf) if review is None else (lambda y: review + (1 - human) * (miss if y else block))
    rejecting = 0.0                       # 여기까지 모두 거절한 손해
    hi = math.inf
    reviewing, start = math.inf, math.inf # 여기까지 거절 뒤 확인으로 넘어간 손해와 그때의 거절 기준
    passing = sum(miss for _, y in ordered if y)
    best = (passing, math.inf, math.inf)
    i = 0
    while i < len(ordered):
        s = ordered[i][0]
        if rejecting < reviewing:         # 확인 칸을 여기서 새로 시작하는 편이 싸면 옮긴다
            reviewing, start = rejecting, hi
        while i < len(ordered) and ordered[i][0] == s:
            y = ordered[i][1]
            rejecting += 0 if y else block
            reviewing += look(y)
            passing -= miss if y else 0
            i += 1
        hi = s
        for cost, h in ((rejecting, s), (reviewing, start)):
            if cost + passing < best[0] - 1e-9:
                best = (cost + passing, h, s)
    return best[1], best[2]


def count(rows, hi, lo):
    c = dict(n=len(rows), fraud=0, caught=0, blocked=0, seen_fraud=0, seen_good=0)
    for s, y in rows:
        c["fraud"] += y
        if s >= hi:
            c["caught" if y else "blocked"] += 1
        elif s >= lo:
            c["seen_fraud" if y else "seen_good"] += 1
    c["missed"] = c["fraud"] - c["caught"] - c["seen_fraud"]
    return c


def cost(c, miss, block, review, human):
    total = miss * c["missed"] + block * c["blocked"]
    if c["seen_fraud"] + c["seen_good"]:
        total += (review or 0) * (c["seen_fraud"] + c["seen_good"]) + (1 - human) * (miss * c["seen_fraud"] + block * c["seen_good"])
    return total


def report(name, rows, plans, a):
    fraud = sum(y for _, y in rows)
    print(f"\n[{name}] 거래 {len(rows):,}건, 사기 {fraud:,}건. 아래는 1만 건당")
    for label, hi, lo in plans:
        c = count(rows, hi, lo)
        k = 1e4 / c["n"]
        seen = c["seen_fraud"] + c["seen_good"]
        wrong = 1 - a.human           # 사람이 틀린 몫도 건수에 넣는다
        print(f"  {label}: 놓친 사기 {(c['missed'] + wrong * c['seen_fraud']) * k:.1f} · 잘못 막은 정상 {(c['blocked'] + wrong * c['seen_good']) * k:.1f}" + (f" · 사람이 확인 {seen * k:.1f}" if lo < hi else "") + f" · 손해 {cost(c, a.miss, a.block, a.review, a.human) * k:,.0f}")
    if fraud < 100:
        print("  주의: 사기가 100건보다 적어 결과가 크게 흔들립니다")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("pick", help="기준값을 고를 자료")
    p.add_argument("--check", help="고른 기준값을 그대로 적용해 볼, 더 나중의 자료")
    p.add_argument("--miss", type=float, required=True, help="사기 하나를 놓친 손해")
    p.add_argument("--block", type=float, required=True, help="정상 하나를 잘못 막은 손해")
    p.add_argument("--review", type=float, help="사람이 하나를 확인하는 비용. 적으면 세 갈래로 나눈다")
    p.add_argument("--human", type=float, default=1.0, help="사람이 맞게 판정하는 비율(기본 1.0)")
    a = p.parse_args(argv)
    if a.miss <= 0 or a.block <= 0 or (a.review is not None and a.review < 0) or not 0 <= a.human <= 1:
        p.error("손해는 0보다 크고, 확인 비용은 0 이상, --human은 0과 1 사이여야 합니다")
    rows = read(a.pick)
    one, _ = choose(rows, a.miss, a.block)
    plans = [("모두 통과", math.inf, math.inf), ("기준값 하나", one, one)]
    print(f"기준값 하나: {one:.4g} 이상이면 거절" if one < math.inf else "기준값 하나: 아무것도 막지 않는 편이 쌉니다")
    if a.review is not None:
        hi, lo = choose(rows, a.miss, a.block, a.review, a.human)
        plans.append(("세 갈래", hi, lo))
        if lo == hi:
            print("세 갈래: 이 비용이면 사람에게 보내지 않는 편이 쌉니다")
        else:
            print(f"세 갈래: {lo:.4g} 이상이면 사람이 확인" + (f", {hi:.4g} 이상이면 거절" if hi < math.inf else ", 자동 거절 없음"))
    report("고른 자료", rows, plans, a)
    if a.check:
        report("나중 자료", read(a.check), plans, a)


if __name__ == "__main__":
    main()
