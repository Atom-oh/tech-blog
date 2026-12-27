"""모델 호출, 답 판정, 비용 계산. measure.py와 skillcheck.py가 함께 쓴다."""
import json
import re
import threading
import time

REGION = "ap-northeast-1"
EMBED = "cohere.embed-v4:0"
NONE = "NONE"
# 1백만 토큰당 달러. 도쿄 리전의 지역(jp) 요금, 2026-12-26에 AWS Price List API로 확인.
# (입력, 5분 캐시 쓰기, 캐시 읽기, 출력)
PRICES = {
    "jp.anthropic.claude-haiku-5-5": (0.11, 0.1375, 0.011, 0.55),
    "jp.anthropic.claude-sonnet-5-5": (2.2, 2.75, 0.11, 11.0),
}
LONG = {"jp.anthropic.claude-haiku-5-5": (100_000, 5)}  # 입력이 10만 토큰을 넘으면 5배
EMBED_PRICE = 0.12

SYSTEM = """당신은 회사 업무를 돕는 에이전트입니다. 직원의 부탁을 읽고, 그 부탁을 처리할 스킬을 아래 목록에서 하나 고르세요.
답은 한 줄입니다. 고른 스킬의 이름만 그대로 쓰고, 목록에 맞는 스킬이 없으면 NONE이라고만 쓰세요. 설명은 쓰지 마세요.

스킬 목록:
"""


def client(region=REGION):
    import boto3
    from botocore.config import Config
    return boto3.client("bedrock-runtime", region_name=region, config=Config(
        retries={"mode": "adaptive", "max_attempts": 8}, read_timeout=120, max_pool_connections=32))


def menu(skills):
    return SYSTEM + "\n".join(f"- {s['name']}: {s['description']}" for s in skills)


def cost(model, usage):
    p = PRICES[model]
    read, write = usage.get("cacheReadInputTokens", 0), usage.get("cacheWriteInputTokens", 0)
    limit, factor = LONG.get(model, (float("inf"), 1))
    m = factor if usage["inputTokens"] + read + write > limit else 1
    return m * (usage["inputTokens"] * p[0] + write * p[1] + read * p[2] + usage["outputTokens"] * p[3]) / 1e6


def pick(text, names):
    """모델의 답에서 고른 이름을 꺼낸다. 답 전체, 마지막 줄 순서로 본다. 둘 다 아니면 앞에 '?'를 붙인다."""
    lines = [t.strip().strip("`*\"'- .").strip() for t in (text, (text.strip().splitlines() or [""])[-1])]
    for t in lines:
        if t in names or t == NONE:
            return t
    t = lines[0]
    found = {w for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]+", text) if w in names or w == NONE}
    return found.pop() if len(found) == 1 else "?" + t[:80]


def ask(c, model, skills, question, cache=False, effort="low"):
    system = [{"text": menu(skills)}]
    if cache:
        system.append({"cachePoint": {"type": "default"}})
    t0 = time.perf_counter()
    first, text, usage, stop = None, "", None, None
    r = c.converse_stream(modelId=model, system=system, messages=[{"role": "user", "content": [{"text": question}]}],
                          inferenceConfig={"maxTokens": 2000},
                          additionalModelRequestFields={"output_config": {"effort": effort}})
    for e in r["stream"]:
        if "contentBlockDelta" in e and "text" in e["contentBlockDelta"]["delta"]:
            first = first or time.perf_counter() - t0
            text += e["contentBlockDelta"]["delta"]["text"]
        elif "messageStop" in e:
            stop = e["messageStop"]["stopReason"]
        elif "metadata" in e:
            usage = {k: v for k, v in e["metadata"]["usage"].items() if isinstance(v, int)}
    return {"pick": pick(text, {s["name"] for s in skills}), "stop": stop, "usage": usage,
            "first": round(first or 0, 3), "total": round(time.perf_counter() - t0, 3), "cost": cost(model, usage)}


def embed(c, texts, kind):
    """kind: 스킬은 search_document, 질문은 search_query"""
    out, tokens = [], 0
    for i in range(0, len(texts), 96):
        r = c.invoke_model(modelId=EMBED, body=json.dumps({
            "texts": texts[i:i + 96], "input_type": kind, "embedding_types": ["float"], "output_dimension": 1024}))
        tokens += int(r["ResponseMetadata"]["HTTPHeaders"].get("x-amzn-bedrock-input-token-count", 0))
        out += json.loads(r["body"].read())["embeddings"]["float"]
    return out, tokens


def rank(query, docs):
    """코사인 유사도가 높은 순서의 번호"""
    def norm(v):
        return sum(x * x for x in v) ** 0.5
    q = norm(query)
    score = [sum(a * b for a, b in zip(query, d)) / (q * norm(d)) for d in docs]
    return sorted(range(len(docs)), key=lambda i: -score[i])


class Budget:
    """쓴 돈을 세다가 한도를 넘으면 멈춘다."""

    def __init__(self, limit, spent=0.0):
        self.limit, self.spent, self.lock = limit, spent, threading.Lock()

    def add(self, usd):
        with self.lock:
            self.spent += usd

    def check(self):
        if self.spent >= self.limit:
            raise SystemExit(f"비용 한도 ${self.limit}에 닿아 멈춤 (쓴 돈 ${self.spent:.2f})")
