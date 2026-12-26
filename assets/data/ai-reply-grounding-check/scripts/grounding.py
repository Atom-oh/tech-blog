#!/usr/bin/env python3
"""답변을 보내기 전에 문장마다 설명서의 근거를 대조한다.

    python grounding.py manual.txt reply.txt

manual.txt는 한 줄에 "M01 문장" 하나씩. 종료 코드: 통과 0, 막음 10, 확인 불가 30.
확인 불가(시간 초과, 깨진 응답, 권한 오류, 빠진 문장)는 통과가 아니다.
"""
import argparse
import json
import re
import sys

import boto3
from botocore.config import Config

HAIKU, OPUS = "jp.anthropic.claude-haiku-5-5", "anthropic.claude-opus-5-5"   # 일본 안에서 처리 / 서울 안에서 처리
REGION = {HAIKU: "ap-northeast-1", OPUS: "ap-northeast-2"}
MENU = re.compile(r"\[[^\[\]]+ > [^\[\]]+\]")
NUMBER = re.compile(r"(?<![-\w.])\d+(?:\.\d+)?\s?(?:GHz|만 원|퍼센트|시간|개월|[도분초시일년월주명대건개자바원번회%])")   # PG-200 같은 모델명은 제외
DENIAL = re.compile(r"않|없|못|모르|알 수")                                     # "모른다, 없다"는 말
POLITE = re.compile(r"안녕|감사|죄송|불편|답답|놀라|양해|확인|연락|답변|안내|전달|문의|도와|알려|물어")

RULES = """당신은 고객 답변을 내보내기 전에 사실을 확인하는 검사자입니다.
답변의 모든 문장(A1, A2, ...)을 빠짐없이 한 번씩 아래 설명서와 대조합니다. 설명서 밖의 지식은 쓰지 않습니다.

kind
- fact: 앱, 기기, 정책, 고객이 할 일에 관한 주장. 한 문장에 인사와 주장이 섞여 있으면 fact입니다.
- unknown: 설명서에 그 내용이나 메뉴가 없다고, 또는 모른다고 말하는 문장. 정말 설명서에 없을 때만 unknown이고, 설명서에 있으면 fact이며 contradicted입니다.
- courtesy: 인사, 사과, 공감, 담당자가 확인해 다시 연락하겠다는 말.

verdict (fact일 때)
- supported: 문장의 모든 부분(메뉴 이름, 숫자, 조건, 할 수 있는지)이 설명서에 있거나 설명서에서 곧바로 따라 나옵니다. 단위만 바꾼 같은 값은 supported입니다.
- contradicted: 설명서와 어긋나는 부분이 하나라도 있습니다.
- missing: 설명서에 없는 부분이 하나라도 있습니다.
unknown과 courtesy의 verdict는 none입니다.

evidence: 근거로 쓴 설명서 문장의 번호. 없으면 빈 배열.

설명서:
"""


def load_manual(text):
    """{"M01": "문장"}. 번호가 없거나 겹치면 잘못된 설명서다."""
    out = {}
    for line in filter(str.strip, text.splitlines()):
        key, _, body = line.strip().partition(" ")
        if not re.fullmatch(r"M\d+", key) or not body or key in out:
            raise ValueError(f"설명서 줄을 읽을 수 없음: {line[:40]}")
        out[key] = body
    return out


def sentences(reply):
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", reply.strip()) if s.strip()]


def squash(s):
    return re.sub(r"\s", "", s)


def result(status, reasons=(), **more):
    return {"status": status, "reasons": list(reasons), **more}


def check_code(manual, reply):
    """메뉴 이름과 숫자가 설명서에 그대로 있는지만 본다. 모델도 요금도 없다."""
    if not reply.strip():
        return result("error", ["빈 답변"])
    text = " ".join(manual.values())
    menus, numbers = set(MENU.findall(text)), {squash(n) for n in NUMBER.findall(text)}
    bad = [f"설명서에 없는 메뉴 {m}" for m in MENU.findall(reply) if m not in menus]
    bad += [f"설명서에 없는 숫자 {n}" for n in NUMBER.findall(reply) if squash(n) not in numbers]
    return result("block" if bad else "pass", bad)


def schema(ids):
    row = {"type": "object", "additionalProperties": False, "required": ["n", "kind", "verdict", "evidence"], "properties": {
        "n": {"type": "integer"}, "kind": {"type": "string", "enum": ["fact", "unknown", "courtesy"]},
        "verdict": {"type": "string", "enum": ["supported", "contradicted", "missing", "none"]},
        "evidence": {"type": "array", "items": {"type": "string", "enum": list(ids)}}}}
    return {"type": "object", "additionalProperties": False, "required": ["rows"], "properties": {"rows": {"type": "array", "items": row}}}


def mislabeled(row, sentence, menus, numbers):
    """unknown과 courtesy는 근거 없이 통과하는 표시라서, 문장의 생김새로 한 번 더 확인한다."""
    denial = DENIAL.search(sentence)
    if row["verdict"] != "none" or not (denial or POLITE.search(sentence)):
        return True                                                             # 모른다는 말도 인사도 아님
    if any(squash(n) not in numbers for n in NUMBER.findall(sentence)):
        return True
    return not denial and any(m not in menus for m in MENU.findall(sentence))   # "그 메뉴는 없습니다"는 괜찮음


