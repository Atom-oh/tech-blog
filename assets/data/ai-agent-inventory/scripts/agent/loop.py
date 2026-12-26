"""A harmless agent: the model picks a tool, the code runs it, the result goes back to the model. Standard library plus boto3."""
import json, os, urllib.request

REGION = os.environ.get("AWS_REGION", "ap-northeast-1")
MODEL = os.environ.get("MODEL_ID", "jp.amazon.nova-2-lite-v1:0")
MANTLE_MODEL = "openai.gpt-oss-20b"
QUESTION = "주문 1001의 배송 상태를 도구로 확인해서 한 문장으로 알려 줘."
SCHEMA = {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"]}


def lookup_order(order_id=""):
    return {"order_id": str(order_id), "status": "배송 중"}          # canned data, no real system behind it


def converse_agent(session=None):
    import boto3
    c = (session or boto3).client("bedrock-runtime", region_name=REGION)
    msgs = [{"role": "user", "content": [{"text": QUESTION}]}]; used = 0
    tools = {"tools": [{"toolSpec": {"name": "lookup_order", "description": "주문 상태 조회", "inputSchema": {"json": SCHEMA}}}]}
    for turn in range(4):
        r = c.converse(modelId=MODEL, messages=msgs, toolConfig=tools, inferenceConfig={"maxTokens": 300})
        m = r["output"]["message"]; msgs.append(m)
        calls = [b["toolUse"] for b in m["content"] if "toolUse" in b]
        if not calls:
            return {"model_calls": turn + 1, "tool_calls": used}
        used += len(calls)
        msgs.append({"role": "user", "content": [{"toolResult": {"toolUseId": t["toolUseId"], "content": [{"json": lookup_order(**t["input"])}]}} for t in calls]})
    return {"model_calls": 4, "tool_calls": used}


def translate_once():
    """Not an agent: one model call, no tool."""
    import boto3
    boto3.client("bedrock-runtime", region_name=REGION).converse(modelId=MODEL, messages=[{"role": "user", "content": [{"text": "Translate to English: 안녕하세요"}]}], inferenceConfig={"maxTokens": 50})
    return {"model_calls": 1, "tool_calls": 0}


def mantle_agent():
    """The same loop through the bedrock-mantle endpoint (OpenAI-compatible), signed with the role's own credentials."""
    import boto3
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest
    url = f"https://bedrock-mantle.{REGION}.api.aws/v1/chat/completions"
    msgs = [{"role": "user", "content": QUESTION}]; used = 0
    tools = [{"type": "function", "function": {"name": "lookup_order", "description": "주문 상태 조회", "parameters": SCHEMA}}]
    for turn in range(4):
        body = json.dumps({"model": MANTLE_MODEL, "messages": msgs, "tools": tools, "max_tokens": 500}).encode()
        req = AWSRequest("POST", url, data=body, headers={"content-type": "application/json"})
        SigV4Auth(boto3.Session().get_credentials(), "bedrock-mantle", REGION).add_auth(req)
        m = json.load(urllib.request.urlopen(urllib.request.Request(url, data=body, headers=dict(req.headers)), timeout=60))["choices"][0]["message"]
        msgs.append({k: m[k] for k in ("role", "content", "tool_calls") if m.get(k) is not None})
        if not m.get("tool_calls"):
            return {"model_calls": turn + 1, "tool_calls": used}
        for t in m["tool_calls"]:
            used += 1; msgs.append({"role": "tool", "tool_call_id": t["id"], "content": json.dumps(lookup_order(**json.loads(t["function"]["arguments"])), ensure_ascii=False)})
    return {"model_calls": 4, "tool_calls": used}


def outside_agent():
    """Stand-in for an agent whose model is outside AWS. The 'model' is this function, so nothing leaves the account."""
    ask = {"tool": "lookup_order", "input": {"order_id": "1001"}}
    lookup_order(**ask["input"])
    return {"model_calls": 2, "tool_calls": 1, "stand_in": True}


MODES = {"agent": converse_agent, "translate": translate_once, "mantle": mantle_agent, "outside": outside_agent}


def handler(event, context):          # Lambda entry point
    return MODES[os.environ.get("MODE", "agent")]()
