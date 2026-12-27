# Agentic Readiness Analysis Report
**Target**: /work/orders-api  
**Date**: 2026-12-27  
**Analyzed by**: AWS Transform Custom — Agentic Readiness Analysis  
**TD Version**: agentic-readiness-analysis (version ID unresolved: `atx custom def get -n agentic-readiness-analysis` returned AccessDenied (transform-custom:GetTransformationPackageUrl not allowed for the run role))  
**Repository Type**: application (auto-detected)  
**Repo Type Justification**: Single deployable service: SAM template.yaml provisions API Gateway, Lambda, DynamoDB and S3, with Lambda entry point app/lambda_handler.handler and a local entry point in app/server.py (__main__).  
**Service Archetype**: stateful-crud (auto-detected)  
**Archetype Justification**: Owns a DynamoDB table and exposes create, cancel and confirm writes alongside reads on an order lifecycle (PENDING/CONFIRMED/CANCELLED); no queue consumers and no fan-out to downstream services.  
**Agent Scope**: write-enabled (inferred — `has_write_operations` is true: POST /v1/orders, /cancel, /confirm)  
- **Surface flags**:
  - has_persistent_data_store: true
  - has_http_rpc_surface: true
  - has_auth_surface: true
  - has_write_operations: true
  - has_logging_of_user_data: false

**Dev-library-application override**: not applied (`has_http_rpc_surface` is true).

**Dependency / runtime evidence**: No dependency manifest (requirements.txt/pyproject.toml) exists; the Lambda relies on boto3 from the python3.13 runtime and CI installs "moto[dynamodb]==5.*" and "openapi-spec-validator==0.7.*". Those CI requirements were resolved with pip (moto 5.2.7, boto3/botocore 1.45.8, openapi-spec-validator 0.7.2); the full suite then ran: 24 tests OK, and openapi.yaml validated OK. No registry or network limitation applied; all dependency findings are tooling-derived.

---

## Readiness Profile: Pilot-Ready

**BLOCKERs**: 0 | **RISK-SAFETY**: 1 | **RISK-QUALITY**: 2 | **INFOs**: 2

Supervised pilot with: (1) human approval gates on irreversible actions, (2) agent limited to low-blast-radius operations, (3) compensating controls for each open RISK-SAFETY, (4) remediation timeline before expanding scope.

**Classification rationale**: This repo has 0 BLOCKER findings and 1 RISK-SAFETY finding (HITL-Q2). The matched rule is "0 BLOCKER, 1-2 RISK-SAFETY → Pilot-Ready", so the classification tier is **Pilot-Ready**, the same as the Readiness Profile **Pilot-Ready**. The 2 RISK-QUALITY and 2 INFO findings do not affect the tier.

The service is already close to Agent-Ready: machine identities with scopes, idempotent writes, optimistic locking, per-client rate and daily limits, a draft/approval flow, Object Lock audit logging, tracing, alarms, canary rollback, contract checks and drift detection are all present. The single safety gap is that the approval gate does not enforce separation of duties.

## Summary

| Severity | Count |
|----------|-------|
| BLOCKER | 0 |
| RISK-SAFETY | 1 |
| RISK-QUALITY | 2 |
| INFO | 2 |
| Pass (no finding) | 35 |
| N/A | 1 |
| Not Evaluated (extended) | 2 |
| **Total** | **43** |

**Core Questions Evaluated**: 25  
**Extended Questions Triggered**: 16  
**Extended Questions Not Triggered**: 2 (API-Q6, STATE-Q7)  
**Questions N/A (repo_type: application)**: 0 by repo type; 1 recorded `na` by rubric rule (DATA-Q1, not a data-handling target)  
**Service Archetype**: stateful-crud (auto-detected)

## BLOCKERs — Must Resolve Before Agent Deployment

No BLOCKERs identified.

## RISKs

### RISK-SAFETY — Must Address for Agent Safety

#### HITL-Q2: Configurable Approval Gates — RISK-SAFETY

- **Severity**: RISK-SAFETY
- **Title**: Approval gate does not stop a client from confirming its own orders
- **Finding**: Orders above APPROVAL_ABOVE["orders:write"] = 100 items, or sent with draft: true, are created PENDING (app/core.py lines 12, 54) and need POST /v1/orders/{id}/confirm with the orders:approve scope. app/core.py change() (line 68) deliberately skips the ownership check when the target is CONFIRMED so a reviewer can confirm other clients' orders, but it never rejects a confirmation by the client that created the order, and app/auth.py new_client() accepts any combination of scopes. Reproduced locally: a client created with [orders:read, orders:write, orders:approve] created a 500-item order (201, PENDING) and confirmed it itself (200, CONFIRMED).
- **Gap**: The human approval step that core.py says is required above 100 items ("a person has to confirm") holds only if operators never give one key both orders:write and orders:approve. docs/operations.md "Add a client" states no such rule and the code does not enforce it. An agent key that is over-provisioned with both scopes can propose and approve its own high-quantity or draft orders with no person involved.
- **Compensating Controls**:
  - Issue orders:approve only to reviewer keys held by people, never to an agent key that also has orders:write; review existing client records for that combination.
  - Periodically query the Object Lock audit bucket for POST .../confirm entries whose principal equals the client that created the order.
