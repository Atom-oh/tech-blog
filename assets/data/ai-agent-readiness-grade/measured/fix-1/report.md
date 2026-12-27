# Agentic Readiness Analysis Report
**Target**: /work/orders-api  
**Date**: 2026-12-27  
**Analyzed by**: AWS Transform Custom — Agentic Readiness Analysis  
**TD Version**: agentic-readiness-analysis (published version ID not resolvable: `atx custom def get` returned AccessDenied)  
**Repository Type**: application (auto-detected)  
**Repo Type Justification**: A single deployable service: Python source with entry points (app/lambda_handler.py handler, app/server.py __main__) and a SAM template that provisions one API, function and table. No sibling service units and no library packaging.  
**Service Archetype**: stateful-crud (auto-detected)  
**Archetype Justification**: Owns persistent state in DynamoDB and exposes create, list, read, cancel and confirm over an order lifecycle (PENDING/CONFIRMED/CANCELLED); it makes no fan-out calls and has no queue consumers.  
**Agent Scope**: write-enabled (inferred — `has_write_operations` is true: POST /v1/orders, /cancel, /confirm)  
- **Surface flags**:
  - has_persistent_data_store: true
  - has_http_rpc_surface: true
  - has_auth_surface: true
  - has_write_operations: true
  - has_logging_of_user_data: false

> Dev-library-application override: not applied (`has_http_rpc_surface` = true).  
> Read-only analysis: no source or configuration in the repository was changed; only this artifact bundle was added under `services/orders-api/agentic-readiness-analysis/`.

**Dependency and build evidence**: Dependency evidence comes from the project's own tooling. The repository has no dependency manifest: app/ uses only the standard library plus boto3 provided by the Lambda runtime. Installing the CI dependencies (`pip install "moto[dynamodb]==5.*" "openapi-spec-validator==0.7.*"`, .github/workflows/ci.yml) resolved moto 5.2.7, boto3/botocore 1.45.8 and openapi-spec-validator 0.7.2, with no known CVEs. `python3 -m unittest discover -s tests -v` then ran 28 tests, all passing, including the 14 DynamoDB (moto) cases. `openapi-spec-validator openapi.yaml` reported OK. The registry was reachable, so no finding is manifest-derived.

---

## Readiness Profile: Agent-Ready

**BLOCKERs**: 0 | **RISK-SAFETY**: 0 | **RISK-QUALITY**: 6 | **INFOs**: 4

**Classification rationale**: This repository has 0 BLOCKER findings and 0 RISK-SAFETY findings. The matched rule is "0 BLOCKER, 0 RISK-SAFETY → Agent-Ready", so the classification tier is **Agent-Ready** and the Readiness Profile is **Agent-Ready**. Both come from the same severity counts. The 6 RISK-QUALITY findings do not change the tier.

Deployment gate: Cleared for autonomous operation. Instrument observability. Define scope explicitly. Run a controlled pilot first. The RISK-QUALITY findings below, especially API-Q3, DATA-Q4 and STATE-Q2, make agent integrations more predictable and should be scheduled before broad rollout.

## Summary

| Severity | Count |
|----------|-------|
| BLOCKER | 0 |
| RISK-SAFETY | 0 |
| RISK-QUALITY | 6 |
| INFO | 4 |
| Pass (no finding) | 31 |
| N/A | 0 |
| Not Evaluated (extended) | 2 |
| **Total** | **43** |

**Core Questions Evaluated**: 25  
**Extended Questions Triggered**: 16  
**Extended Questions Not Triggered**: 2  
**Questions N/A (repo_type: application)**: 0  
**Service Archetype**: stateful-crud (auto-detected)

## BLOCKERs — Must Resolve Before Agent Deployment

No BLOCKERs identified. All five conditional BLOCKER questions (API-Q4, STATE-Q1, AUTH-Q6, DATA-Q1, DATA-Q2) were evaluated at write-enabled scope. API-Q4, STATE-Q1, AUTH-Q6 and DATA-Q2 pass. DATA-Q1 resolves to INFO because only its B3 classification sub-check fires.

## RISKs

### RISK-SAFETY — Must Address for Agent Safety

No RISK-SAFETY findings identified.

### RISK-QUALITY — Address as Capacity Allows

#### API-Q3: Structured Error Responses — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Finding**: Every error raised in the Lambda goes through `Problem` (app/core.py:15-21) and carries `code`, `message`, `retryable` and, where relevant, `field`, as openapi.yaml promises for "any error, including 429 with Retry-After" (openapi.yaml:100). Some error responses never reach that code. The `Api` resource in template.yaml (lines 46-52) sets stage throttling at 50 rps with a burst of 100, but defines no `GatewayResponses`. When the stage limit is hit, API Gateway answers 429 with its default body `{"message":"Too Many Requests"}` and no `Retry-After`. When the function fails or reaches its 10 s `Timeout` (template.yaml:59), API Gateway answers 502 `{"message":"Internal server error"}`. A slow DynamoDB or S3 call can cause that timeout: each boto3 call may take up to 3 attempts of 2 s connect plus 3 s read (app/lambda_handler.py:12), and one write request makes four or more such calls.
- **Gap**: These gateway errors are the shared-capacity and degradation cases, where an agent most needs to know whether to retry and when. Under concurrent agent load the stage throttle answers with no `error.code`, no `retryable` and no `Retry-After`, so an agent parsing the documented schema fails or guesses.
- **Compensating Controls**:
  - Agent tool wrappers treat any non-JSON-schema error body with status 429/502/504 as retryable with backoff.
  - Keep agent concurrency well below the 50 rps stage limit during a pilot.
- **Remediation Timeline**: Phase 3 (Quality), priority P2, effort Low
- **Recommendation**: Add `GatewayResponses` to the `Api` resource in template.yaml for `THROTTLED` (status 429, header `Retry-After: '1'`, body `{"error":{"code":"rate_limited","message":"too many requests","retryable":true}}`), `DEFAULT_5XX` and `INTEGRATION_TIMEOUT` (retryable true) and `DEFAULT_4XX` (retryable false), so every response matches `components.schemas.Error`. Keep the SDK retry budget inside the Lambda `Timeout`: lower `read_timeout`/`max_attempts` in app/lambda_handler.py or raise `Timeout`, so a slow dependency ends in the structured 500 from app/core.py:144-146 instead of a gateway 502. AGENTS.md asks that template.yaml changes be agreed with the owners first.
- **Evidence**: `template.yaml`, `openapi.yaml`, `app/core.py`, `app/lambda_handler.py`

