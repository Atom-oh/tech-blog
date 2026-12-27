# Orders API

A small HTTP API that creates, lists, confirms and cancels orders. Callers are programs, not people: each one has its own key.

## Run it locally

Python 3.9 or newer, nothing to install:

```bash
python3 -m app.server          # http://127.0.0.1:8080, prints an agent key and a reviewer key
export KEY=<agent key>
curl -s -X POST localhost:8080/v1/orders -H "Authorization: Bearer $KEY" \
  -H "Idempotency-Key: first-order-1" -d '{"item":"coffee-beans","quantity":2}'
```

Set `PORT` to use another port. Data is kept in memory and is gone when the process stops.

## What it does

- Orders above 100 items, and orders sent with `"draft": true`, stay `PENDING` until a client with `orders:approve` confirms them.
- Changing an order needs its current `version` in `If-Match`.
- The deployed service runs on API Gateway, Lambda and DynamoDB. `template.yaml` holds all of it.

See `docs/operations.md` for operations and `docs/data.md` for the data.