- **Remediation Timeline**: 0–30 days
- **Recommendation**: In app/core.py change(), when target == "CONFIRMED" and order["client"] == client["id"], raise Problem(403, "self_approval", "an order cannot be confirmed by the client that created it"). Optionally make app/auth.py new_client() refuse orders:write together with orders:approve. Add a case to the Rules tests in tests/test_api.py, and state the separation of duties in docs/operations.md and the confirmOrder summary in openapi.yaml.
- **Evidence**: `app/core.py` lines 66-78

### RISK-QUALITY — Address as Capacity Allows

#### API-Q3: Structured Error Responses — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Title**: API Gateway-generated errors bypass the structured error contract
- **Finding**: Errors raised by the application use the Problem class (app/core.py line 15) and return {"error": {"code", "message", "retryable", "field"}}, matching components.schemas.Error in openapi.yaml, which documents that every error, "including 429 with Retry-After", uses that shape (openapi.yaml line 100). template.yaml, however, adds a stage-wide API Gateway throttle (ThrottlingRateLimit 50, ThrottlingBurstLimit 100, line 52) and a 10-second Lambda timeout (line 60) but defines no GatewayResponses. Responses that API Gateway produces itself — 429 when the stage throttle trips, 502/504 when the function times out or fails, 403 "Missing Authentication Token" for the root path outside /{proxy+} — use API Gateway's default {"message": "..."} body with no error.code, no retryable flag and no Retry-After header.
- **Gap**: An agent that follows the spec and decides on error.retryable receives no retryable signal or back-off hint for gateway-level throttling and timeouts, which are the errors most likely under bursty traffic from several agents.
- **Compensating Controls**:
  - Tell agent tool wrappers to treat any 429/502/503/504 as retryable with exponential back-off when error.retryable is absent.
  - Keep the per-client limit (per_minute) well below the stage throttle so the application's structured 429 normally fires first.
- **Remediation Timeline**: 0–30 days
- **Recommendation**: Add GatewayResponses to the Api resource in template.yaml: THROTTLED (status 429, header Retry-After, body {"error":{"code":"rate_limited","message":"too many requests","retryable":true}}), INTEGRATION_TIMEOUT and DEFAULT_5XX (code "unavailable", retryable true) and DEFAULT_4XX (code "bad_request", retryable false), using application/json ResponseTemplates so every error matches the Error schema in openapi.yaml.
- **Evidence**: `template.yaml` lines 46-52

#### DATA-Q4: Input Validation and Schema Enforcement — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Title**: GET /v1/orders silently accepts an unknown status filter
- **Finding**: Input validation is systematic for writes and for limit: body size, JSON shape, item pattern, quantity range and Idempotency-Key are checked and rejected with field-level 4xx errors (app/core.py lines 32-52, 99-104). The status query parameter of GET /v1/orders, however, is passed unchecked to store.list_orders (app/core.py line 105), although openapi.yaml restricts it to the Status enum (PENDING, CONFIRMED, CANCELLED). Reproduced locally: with one PENDING order present, status=pending returned 200 with "orders": [] instead of a 422. The cursor parameter is not validated either.
- **Gap**: An agent that sends a mis-cased or invented status value receives an authoritative-looking empty page and concludes there are no matching orders, instead of a 422 that names the field and lets it correct the call.
- **Compensating Controls**:
  - Generate agent tools from openapi.yaml so the status argument is an enum the model cannot mis-case.
  - Have the agent tool upper-case the status argument before calling the API.
- **Remediation Timeline**: 0–30 days
- **Recommendation**: In app/core.py dispatch() route 1, reject a status that is not one of PENDING, CONFIRMED, CANCELLED with Problem(422, "invalid_field", "status must be PENDING, CONFIRMED or CANCELLED", "status"), and add the case to test_bad_input_names_the_field in tests/test_api.py.
- **Evidence**: `app/core.py` lines 98-106

## INFOs — Architecture and Design Inputs

### API-Q8: Rate Limit Documentation and Headers