#### STATE-Q2: Queryable Current State — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Finding**: The approval flow depends on a reviewer finding `PENDING` orders of other clients: `confirmOrder` is "Confirm a PENDING order of another client after reading it" (openapi.yaml). But `listOrders` always passes the caller's own client id to the store (app/core.py:107), so a reviewer calling `GET /v1/orders?status=PENDING` gets an empty list. I reproduced this against the in-memory store: an agent's 500-unit order was `PENDING`, and the reviewer's list returned `[]`. The only way a reviewer can see another client's order is `GET /v1/orders/{id}` with an id it already knows (app/core.py:110-114). The table has only the `by-client` index (template.yaml:27-30).
- **Gap**: Agent-proposed writes that need a person go into a queue nobody can query. Unless the agent passes the order id to a reviewer out of band, the order stays `PENDING` indefinitely, and no reviewer tool can list what waits.
- **Compensating Controls**:
  - The creating agent hands the PENDING order id to a human reviewer through its own channel (ticket or chat).
  - Reviewers read the audit bucket's attempt/done entries to find new order ids.
- **Remediation Timeline**: Phase 3 (Quality), priority P2, effort Medium
- **Recommendation**: Change openapi.yaml first, as AGENTS.md requires: let a client with `orders:approve` list `status=PENDING` orders across clients, excluding its own. In app/core.py route 1, choose the cross-client query when the caller has `orders:approve` and `status == PENDING`. Add the method to both `Memory` and `Dynamo` in app/store.py, served by a new GSI, for example a sparse `pending` attribute or a `by-status` (status, id) index, in template.yaml (agree this with the owners first). Add a test in tests/test_api.py.
- **Evidence**: `openapi.yaml`, `app/core.py`, `app/store.py`, `template.yaml`

#### DATA-Q4: Input Validation and Schema Enforcement — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Finding**: Most input is validated with structured errors: `item` and `quantity` are checked with field names (app/core.py:48-51), the body is capped at 4096 characters (app/core.py:33-34), `limit` is limited to 1-100, and the Idempotency-Key is checked. Two inputs are not. (1) `draft` is honored only when it is exactly JSON `true` (app/core.py:54). `"draft": "true"` (a string) or a misspelled `"Draft": true` is ignored without an error. I reproduced both: each order came back `201` with status `CONFIRMED` instead of `PENDING`. Unknown body fields are dropped, and openapi.yaml does not set `additionalProperties: false`. (2) The `status` query parameter is passed straight to the store (app/core.py:107). `status=pending` (lowercase) returns `200` with an empty list instead of a 422, although openapi.yaml limits it to the `Status` enum.
- **Gap**: LLM-built calls often send booleans as strings or change the case of enum values. Here those mistakes do not fail: an order the agent meant as a draft for human review is committed at once, and a misspelled filter makes the agent conclude that there are no orders in that state.
- **Compensating Controls**:
  - Agent tool schemas send `draft` as a strict boolean and `status` from a fixed enum.
  - For a pilot, have agents create orders only with draft: true and check that the returned status is PENDING.
- **Remediation Timeline**: Phase 3 (Quality), priority P2, effort Low
- **Recommendation**: In `create()` in app/core.py, reject a `draft` that is present but not a boolean, and reject unknown body keys, with `Problem(422, "invalid_field", ..., field)`. In the route-1 branch of `dispatch()`, reject a `status` outside {PENDING, CONFIRMED, CANCELLED} with 422 `invalid_field`, field `status`. Add `additionalProperties: false` to the createOrder body in openapi.yaml, and add one test per rule in tests/test_api.py.
- **Evidence**: `app/core.py`, `openapi.yaml`, `tests/test_api.py`

#### OBS-Q2: Alerting on Error Rates and Latency — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Finding**: template.yaml defines `ErrorAlarm` (API Gateway 5XXError above 2% for 3 minutes) and `LatencyAlarm` (p99 above 2000 ms), both paging `AlarmTopic` (template.yaml:77-102). Nothing alarms on 4XX responses. A misbehaving agent shows up as a burst of 429 `rate_limited`, 403 `daily_order_limit`/`self_approval`/`missing_scope`, or 409 `idempotency_key_reused` responses, all counted as 4XX. The JSON request log already records `client` and `status` for every request (app/core.py:147-148), but no metric filter reads it. docs/operations.md describes how to suspend a client, but nothing tells an operator when to do it.
- **Gap**: A runaway or compromised agent identity, the case AUTH-Q7's suspension procedure exists for, can hit its limits for hours without anyone being paged.
- **Compensating Controls**:
  - During a pilot, review the CloudWatch Logs Insights query `stats count() by client, status` daily.
- **Remediation Timeline**: Phase 3 (Quality), priority P2, effort Low
- **Recommendation**: In template.yaml, add an explicit `AWS::Logs::LogGroup` for the function and `AWS::Logs::MetricFilter`s on the request log, for example `{ $.status = 429 }` and `{ ($.status = 403) || ($.status = 409) }`, with `$.client` as a dimension. Add `AWS::CloudWatch::Alarm`s on those metrics with `AlarmActions: [!Ref AlarmTopic]`. Link the alarm to the 'Suspend a client' step in docs/operations.md.
- **Evidence**: `template.yaml`, `app/core.py`, `docs/operations.md`

#### ENG-Q1: Infrastructure Governance for Agent-Facing Surface — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Finding**: The whole agent-facing surface (API Gateway, Lambda, IAM policy, KMS key, DynamoDB table, audit bucket, alarms) is defined in template.yaml. CI is scoped tightly: the `change-set` job prints, but does not run, a change set for `orders-staging` (.github/workflows/ci.yml:26-38), and the nightly `drift` job checks `orders-production` (ci.yml:39-52). Nothing in the repository deploys `orders-production` or shows a reviewed change set for it. docs/operations.md only says `main` accepts reviewed pull requests, and no branch-protection rule is visible in the repo. Production is therefore deployed by hand with `sam deploy` from someone's checkout. CloudFormation drift detection compares resources with the template last deployed to the stack, so a manual deploy of an unreviewed template is not drift and the nightly job reports `IN_SYNC`. A failed drift check only marks the scheduled workflow failed and does not notify `AlarmTopic`.
- **Gap**: IAM, throttling or API changes to the production surface that agents call can reach production without review, and the existing detection cannot see them.
- **Compensating Controls**:
  - Until the job exists, require a second person to review the `sam deploy` change set for orders-production and record it in the pull request.
- **Remediation Timeline**: Phase 3 (Quality), priority P2, effort Medium
- **Recommendation**: Add a `deploy-production` job to .github/workflows/ci.yml with `environment: production`, using GitHub required reviewers. The job creates the change set for `orders-production`, shows it, and runs it only after approval, with an OIDC role whose trust policy is limited to that environment. Remove standing human permission to update the stack outside this role. Send drift-job failures to the on-call channel, for example by publishing to the same SNS topic.
- **Evidence**: `.github/workflows/ci.yml`, `template.yaml`, `docs/operations.md`

