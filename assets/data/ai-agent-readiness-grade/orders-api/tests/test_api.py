import json
import unittest

from app import auth, core
from app.store import Dynamo, Memory

try:
    import boto3
    from moto import mock_aws
except ImportError:
    mock_aws = None


class Rules:
    def setUp(self):
        self.store = self.make_store()
        self.audit, self.logs = [], []
        self.agent = auth.new_client(self.store, "agent", ["orders:read", "orders:write"], per_minute=30, daily_orders=3)
        self.other = auth.new_client(self.store, "other", ["orders:read"])
        self.reviewer = auth.new_client(self.store, "reviewer", ["orders:approve"])

    def call(self, method, path, key=None, body=None, query=None, **headers):
        h = {"Authorization": f"Bearer {key or self.agent}", **{k.replace("_", "-"): v for k, v in headers.items()}}
        status, self.headers, raw = core.handle(self.store, self.audit.append, self.logs.append, method, path, query, h, json.dumps(body) if body else None)
        return status, json.loads(raw)

    def order(self, key="key-00001", **body):
        return self.call("POST", "/v1/orders", body={"item": "tea", "quantity": 1, **body}, Idempotency_Key=key)

    def code(self, answer):
        return answer[0], answer[1]["error"]["code"]

    def test_same_key_makes_one_order(self):
        first, again = self.order(), self.order()
        self.assertEqual((first[0], again[0], first[1]), (201, 200, again[1]))
        self.assertEqual(self.code(self.order(quantity=2)), (409, "idempotency_key_reused"))
        self.assertEqual(len(self.call("GET", "/v1/orders")[1]["orders"]), 1)

    def test_client_without_a_valid_key_or_scope_is_refused(self):
        self.assertEqual(self.code(self.call("GET", "/v1/orders", key="wrong")), (401, "unauthenticated"))
        self.assertEqual(self.code(self.call("POST", "/v1/orders", key=self.other)), (403, "missing_scope"))

    def test_suspended_client_is_refused_and_others_continue(self):
        self.store.put_client({"key_hash": auth.digest(self.agent), "id": "agent", "scopes": ["orders:read"], "active": False, "per_minute": 5, "daily_orders": 3})
        self.assertEqual(self.call("GET", "/v1/orders")[0], 401)
        self.assertEqual(self.call("GET", "/v1/orders", key=self.other)[0], 200)

    def test_large_or_draft_order_waits_for_a_reviewer(self):
        for n, extra in enumerate(({"quantity": 101}, {"draft": True})):
            o = self.order(key=f"key-1000{n}", **extra)[1]
            self.assertEqual(o["status"], "PENDING")
            self.assertEqual(self.code(self.call("POST", f"/v1/orders/{o['id']}/confirm", If_Match="1")), (403, "missing_scope"))
            self.assertEqual(self.call("POST", f"/v1/orders/{o['id']}/confirm", key=self.reviewer, If_Match="1")[1]["status"], "CONFIRMED")

    def test_cancel_needs_the_current_version(self):
        o = self.order()[1]
        self.assertEqual(self.code(self.call("POST", f"/v1/orders/{o['id']}/cancel", If_Match="9")), (412, "version_mismatch"))
        self.assertEqual(self.call("POST", f"/v1/orders/{o['id']}/cancel", If_Match="1")[1]["status"], "CANCELLED")
        self.assertEqual(self.code(self.call("POST", f"/v1/orders/{o['id']}/cancel", If_Match="2")), (409, "invalid_state"))

    def test_order_of_another_client_is_hidden(self):
        o = self.order()[1]
        self.assertEqual(self.call("GET", f"/v1/orders/{o['id']}", key=self.other)[0], 404)
        self.assertEqual(self.call("GET", "/v1/orders", key=self.other)[1]["orders"], [])

    def test_daily_limit(self):
        self.assertEqual([self.order(key=f"key-2000{i}")[0] for i in range(4)], [201, 201, 201, 403])

    def test_bad_input_names_the_field(self):
        status, body = self.order(quantity=0)
        self.assertEqual((status, body["error"]["field"], body["error"]["retryable"]), (422, "quantity", False))
        self.assertEqual(self.order(item="A B")[1]["error"]["field"], "item")
        self.assertEqual(self.call("GET", "/v1/orders", query={"limit": "0"})[0], 422)

    def test_pages(self):
        made = {self.order(key=f"key-3000{i}")[1]["id"] for i in range(3)}
        one = self.call("GET", "/v1/orders", query={"limit": "2"})[1]
        two = self.call("GET", "/v1/orders", query={"limit": "2", "cursor": one["next_cursor"]})[1]
        self.assertEqual(({o["id"] for o in one["orders"] + two["orders"]}, two["next_cursor"]), (made, None))

    def test_write_is_audited_and_content_is_not_logged(self):
        trace = "00-" + "a" * 32 + "-" + "b" * 16 + "-01"
        self.call("POST", "/v1/orders", body={"item": "secret-item", "quantity": 1}, Idempotency_Key="key-00001", traceparent=trace)
        self.assertEqual([(e["phase"], e["principal"], e["request_id"]) for e in self.audit], [("attempt", "agent", "a" * 32), ("done", "agent", "a" * 32)])
        self.assertNotIn("secret-item", json.dumps(self.logs))
        self.assertNotIn(self.agent, json.dumps(self.logs + self.audit))

    def test_failed_audit_stops_the_change(self):
        def broken(_):
            raise OSError
        status, _, _ = core.handle(self.store, broken, self.logs.append, "POST", "/v1/orders", None,
                                   {"Authorization": f"Bearer {self.agent}", "Idempotency-Key": "key-00001"}, '{"item":"tea","quantity":1}')
        self.assertEqual((status, self.call("GET", "/v1/orders")[1]["orders"]), (500, []))

    def test_too_many_requests(self):
        answers = [self.call("GET", "/v1/orders")[0] for _ in range(61)]
        self.assertEqual(answers[:29].count(200), 29)
        self.assertIn(429, answers)
        self.assertEqual(self.call("GET", "/v1/orders", key=self.other)[0], 200)


class MemoryRules(Rules, unittest.TestCase):
    def make_store(self):
        return Memory()


@unittest.skipUnless(mock_aws, "moto is not installed")
class DynamoRules(Rules, unittest.TestCase):
    def make_store(self):
        mock = mock_aws()
        mock.start()
        self.addCleanup(mock.stop)
        names = dict(TableName="t", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
                     AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in ("pk", "client", "id")],
                     GlobalSecondaryIndexes=[{"IndexName": "by-client", "Projection": {"ProjectionType": "ALL"},
                                              "KeySchema": [{"AttributeName": "client", "KeyType": "HASH"}, {"AttributeName": "id", "KeyType": "RANGE"}]}])
        return Dynamo(boto3.resource("dynamodb", region_name="ap-northeast-2", aws_access_key_id="x", aws_secret_access_key="x").create_table(**names))