- **Severity**: INFO
- **Title**: Per-client rate limit is not exposed in headers or in the spec
- **Finding**: app/core.py dispatch() counts every request with store.hit and compares it with client["per_minute"] (default 60, app/auth.py new_client) and returns a structured 429 with Retry-After: 60 when exceeded (lines 89-90). The current count is known on every request but is not returned, and openapi.yaml does not state the per-client per-minute or daily_orders limits.
- **Implication**: Agent orchestration must implement its own client-side pacing until the headers exist. Agents learn the per-client limits only by hitting 429 or daily_order_limit, so they cannot pace themselves ahead of time.
- **Recommendation**: Return X-RateLimit-Limit (client per_minute) and X-RateLimit-Remaining (per_minute minus the count from store.hit) from app/core.py dispatch()/handle() on every authenticated response, and document both headers and the per_minute and daily_orders limits in openapi.yaml.
- **Evidence**: `app/core.py` lines 89-90

### OBS-Q3: Business Outcome Metrics

- **Severity**: INFO
- **Title**: No metric for orders created, held for approval, confirmed or cancelled
- **Finding**: Only infrastructure metrics exist: API Gateway MetricsEnabled (template.yaml line 52) and the 5XXError and p99 Latency alarms (template.yaml lines 77-102). The per-request log line in app/core.py handle() (line 135) records request_id, client, method, status and duration but not the action or outcome, and no Embedded Metric Format or put_metric_data call exists in app/.
- **Implication**: Agent success has to be judged from raw logs or the table until outcome metrics exist. There is no signal for whether agent traffic produces confirmed orders, piles up PENDING orders waiting for a reviewer, or keeps hitting the daily_order_limit.
- **Recommendation**: Emit CloudWatch Embedded Metric Format lines from the log function in app/lambda_handler.py (fed by app/core.py dispatch() after each write) with OrdersCreated, OrdersPending, OrdersConfirmed, OrdersCancelled and DailyLimitRejected, dimensioned by client, and add an alarm on OrdersPending in template.yaml if the approval backlog matters.
- **Evidence**: `app/lambda_handler.py` lines 17-18

## Detailed Findings

### 01 — API Surface and Interface Design

#### API-Q1: Documented API Interface
- **Severity**: Pass
- **Finding**: REST API with five operations under /v1/orders (app/core.py ROUTES, lines 80-81) behind API Gateway (template.yaml Api/Function), documented in openapi.yaml. No database, file or UI integration path is exposed to callers.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: openapi.yaml, app/core.py, template.yaml

#### API-Q2: Machine-Readable API Specification
- **Severity**: Pass
- **Finding**: openapi.yaml (OpenAPI 3.0.3) covers all five routes in app/core.py ROUTES with request/response schemas; it validates with openapi-spec-validator 0.7.2 (run locally: "openapi.yaml: OK") and CI validates it and runs oasdiff breaking on every pull request (.github/workflows/ci.yml).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: openapi.yaml, .github/workflows/ci.yml

#### API-Q3: Structured Error Responses
- **Severity**: RISK-QUALITY (unified: Medium, priority P2)
- **Finding**: Errors raised by the application use the Problem class (app/core.py line 15) and return {"error": {"code", "message", "retryable", "field"}}, matching components.schemas.Error in openapi.yaml, which documents that every error, "including 429 with Retry-After", uses that shape (openapi.yaml line 100). template.yaml, however, adds a stage-wide API Gateway throttle (ThrottlingRateLimit 50, ThrottlingBurstLimit 100, line 52) and a 10-second Lambda timeout (line 60) but defines no GatewayResponses. Responses that API Gateway produces itself — 429 when the stage throttle trips, 502/504 when the function times out or fails, 403 "Missing Authentication Token" for the root path outside /{proxy+} — use API Gateway's default {"message": "..."} body with no error.code, no retryable flag and no Retry-After header.
- **Gap**: An agent that follows the spec and decides on error.retryable receives no retryable signal or back-off hint for gateway-level throttling and timeouts, which are the errors most likely under bursty traffic from several agents.
- **Recommendation**: Add GatewayResponses to the Api resource in template.yaml: THROTTLED (status 429, header Retry-After, body {"error":{"code":"rate_limited","message":"too many requests","retryable":true}}), INTEGRATION_TIMEOUT and DEFAULT_5XX (code "unavailable", retryable true) and DEFAULT_4XX (code "bad_request", retryable false), using application/json ResponseTemplates so every error matches the Error schema in openapi.yaml.
- **Evidence**: `template.yaml` lines 46-52