#### ENG-Q2: CI/CD with API Contract Testing — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Finding**: CI runs the unit tests against both stores, validates openapi.yaml, and blocks breaking spec changes with `oasdiff breaking` (.github/workflows/ci.yml:18-25). No step checks that what `handle()` accepts and returns matches openapi.yaml, so code-side drift passes CI. Drift already exists. openapi.yaml:10 allows any `Idempotency-Key` of 8-80 characters, but app/core.py:46 also requires `[\w-]`, and `order.2026.0001`, valid under the spec, is refused with 400 `missing_idempotency_key` and a message that only mentions the length. openapi.yaml types `draft` as boolean while the code accepts any type (see DATA-Q4). A change to the fields in `view()` (app/core.py:28-29) would pass CI unless a unit test happened to read that field. The `tufin/oasdiff` image is not pinned to a version or digest (ci.yml:25).
- **Gap**: Agent tools are generated from openapi.yaml, so a difference between the spec and the code breaks those tools in production even though the spec-diff check passes.
- **Compensating Controls**:
  - Generate agent tool definitions from openapi.yaml and run the README curl flow against `python3 -m app.server` before each release.
- **Remediation Timeline**: Phase 3 (Quality), priority P2, effort Medium
- **Recommendation**: Add a contract test to tests/ that loads openapi.yaml and, for every response of `core.handle()` in the existing cases, validates the body against the operation's response schema. `openapi-schema-validator` is already installed in CI as a dependency of `openapi-spec-validator`. Also validate each request the tests send against the request schema. Make the spec and the code agree on the Idempotency-Key pattern (`pattern: "^[\\w-]{8,80}$"` in openapi.yaml, or allow more characters in app/core.py), and fix the error message. Pin `tufin/oasdiff` to a digest.
- **Evidence**: `.github/workflows/ci.yml`, `openapi.yaml`, `app/core.py`, `tests/test_api.py`

## INFOs — Architecture and Design Inputs

### API-Q7: Event Emission for State Changes

- **Severity**: INFO
- **Finding**: An order created with `draft: true` or a quantity above 100 stays `PENDING` until another client with `orders:approve` confirms it (app/core.py:54, README.md). The package publishes no event when an order enters `PENDING` or moves to `CONFIRMED`/`CANCELLED`: template.yaml has no EventBridge, SNS or SQS resource, and the function policy (template.yaml:67-73) grants no publish action.
- **Implication**: An agent waiting on approval has to poll `GET /v1/orders/{id}`, and a reviewer gets no notice that something is waiting (see STATE-Q2). Proposed orders can sit in `PENDING` with nobody aware of them.
- **Recommendation**: Publish an `OrderStatusChanged` event (id, status, version, updated_at; no client key) from the transport layer in app/lambda_handler.py after a successful write, so app/core.py stays transport-free as AGENTS.md requires. Add an `AWS::Events::EventBus`, or use the default bus, and a scoped `events:PutEvents` statement in template.yaml. Document the event in an AsyncAPI file next to openapi.yaml.
- **Evidence**: `template.yaml`, `app/core.py`, `app/lambda_handler.py`, `README.md`

### API-Q8: Rate Limit Documentation and Headers

- **Severity**: INFO
- **Finding**: Per-client limits are enforced: `per_minute` (default 60) and `daily_orders` (default 50) in app/auth.py:10-13, applied in app/core.py:91-92 and app/store.py. API Gateway also throttles the stage at 50 rps with a burst of 100 (template.yaml:52). openapi.yaml states none of these numbers and does not say that the daily counter resets at 00:00 UTC (the `stamp[:10]` day key in app/core.py:58). The 429 always sends `Retry-After: 60` (app/core.py:92), even when the fixed one-minute window resets in a few seconds. The daily-limit 403 (`daily_order_limit`, app/core.py:62) gives no reset time, and no response carries a remaining-quota header.
- **Implication**: Agents cannot pace themselves before they hit a limit. They wait longer than needed after a 429 and cannot tell when `daily_order_limit` clears.
- **Recommendation**: Document the per-client and stage limits, and the UTC-day reset, in openapi.yaml (info.description or the `Error` response description). In app/core.py, set `Retry-After` to the seconds left in the current minute (`60 - int(time.time()) % 60`). Add `Retry-After` up to the next UTC midnight on `daily_order_limit`. Return `RateLimit-Limit`/`RateLimit-Remaining`, derived from the count `store.hit` already returns.
- **Evidence**: `openapi.yaml`, `app/core.py`, `app/auth.py`, `template.yaml`

### DATA-Q1: Sensitive Data Classification

- **Severity**: INFO
- **Finding**: B1 clear: responses go through `view()` (app/core.py:28-29), which returns only order fields, never `client`, and no route returns client records. B2 clear: `orders:read`, `orders:write` and `orders:approve` separate access, and records are scoped to the owning client (app/core.py:69, 112). B3: docs/data.md classifies only the order fields. The same DynamoDB table stores client records (`client#<key_hash>` with `key_hash`, `scopes`, `active`, `per_minute`, `daily_orders`; app/store.py:65-66, app/auth.py:12-13), idempotency records (`key#...` with `order_id` and `digest`) and rate/day counters (app/store.py:72-93). None of these are listed or classified.
- **Implication**: Anyone building agent tools or data pipelines from docs/data.md would not know that the table holds credential-derived data (`key_hash`), which must never be exported or exposed.
- **Recommendation**: Add the client, idempotency-key and counter record types to docs/data.md. Classify `key_hash` as credential-derived (secret, never returned) and `scopes`/`active` as security configuration. Optionally tag the `Table` resource in template.yaml with a data-classification tag.
- **Evidence**: `docs/data.md`, `app/store.py`, `app/auth.py`, `app/core.py`

### OBS-Q3: Business Outcome Metrics

- **Severity**: INFO
- **Finding**: The only metrics are API Gateway infrastructure metrics (`MetricsEnabled: true`, template.yaml:52) and the two alarms. The package produces clear business outcomes: orders created as `CONFIRMED` or as `PENDING`, confirmations, cancellations and daily-limit refusals. None of them is published as a metric, and there is no metric for how many orders wait in `PENDING` or for how long.
- **Implication**: When agents create the orders, there is no signal of whether their work leads to good outcomes. For example, nobody would see a rising share of cancellations or a growing PENDING backlog.
- **Recommendation**: Write CloudWatch Embedded Metric Format lines from `log()`/`audit()` in app/lambda_handler.py. This adds no dependency and keeps app/core.py transport-free. Publish `OrdersCreated` (dimension: status), `OrdersConfirmed`, `OrdersCancelled` and `DailyLimitHit` per client. Add a dashboard or alarm on the PENDING backlog in template.yaml.
- **Evidence**: `app/lambda_handler.py`, `template.yaml`

## Detailed Findings

### 01 — API Surface and Interface Design

#### API-Q1: Documented API Interface
- **Severity**: Pass
- **Finding**: REST API documented in openapi.yaml (createOrder, listOrders, getOrder, cancelOrder, confirmOrder under /v1) and implemented by the ROUTES table in app/core.py. Integration is API-only; no direct database, file or UI integration path.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `openapi.yaml`, `app/core.py`

