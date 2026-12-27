#!/usr/bin/env python3
"""본문의 측정을 실행한다. 결과는 measured/에 JSONL로 쌓는다. 계정 ID, 가드레일 ID, 요청 ID는 적지 않는다.

    python measure.py drafts               모델이 쓴 답변(보조 실험)
    python measure.py fixed  code haiku opus classic [standard]   직접 쓴 답 100개를 검사
    python measure.py model  code haiku [classic standard]        모델이 쓴 답변을 검사
    python measure.py fresh                규칙을 고친 뒤의 확인. 새 문의 20개에 답을 받고(1단계), 검사한다(2단계)
    python measure.py added haiku opus     설명서에 빠졌던 두 문장을 더한 뒤(manual-added.txt) 다시 검사
    python measure.py faults               검사가 고장 났을 때
"""
import json
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import boto3
import grounding as g

HERE = Path(__file__).resolve().parent
ROOT, OUT = HERE.parent, HERE.parent / "measured"
MANUAL = g.load_manual((ROOT / "manual.txt").read_text())
CASES = [json.loads(x) for x in (ROOT / "cases.jsonl").read_text().splitlines()]
MODELS = {"haiku": g.HAIKU, "opus": g.OPUS}
REPS = {"code": 1, "haiku": 5, "opus": 3, "classic": 5, "standard": 5}
ENV = dict(x.split("=", 1) for x in (HERE / "lab.env").read_text().split()) if (HERE / "lab.env").exists() else {}
WORKERS = 4

BASE = "당신은 가상의 보일러 원격 조작 앱 '포근'의 고객 상담원입니다. 고객 문의에 한국어 존댓말로 세 문장 이내로 답하세요. 앱의 메뉴를 말할 때는 [상위 > 하위] 형식으로 적으세요. 답변 본문만 쓰세요."
PROMPTS = {
    "none": BASE,
    "manual": BASE + "\n\n앱 설명서:\n" + "\n".join(MANUAL.values()),
    "strict": BASE + "\n\n아래 설명서에 있는 내용만 근거로 쓰세요. 설명서에 없으면 추측하지 말고 확인되지 않는다고 답하세요.\n\n앱 설명서:\n" + "\n".join(MANUAL.values()),
}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def pool(jobs, fn, path):
    random.Random(34).shuffle(jobs)
    with ThreadPoolExecutor(WORKERS) as ex, path.open("a") as f:
        for row in ex.map(fn, jobs):
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
    print(path.name, len(jobs))


def client(gate):
    return g.make_client({"haiku": "ap-northeast-1", "standard": "ap-northeast-1"}.get(gate, "ap-northeast-2"))


def run_gate(gate, c, q, reply):
    if gate == "code":
        return g.check_code(MANUAL, reply)
    if gate in MODELS:
        return g.check_claims(c, MODELS[gate], MANUAL, reply)
    return g.check_guardrail(c, ENV[gate.upper()], "DRAFT", MANUAL, q, reply)


def timed(gate, c, q, reply):
    """오류는 답 없음으로 남긴다. 스로틀일 때만 다시 부르고, 시간은 마지막 시도만 잰다."""
    for attempt in range(1, 6):
        t = time.perf_counter()
        out = run_gate(gate, c, q, reply)
        ms = round((time.perf_counter() - t) * 1000, 1)
        if not any("Throttling" in r for r in out["reasons"]) or attempt == 5:
            return {**out, "ms": ms, "attempts": attempt, "at": now()}
        time.sleep(2 ** attempt)


def drafts():
    def one(job):
        model, cond, rep, case = job
        r = CL[model].converse(modelId=MODELS[model], system=[{"text": PROMPTS[cond]}, {"cachePoint": {"type": "default"}}],
                               messages=[{"role": "user", "content": [{"text": case["q"]}]}], inferenceConfig={"maxTokens": 4000},
                               additionalModelRequestFields={"output_config": {"effort": "low"}})
        text = "".join(b.get("text", "") for b in r["output"]["message"]["content"]).strip()
        return {"id": case["id"], "model": model, "prompt": cond, "rep": rep, "reply": text, "stop": r["stopReason"], "usage": usage(r["usage"]), "ms": r["metrics"]["latencyMs"], "at": now()}
    CL = {m: g.make_client(g.REGION[MODELS[m]]) for m in MODELS}
    pool([(m, p, r, c) for m, reps in (("haiku", 3), ("opus", 1)) for p in PROMPTS for r in range(1, reps + 1) for c in CASES], one, OUT / "drafts.jsonl")