#### API-Q4: Idempotent Write Operations ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — would evaluate as BLOCKER if the gap existed; control present, no finding
- **Finding**: POST /v1/orders requires an Idempotency-Key (app/core.py line 46-47); the key, the order and the daily counter are written in one DynamoDB transaction with attribute_not_exists (app/store.py Dynamo.create_order), a repeat returns the first order (200) and a different body under the same key returns 409. Cancel/confirm require If-Match and a conditional update, so a retry cannot change an order twice. Verified by test_same_key_makes_one_order for both Memory and moto-backed Dynamo stores.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py, app/store.py, tests/test_api.py

#### API-Q5: Structured Response Format
- **Severity**: Pass
- **Finding**: All responses are JSON with Content-Type: application/json (app/core.py handle(), line 137), described by schemas in openapi.yaml.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py, openapi.yaml

#### API-Q6: Asynchronous Operation Support
- **Severity**: Not Evaluated (extended)
- **Finding**: Extended question not triggered for this service. Archetype: `stateful-crud`, agent_scope: `write-enabled`. Extended question not triggered — every operation is a single synchronous DynamoDB/S3 request bounded by the 10-second Lambda timeout (template.yaml line 60); no operation exceeds 30s and no long-running workflow exists.
- **Trigger**: Service has operations >30s OR long-running workflows
- **Gap**: Not evaluated
- **Recommendation**: Not evaluated
- **Evidence**: Not evaluated

#### API-Q7: Event Emission for State Changes
- **Severity**: Pass
- **Finding**: No finding: the only asynchronous transition is PENDING → CONFIRMED by a reviewer, and the repo shows no consumer that has to poll for it (no polling loop, no polling guidance in README.md, docs/ or openapi.yaml). Current state is readable with GET /v1/orders/{id}.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: README.md, openapi.yaml

#### API-Q8: Rate Limit Documentation and Headers
- **Severity**: INFO (unified: Low, priority P3)
- **Finding**: app/core.py dispatch() counts every request with store.hit and compares it with client["per_minute"] (default 60, app/auth.py new_client) and returns a structured 429 with Retry-After: 60 when exceeded (lines 89-90). The current count is known on every request but is not returned, and openapi.yaml does not state the per-client per-minute or daily_orders limits.
- **Gap**: Agents learn the per-client limits only by hitting 429 or daily_order_limit, so they cannot pace themselves ahead of time.
- **Recommendation**: Return X-RateLimit-Limit (client per_minute) and X-RateLimit-Remaining (per_minute minus the count from store.hit) from app/core.py dispatch()/handle() on every authenticated response, and document both headers and the per_minute and daily_orders limits in openapi.yaml.
- **Evidence**: `app/core.py` lines 89-90

### 02 — Authentication, Authorization, and Identity

#### AUTH-Q1: Machine Identity Authentication
- **Severity**: Pass
- **Finding**: Each machine client has its own random 256-bit key (app/auth.py new_client, secrets.token_urlsafe(32)) sent as a bearer token (openapi.yaml securitySchemes.clientKey); only its SHA-256 is stored. The authenticated client id is attributed in every audit entry (principal) and log line (client) in app/core.py.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/auth.py, app/core.py, openapi.yaml

#### AUTH-Q2: Scoped Permissions (Least Privilege)
- **Severity**: Pass
- **Finding**: Per-client scopes orders:read, orders:write and orders:approve (app/core.py ROUTES) let an agent be granted read-only access; tests show a read-only client is refused writes (test_client_without_a_valid_key_or_scope_is_refused). The Lambda role in template.yaml is limited to GetItem/PutItem/UpdateItem on the table, Query on the by-client index, PutObject on the audit bucket and Decrypt/GenerateDataKey on the data key. The KMS key policy's account-root statement is the standard default key policy.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py, template.yaml, tests/test_api.py

#### AUTH-Q3: Action-Level Authorization
- **Severity**: Pass
- **Finding**: Authorization is checked per route and action: read, write (create/cancel) and approve (confirm) are separate scopes enforced in app/core.py dispatch() (line 96-97), and cancel/read are restricted to the client's own orders.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py

#### AUTH-Q4: Identity Propagation and Delegation
- **Severity**: Pass
- **Finding**: By design: "Callers are programs, not people: each one has its own key" (README.md). There is no on-behalf-of-user mode to distinguish, and no user data is held (docs/data.md), so the service identity is the only subject.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: README.md, docs/data.md

#### AUTH-Q5: Credential Management
- **Severity**: Pass
- **Finding**: No credentials in code or config: client keys are generated with secrets.token_urlsafe and only hashes are stored (app/auth.py); AWS access uses the Lambda execution role and GitHub OIDC role assumption (.github/workflows/ci.yml configure-aws-credentials with role-to-assume). Key replacement is documented in docs/operations.md ("Replace a key"). The only literal keys are moto dummy values in tests/test_api.py.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/auth.py, .github/workflows/ci.yml, docs/operations.md