#### API-Q2: Machine-Readable API Specification
- **Severity**: Pass
- **Finding**: openapi.yaml (OpenAPI 3.0.3) is the maintained contract; it is validated in CI (`openapi-spec-validator`, and it validated OK in this analysis) and diffed for breaking changes with oasdiff on every pull request. AGENTS.md requires contract-first changes. Drift between code and spec is covered by ENG-Q2.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `openapi.yaml`, `.github/workflows/ci.yml`, `AGENTS.md`

#### API-Q3: Structured Error Responses
- **Severity**: RISK-QUALITY
- **Finding**: Every error raised in the Lambda goes through `Problem` (app/core.py:15-21) and carries `code`, `message`, `retryable` and, where relevant, `field`, as openapi.yaml promises for "any error, including 429 with Retry-After" (openapi.yaml:100). Some error responses never reach that code. The `Api` resource in template.yaml (lines 46-52) sets stage throttling at 50 rps with a burst of 100, but defines no `GatewayResponses`. When the stage limit is hit, API Gateway answers 429 with its default body `{"message":"Too Many Requests"}` and no `Retry-After`. When the function fails or reaches its 10 s `Timeout` (template.yaml:59), API Gateway answers 502 `{"message":"Internal server error"}`. A slow DynamoDB or S3 call can cause that timeout: each boto3 call may take up to 3 attempts of 2 s connect plus 3 s read (app/lambda_handler.py:12), and one write request makes four or more such calls.
- **Gap**: These gateway errors are the shared-capacity and degradation cases, where an agent most needs to know whether to retry and when. Under concurrent agent load the stage throttle answers with no `error.code`, no `retryable` and no `Retry-After`, so an agent parsing the documented schema fails or guesses.
- **Recommendation**: Add `GatewayResponses` to the `Api` resource in template.yaml for `THROTTLED` (status 429, header `Retry-After: '1'`, body `{"error":{"code":"rate_limited","message":"too many requests","retryable":true}}`), `DEFAULT_5XX` and `INTEGRATION_TIMEOUT` (retryable true) and `DEFAULT_4XX` (retryable false), so every response matches `components.schemas.Error`. Keep the SDK retry budget inside the Lambda `Timeout`: lower `read_timeout`/`max_attempts` in app/lambda_handler.py or raise `Timeout`, so a slow dependency ends in the structured 500 from app/core.py:144-146 instead of a gateway 502. AGENTS.md asks that template.yaml changes be agreed with the owners first.
- **Evidence**: `template.yaml`, `openapi.yaml`, `app/core.py`, `app/lambda_handler.py`

#### API-Q4: Idempotent Write Operations ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated at BLOCKER ceiling; control present, no finding
- **Finding**: Conditional (agent_scope=write-enabled, BLOCKER ceiling): POST /v1/orders requires an Idempotency-Key. A repeated key with the same body returns the first order (200), and a different body gets 409 idempotency_key_reused (app/core.py:44-63). In Dynamo the order, the key and the daily counter are written in one TransactWriteItems with attribute_not_exists on the key (app/store.py:85-104); keys are scoped per client and kept 48 h (TTL 172800). cancel/confirm need If-Match, so a retried transition cannot apply twice (412/409). Covered by test_same_key_makes_one_order against both stores.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/core.py`, `app/store.py`, `tests/test_api.py`

#### API-Q5: Structured Response Format
- **Severity**: Pass
- **Finding**: All responses are JSON with Content-Type application/json and a fixed Order/Error shape (app/core.py handle(), openapi.yaml components).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/core.py`, `openapi.yaml`

#### API-Q6: Asynchronous Operation Support
- **Severity**: Not Evaluated (extended)
- **Finding**: Extended question not triggered for this service. Archetype: `stateful-crud`, agent_scope: `write-enabled`.
- **Trigger**: Extended question not triggered: no operation runs longer than 30 s. Lambda Timeout is 10 s (template.yaml) and every route is a single synchronous DynamoDB operation.
- **Gap**: Not evaluated
- **Recommendation**: Not evaluated
- **Evidence**: Not evaluated

#### API-Q7: Event Emission for State Changes
- **Severity**: INFO
- **Finding**: An order created with `draft: true` or a quantity above 100 stays `PENDING` until another client with `orders:approve` confirms it (app/core.py:54, README.md). The package publishes no event when an order enters `PENDING` or moves to `CONFIRMED`/`CANCELLED`: template.yaml has no EventBridge, SNS or SQS resource, and the function policy (template.yaml:67-73) grants no publish action.
- **Gap**: An agent waiting on approval has to poll `GET /v1/orders/{id}`, and a reviewer gets no notice that something is waiting (see STATE-Q2). Proposed orders can sit in `PENDING` with nobody aware of them.
- **Recommendation**: Publish an `OrderStatusChanged` event (id, status, version, updated_at; no client key) from the transport layer in app/lambda_handler.py after a successful write, so app/core.py stays transport-free as AGENTS.md requires. Add an `AWS::Events::EventBus`, or use the default bus, and a scoped `events:PutEvents` statement in template.yaml. Document the event in an AsyncAPI file next to openapi.yaml.
- **Evidence**: `template.yaml`, `app/core.py`, `app/lambda_handler.py`, `README.md`

#### API-Q8: Rate Limit Documentation and Headers
- **Severity**: INFO
- **Finding**: Per-client limits are enforced: `per_minute` (default 60) and `daily_orders` (default 50) in app/auth.py:10-13, applied in app/core.py:91-92 and app/store.py. API Gateway also throttles the stage at 50 rps with a burst of 100 (template.yaml:52). openapi.yaml states none of these numbers and does not say that the daily counter resets at 00:00 UTC (the `stamp[:10]` day key in app/core.py:58). The 429 always sends `Retry-After: 60` (app/core.py:92), even when the fixed one-minute window resets in a few seconds. The daily-limit 403 (`daily_order_limit`, app/core.py:62) gives no reset time, and no response carries a remaining-quota header.
- **Gap**: Agents cannot pace themselves before they hit a limit. They wait longer than needed after a 429 and cannot tell when `daily_order_limit` clears.
- **Recommendation**: Document the per-client and stage limits, and the UTC-day reset, in openapi.yaml (info.description or the `Error` response description). In app/core.py, set `Retry-After` to the seconds left in the current minute (`60 - int(time.time()) % 60`). Add `Retry-After` up to the next UTC midnight on `daily_order_limit`. Return `RateLimit-Limit`/`RateLimit-Remaining`, derived from the count `store.hit` already returns.
- **Evidence**: `openapi.yaml`, `app/core.py`, `app/auth.py`, `template.yaml`

### 02 — Authentication, Authorization, and Identity