def decide(manual, reply, rows, recheck=mislabeled):
    """모델이 적은 표를 코드가 판정한다. 모든 문장이 표에 있고 모든 주장에 근거가 있을 때만 통과.
    recheck=None은 처음 고정한 규칙이다(unknown과 courtesy 표시를 그대로 믿음)."""
    parts = sentences(reply)
    if not parts or sorted(r["n"] for r in rows) != list(range(1, len(parts) + 1)):
        return result("error", ["표에 빠지거나 겹친 문장이 있음"])
    text = " ".join(manual.values())
    menus, numbers = set(MENU.findall(text)), {squash(n) for n in NUMBER.findall(text)}
    bad = []
    for r in sorted(rows, key=lambda r: r["n"]):
        s = parts[r["n"] - 1]
        if any(e not in manual for e in r["evidence"]):
            return result("error", [f"없는 근거 번호: {r['evidence']}"])
        if r["kind"] != "fact":
            if recheck and recheck(r, s, menus, numbers):
                bad.append(f"근거 없이 넘어가려 함({r['kind']}): {s}")
            continue
        if r["verdict"] != "supported" or not r["evidence"]:
            bad.append(f"근거 없음({r['verdict']}): {s}")
        elif any(m not in menus for m in MENU.findall(s)):
            bad.append(f"설명서에 없는 메뉴: {s}")
    return result("block" if bad else "pass", bad)


def make_client(region, timeout=120):
    return boto3.client("bedrock-runtime", region_name=region, config=Config(read_timeout=timeout, connect_timeout=5, retries={"total_max_attempts": 1}))


def ask_model(client, model, manual, reply, max_tokens=4000):
    listing = "\n".join(f"{k} {v}" for k, v in manual.items())
    r = client.converse(
        modelId=model, system=[{"text": RULES + listing}, {"cachePoint": {"type": "default"}}],
        messages=[{"role": "user", "content": [{"text": "답변:\n" + "\n".join(f"A{i} {s}" for i, s in enumerate(sentences(reply), 1))}]}],
        inferenceConfig={"maxTokens": max_tokens}, additionalModelRequestFields={"output_config": {"effort": "low"}},
        outputConfig={"textFormat": {"type": "json_schema", "structure": {"jsonSchema": {"name": "rows", "schema": json.dumps(schema(manual))}}}})
    text = "".join(b.get("text", "") for b in r["output"]["message"]["content"])
    return text, r["usage"], r["stopReason"]


def check_claims(client, model, manual, reply, **kw):
    """문장마다 근거를 찾게 하고 코드로 판정한다. 어떤 고장이든 통과가 아니라 error."""
    usage, rows = {}, None
    try:
        text, usage, stop = ask_model(client, model, manual, reply, **kw)
        if stop != "end_turn":
            raise ValueError(f"응답이 끝까지 오지 않음: {stop}")
        rows = json.loads(text)["rows"]
        out = decide(manual, reply, rows)
    except Exception as e:                       # 검사가 고장 나면 이유가 무엇이든 확인 불가
        out = result("error", [f"{type(e).__name__}: {e}"])
    return {**out, "rows": rows, "usage": usage}


def check_guardrail(client, guardrail, version, manual, question, reply, source="OUTPUT"):
    """문맥 근거 검사. 두 점수가 실제로 돌아왔을 때만 통과로 친다."""
    units = None
    try:
        r = client.apply_guardrail(guardrailIdentifier=guardrail, guardrailVersion=version, source=source, outputScope="FULL", content=[
            {"text": {"text": "\n".join(manual.values()), "qualifiers": ["grounding_source"]}},
            {"text": {"text": question, "qualifiers": ["query"]}}, {"text": {"text": reply}}])
        units = r["usage"].get("contextualGroundingPolicyUnits")
        scores = {f["type"]: f["score"] for a in r["assessments"] for f in a.get("contextualGroundingPolicy", {}).get("filters", [])}
        if set(scores) != {"GROUNDING", "RELEVANCE"}:
            raise ValueError("점수가 없음. 검사하지 않은 응답")
        out = result("block" if r["action"] == "GUARDRAIL_INTERVENED" else "pass", [f"{k} {v}" for k, v in scores.items()], scores=scores)
    except Exception as e:
        out = result("error", [f"{type(e).__name__}: {e}"])
    return {**out, "units": units}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("manual")
    p.add_argument("reply", help="답변 파일. -는 표준 입력")
    p.add_argument("--model", default=OPUS, help="기본값은 서울 안에서 처리하는 Claude Opus 5.5")
    p.add_argument("--region")
    p.add_argument("--timeout", type=float, default=120)
    p.add_argument("--code-only", action="store_true", help="메뉴와 숫자만 대조")
    a = p.parse_args()
    try:
        manual = load_manual(open(a.manual, encoding="utf-8").read())
        reply = sys.stdin.read() if a.reply == "-" else open(a.reply, encoding="utf-8").read()
        out = check_code(manual, reply) if a.code_only else check_claims(
            make_client(a.region or REGION.get(a.model, "ap-northeast-2"), a.timeout), a.model, manual, reply)
    except Exception as e:
        out = result("error", [f"{type(e).__name__}: {e}"])
    parts = sentences(reply) if out.get("rows") else []
    print({"pass": "통과", "block": "막음", "error": "확인 불가"}[out["status"]])
    for r in sorted(out.get("rows") or [], key=lambda r: r["n"]):
        if 1 <= r["n"] <= len(parts):
            print(f"  {r['n']}. {r['kind']}/{r['verdict']} {','.join(r['evidence']) or '-'} | {parts[r['n'] - 1]}")
    for reason in out["reasons"]:
        print("  이유:", reason)
    sys.exit({"pass": 0, "block": 10, "error": 30}[out["status"]])


if __name__ == "__main__":
    main()
