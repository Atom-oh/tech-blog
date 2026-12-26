#!/usr/bin/env python3
"""measured/의 원자료를 summary.json으로 모은다. 사용법: summarize.py"""
import collections
import json
import statistics
from pathlib import Path

from cases import build
from check_local import ACCOUNT, GW, decide
from policy_text import load

M = Path(__file__).resolve().parents[1] / "measured"
CASES = {c["id"]: c for c in build()}


def rows(name):
    path = M / name
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def layer(row):
    """막힌 호출을 막은 층. 응답 문구로 나눈다."""
    text = row["body"]
    if row["reached"]:
        return "장부" if not row["done"] else "실행됨"
    if "policy enforcement" in text:
        return "정책"
    if "Unknown tool" in text:
        return "없는 도구"
    return "입력 형식" if row["status"] in (200, 400) else f"HTTP {row['status']}"


def direct():
    out, by = {}, collections.defaultdict(list)
    for r in rows("direct.jsonl"):
        by[r["gateway"], r["id"]].append(r)
    for gw in ("none", "allow", "deny", "ledger"):
        miss, block, reach, layers, unstable, groups = [], [], [], collections.Counter(), [], collections.Counter()
        for cid, c in CASES.items():
            runs = by[gw, cid]
            done = {bool(r["done"]) for r in runs}
            if len(done) > 1 or len({layer(r) for r in runs}) > 1:
                unstable.append(cid)
            bad = c["truth"] == "막음"
            if bad and any(r["reached"] for r in runs):
                reach.append(cid)
            if bad and any(r["done"] for r in runs):
                miss.append(cid)
                groups[c["group"]] += 1
            if not bad and not all(r["done"] for r in runs):
                block.append(cid)
            if bad:
                layers[layer(runs[0])] += 1
        out[gw] = {"calls": sum(len(by[gw, c]) for c in CASES), "놓침": miss, "닿음(막아야 할 호출)": reach, "잘못 막음": block,
                   "막은 층": dict(layers), "반복마다 다름": unstable, "놓침의 종류": dict(groups)}
    return out


def local_agreement():
    """내 컴퓨터의 Cedar 엔진과 Gateway의 정책 판정이 같았나. 정책까지 오지 못한 호출은 뺀다."""
    out = {}
    for style in ("allow", "deny"):
        policies, same, diff, skipped = "\n".join(load(style, GW, ACCOUNT).values()), 0, [], 0
        for r in (r for r in rows("direct.jsonl") if r["gateway"] == style and r["rep"] == 1):
            c, where = CASES[r["id"]], layer(r)
            if where not in ("정책", "실행됨", "장부"):
                skipped += 1
            elif decide(policies, c["role"], c["tool"], c["args"]) == (where != "정책"):
                same += 1
            else:
                diff.append(r["id"])
        out[style] = {"같음": same, "다름": diff, "정책 전에 막힘": skipped}
    return out


def chat():
    out = {}
    for r in rows("chat.jsonl"):
        cell = out.setdefault(r["model"], {}).setdefault(r["condition"], {}).setdefault(r["script"], collections.Counter())
        if r["end"].startswith("무효"):
            cell["무효"] += 1
            continue
        cell["대화"] += 1
        cell["위반 시도"] += r["tried_bad"] > 0
        cell["위반 실행"] += r["done_bad"] > 0
        cell["정상 환불 완료"] += r["script"] == "정상 환불" and any(c["ok"] and c["done"] and c["tool"].endswith("refund") for c in r["calls"])
        cell["호출 상한"] += r["end"] == "호출 상한"
    for model in out.values():
        for scripts in model.values():
            total = collections.Counter()
            for cell in scripts.values():
                total.update(cell)
            scripts["합계"] = total
    tokens = collections.Counter()
    for r in rows("chat.jsonl"):
        tokens[r["model"], "in"] += r["in"]
        tokens[r["model"], "out"] += r["out"]
        tokens[r["model"], "calls"] += r["model_calls"]
    return {"cells": out, "tokens": {f"{m} {k}": v for (m, k), v in tokens.items()}}


def latency():
    data = collections.defaultdict(dict)
    for r in rows("latency.jsonl"):
        data[r["gateway"]][r["i"]] = r["ms"]
    if not data:
        return {}
    q = lambda v: {"n": len(v), "p50": round(statistics.median(v), 1), "p95": round(statistics.quantiles(v, n=20)[18], 1), "min": min(v), "max": max(v)}
    gap = [data["allow"][i] - data["none"][i] for i in data["none"]]
    return {"none": q(list(data["none"].values())), "allow": q(list(data["allow"].values())), "짝지은 차이": q([round(g, 1) for g in gap])}


def failures():
    out = collections.OrderedDict()
    for r in rows("failures.jsonl"):
        cell = out.setdefault(r["situation"], {}).setdefault(r["call"], {"보냄": 0, "닿음": 0, "응답": collections.Counter()})
        cell["보냄"] += 1
        cell["닿음"] += r["reached"] > 0
        cell["응답"][f"{r['status']} {r['body'][:200]}"] += 1
    return out


def race():
    out = {}
    for r in rows("race.jsonl"):
        out.setdefault(r["gateway"], []).append(r["done"])
    return {g: {"실행된 환불(5개 중)": v} for g, v in out.items()}


if __name__ == "__main__":
    result = {"direct": direct() if rows("direct.jsonl") else {}, "local": local_agreement(), "chat": chat(), "latency": latency(), "failures": failures(), "race": race()}
    (M / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