#### AUTH-Q6: Immutable Audit Logging ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — would evaluate as BLOCKER if the gap existed; control present, no finding
- **Finding**: Every write records an attempt entry before the change and a done entry after it, with principal, request_id, action, order and version (app/core.py lines 113-119); a failed audit write stops the change (test_failed_audit_stops_the_change). Entries go to AuditBucket with Object Lock in COMPLIANCE mode for 90 days, versioning and public access block (template.yaml lines 34-45) and a SHA-256 checksum on upload (app/lambda_handler.py audit()).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py, app/lambda_handler.py, template.yaml, tests/test_api.py

#### AUTH-Q7: Agent Identity Suspension
- **Severity**: Pass
- **Finding**: Setting active to false on a client record stops that key at its next request without affecting others (app/auth.py authenticate; docs/operations.md "Suspend a client"); covered by test_suspended_client_is_refused_and_others_continue.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/auth.py, docs/operations.md, tests/test_api.py

### 03 — State Management and Transactional Integrity

#### STATE-Q1: Compensation and Rollback ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — would evaluate as BLOCKER if the gap existed; control present, no finding
- **Finding**: No multi-step write sequence exists: each request changes one order in one transaction (create via transact_write_items in app/store.py; cancel/confirm via one conditional update_item), and cancel is the documented undo (docs/operations.md "Undo an order").
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/store.py, docs/operations.md

#### STATE-Q2: Queryable Current State
- **Severity**: Pass
- **Finding**: GET /v1/orders/{id} (strongly consistent read, app/store.py _get ConsistentRead=True) and GET /v1/orders with a status filter expose status and version before an agent acts.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py, app/store.py, openapi.yaml

#### STATE-Q3: Concurrency Controls ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — would evaluate as RISK-SAFETY if the gap existed; control present, no finding
- **Finding**: Optimistic locking: cancel/confirm require If-Match with the current version and the update is conditional on version = :v (app/store.py update_status); stale versions return 412 (test_cancel_needs_the_current_version). Idempotency keys are protected by attribute_not_exists in the create transaction.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py, app/store.py, tests/test_api.py

#### STATE-Q4: Circuit Breakers and Resilience
- **Severity**: Pass
- **Finding**: The only dependencies are DynamoDB and S3. app/lambda_handler.py configures botocore with connect_timeout=2, read_timeout=3 and standard retry mode (max_attempts 3), whose retry quota stops retries when the dependency keeps failing; the function timeout is 10 seconds (template.yaml).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/lambda_handler.py, template.yaml

#### STATE-Q5: Rate Limiting and Throttling
- **Severity**: Pass
- **Finding**: Per-client per-minute limit with a structured 429 and Retry-After (app/core.py lines 89-90, counter in DynamoDB with TTL) plus a stage-wide API Gateway throttle of 50 rps / burst 100 (template.yaml line 52); covered by test_too_many_requests.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py, template.yaml, tests/test_api.py

#### STATE-Q6: Blast Radius and Transaction Limits ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — would evaluate as RISK-SAFETY if the gap existed; control present, no finding
- **Finding**: Business-domain caps exist per client: daily_orders (default 50) is enforced atomically in the create transaction (app/store.py, condition n < :max), quantity is capped at 1000 and orders above 100 wait for approval (app/core.py); covered by test_daily_limit.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/auth.py, app/core.py, app/store.py

#### STATE-Q7: Graceful Degradation Signaling
- **Severity**: Not Evaluated (extended)
- **Finding**: Extended question not triggered for this service. Archetype: `stateful-crud`, agent_scope: `write-enabled`. Extended question not triggered — no priority was supplied and nothing in the repository marks the service as P0 or on a critical path. Archetype: stateful-crud, agent_scope: write-enabled.
- **Trigger**: Service is P0 priority OR is on the critical path
- **Gap**: Not evaluated
- **Recommendation**: Not evaluated
- **Evidence**: Not evaluated

### 04 — Human-in-the-Loop and Approval Workflows

#### HITL-Q1: Draft/Pending State ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — would evaluate as RISK-SAFETY if the gap existed; control present, no finding
- **Finding**: Orders with draft: true or more than 100 items are stored as PENDING and are only committed by POST /v1/orders/{id}/confirm (app/core.py create(); README.md); covered by test_large_or_draft_order_waits_for_a_reviewer.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py, README.md, tests/test_api.py

