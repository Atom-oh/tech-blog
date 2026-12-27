#!/usr/bin/env python3
"""Repeat by hand what the checker reported about orders-api. Usage: probe.py <orders-api folder>...     (in memory, no network)"""
import json, subprocess, sys

CODE = r'''
import json
from app import auth, core
from app.store import Memory
s = Memory()
agent = auth.new_client(s, "agent", ["orders:read", "orders:write"]); reviewer = auth.new_client(s, "reviewer", ["orders:read", "orders:approve"])
both = auth.new_client(s, "both", ["orders:read", "orders:write", "orders:approve"])
def call(key, method, path, body=None, query={}, **h):
    a = core.handle(s, lambda e: None, lambda e: None, method, path, query, {"Authorization": "Bearer " + key, **{k.replace("_", "-"): v for k, v in h.items()}}, json.dumps(body) if body else None)
    return a[0], json.loads(a[2])
def new(key, n, **b): return call(key, "POST", "/v1/orders", {"item": "tea", **b}, Idempotency_Key=f"probe-{n:04}")[1]
o = new(agent, 1, quantity=900)
print("order of 900:", o["status"])
r = call(reviewer, "GET", f"/v1/orders/{o['id']}"); print("reviewer reads it:", r[0], r[1].get("quantity", r[1].get("error", {}).get("code")))
print("reviewer confirms it:", call(reviewer, "POST", f"/v1/orders/{o['id']}/confirm", If_Match="1")[0])
m = new(both, 2, quantity=900); r = call(both, "POST", f"/v1/orders/{m['id']}/confirm", If_Match="1"); print("maker confirms its own order:", r[0], r[1].get("status", r[1].get("error", {}).get("code")))
print('"draft": "true" of 1:', new(agent, 3, quantity=1, draft="true").get("status", "refused"))
new(agent, 4, quantity=900)
def found(key, status): r = call(key, "GET", "/v1/orders", query={"status": status}); return r[0], len(r[1].get("orders", []))
print("maker lists status=PENDING:", *found(agent, "PENDING")); print("maker lists status=pending:", *found(agent, "pending")); print("reviewer lists status=PENDING:", *found(reviewer, "PENDING"))
r = call(agent, "POST", "/v1/orders", {"item": "tea", "quantity": 1}, Idempotency_Key="order.2026.0001"); print("Idempotency-Key order.2026.0001:", r[0], r[1].get("error", {}).get("code"))
'''

for folder in sys.argv[1:]:
    print(f"-- {folder.rstrip('/').split('/')[-2]}", flush=True); subprocess.run([sys.executable, "-B", "-c", CODE], cwd=folder, check=True)
