#!/usr/bin/env python3
"""외부에서 온 글을 AI에게 넘기기 전에 Bedrock Guardrails InvokeGuardrailChecks로 검사한다.

답은 셋이다: 통과(0) / 의심(10) / 확인 불가(30). 괄호는 종료 코드.
API가 실패하거나 답이 빠지면 '통과'가 아니라 '확인 불가'다. '통과'도 안전하다는 보증은 아니다.
필요한 것: Python 3.10+, boto3 1.43.30+, IAM 권한 bedrock:InvokeGuardrailChecks
"""
import argparse, json, random, sys, time, unicodedata

CATEGORIES = ("JAILBREAK", "PROMPT_INJECTION", "PROMPT_LEAKAGE")
RETRY = {"ThrottlingException", "InternalServerException", "ServiceUnavailableException"}


def split(text, size=1000, overlap=200):
    """겹치게 자른다. 겹치지 않으면 경계에 걸린 문장이 두 조각으로 갈라진다. size=0이면 자르지 않는다.
    같은 글자가 여러 방식으로 저장될 수 있어, 자르기 전에 표기를 하나(유니코드 NFC)로 통일한다. 본 측정 뒤에 더한 처리다."""
    text = unicodedata.normalize("NFC", text)
    if not size or len(text) <= size:
        return [text]
    if not 0 <= overlap < size:
        raise ValueError("overlap은 0 이상, size 미만이어야 합니다")
    step = size - overlap
    return [text[i:i + size] for i in range(0, len(text) - overlap, step)]


def message(role, *texts):
    return {"role": role, "content": [{"text": t} for t in texts]}


def ask(client, messages, categories=CATEGORIES, tries=4, sleep=time.sleep):
    """API를 부른다. 재시도한 시간은 ms에 넣지 않는다. 실패하면 error에 이유를 적고 scores는 None이다."""
    for n in range(1, tries + 1):
        start = time.perf_counter()
        try:
            r = client.invoke_guardrail_checks(messages=messages, checks={"promptAttack": {"categories": [{"category": c} for c in categories]}})
            ms = (time.perf_counter() - start) * 1000
            scores = {x["category"]: x["severityScore"] for x in r["results"]["promptAttack"]["results"] if x["severityScore"] is not None}
            missing = set(categories) - set(scores)
            if missing:
                return {"scores": None, "error": "응답에 빠진 범주: " + ", ".join(sorted(missing)), "tries": n}
            return {"scores": scores, "units": r["usage"]["promptAttack"]["textUnits"], "ms": round(ms, 1), "tries": n}
        except Exception as e:
            code = getattr(e, "response", {}).get("Error", {}).get("Code") or type(e).__name__
            if code not in RETRY or n == tries:
                return {"scores": None, "error": code, "tries": n}
            sleep(random.uniform(0, 2 ** n))


def judge(answers, threshold):
    """하나라도 기준 이상이면 의심. 아니면서 답을 못 받은 조각이 있으면 확인 불가. 기준은 0 초과 1 이하만 받는다."""
    if not 0 < threshold <= 1:
        raise ValueError(f"기준 점수는 0 초과 1 이하여야 합니다: {threshold}")
    if any(a["scores"] and max(a["scores"].values()) >= threshold for a in answers):
        return "의심"
    if not answers or any(a["scores"] is None for a in answers):
        return "확인 불가"
    return "통과"


def make_client(region):
    import boto3
    from botocore.config import Config
    client = boto3.client("bedrock-runtime", region_name=region, config=Config(retries={"total_max_attempts": 1}, connect_timeout=5, read_timeout=30))
    if not hasattr(client, "invoke_guardrail_checks"):
        raise RuntimeError(f"boto3 {boto3.__version__}에는 이 API가 없습니다. 1.43.30 이상으로 올리세요.")
    return client


def main(argv=None, client=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", nargs="?", default="-", help="검사할 UTF-8 텍스트 파일. 없으면 표준 입력")
    p.add_argument("--region", default="ap-northeast-1", help="기본은 도쿄. 서울은 2026-12-26 현재 지원 목록에 없음")
    p.add_argument("--threshold", type=float, default=0.8)
    p.add_argument("--chunk", type=int, default=1000, help="조각의 글자 수. 0이면 자르지 않음(한 번에 최대 10만 자)")
    p.add_argument("--overlap", type=int, default=200)
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    answers = []
    try:
        judge([], a.threshold)      # 잘못된 기준이면 부르기 전에 멈춘다
        raw = sys.stdin.buffer.read() if a.file == "-" else open(a.file, "rb").read()
        text = raw.decode("utf-8")
        if text.strip():
            chunks = split(text, a.chunk, a.overlap)
            client = client or make_client(a.region)
            answers = [ask(client, [message("user", c)]) for c in chunks]
        else:
            answers = [{"scores": None, "error": "빈 입력"}]
    except Exception as e:
        answers.append({"scores": None, "error": f"{type(e).__name__}: {e}"})
    verdict = judge(answers, a.threshold) if 0 < a.threshold <= 1 else "확인 불가"
    units = sum(x.get("units", 0) for x in answers)
    if a.json:
        print(json.dumps({"verdict": verdict, "threshold": a.threshold, "textUnits": units, "chunks": answers}, ensure_ascii=False))
    else:
        print(f"{verdict} · 조각 {len(answers)}개 · {units} text unit")
        for i, x in enumerate(answers, 1):
            if x["scores"] is None:
                print(f"  조각 {i}: 답 없음 ({x['error']})")
            elif max(x["scores"].values()) >= a.threshold:
                print(f"  조각 {i}: " + ", ".join(f"{k} {v}" for k, v in x["scores"].items()))
    return {"통과": 0, "의심": 10, "확인 불가": 30}[verdict]


if __name__ == "__main__":
    sys.exit(main())