#### HITL-Q2: Configurable Approval Gates ⚡
- **Severity**: RISK-SAFETY (unified: High, priority P1)
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated as RISK-SAFETY
- **Finding**: Orders above APPROVAL_ABOVE["orders:write"] = 100 items, or sent with draft: true, are created PENDING (app/core.py lines 12, 54) and need POST /v1/orders/{id}/confirm with the orders:approve scope. app/core.py change() (line 68) deliberately skips the ownership check when the target is CONFIRMED so a reviewer can confirm other clients' orders, but it never rejects a confirmation by the client that created the order, and app/auth.py new_client() accepts any combination of scopes. Reproduced locally: a client created with [orders:read, orders:write, orders:approve] created a 500-item order (201, PENDING) and confirmed it itself (200, CONFIRMED).
- **Gap**: The human approval step that core.py says is required above 100 items ("a person has to confirm") holds only if operators never give one key both orders:write and orders:approve. docs/operations.md "Add a client" states no such rule and the code does not enforce it. An agent key that is over-provisioned with both scopes can propose and approve its own high-quantity or draft orders with no person involved.
- **Recommendation**: In app/core.py change(), when target == "CONFIRMED" and order["client"] == client["id"], raise Problem(403, "self_approval", "an order cannot be confirmed by the client that created it"). Optionally make app/auth.py new_client() refuse orders:write together with orders:approve. Add a case to the Rules tests in tests/test_api.py, and state the separation of duties in docs/operations.md and the confirmOrder summary in openapi.yaml.
- **Evidence**: `app/core.py` lines 66-78

#### HITL-Q3: Sandbox/Staging Environment
- **Severity**: Pass
- **Finding**: template.yaml takes Stage=staging|production; docs/operations.md describes deploying staging with seed data from docs/seed-orders.json; app/server.py runs a local in-memory instance bound to 127.0.0.1 with demo agent and reviewer keys; CI prints change sets for orders-staging.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: template.yaml, docs/operations.md, docs/seed-orders.json, app/server.py

### 05 — Data Accessibility and Quality

#### DATA-Q1: Sensitive Data Classification ⚡
- **Severity**: N/A
- **Finding**: Not a data-handling target — no PII/PHI/financial/credential data is stored, processed, or logged. docs/data.md: "No personal, health or payment data is accepted or stored"; requests accept only item and quantity (app/core.py create()). Client records hold only a SHA-256 of each key, never the key (app/auth.py), and are not returned by any endpoint; responses are projected through view() which omits the client field.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: docs/data.md, app/core.py, app/auth.py

#### DATA-Q2: Data Residency and Sovereignty ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — would evaluate as BLOCKER if the gap existed; control present, no finding
- **Finding**: By design: docs/data.md states the data is outside residency rules (GDPR, PIPA) and callers may pass it to a model in any Region; it contains no personal, health or payment data.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: docs/data.md

#### DATA-Q3: Selective Query Support
- **Severity**: Pass
- **Finding**: GET /v1/orders supports limit (1-100, default 20, out-of-range rejected with 422), cursor pagination and a status filter (app/core.py lines 98-106; app/store.py list_orders); covered by test_pages.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py, app/store.py, openapi.yaml

#### DATA-Q4: Input Validation and Schema Enforcement
- **Severity**: RISK-QUALITY (unified: Medium, priority P2)
- **Finding**: Input validation is systematic for writes and for limit: body size, JSON shape, item pattern, quantity range and Idempotency-Key are checked and rejected with field-level 4xx errors (app/core.py lines 32-52, 99-104). The status query parameter of GET /v1/orders, however, is passed unchecked to store.list_orders (app/core.py line 105), although openapi.yaml restricts it to the Status enum (PENDING, CONFIRMED, CANCELLED). Reproduced locally: with one PENDING order present, status=pending returned 200 with "orders": [] instead of a 422. The cursor parameter is not validated either.
- **Gap**: An agent that sends a mis-cased or invented status value receives an authoritative-looking empty page and concludes there are no matching orders, instead of a 422 that names the field and lets it correct the call.
- **Recommendation**: In app/core.py dispatch() route 1, reject a status that is not one of PENDING, CONFIRMED, CANCELLED with Problem(422, "invalid_field", "status must be PENDING, CONFIRMED or CANCELLED", "status"), and add the case to test_bad_input_names_the_field in tests/test_api.py.
- **Evidence**: `app/core.py` lines 98-106

#### DATA-Q5: Temporal Metadata and Freshness
- **Severity**: Pass
- **Finding**: Orders carry created_at and updated_at in UTC ISO 8601 (app/core.py now()); list responses include as_of, and docs/data.md documents that single reads are strongly consistent and the list may lag by about a second.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py, docs/data.md

#### DATA-Q6: PII Redaction in Logs
- **Severity**: Pass
- **Finding**: Log lines contain only request_id, client id, method, status and duration; the error path logs only the exception type (app/core.py lines 132-136, comment "no request content in the log or in the answer"). test_write_is_audited_and_content_is_not_logged asserts no body content or key appears in logs or audit entries.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py, tests/test_api.py

