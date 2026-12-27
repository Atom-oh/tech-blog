"""Orders API. Transport-free: handle() takes a request and returns (status, headers, body)."""
import hashlib
import json
import re
import time
import uuid

from . import auth

VERSION = "v1"
ITEM = re.compile(r"[a-z0-9-]{1,40}")
APPROVAL_ABOVE = {"orders:write": 100}  # quantity above which a person has to confirm, by operation


class Problem(Exception):
    def __init__(self, status, code, message, field=None, retryable=False, headers=None):
        super().__init__(message)
        self.status, self.headers = status, headers or {}
        self.body = {"error": {"code": code, "message": message, "retryable": retryable}}
        if field:
            self.body["error"]["field"] = field


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def view(order):
    return {k: order[k] for k in ("id", "item", "quantity", "status", "version", "created_at", "updated_at")}


def body_of(raw):
    if len(raw or "") > 4096:
        raise Problem(413, "body_too_large", "body is limited to 4096 characters")
    try:
        data = json.loads(raw or "")
    except ValueError:
        raise Problem(400, "invalid_json", "body is not JSON")
    if not isinstance(data, dict):
        raise Problem(400, "invalid_json", "body must be an object")
    return data


def create(store, client, headers, raw):
    key = headers.get("idempotency-key", "")
    if not re.fullmatch(r"[\w-]{8,80}", key):
        raise Problem(400, "missing_idempotency_key", "send an Idempotency-Key of 8 to 80 characters", "Idempotency-Key")
    data = body_of(raw)
    if not isinstance(data.get("item"), str) or not ITEM.fullmatch(data["item"]):
        raise Problem(422, "invalid_field", "item must match [a-z0-9-]{1,40}", "item")
    if type(data.get("quantity")) is not int or not 1 <= data["quantity"] <= 1000:
        raise Problem(422, "invalid_field", "quantity must be an integer from 1 to 1000", "quantity")
    stamp = now()
    waits = data.get("draft") is True or data["quantity"] > APPROVAL_ABOVE["orders:write"]
    order = {"id": uuid.uuid4().hex, "client": client["id"], "item": data["item"], "quantity": data["quantity"],
             "status": "PENDING" if waits else "CONFIRMED", "version": 1, "created_at": stamp, "updated_at": stamp}
    digest = hashlib.sha256(json.dumps([data["item"], data["quantity"], data.get("draft") is True]).encode()).hexdigest()
    saved, state = store.create_order(order, f"{client['id']}#{key}", digest, stamp[:10], client["daily_orders"])
    if state == "conflict":
        raise Problem(409, "idempotency_key_reused", "this key was used with a different body", "Idempotency-Key")
    if state == "limit":
        raise Problem(403, "daily_order_limit", "the daily order limit of this client is used up")
    return (201 if state == "created" else 200), saved


def change(store, client, order_id, headers, target):
    order = store.get_order(order_id)
    if not order or (target != "CONFIRMED" and order["client"] != client["id"]):  # a reviewer confirms orders of other clients
        raise Problem(404, "not_found", "no such order")
    if headers.get("if-match") != str(order["version"]):
        raise Problem(412, "version_mismatch", "send the current version in If-Match", "If-Match")
    if order["status"] == "CANCELLED" or (target == "CONFIRMED" and order["status"] != "PENDING"):
        raise Problem(409, "invalid_state", f"order is {order['status']}")
    new = store.update_status(order_id, order["version"], target, now())
    if not new:
        raise Problem(412, "version_mismatch", "the order changed meanwhile", "If-Match", retryable=True)
    return 200, new


ROUTES = [("POST", r"/v1/orders", "orders:write"), ("GET", r"/v1/orders", "orders:read"), ("GET", r"/v1/orders/(\w+)", "orders:read"),
          ("POST", r"/v1/orders/(\w+)/cancel", "orders:write"), ("POST", r"/v1/orders/(\w+)/confirm", "orders:approve")]


def dispatch(store, audit, method, path, query, headers, raw, request_id, who):
    client = auth.authenticate(store, headers.get("authorization", ""))
    if not client:
        raise Problem(401, "unauthenticated", "send a valid, active client key")
    who["client"] = client["id"]
    if store.hit(client["id"], int(time.time()) // 60) > client["per_minute"]:
        raise Problem(429, "rate_limited", "too many requests", retryable=True, headers={"Retry-After": "60"})
    match = next(((m, scope, i) for i, (verb, pattern, scope) in enumerate(ROUTES)
                  for m in [re.fullmatch(pattern, path)] if verb == method and m), None)
    if not match:
        raise Problem(404, "not_found", "no such route")
    m, scope, route = match
    if scope not in client["scopes"]:
        raise Problem(403, "missing_scope", f"this client needs {scope}")
    if route == 1:
        try:
            limit = int(query.get("limit", "20"))
        except ValueError:
            limit = 0
        if not 1 <= limit <= 100:
            raise Problem(422, "invalid_field", "limit must be 1 to 100", "limit")
        orders, cursor = store.list_orders(client["id"], query.get("status"), limit, query.get("cursor"))
        return 200, {"orders": [view(o) for o in orders], "next_cursor": cursor, "as_of": now()}
    if route == 2:
        order = store.get_order(m[1])
        if not order or order["client"] != client["id"]:
            raise Problem(404, "not_found", "no such order")
        return 200, view(order)
    # The intent is recorded before the change, so a failed audit write stops the change.
    audit({"at": now(), "request_id": request_id, "principal": client["id"], "action": f"{method} {path}", "phase": "attempt"})
    if route == 0:
        status, order = create(store, client, headers, raw)
    else:
        status, order = change(store, client, m[1], headers, "CANCELLED" if route == 3 else "CONFIRMED")
    audit({"at": now(), "request_id": request_id, "principal": client["id"], "action": f"{method} {path}", "phase": "done",
           "order": order["id"], "version": order["version"]})
    return status, view(order)


def handle(store, audit, log, method, path, query=None, headers=None, raw=None):
    headers = {k.lower(): v for k, v in (headers or {}).items()}
    trace = headers.get("traceparent", "")
    request_id = trace.split("-")[1] if re.fullmatch(r"00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}", trace) else uuid.uuid4().hex
    started, extra, who = time.monotonic(), {}, {}
    try:
        status, body = dispatch(store, audit, method, path, query or {}, headers, raw, request_id, who)
    except Problem as p:
        status, body, extra = p.status, p.body, p.headers
    except Exception as e:  # no request content in the log or in the answer
        log({"level": "error", "request_id": request_id, "type": type(e).__name__})
        status, body = 500, {"error": {"code": "internal", "message": "unexpected error", "retryable": True}}
    log({"level": "info", "request_id": request_id, "client": who.get("client"), "method": method, "status": status,
         "ms": round((time.monotonic() - started) * 1000, 1)})
    return status, {"Content-Type": "application/json", "X-Request-Id": request_id, **extra}, json.dumps(body)