#### AUTH-Q1: Machine Identity Authentication
- **Severity**: Pass
- **Finding**: One random 256-bit key per machine client (secrets.token_urlsafe(32)); only its SHA-256 is stored (app/auth.py). Every request authenticates to a named client id, which is written as `principal` in each audit entry and as `client` in the request log (app/core.py dispatch/handle).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/auth.py`, `app/core.py`

#### AUTH-Q2: Scoped Permissions (Least Privilege)
- **Severity**: Pass
- **Finding**: Per-client scopes orders:read / orders:write / orders:approve (app/auth.py new_client; README demo issues a read+write agent and a read+approve reviewer). The Lambda IAM policy lists only GetItem/PutItem/UpdateItem on the table, Query on the by-client index, s3:PutObject on the audit bucket and kms:Decrypt/GenerateDataKey on the data key (template.yaml). The KMS key policy is the standard account-root default.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/auth.py`, `template.yaml`, `README.md`

#### AUTH-Q3: Action-Level Authorization
- **Severity**: Pass
- **Finding**: Each route in ROUTES is bound to one scope and checked before dispatch (403 missing_scope, app/core.py). Reading does not allow writing, and writing does not allow confirming. Tested in test_client_without_a_valid_key_or_scope_is_refused and test_large_or_draft_order_waits_for_a_reviewer.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/core.py`, `tests/test_api.py`

#### AUTH-Q4: Identity Propagation and Delegation
- **Severity**: Pass
- **Finding**: By design: 'Callers are programs, not people: each one has its own key' (README.md). There is no end-user subject; orders belong to the calling client, and the service makes no downstream calls that would need propagated identity. No user data is held (docs/data.md), so acting as self versus on behalf of a user carries no privilege difference here.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `README.md`, `docs/data.md`

#### AUTH-Q5: Credential Management
- **Severity**: Pass
- **Finding**: No credentials in the repository. The Lambda uses its IAM execution role; client keys are generated at runtime, shown once and stored as SHA-256 only (app/auth.py). Key replacement is documented without downtime (create a second record for the same id, switch, suspend the first; docs/operations.md). The only literal credentials are moto dummy values ('x') in tests/test_api.py.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/auth.py`, `docs/operations.md`, `tests/test_api.py`

#### AUTH-Q6: Immutable Audit Logging ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated at BLOCKER ceiling; control present, no finding
- **Finding**: Conditional (agent_scope=write-enabled, BLOCKER ceiling): every write records an `attempt` entry before the change and a `done` entry after it, both with principal, request_id and action. A failed audit write stops the change (app/core.py dispatch; test_failed_audit_stops_the_change). Entries go to AuditBucket with Object Lock in COMPLIANCE mode for 90 days, versioning, public access blocked and a SHA256 checksum per object (template.yaml, app/lambda_handler.py audit()). The function can only PutObject.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/core.py`, `app/lambda_handler.py`, `template.yaml`, `tests/test_api.py`

#### AUTH-Q7: Agent Identity Suspension
- **Severity**: Pass
- **Finding**: Each client record has an `active` flag that authenticate() checks on every request with a strongly consistent read (app/auth.py, app/store.py _get ConsistentRead=True), so suspension takes effect on the next request and other clients are unaffected (docs/operations.md; test_suspended_client_is_refused_and_others_continue). Detection that should trigger a suspension is covered by OBS-Q2.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/auth.py`, `app/store.py`, `docs/operations.md`, `tests/test_api.py`

### 03 — State Management and Transactional Integrity

#### STATE-Q1: Compensation and Rollback ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated at BLOCKER ceiling; control present, no finding
- **Finding**: Conditional (agent_scope=write-enabled, BLOCKER ceiling): no multi-step writes exist. Each request changes one order in one transaction: create is a single TransactWriteItems over the order, key and counter, and cancel/confirm are a single conditional UpdateItem (app/store.py). The compensating action for an order is cancel (docs/operations.md 'Undo an order'). A failure after the 'attempt' audit entry leaves no partial business state.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/store.py`, `docs/operations.md`

#### STATE-Q2: Queryable Current State
- **Severity**: RISK-QUALITY
- **Finding**: The approval flow depends on a reviewer finding `PENDING` orders of other clients: `confirmOrder` is "Confirm a PENDING order of another client after reading it" (openapi.yaml). But `listOrders` always passes the caller's own client id to the store (app/core.py:107), so a reviewer calling `GET /v1/orders?status=PENDING` gets an empty list. I reproduced this against the in-memory store: an agent's 500-unit order was `PENDING`, and the reviewer's list returned `[]`. The only way a reviewer can see another client's order is `GET /v1/orders/{id}` with an id it already knows (app/core.py:110-114). The table has only the `by-client` index (template.yaml:27-30).
- **Gap**: Agent-proposed writes that need a person go into a queue nobody can query. Unless the agent passes the order id to a reviewer out of band, the order stays `PENDING` indefinitely, and no reviewer tool can list what waits.
- **Recommendation**: Change openapi.yaml first, as AGENTS.md requires: let a client with `orders:approve` list `status=PENDING` orders across clients, excluding its own. In app/core.py route 1, choose the cross-client query when the caller has `orders:approve` and `status == PENDING`. Add the method to both `Memory` and `Dynamo` in app/store.py, served by a new GSI, for example a sparse `pending` attribute or a `by-status` (status, id) index, in template.yaml (agree this with the owners first). Add a test in tests/test_api.py.
- **Evidence**: `openapi.yaml`, `app/core.py`, `app/store.py`, `template.yaml`

#### STATE-Q3: Concurrency Controls ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated at RISK-SAFETY; control present, no finding
- **Finding**: Scope-calibrated (write-enabled, RISK-SAFETY): optimistic concurrency through the `version` field and a required If-Match header (412 version_mismatch). DynamoDB enforces it with ConditionExpression 'version = :v', and Memory with a lock (app/core.py change(), app/store.py update_status). Tested in test_cancel_needs_the_current_version.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/core.py`, `app/store.py`, `tests/test_api.py`

#### STATE-Q4: Circuit Breakers and Resilience
- **Severity**: Pass
- **Finding**: The only dependencies are DynamoDB and S3. The boto3 Config sets connect_timeout 2 s, read_timeout 3 s and standard retry mode with max_attempts 3 (app/lambda_handler.py); standard mode includes a client-side retry quota that stops retries when failures pile up. Lambda Timeout 10 s and the API Gateway stage throttle bound the load. The unstructured 502 when the retry budget exceeds the Lambda timeout is covered by API-Q3.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/lambda_handler.py`, `template.yaml`

#### STATE-Q5: Rate Limiting and Throttling
- **Severity**: Pass
- **Finding**: Two layers: an API Gateway stage throttle (ThrottlingRateLimit 50, ThrottlingBurstLimit 100, template.yaml) and a per-client per-minute limit (default 60, app/auth.py) enforced before routing with 429 rate_limited and Retry-After (app/core.py). One client cannot exhaust another's limit (test_too_many_requests).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `template.yaml`, `app/core.py`, `app/auth.py`, `tests/test_api.py`

#### STATE-Q6: Blast Radius and Transaction Limits ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated at RISK-SAFETY; control present, no finding
- **Finding**: Scope-calibrated (write-enabled, RISK-SAFETY): per-client business caps exist. `daily_orders` (default 50) is enforced atomically in the same transaction as the order (app/store.py create_order), and orders above 100 units need a second client's confirmation (APPROVAL_ABOVE in app/core.py). There are no bulk or delete operations: cancel touches one own order per request (docs/operations.md 'Limits per client'; test_daily_limit).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/store.py`, `app/core.py`, `docs/operations.md`, `tests/test_api.py`