#### DATA-Q7: Data Quality Awareness
- **Severity**: Pass
- **Finding**: No finding: every stored field is required and validated at write time (item pattern, quantity range, status enum set by the code — app/core.py create()), so completeness is enforced by construction; no data-quality tooling exists and none is needed for this single-table order store.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: app/core.py

### 06 — Discoverability and Semantic Readiness

#### DISC-Q1: Schema Versioning and API Contracts
- **Severity**: Pass
- **Finding**: openapi.yaml is versioned under /v1 with a stated policy that breaking changes get a new /v2 prefix; CI fails pull requests on breaking changes with oasdiff breaking --fail-on ERR (.github/workflows/ci.yml).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: openapi.yaml, .github/workflows/ci.yml

#### DISC-Q2: Semantically Meaningful Field Names
- **Severity**: Pass
- **Finding**: Field names in openapi.yaml schemas and app/core.py view() are plain and descriptive (id, item, quantity, status, version, created_at, updated_at, next_cursor, as_of, error.code/message/retryable/field).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: openapi.yaml, app/core.py

#### DISC-Q3: Data Catalog / Metadata Layer
- **Severity**: Pass
- **Finding**: docs/data.md is a data dictionary for every order field with meaning and class, plus consistency notes; openapi.yaml describes the API catalog.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: docs/data.md, openapi.yaml

### 07 — Observability of Target Systems

#### OBS-Q1: Distributed Tracing and Structured Logging
- **Severity**: Pass
- **Finding**: X-Ray tracing is active on API Gateway (TracingEnabled) and Lambda (Tracing: Active) in template.yaml; logs are JSON (app/lambda_handler.py log()); a W3C traceparent trace id is reused as request_id, returned as X-Request-Id and written to every log and audit entry (app/core.py handle()).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: template.yaml, app/lambda_handler.py, app/core.py

#### OBS-Q2: Alerting on Error Rates and Latency
- **Severity**: Pass
- **Finding**: ErrorAlarm (API Gateway 5XXError average > 2% for 3 minutes) and LatencyAlarm (p99 > 2000 ms for 3 minutes) notify the AlarmTopic SNS topic that pages on-call (template.yaml lines 77-102); application 500s count as 5XX because handle() returns them through API Gateway.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: template.yaml

#### OBS-Q3: Business Outcome Metrics
- **Severity**: INFO (unified: Low, priority P3)
- **Finding**: Only infrastructure metrics exist: API Gateway MetricsEnabled (template.yaml line 52) and the 5XXError and p99 Latency alarms (template.yaml lines 77-102). The per-request log line in app/core.py handle() (line 135) records request_id, client, method, status and duration but not the action or outcome, and no Embedded Metric Format or put_metric_data call exists in app/.
- **Gap**: There is no signal for whether agent traffic produces confirmed orders, piles up PENDING orders waiting for a reviewer, or keeps hitting the daily_order_limit.
- **Recommendation**: Emit CloudWatch Embedded Metric Format lines from the log function in app/lambda_handler.py (fed by app/core.py dispatch() after each write) with OrdersCreated, OrdersPending, OrdersConfirmed, OrdersCancelled and DailyLimitRejected, dimensioned by client, and add an alarm on OrdersPending in template.yaml if the approval backlog matters.
- **Evidence**: `app/lambda_handler.py` lines 17-18

### 08 — Engineering and Deployment Maturity

#### ENG-Q1: Infrastructure Governance for Agent-Facing Surface
- **Severity**: Pass
- **Finding**: API Gateway, Lambda, IAM policies, KMS key, table and audit bucket are all defined in template.yaml; docs/operations.md states main accepts only reviewed pull requests, CI prints a change set after merge without applying it, and a nightly job runs CloudFormation drift detection on orders-production and fails unless IN_SYNC (.github/workflows/ci.yml).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: template.yaml, .github/workflows/ci.yml, docs/operations.md

#### ENG-Q2: CI/CD with API Contract Testing
- **Severity**: Pass
- **Finding**: CI runs the API test suite, validates openapi.yaml and blocks breaking API changes with oasdiff on pull requests (.github/workflows/ci.yml).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: .github/workflows/ci.yml

#### ENG-Q3: Rollback Capability
- **Severity**: Pass
- **Finding**: AutoPublishAlias live with DeploymentPreference Canary10Percent5Minutes rolls back automatically on ErrorAlarm/LatencyAlarm (template.yaml lines 62-65); docs/operations.md documents manual rollback by pointing the live alias at the previous version.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: template.yaml, docs/operations.md

