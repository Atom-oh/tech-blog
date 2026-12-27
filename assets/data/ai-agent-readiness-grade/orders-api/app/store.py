"""Two stores with the same methods: Memory for local work and tests, Dynamo for the deployed service."""
import threading
import time


class Memory:
    def __init__(self):
        self.clients, self.orders, self.keys, self.counts, self.lock = {}, {}, {}, {}, threading.Lock()

    def put_client(self, client):
        self.clients[client["key_hash"]] = dict(client)

    def get_client(self, key_hash):
        return self.clients.get(key_hash)

    def hit(self, client_id, minute):
        with self.lock:
            k = f"rate#{client_id}#{minute}"
            self.counts[k] = self.counts.get(k, 0) + 1
            return self.counts[k]

    def create_order(self, order, key, digest, day, daily_limit):
        with self.lock:
            if key in self.keys:
                order_id, old = self.keys[key]
                return (self.orders[order_id], "repeated") if old == digest else (None, "conflict")
            k = f"day#{order['client']}#{day}"
            if self.counts.get(k, 0) >= daily_limit:
                return None, "limit"
            self.counts[k] = self.counts.get(k, 0) + 1
            self.orders[order["id"]], self.keys[key] = dict(order), (order["id"], digest)
            return order, "created"

    def get_order(self, order_id):
        return self.orders.get(order_id)

    def list_orders(self, client_id, status, limit, cursor):
        rows = sorted((o for o in self.orders.values() if o["client"] == client_id and o["id"] > (cursor or "")
                       and status in (None, o["status"])), key=lambda o: o["id"])
        return rows[:limit], rows[limit - 1]["id"] if len(rows) > limit else None

    def update_status(self, order_id, version, status, stamp):
        with self.lock:
            o = self.orders[order_id]
            if o["version"] != version:
                return None
            self.orders[order_id] = {**o, "status": status, "version": version + 1, "updated_at": stamp}
            return self.orders[order_id]


class Dynamo:
    """One table, partition key pk. The index by-client (client, id) serves the list."""

    def __init__(self, table):
        self.t = table

    def _get(self, pk):
        item = self.t.get_item(Key={"pk": pk}, ConsistentRead=True).get("Item")
        return self._plain(item) if item else None

    @staticmethod
    def _plain(item):
        return {k: int(v) if type(v).__name__ == "Decimal" else v for k, v in item.items() if k != "pk"}

    def put_client(self, client):
        self.t.put_item(Item={"pk": f"client#{client['key_hash']}", **{("name" if k == "id" else k): v for k, v in client.items()}})

    def get_client(self, key_hash):
        c = self._get(f"client#{key_hash}")
        return {**c, "id": c["name"]} if c else None

    def _count(self, pk, seconds):
        return int(self.t.update_item(Key={"pk": pk}, UpdateExpression="ADD n :one SET expires = :e", ReturnValues="UPDATED_NEW",
                                      ExpressionAttributeValues={":one": 1, ":e": int(time.time()) + seconds})["Attributes"]["n"])

    def hit(self, client_id, minute):
        return self._count(f"rate#{client_id}#{minute}", 300)

    def create_order(self, order, key, digest, day, daily_limit):
        def seen():
            k = self._get(f"key#{key}")
            if not k:
                return None
            return (self._get(f"order#{k['order_id']}"), "repeated") if k["digest"] == digest else (None, "conflict")

        done = seen()
        if done:
            return done
        client, name, ttl = self.t.meta.client, self.t.name, int(time.time()) + 172800
        try:  # the order, its idempotency key and the daily counter change together or not at all
            client.transact_write_items(TransactItems=[
                {"Put": {"TableName": name, "Item": {"pk": f"order#{order['id']}", **order}}},
                {"Put": {"TableName": name, "Item": {"pk": f"key#{key}", "order_id": order["id"], "digest": digest, "expires": ttl},
                         "ConditionExpression": "attribute_not_exists(pk)"}},
                {"Update": {"TableName": name, "Key": {"pk": f"day#{order['client']}#{day}"},
                            "UpdateExpression": "ADD n :one SET expires = :e", "ConditionExpression": "attribute_not_exists(n) OR n < :max",
                            "ExpressionAttributeValues": {":one": 1, ":max": daily_limit, ":e": ttl}}}])
        except client.exceptions.TransactionCanceledException as e:
            done = seen()
            if done:
                return done
            if e.response["CancellationReasons"][2]["Code"] == "ConditionalCheckFailed":
                return None, "limit"
            raise
        return order, "created"

    def get_order(self, order_id):
        return self._get(f"order#{order_id}")

    def list_orders(self, client_id, status, limit, cursor):
        from boto3.dynamodb.conditions import Attr, Key
        cond, rows, args = Key("client").eq(client_id), [], {}
        if cursor:
            cond &= Key("id").gt(cursor)
        if status:
            args["FilterExpression"] = Attr("status").eq(status)
        while True:
            page = self.t.query(IndexName="by-client", KeyConditionExpression=cond, **args)
            rows += [self._plain(i) for i in page["Items"]]
            if len(rows) > limit or "LastEvaluatedKey" not in page:
                return rows[:limit], rows[limit - 1]["id"] if len(rows) > limit else None
            args["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def update_status(self, order_id, version, status, stamp):
        try:
            return self._plain(self.t.update_item(
                Key={"pk": f"order#{order_id}"}, UpdateExpression="SET #s = :s, version = :n, updated_at = :t", ConditionExpression="version = :v",
                ExpressionAttributeNames={"#s": "status"}, ReturnValues="ALL_NEW",
                ExpressionAttributeValues={":s": status, ":n": version + 1, ":t": stamp, ":v": version})["Attributes"])
        except self.t.meta.client.exceptions.ConditionalCheckFailedException:
            return None
