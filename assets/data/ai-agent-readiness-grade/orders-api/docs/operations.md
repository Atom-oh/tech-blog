# Operations

- **Add a client:** `app.auth.new_client(store, id, scopes)`. The key is shown once and only its hash is stored.
- **Suspend a client:** set `active` to `false` on its record. It stops at the next request; other clients are not affected.
- **Replace a key:** create a second client record with the same `id`, switch the caller, then suspend the first.
- **Limits per client:** `daily_orders` and the approval threshold bound what one client can do in a day.
- **Rollback:** a deployment moves 10% of traffic for 5 minutes. The alarms in `template.yaml` return traffic to the previous version. To go back later,
  point the `live` alias to the previous version: `aws lambda update-alias --name live --function-version <previous>`.
- **Undo an order:** cancel it. One request changes one order in one transaction, so there is no half-finished state.
- **Audit:** each write leaves an `attempt` and a `done` entry with the client and request id in a bucket with Object Lock (90 days).
- **Staging:** deploy the same template with `Stage=staging` and load `docs/seed-orders.json`.
- **Change review:** `main` accepts only reviewed pull requests. After the merge, CI prints the change set without applying it, and a scheduled job checks drift every night.