#### STATE-Q7: Graceful Degradation Signaling
- **Severity**: Not Evaluated (extended)
- **Finding**: Extended question not triggered for this service. Archetype: `stateful-crud`, agent_scope: `write-enabled`.
- **Trigger**: Extended question not triggered: no priority (P0) was supplied and the repository does not mark the service as critical path. Note: list responses carry `as_of`, and docs/data.md documents the list's eventual consistency.
- **Gap**: Not evaluated
- **Recommendation**: Not evaluated
- **Evidence**: Not evaluated

### 04 — Human-in-the-Loop and Approval Workflows

#### HITL-Q1: Draft/Pending State ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated at RISK-SAFETY; control present, no finding
- **Finding**: Scope-calibrated (write-enabled, RISK-SAFETY): orders sent with `draft: true` or above 100 units are created as PENDING and need POST /v1/orders/{id}/confirm (app/core.py create/change; openapi.yaml; test_large_or_draft_order_waits_for_a_reviewer). The silent loss of a malformed draft flag is covered by DATA-Q4.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/core.py`, `openapi.yaml`, `tests/test_api.py`

#### HITL-Q2: Configurable Approval Gates ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated at RISK-SAFETY; control present, no finding
- **Finding**: Scope-calibrated (write-enabled, RISK-SAFETY): confirmation needs a separate scope (orders:approve), and the creating client can never confirm its own order (403 self_approval; test_maker_cannot_confirm_its_own_order). The threshold is set per operation in APPROVAL_ABOVE (app/core.py). Whether the approving client is a person rests on key issuance (docs/operations.md 'Add a client'); the code does not check it. Reviewer discoverability is covered by STATE-Q2.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/core.py`, `docs/operations.md`, `tests/test_api.py`

#### HITL-Q3: Sandbox/Staging Environment
- **Severity**: Pass
- **Finding**: The same template deploys a staging stack (Stage AllowedValues staging|production; CI creates change sets for orders-staging), with seed data in docs/seed-orders.json (docs/operations.md 'Staging'). A local server with an in-memory store and demo agent and reviewer keys runs with no dependencies (app/server.py, README.md).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `template.yaml`, `.github/workflows/ci.yml`, `docs/seed-orders.json`, `docs/operations.md`, `app/server.py`

### 05 — Data Accessibility and Quality

#### DATA-Q1: Sensitive Data Classification ⚡
- **Severity**: INFO
- **Conditional**: agent_scope is "write-enabled" — evaluated as INFO (Resolved to INFO: Stage A = Yes (the table persists credential digests); B1 and B2 clear; only B3 fires.)
- **Sub-checks**: B1 clear — view() returns id, item, quantity, status, version, created_at, updated_at only; client records are never returned. B2 clear — Scopes orders:read / orders:write / orders:approve, plus per-client ownership checks. B3 fires (INFO) — docs/data.md omits client#, key# and counter records, including key_hash.
- **Finding**: B1 clear: responses go through `view()` (app/core.py:28-29), which returns only order fields, never `client`, and no route returns client records. B2 clear: `orders:read`, `orders:write` and `orders:approve` separate access, and records are scoped to the owning client (app/core.py:69, 112). B3: docs/data.md classifies only the order fields. The same DynamoDB table stores client records (`client#<key_hash>` with `key_hash`, `scopes`, `active`, `per_minute`, `daily_orders`; app/store.py:65-66, app/auth.py:12-13), idempotency records (`key#...` with `order_id` and `digest`) and rate/day counters (app/store.py:72-93). None of these are listed or classified.
- **Gap**: Anyone building agent tools or data pipelines from docs/data.md would not know that the table holds credential-derived data (`key_hash`), which must never be exported or exposed.
- **Recommendation**: Add the client, idempotency-key and counter record types to docs/data.md. Classify `key_hash` as credential-derived (secret, never returned) and `scopes`/`active` as security configuration. Optionally tag the `Table` resource in template.yaml with a data-classification tag.
- **Evidence**: `docs/data.md`, `app/store.py`, `app/auth.py`, `app/core.py`

#### DATA-Q2: Data Residency and Sovereignty ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated at BLOCKER ceiling; control present, no finding
- **Finding**: Conditional (agent_scope=write-enabled, BLOCKER ceiling). By design: 'No personal, health or payment data is accepted or stored. The data is outside residency rules (GDPR, PIPA), and callers may pass it to a model in any Region.' (docs/data.md). Input validation enforces it: item is limited to [a-z0-9-]{1,40} and quantity to an integer (app/core.py).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `docs/data.md`, `app/core.py`

#### DATA-Q3: Selective Query Support
- **Severity**: Pass
- **Finding**: listOrders supports limit 1-100 (default 20, validated), an opaque cursor and a status filter. The DynamoDB store pages through the by-client GSI (openapi.yaml, app/core.py, app/store.py; test_pages).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `openapi.yaml`, `app/core.py`, `app/store.py`, `tests/test_api.py`

#### DATA-Q4: Input Validation and Schema Enforcement
- **Severity**: RISK-QUALITY
- **Finding**: Most input is validated with structured errors: `item` and `quantity` are checked with field names (app/core.py:48-51), the body is capped at 4096 characters (app/core.py:33-34), `limit` is limited to 1-100, and the Idempotency-Key is checked. Two inputs are not. (1) `draft` is honored only when it is exactly JSON `true` (app/core.py:54). `"draft": "true"` (a string) or a misspelled `"Draft": true` is ignored without an error. I reproduced both: each order came back `201` with status `CONFIRMED` instead of `PENDING`. Unknown body fields are dropped, and openapi.yaml does not set `additionalProperties: false`. (2) The `status` query parameter is passed straight to the store (app/core.py:107). `status=pending` (lowercase) returns `200` with an empty list instead of a 422, although openapi.yaml limits it to the `Status` enum.
- **Gap**: LLM-built calls often send booleans as strings or change the case of enum values. Here those mistakes do not fail: an order the agent meant as a draft for human review is committed at once, and a misspelled filter makes the agent conclude that there are no orders in that state.
- **Recommendation**: In `create()` in app/core.py, reject a `draft` that is present but not a boolean, and reject unknown body keys, with `Problem(422, "invalid_field", ..., field)`. In the route-1 branch of `dispatch()`, reject a `status` outside {PENDING, CONFIRMED, CANCELLED} with 422 `invalid_field`, field `status`. Add `additionalProperties: false` to the createOrder body in openapi.yaml, and add one test per rule in tests/test_api.py.
- **Evidence**: `app/core.py`, `openapi.yaml`, `tests/test_api.py`