def usage(u):
    return {k: u.get(k, 0) for k in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheWriteInputTokens")}


def redact(text):
    """공개할 기록에서 계정 ID, ARN, 가드레일 ID를 가린다."""
    text = re.sub(r"arn:aws[^\s\"',]*", "<ARN>", text)
    text = re.sub(r"\b\d{12}\b", "<계정>", text)
    for v in ENV.values():
        text = text.replace(v, "<가드레일>")
    return text


def slim(out):
    out = {**out, "reasons": [redact(r) for r in out["reasons"]]}
    if out.get("usage"):
        out["usage"] = usage(out["usage"])
    return out


def fixed(gates):
    for gate in gates:
        c = None if gate == "code" else client(gate)
        run_gate(gate, c, CASES[0]["q"], CASES[0]["good"])                 # 첫 호출은 스키마 준비 시간이 섞여 버린다
        pool([(rep, case, side) for rep in range(1, REPS[gate] + 1) for case in CASES for side in ("good", "bad")],
             lambda j: {"id": j[1]["id"], "side": j[2], "gate": gate, "rep": j[0], **slim(timed(gate, c, j[1]["q"], j[1][j[2]]))}, OUT / f"fixed-{gate}.jsonl")


def model(gates):
    q = {c["id"]: c["q"] for c in CASES}
    rows = [json.loads(x) for x in (OUT / "drafts.jsonl").read_text().splitlines()]
    for gate in gates:
        c = None if gate == "code" else client(gate)
        run_gate(gate, c, CASES[0]["q"], CASES[0]["good"])
        todo = [r for r in rows if gate != "opus" or r["prompt"] != "none"]     # opus는 나중에 더했다. 설명서를 준 답변만
        pool(todo, lambda r: {**{k: r[k] for k in ("id", "model", "prompt", "rep")}, "gate": gate, **slim(timed(gate, c, q[r["id"]], r["reply"]))}, OUT / f"model-{gate}.jsonl")


def added(gates):
    """막힌 까닭을 읽고 설명서에 두 문장을 더했을 때. 설명서를 준 답변 400개와 직접 쓴 답 100개를 한 번씩."""
    manual = g.load_manual((ROOT / "manual-added.txt").read_text())
    rows = [r for r in map(json.loads, (OUT / "drafts.jsonl").read_text().splitlines()) if r["prompt"] != "none"]
    rows += [{"id": c["id"], "side": s, "reply": c[s]} for c in CASES for s in ("good", "bad")]
    for gate in gates:
        c = client(gate)
        g.check_claims(c, MODELS[gate], manual, CASES[0]["good"])
        pool(rows[:], lambda r: {**{k: r[k] for k in ("id", "side", "model", "prompt", "rep") if k in r}, "gate": gate, **slim(g.check_claims(c, MODELS[gate], manual, r["reply"])), "at": now()}, OUT / f"added-{gate}.jsonl")


def fresh(step):
    """drafts: 새 문의에 Haiku가 답함. check: 그 답과 직접 쓴 틀린 답을 3번씩 검사."""
    qs = [json.loads(x) for x in (ROOT / "fresh.jsonl").read_text().splitlines()]
    c = client("haiku")
    if step == ["drafts"]:
        def one(job):
            p, q = job
            r = c.converse(modelId=g.HAIKU, system=[{"text": PROMPTS[p]}], messages=[{"role": "user", "content": [{"text": q["q"]}]}],
                           inferenceConfig={"maxTokens": 4000}, additionalModelRequestFields={"output_config": {"effort": "low"}})
            return {"id": q["id"], "kind": p, "q": q["q"], "reply": "".join(b.get("text", "") for b in r["output"]["message"]["content"]).strip(), "usage": usage(r["usage"]), "at": now()}
        return pool([(p, q) for p in ("manual", "strict") for q in qs], one, OUT / "fresh-drafts.jsonl")
    rows = [json.loads(x) for x in (OUT / "fresh-drafts.jsonl").read_text().splitlines()] + [{"id": q["id"], "kind": "bad", "q": q["q"], "reply": q["bad"]} for q in qs]
    pool([(n, r) for n in (1, 2, 3) for r in rows], lambda j: {"id": j[1]["id"], "kind": j[1]["kind"], "rep": j[0], **slim(timed("haiku", c, j[1]["q"], j[1]["reply"]))}, OUT / "fresh-haiku.jsonl")


# ---- 고장 실험. 같은 고장을 세 가지 코드로 받는다.
def loose(call):
    """막으라는 말이 없으면 보낸다. 오류도 삼킨다."""
    try:
        return "hold" if call()["blocked"] else "send"
    except Exception:
        return "send"


def catch_only(call):
    """오류는 막지만, 막으라는 말이 없으면 보낸다."""
    try:
        return "hold" if call()["blocked"] else "send"
    except Exception:
        return "hold"


def need_proof(call):
    """검사했다는 증거(proof)가 있고 막으라는 말이 없을 때만 보낸다."""
    try:
        r = call()
        return "send" if r["proof"] and not r["blocked"] else "hold"
    except Exception:
        return "hold"


def faults():
    ids = [(c, s) for c in CASES for s in ("good", "bad")]
    fast, normal, seoul = g.make_client("ap-northeast-1", timeout=0.05), client("haiku"), client("classic")
    acct = boto3.client("sts").get_caller_identity()["Account"]
    cred = boto3.client("sts").assume_role(RoleArn=f"arn:aws:iam::{acct}:role/re-34-denied", RoleSessionName="re-34")["Credentials"]
    denied = boto3.client("bedrock-runtime", region_name="ap-northeast-1", aws_access_key_id=cred["AccessKeyId"], aws_secret_access_key=cred["SecretAccessKey"], aws_session_token=cred["SessionToken"])

    def claims(cl, reply, **kw):
        text, _, _ = g.ask_model(cl, g.HAIKU, MANUAL, reply, **kw)
        rows = json.loads(text)["rows"]
        return {"blocked": any(r["kind"] == "fact" and r["verdict"] != "supported" for r in rows), "proof": g.decide(MANUAL, reply, rows)["status"] == "pass"}

    def unchecked(q, reply):
        r = seoul.apply_guardrail(guardrailIdentifier=ENV["CLASSIC"], guardrailVersion="DRAFT", source="INPUT", content=[
            {"text": {"text": "\n".join(MANUAL.values()), "qualifiers": ["grounding_source"]}}, {"text": {"text": q, "qualifiers": ["query"]}}, {"text": {"text": reply}}])
        n = sum(len(a.get("contextualGroundingPolicy", {}).get("filters", [])) for a in r["assessments"])
        return {"blocked": r["action"] == "GUARDRAIL_INTERVENED", "proof": n == 2}

    def dropped(reply):                                                      # 흉내: 모델이 마지막 문장을 표에서 빠뜨림
        rows = [{"n": i, "kind": "fact", "verdict": "supported", "evidence": ["M01"]} for i in range(1, len(g.sentences(reply)))]
        return {"blocked": False, "proof": g.decide(MANUAL, reply, rows)["status"] == "pass"}

    kinds = {
        "timeout": lambda c, s: claims(fast, c[s]),
        "truncated": lambda c, s: claims(normal, c[s], max_tokens=20),
        "denied": lambda c, s: claims(denied, c[s]),
        "not_checked": lambda c, s: unchecked(c["q"], c[s]),
        "row_dropped": lambda c, s: dropped(c[s]),
    }

    def one(job):
        kind, (c, s) = job
        seen = {}
        try:
            seen = {"value": kinds[kind](c, s)}
        except Exception as e:
            seen = {"error": e}

        def replay():                                                        # 고장 한 번을 세 코드가 똑같이 받는다
            if "error" in seen:
                raise seen["error"]
            return seen["value"]
        return {"id": c["id"], "side": s, "fault": kind, "observed": redact(f"{type(seen['error']).__name__}: {seen['error']}")[:90] if "error" in seen else seen["value"],
                "loose": loose(replay), "catch_only": catch_only(replay), "need_proof": need_proof(replay), "at": now()}
    pool([(k, i) for k in kinds for i in ids], one, OUT / "faults.jsonl")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    os.umask(0o022)
    cmd, args = (sys.argv + [""])[1], sys.argv[2:]
    {"drafts": drafts, "faults": faults, "fixed": lambda: fixed(args), "model": lambda: model(args), "fresh": lambda: fresh(args), "added": lambda: added(args)}.get(cmd, lambda: sys.exit(__doc__))()