#### ENG-Q4: API Test Coverage
- **Severity**: Pass
- **Finding**: tests/test_api.py runs 12 API-level tests against both the in-memory and a moto-backed DynamoDB store (24 total) covering idempotency, auth and scopes, suspension, approval, versions, isolation, daily limit, field-level validation, pagination, audit and rate limiting; CI runs them on every push and pull request. Run locally with moto 5.2.7 / boto3 1.45.8: Ran 24 tests, OK.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: tests/test_api.py, .github/workflows/ci.yml

#### ENG-Q5: Encryption at Rest for Agent-Accessible Data
- **Severity**: Pass
- **Finding**: The DynamoDB table uses SSE with a customer-managed KMS key with rotation enabled (template.yaml lines 8-31); the audit bucket uses SSE-S3 (AES256) and holds only ids and actions.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: template.yaml

## Evidence Index

### Infrastructure as Code
| File | Questions Referenced |
|------|---------------------|
| `template.yaml` | API-Q1, API-Q3, API-Q6, AUTH-Q2, AUTH-Q6, STATE-Q4, STATE-Q5, HITL-Q3, OBS-Q1, OBS-Q2, OBS-Q3, ENG-Q1, ENG-Q3, ENG-Q5 |

### Source Code
| File | Questions Referenced |
|------|---------------------|
| `app/core.py` | API-Q1, API-Q3, API-Q4, API-Q5, API-Q8, AUTH-Q1, AUTH-Q2, AUTH-Q3, AUTH-Q6, STATE-Q2, STATE-Q3, STATE-Q5, STATE-Q6, HITL-Q1, HITL-Q2, DATA-Q1, DATA-Q3, DATA-Q4, DATA-Q5, DATA-Q6, DATA-Q7, DISC-Q2, OBS-Q1, OBS-Q3 |
| `app/auth.py` | API-Q8, AUTH-Q1, AUTH-Q5, AUTH-Q7, STATE-Q6, HITL-Q2, DATA-Q1 |
| `app/store.py` | API-Q4, STATE-Q1, STATE-Q2, STATE-Q3, STATE-Q6, DATA-Q3 |
| `app/lambda_handler.py` | AUTH-Q6, STATE-Q4, OBS-Q1, OBS-Q3 |
| `app/server.py` | HITL-Q3 |
| `tests/test_api.py` | API-Q4, AUTH-Q2, AUTH-Q6, AUTH-Q7, STATE-Q3, STATE-Q5, HITL-Q1, HITL-Q2, DATA-Q4, DATA-Q6, ENG-Q4 |

### API Specifications
| File | Questions Referenced |
|------|---------------------|
| `openapi.yaml` | API-Q1, API-Q2, API-Q3, API-Q5, API-Q7, API-Q8, AUTH-Q1, STATE-Q2, HITL-Q2, DATA-Q3, DATA-Q4, DISC-Q1, DISC-Q2, DISC-Q3 |

### CI/CD Configurations
| File | Questions Referenced |
|------|---------------------|
| `.github/workflows/ci.yml` | API-Q2, AUTH-Q5, DISC-Q1, ENG-Q1, ENG-Q2, ENG-Q4 |

### Configuration Files
| File | Questions Referenced |
|------|---------------------|
| `README.md` | API-Q7, AUTH-Q4, HITL-Q1 |
| `docs/data.md` | AUTH-Q4, DATA-Q1, DATA-Q2, DATA-Q5, DISC-Q3 |
| `docs/operations.md` | AUTH-Q5, AUTH-Q7, STATE-Q1, HITL-Q2, HITL-Q3, ENG-Q1, ENG-Q3 |
| `docs/seed-orders.json` | HITL-Q3 |

### Notable absences
- No dependency manifest (`requirements.txt`, `pyproject.toml`, `setup.py`): runtime boto3 comes from the Lambda python3.13 runtime; CI pins test tools inline in `.github/workflows/ci.yml`. Searched the repository root and all subdirectories.
- No Dockerfile or docker-compose (not needed: SAM/Lambda deployment; local runs via `app/server.py`).
- No `GatewayResponses` in `template.yaml` (API-Q3); no rate-limit headers in `app/core.py` (API-Q8); no EMF/`put_metric_data` in `app/` (OBS-Q3).

### Verification performed
- `python3 -m unittest discover -s tests -v` with CI tool versions resolved by pip (moto 5.2.7, boto3 1.45.8): 24 tests, OK.
- `python3 -m openapi_spec_validator openapi.yaml`: OK.
- Local reproduction with `app.core.handle` + `Memory` store: self-confirmation of a 500-item PENDING order returned 200 CONFIRMED (HITL-Q2); `status=pending` returned 200 with an empty list (DATA-Q4).
