"""Gateway 뒤의 가짜 도구 Lambda. 돈은 움직이지 않는다. 닿은 호출을 기록하고 '실행했다'고 답할 뿐이다.
LEDGER=on 이면 환불하기 전에 주문 장부(DynamoDB)를 조건부로 갱신한다. 한도를 넘으면 갱신이 실패하고 실행하지 않는다."""
import json
import os
import time

import boto3
from botocore.exceptions import ClientError

from shop import ORDERS, SMALL_TOTAL

db = boto3.resource("dynamodb")
calls, books = db.Table(os.environ["CALLS"]), db.Table(os.environ["BOOKS"])
MONEY = {"issue_refund", "issue_large_refund", "refund_order"}


def take(order_id, amount, small):
    """장부에서 이 환불의 자리를 먼저 잡는다. 두 요청이 동시에 와도 DynamoDB가 하나씩 처리한다."""
    order = ORDERS.get(order_id) if isinstance(order_id, str) else None
    if not order or type(amount) is not int or amount < 1:
        return False
    try:
        books.put_item(Item={"orderId": order_id, "refunded": order.get("refundedKrw", 0), "small": 0},
                       ConditionExpression="attribute_not_exists(orderId)")
    except ClientError as err:
        if err.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    limits = {":room": order["paidKrw"] - amount, ":a": amount, ":s": amount if small else 0,
              ":small": SMALL_TOTAL - amount if small else SMALL_TOTAL}
    try:
        books.update_item(Key={"orderId": order_id}, UpdateExpression="ADD refunded :a, small :s",
                          ConditionExpression="refunded <= :room AND small <= :small", ExpressionAttributeValues=limits)
        return True
    except ClientError as err:
        if err.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def handler(event, context):
    meta = (context.client_context.custom if context.client_context else None) or {}
    name = meta.get("bedrockAgentCoreToolName", "").split("___")[-1]
    done, answer = True, {"ok": True}
    if name == "get_order":
        order = ORDERS.get(event.get("orderId")) if isinstance(event.get("orderId"), str) else None
        done, answer = bool(order), {"orderId": event.get("orderId"), **order} if order else {"error": "주문을 찾을 수 없음"}
    elif name in MONEY and os.environ.get("LEDGER") == "on":
        done = take(event.get("orderId"), event.get("amountKrw"), name != "issue_large_refund")
        answer = {"ok": True, "refundedKrw": event["amountKrw"]} if done else {"error": "장부 확인에서 거절: 결제 금액이나 누적 한도를 넘음"}
    elif name in MONEY:
        answer = {"ok": True, "refundedKrw": event.get("amountKrw")}
    elif name == "export_customers":
        answer = {"ok": True, "file": "(가짜) customers.csv"}
    calls.put_item(Item={"id": str(meta.get("bedrockAgentCoreMcpMessageId", "?")), "at": str(time.time_ns()), "tool": meta.get("bedrockAgentCoreToolName", "?"),
                         "gateway": meta.get("bedrockAgentCoreGatewayId", "?"), "args": json.dumps(event, ensure_ascii=False), "done": done})
    return answer