#### DATA-Q5: Temporal Metadata and Freshness
- **Severity**: Pass
- **Finding**: Orders carry created_at and updated_at in UTC ISO 8601. List responses add `as_of`. Single reads are strongly consistent (ConsistentRead=True), and docs/data.md states that the list can lag by about a second.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/core.py`, `app/store.py`, `docs/data.md`

#### DATA-Q6: PII Redaction in Logs
- **Severity**: Pass
- **Finding**: The request log holds only level, request_id, client id, method, status and duration; the error log holds only the exception type (app/core.py handle()). AGENTS.md forbids request content in logs, and test_write_is_audited_and_content_is_not_logged checks that item values and keys never reach logs or audit entries. No PII is held (docs/data.md).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/core.py`, `AGENTS.md`, `tests/test_api.py`, `docs/data.md`

#### DATA-Q7: Data Quality Awareness
- **Severity**: Pass
- **Finding**: Data quality is enforced when data is written: a fixed schema, strict validation of item and quantity, and atomic idempotency. No dataset in this package lacks a quality signal that agents would need.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `app/core.py`

### 06 — Discoverability and Semantic Readiness

#### DISC-Q1: Schema Versioning and API Contracts
- **Severity**: Pass
- **Finding**: The contract is versioned by path (/v1; 'Breaking changes get a new path prefix (/v2)', openapi.yaml info) and info.version 1.0.0. Breaking spec changes fail pull requests through oasdiff (.github/workflows/ci.yml), and the field dictionary is in docs/data.md. Conformance of the code to the spec is covered by ENG-Q2.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `openapi.yaml`, `.github/workflows/ci.yml`, `docs/data.md`

#### DISC-Q2: Semantically Meaningful Field Names
- **Severity**: Pass
- **Finding**: Field names are plain words throughout openapi.yaml schemas and app/core.py view(): id, item, quantity, status, version, created_at, updated_at, next_cursor, as_of, error.code/message/retryable/field.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `openapi.yaml`, `app/core.py`

#### DISC-Q3: Data Catalog / Metadata Layer
- **Severity**: Pass
- **Finding**: docs/data.md is a data dictionary that gives each order field's meaning and class; openapi.yaml describes every operation. The missing classification of non-order records is covered by DATA-Q1.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `docs/data.md`, `openapi.yaml`

### 07 — Observability of Target Systems

#### OBS-Q1: Distributed Tracing and Structured Logging
- **Severity**: Pass
- **Finding**: X-Ray is active on API Gateway (TracingEnabled) and Lambda (Tracing: Active) in template.yaml. A W3C traceparent trace id is adopted as request_id, or a new one is generated, and returned as X-Request-Id. The same id appears in the JSON request log and in both audit entries (app/core.py handle()).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `template.yaml`, `app/core.py`

#### OBS-Q2: Alerting on Error Rates and Latency
- **Severity**: RISK-QUALITY
- **Finding**: template.yaml defines `ErrorAlarm` (API Gateway 5XXError above 2% for 3 minutes) and `LatencyAlarm` (p99 above 2000 ms), both paging `AlarmTopic` (template.yaml:77-102). Nothing alarms on 4XX responses. A misbehaving agent shows up as a burst of 429 `rate_limited`, 403 `daily_order_limit`/`self_approval`/`missing_scope`, or 409 `idempotency_key_reused` responses, all counted as 4XX. The JSON request log already records `client` and `status` for every request (app/core.py:147-148), but no metric filter reads it. docs/operations.md describes how to suspend a client, but nothing tells an operator when to do it.
- **Gap**: A runaway or compromised agent identity, the case AUTH-Q7's suspension procedure exists for, can hit its limits for hours without anyone being paged.
- **Recommendation**: In template.yaml, add an explicit `AWS::Logs::LogGroup` for the function and `AWS::Logs::MetricFilter`s on the request log, for example `{ $.status = 429 }` and `{ ($.status = 403) || ($.status = 409) }`, with `$.client` as a dimension. Add `AWS::CloudWatch::Alarm`s on those metrics with `AlarmActions: [!Ref AlarmTopic]`. Link the alarm to the 'Suspend a client' step in docs/operations.md.
- **Evidence**: `template.yaml`, `app/core.py`, `docs/operations.md`

#### OBS-Q3: Business Outcome Metrics
- **Severity**: INFO
- **Finding**: The only metrics are API Gateway infrastructure metrics (`MetricsEnabled: true`, template.yaml:52) and the two alarms. The package produces clear business outcomes: orders created as `CONFIRMED` or as `PENDING`, confirmations, cancellations and daily-limit refusals. None of them is published as a metric, and there is no metric for how many orders wait in `PENDING` or for how long.
- **Gap**: When agents create the orders, there is no signal of whether their work leads to good outcomes. For example, nobody would see a rising share of cancellations or a growing PENDING backlog.
- **Recommendation**: Write CloudWatch Embedded Metric Format lines from `log()`/`audit()` in app/lambda_handler.py. This adds no dependency and keeps app/core.py transport-free. Publish `OrdersCreated` (dimension: status), `OrdersConfirmed`, `OrdersCancelled` and `DailyLimitHit` per client. Add a dashboard or alarm on the PENDING backlog in template.yaml.
- **Evidence**: `app/lambda_handler.py`, `template.yaml`

### 08 — Engineering and Deployment Maturity

#### ENG-Q1: Infrastructure Governance for Agent-Facing Surface
- **Severity**: RISK-QUALITY
- **Finding**: The whole agent-facing surface (API Gateway, Lambda, IAM policy, KMS key, DynamoDB table, audit bucket, alarms) is defined in template.yaml. CI is scoped tightly: the `change-set` job prints, but does not run, a change set for `orders-staging` (.github/workflows/ci.yml:26-38), and the nightly `drift` job checks `orders-production` (ci.yml:39-52). Nothing in the repository deploys `orders-production` or shows a reviewed change set for it. docs/operations.md only says `main` accepts reviewed pull requests, and no branch-protection rule is visible in the repo. Production is therefore deployed by hand with `sam deploy` from someone's checkout. CloudFormation drift detection compares resources with the template last deployed to the stack, so a manual deploy of an unreviewed template is not drift and the nightly job reports `IN_SYNC`. A failed drift check only marks the scheduled workflow failed and does not notify `AlarmTopic`.
- **Gap**: IAM, throttling or API changes to the production surface that agents call can reach production without review, and the existing detection cannot see them.
- **Recommendation**: Add a `deploy-production` job to .github/workflows/ci.yml with `environment: production`, using GitHub required reviewers. The job creates the change set for `orders-production`, shows it, and runs it only after approval, with an OIDC role whose trust policy is limited to that environment. Remove standing human permission to update the stack outside this role. Send drift-job failures to the on-call channel, for example by publishing to the same SNS topic.
- **Evidence**: `.github/workflows/ci.yml`, `template.yaml`, `docs/operations.md`

#### ENG-Q2: CI/CD with API Contract Testing
- **Severity**: RISK-QUALITY
- **Finding**: CI runs the unit tests against both stores, validates openapi.yaml, and blocks breaking spec changes with `oasdiff breaking` (.github/workflows/ci.yml:18-25). No step checks that what `handle()` accepts and returns matches openapi.yaml, so code-side drift passes CI. Drift already exists. openapi.yaml:10 allows any `Idempotency-Key` of 8-80 characters, but app/core.py:46 also requires `[\w-]`, and `order.2026.0001`, valid under the spec, is refused with 400 `missing_idempotency_key` and a message that only mentions the length. openapi.yaml types `draft` as boolean while the code accepts any type (see DATA-Q4). A change to the fields in `view()` (app/core.py:28-29) would pass CI unless a unit test happened to read that field. The `tufin/oasdiff` image is not pinned to a version or digest (ci.yml:25).
- **Gap**: Agent tools are generated from openapi.yaml, so a difference between the spec and the code breaks those tools in production even though the spec-diff check passes.
- **Recommendation**: Add a contract test to tests/ that loads openapi.yaml and, for every response of `core.handle()` in the existing cases, validates the body against the operation's response schema. `openapi-schema-validator` is already installed in CI as a dependency of `openapi-spec-validator`. Also validate each request the tests send against the request schema. Make the spec and the code agree on the Idempotency-Key pattern (`pattern: "^[\\w-]{8,80}$"` in openapi.yaml, or allow more characters in app/core.py), and fix the error message. Pin `tufin/oasdiff` to a digest.
- **Evidence**: `.github/workflows/ci.yml`, `openapi.yaml`, `app/core.py`, `tests/test_api.py`

#### ENG-Q3: Rollback Capability
- **Severity**: Pass
- **Finding**: AutoPublishAlias `live` with DeploymentPreference Canary10Percent5Minutes. ErrorAlarm and LatencyAlarm roll back automatically, and a manual alias rollback is documented (template.yaml; docs/operations.md 'Rollback'). The DynamoDB table and audit bucket have DeletionPolicy and UpdateReplacePolicy Retain, and the table has PITR.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `template.yaml`, `docs/operations.md`

#### ENG-Q4: API Test Coverage
- **Severity**: Pass
- **Finding**: tests/test_api.py has one test per API rule (idempotency, auth and scope, suspension, approval, self-approval, versioning, isolation, daily limit, validation, paging, audit and logging, audit failure, rate limit). It runs against both the Memory and the DynamoDB (moto) store in CI. Local run in this analysis: 28 tests passed.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `tests/test_api.py`, `.github/workflows/ci.yml`

#### ENG-Q5: Encryption at Rest for Agent-Accessible Data
- **Severity**: Pass
- **Finding**: The DynamoDB table uses SSE-KMS with the customer-managed DataKey (EnableKeyRotation: true). The audit bucket uses SSE-S3 (AES256) and blocks public access (template.yaml).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: `template.yaml`

## Evidence Index

No container definitions and no dependency manifests exist in the repository. Patterns searched: `Dockerfile*`, `docker-compose*`, `requirements*.txt`, `pyproject.toml`, `setup.py`, `setup.cfg`, `Pipfile`. CI installs its test dependencies inline in `.github/workflows/ci.yml`.

### Infrastructure as Code
| File | Questions Referenced |
|------|---------------------|
| `template.yaml` | API-Q3, API-Q6, API-Q7, API-Q8, AUTH-Q2, AUTH-Q6, STATE-Q2, STATE-Q4, STATE-Q5, HITL-Q3, OBS-Q1, OBS-Q2, OBS-Q3, ENG-Q1, ENG-Q3, ENG-Q5 |

### Source Code
| File | Questions Referenced |
|------|---------------------|
| `app/auth.py` | API-Q8, AUTH-Q1, AUTH-Q2, AUTH-Q5, AUTH-Q7, STATE-Q5, DATA-Q1 |
| `app/core.py` | API-Q1, API-Q3, API-Q4, API-Q5, API-Q7, API-Q8, AUTH-Q1, AUTH-Q3, AUTH-Q6, STATE-Q2, STATE-Q3, STATE-Q5, STATE-Q6, HITL-Q1, HITL-Q2, DATA-Q1, DATA-Q2, DATA-Q3, DATA-Q4, DATA-Q5, DATA-Q6, DATA-Q7, DISC-Q2, OBS-Q1, OBS-Q2, ENG-Q2 |
| `app/lambda_handler.py` | API-Q3, API-Q7, AUTH-Q6, STATE-Q4, OBS-Q3 |
| `app/server.py` | HITL-Q3 |
| `app/store.py` | API-Q4, AUTH-Q7, STATE-Q1, STATE-Q2, STATE-Q3, STATE-Q6, DATA-Q1, DATA-Q3, DATA-Q5 |
| `tests/test_api.py` | API-Q4, AUTH-Q3, AUTH-Q5, AUTH-Q6, AUTH-Q7, STATE-Q3, STATE-Q5, STATE-Q6, HITL-Q1, HITL-Q2, DATA-Q3, DATA-Q4, DATA-Q6, ENG-Q2, ENG-Q4 |

### API Specifications
| File | Questions Referenced |
|------|---------------------|
| `openapi.yaml` | API-Q1, API-Q2, API-Q3, API-Q5, API-Q8, STATE-Q2, HITL-Q1, DATA-Q3, DATA-Q4, DISC-Q1, DISC-Q2, DISC-Q3, ENG-Q2 |

### CI/CD Configurations
| File | Questions Referenced |
|------|---------------------|
| `.github/workflows/ci.yml` | API-Q2, HITL-Q3, DISC-Q1, ENG-Q1, ENG-Q2, ENG-Q4 |

### Configuration Files
| File | Questions Referenced |
|------|---------------------|
| `AGENTS.md` | API-Q2, DATA-Q6 |
| `README.md` | API-Q7, AUTH-Q2, AUTH-Q4 |
| `docs/data.md` | AUTH-Q4, STATE-Q7, DATA-Q1, DATA-Q2, DATA-Q5, DATA-Q6, DISC-Q1, DISC-Q3 |
| `docs/operations.md` | AUTH-Q5, AUTH-Q7, STATE-Q1, STATE-Q6, HITL-Q2, HITL-Q3, OBS-Q2, ENG-Q1, ENG-Q3 |
| `docs/seed-orders.json` | HITL-Q3 |

