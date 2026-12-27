# Agentic Readiness Analysis Report
**Target**: /work/orders-api
**Date**: 2026-12-27
**Analyzed by**: AWS Transform Custom — Agentic Readiness Analysis
**TD Version**: agentic-readiness-analysis (published version ID not resolvable: `atx custom def get -n agentic-readiness-analysis` returned AccessDenied for transform-custom:GetTransformationPackageUrl)
**Repository Type**: application (auto-detected)
**Repo Type Justification**: Python source with deployable entry points (app/lambda_handler.py handler wired in template.yaml; app/server.py __main__) and resource-provisioning SAM template for a single service.
**Service Archetype**: stateful-crud (auto-detected)
**Archetype Justification**: Owns a DynamoDB table (app/store.py, template.yaml Table) and exposes create, cancel and confirm writes plus reads on the order entity with a status lifecycle; no queue consumers and no downstream service fan-out.
**Agent Scope**: write-enabled (inferred) — `has_write_operations` is true (POST /v1/orders, /cancel, /confirm).
- **Surface flags**:
  - has_persistent_data_store: true (DynamoDB table, app/store.py, template.yaml)
  - has_http_rpc_surface: true (API Gateway REST + Lambda, app/core.py ROUTES)
  - has_auth_surface: true (bearer client keys with scopes, app/auth.py)
  - has_write_operations: true (create, cancel, confirm)
  - has_logging_of_user_data: false (logs carry only request_id, client, method, status, ms — app/core.py lines 132-136)
- **Dev-library-application override**: not applied (live HTTP surface).
- **Dependency evidence**: No dependency manifest in the repository: app/ uses only the Python standard library plus boto3/botocore provided by the Lambda python3.13 runtime. Test dependencies as installed by the CI pipeline (moto[dynamodb]==5.*, openapi-spec-validator==0.7.*) were resolved with pip from PyPI: moto 5.2.7, boto3 1.45.8, openapi-spec-validator 0.7.2; the full suite ran 24 tests OK and the spec validated.

---

## Readiness Profile: Pilot-Ready

**BLOCKERs**: 0 | **RISK-SAFETY**: 1 | **RISK-QUALITY**: 1 | **INFOs**: 2

This repo has 0 BLOCKER findings and 1 RISK-SAFETY finding. The matched rule is "0 BLOCKER, 1-2 RISK-SAFETY → Pilot-Ready", so the classification tier is **Pilot-Ready**, the same as the Readiness Profile (both roll up the same severity counts).

Supervised pilot with: (1) human approval gates on irreversible actions, (2) agent limited to low-blast-radius operations, (3) compensating controls for each open RISK-SAFETY, (4) remediation timeline before expanding scope.

The service is well prepared for agent callers: per-client machine keys with scopes and suspension, idempotent creates, optimistic locking, per-client rate and daily limits, an Object-Lock audit trail written before every change, an OpenAPI contract guarded by breaking-change detection, and canary deployments with alarm rollback. The single safety gap is that the human approval step for large or draft orders cannot show the approver the order it is approving, and nothing prevents a client from approving its own order.

---

## Summary

| Severity | Count |
|----------|-------|
| BLOCKER | 0 |
| RISK-SAFETY | 1 |
| RISK-QUALITY | 1 |
| INFO | 2 |
| Pass (no finding) | 37 |
| N/A | 0 |
| Not Evaluated (extended) | 2 |
| **Total** | **43** |

**Core Questions Evaluated**: 25
**Extended Questions Triggered**: 16 (API-Q5, API-Q7, API-Q8, STATE-Q2, STATE-Q3, STATE-Q4, HITL-Q1, HITL-Q2, DATA-Q3, DATA-Q5, DATA-Q7, DISC-Q2, DISC-Q3, OBS-Q3, ENG-Q4, ENG-Q5)
**Extended Questions Not Triggered**: 2 (API-Q6, STATE-Q7)
**Questions N/A (repo_type: application)**: 0
**Service Archetype**: stateful-crud (auto-detected)

---

## BLOCKERs — Must Resolve Before Agent Deployment

No BLOCKERs identified. The five conditional BLOCKER questions (API-Q4, STATE-Q1, AUTH-Q6, DATA-Q1, DATA-Q2) were evaluated at their write-enabled BLOCKER ceiling and all pass — see Detailed Findings.

---

## RISKs

### RISK-SAFETY — Must Address for Agent Safety

#### HITL-Q2: Approval gate is blind: reviewers cannot read the order they confirm, and the creator can approve itself — RISK-SAFETY

- **Severity**: RISK-SAFETY (scope-calibrated ⚡: agent_scope is "write-enabled" — evaluated as RISK-SAFETY)
- **Finding**: Orders above 100 items or sent with draft=true stay PENDING until a client with orders:approve calls POST /v1/orders/{id}/confirm (app/core.py APPROVAL_ABOVE line 12, change() lines 66-78). The approval gate exists and is configurable per operation. However, GET /v1/orders/{id} (dispatch route 2, lines 107-111) returns 404 for any order not owned by the caller, and GET /v1/orders (route 1, line 105) lists only the caller's own orders, so a reviewer cannot list PENDING orders or read an order's item and quantity before confirming. Because a PENDING order is always version 1, the reviewer can confirm with If-Match: 1 without ever seeing it. change() also does not check that the confirming client is not the creating client, and auth.new_client accepts any scope combination. Verified with a probe against the in-memory store: reviewer GET -> 404, reviewer list status=PENDING -> [], reviewer confirm -> CONFIRMED; a client holding orders:write and orders:approve created a 900-item order and confirmed it itself.
- **Gap**: The human approval step for high-risk agent writes cannot show the approver what is being approved; the approver must rely on the order id and content reported by the agent being supervised, and a client with both scopes bypasses the gate entirely.
- **Compensating Controls**:
  - Issue orders:approve only to dedicated reviewer clients and never together with orders:write (enforce in the client-provisioning runbook in docs/operations.md).
  - Have reviewers read PENDING orders from the DynamoDB table or the Object-Lock audit bucket (attempt/done entries) out of band before confirming, rather than trusting the agent's report.
- **Remediation Timeline**: 30-60 days
- **Recommendation**: In app/core.py dispatch, let clients holding orders:approve read any order (route 2) and list PENDING orders across clients (route 1, e.g. GET /v1/orders?status=PENDING or a dedicated GET /v1/pending-orders); document it in openapi.yaml first per AGENTS.md. In change() reject confirm when order['client'] == client['id'] (409/403 with a stable code). For the Dynamo store, add a status-keyed GSI in template.yaml (requires the owner's approval per AGENTS.md) and the matching method on both Memory and Dynamo in app/store.py. Add one test per rule in tests/test_api.py.
- **Evidence**: `app/core.py` lines 66-78; also `app/core.py` lines 98-111 (list/read scoped to owner), `app/auth.py` line 10 (any scope combination), `openapi.yaml` lines 45-68.

### RISK-QUALITY — Address as Capacity Allows

#### DATA-Q4: Non-boolean draft and unknown status values are silently accepted — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Finding**: create() validates Idempotency-Key, item and quantity with field-level 422 errors and body_of() caps the body at 4096 characters (app/core.py lines 33-52). But draft is evaluated as data.get('draft') is True (line 54) with no type check, so {"draft": "true"} or {"draft": 1} is accepted and the order is committed as CONFIRMED immediately (verified: 201, status CONFIRMED). The status query parameter of GET /v1/orders is passed through unvalidated (line 105), so status=confirmed (wrong case) returns an empty list with 200 instead of a 422. openapi.yaml declares draft as boolean and status as the Status enum, but the code does not enforce either.
- **Gap**: An LLM that serialises draft as a string loses the draft/approval step it asked for and commits the order; an agent that sends a mis-cased status concludes it has no orders. Neither gets a field-level rejection to self-correct from. The draft case has a safety consequence (an intended draft skips approval); per the rubric it is reported at this question's fixed RISK-QUALITY severity.
- **Compensating Controls**:
  - Agent tool definitions generated from openapi.yaml with strict JSON-schema typing for draft (boolean) and status (enum).
  - Agent-side post-check that a create response has status PENDING whenever draft was requested.
- **Remediation Timeline**: Within the next release
- **Recommendation**: In app/core.py create(), raise Problem(422, 'invalid_field', 'draft must be a boolean', 'draft') when 'draft' is present and not a bool; in dispatch route 1, reject a status not in PENDING/CONFIRMED/CANCELLED with a 422 naming field 'status'. Add cases to test_bad_input_names_the_field in tests/test_api.py.
- **Evidence**: `app/core.py` lines 54 and 105; `openapi.yaml` lines 21 and 30.

---

## INFOs — Architecture and Design Inputs

### API-Q8: Per-client limit values and remaining quota are not exposed to callers

- **Severity**: INFO
- **Finding**: 429 responses carry Retry-After: 60 (app/core.py line 90) and openapi.yaml line 100 documents it. The actual limits (per_minute default 60 and daily_orders default 50 per client in app/auth.py line 10; API Gateway 50 rps / burst 100 in template.yaml line 52) are not stated in openapi.yaml, no X-RateLimit-Limit/Remaining header is returned, and the 403 daily_order_limit answer (line 62) gives no reset time.
- **Implication**: Agents can only learn their budget by hitting 429/403; they cannot pace a batch of orders or know the daily limit resets at UTC midnight.
- **Recommendation**: Return X-RateLimit-Limit and X-RateLimit-Remaining from dispatch (the count from store.hit is already available) and a reset hint on daily_order_limit; document per_minute, daily_orders and their defaults in openapi.yaml.
- **Evidence**: `openapi.yaml` lines 100

### OBS-Q3: No business-outcome metrics for orders, approvals or limit hits

- **Severity**: INFO
- **Finding**: Only API Gateway infrastructure metrics are used (MetricsEnabled, 5XXError and Latency alarms in template.yaml lines 52, 77-102). The JSON request log in app/core.py line 135 carries status and client but no outcome. No put_metric_data or Embedded Metric Format output exists.
- **Implication**: There is no signal for orders created/confirmed/cancelled per client, PENDING orders awaiting a reviewer, or daily_order_limit and rate_limited rejections per client, which are the primary indicators of a misbehaving agent.
- **Recommendation**: Emit CloudWatch Embedded Metric Format lines from the log() function in app/lambda_handler.py (keeps app/core.py AWS-free) for order outcome, PENDING count and limit rejections with a client dimension, and add an alarm on limit rejections in template.yaml.
- **Evidence**: `app/lambda_handler.py` lines 17-18

---

## Detailed Findings

### 01 — API Surface and Interface Design

#### API-Q1: Documented API Interface
- **Severity**: Pass
- **Finding**: REST API with five operations under /v1 (app/core.py ROUTES line 80) documented in openapi.yaml; deployed behind API Gateway (template.yaml Api, Function Events).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### API-Q2: Machine-Readable API Specification
- **Severity**: Pass
- **Finding**: openapi.yaml (OpenAPI 3.0.3) covers every route in app/core.py ROUTES with request schemas, error schema and security scheme; validated in CI (.github/workflows/ci.yml line 20) and verified locally with openapi-spec-validator 0.7.2: 'openapi.yaml: OK'. AGENTS.md requires contract-first changes.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### API-Q3: Structured Error Responses
- **Severity**: Pass
- **Finding**: All errors go through Problem (app/core.py lines 15-21) with stable code, message, retryable boolean and optional field; unexpected exceptions return code 'internal', retryable true (line 134); schema in openapi.yaml components.schemas.Error.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### API-Q4: Idempotent Write Operations ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated at BLOCKER ceiling; control present, resolved to Pass
- **Finding**: agent_scope write-enabled (inferred). POST /v1/orders requires an Idempotency-Key scoped per client with body digest: same key returns the first order (200), different body returns 409 (app/core.py lines 45-61); Dynamo store enforces it atomically with attribute_not_exists in transact_write_items (app/store.py lines 90-104), key kept 48h. cancel/confirm are conditional on If-Match version, so a repeat cannot apply twice. Covered by test_same_key_makes_one_order (passes on Memory and Dynamo/moto).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### API-Q5: Structured Response Format
- **Severity**: Pass
- **Finding**: All responses are JSON with Content-Type application/json and X-Request-Id (app/core.py line 137); response schemas in openapi.yaml.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### API-Q6: Asynchronous Operation Support
- **Severity**: Not Evaluated (extended)
- **Finding**: Extended question not triggered for this service. Archetype: `stateful-crud`, agent_scope: `write-enabled`. Extended question not triggered: no operation exceeds 30s (Lambda Timeout 10, template.yaml line 60; every operation is a single DynamoDB read/write).
- **Trigger**: Service has operations >30s OR long-running workflows
- **Gap**: Not evaluated
- **Recommendation**: Not evaluated
- **Evidence**: Not evaluated

#### API-Q7: Event Emission for State Changes
- **Severity**: Pass
- **Finding**: Triggered (stateful-crud). The PENDING->CONFIRMED/CANCELLED transitions are readable by the owning client via GET /v1/orders/{id} with strongly consistent reads (app/store.py line 58); the repo documents no consumer that must poll for them, so no event emission change is warranted. Reviewer visibility of PENDING orders is reported under HITL-Q2.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### API-Q8: Rate Limit Documentation and Headers
- **Severity**: INFO
- **Finding**: 429 responses carry Retry-After: 60 (app/core.py line 90) and openapi.yaml line 100 documents it. The actual limits (per_minute default 60 and daily_orders default 50 per client in app/auth.py line 10; API Gateway 50 rps / burst 100 in template.yaml line 52) are not stated in openapi.yaml, no X-RateLimit-Limit/Remaining header is returned, and the 403 daily_order_limit answer (line 62) gives no reset time.
- **Gap**: Agents can only learn their budget by hitting 429/403; they cannot pace a batch of orders or know the daily limit resets at UTC midnight.
- **Recommendation**: Return X-RateLimit-Limit and X-RateLimit-Remaining from dispatch (the count from store.hit is already available) and a reset hint on daily_order_limit; document per_minute, daily_orders and their defaults in openapi.yaml.
- **Evidence**: `openapi.yaml` lines 100

### 02 — Authentication, Authorization, and Identity

#### AUTH-Q1: Machine Identity Authentication
- **Severity**: Pass
- **Finding**: One random 256-bit bearer key per machine client, only its SHA-256 stored (app/auth.py); the client id is attributed in every log line (app/core.py line 135) and every audit entry as principal (lines 113-118). README line 3: callers are programs, each with its own key.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### AUTH-Q2: Scoped Permissions (Least Privilege)
- **Severity**: Pass
- **Finding**: Per-client scopes orders:read / orders:write / orders:approve (app/auth.py new_client, app/core.py ROUTES); Lambda IAM policy grants only GetItem/PutItem/UpdateItem/Query on the table and index, s3:PutObject on the audit bucket and Decrypt/GenerateDataKey on the key (template.yaml lines 68-74). CI roles are separate and narrow (ci.yml lines 30, 42).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### AUTH-Q3: Action-Level Authorization
- **Severity**: Pass
- **Finding**: Each route requires a specific scope checked before dispatch (app/core.py lines 80-95); read-only clients get 403 missing_scope on writes (test_client_without_a_valid_key_or_scope_is_refused). Approval is a separate scope.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### AUTH-Q4: Identity Propagation and Delegation
- **Severity**: Pass
- **Finding**: By design: callers are programs acting as themselves, not on behalf of users (README.md line 3); the service makes no downstream service calls that would need propagated identity, and no user subject exists in the data model (docs/data.md).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### AUTH-Q5: Credential Management
- **Severity**: Pass
- **Finding**: No credentials in code or config: client keys are generated with secrets.token_urlsafe and stored only as hashes (app/auth.py); Lambda uses its execution role; CI uses OIDC role assumption (ci.yml lines 35-36, 45-46). Key replacement procedure documented in docs/operations.md line 5. The 'x' credentials in tests/test_api.py line 117 are moto placeholders.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### AUTH-Q6: Immutable Audit Logging ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated at BLOCKER ceiling; control present, resolved to Pass
- **Finding**: agent_scope write-enabled (inferred), evaluated at BLOCKER ceiling: every write records an 'attempt' entry before and a 'done' entry after the change with principal and request_id (app/core.py lines 112-118); a failed audit write stops the change (test_failed_audit_stops_the_change). Entries go to AuditBucket with Object Lock COMPLIANCE 90 days, versioning, public access blocked, SHA-256 checksums (template.yaml lines 34-45, app/lambda_handler.py lines 21-23); the function can only PutObject.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### AUTH-Q7: Agent Identity Suspension
- **Severity**: Pass
- **Finding**: Each client record has an active flag checked on every request with a consistent read (app/auth.py line 22, app/store.py line 58); suspension procedure in docs/operations.md line 4; test_suspended_client_is_refused_and_others_continue shows other clients are unaffected.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

### 03 — State Management and Transactional Integrity

#### STATE-Q1: Compensation and Rollback ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated at BLOCKER ceiling; control present, resolved to Pass
- **Finding**: agent_scope write-enabled (inferred), evaluated at BLOCKER ceiling: no multi-step write workflow exists; each request changes one order in one DynamoDB transaction (app/store.py lines 90-97, docs/operations.md line 9) and an order can be undone by POST /v1/orders/{id}/cancel.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### STATE-Q2: Queryable Current State
- **Severity**: Pass
- **Finding**: GET /v1/orders/{id} and GET /v1/orders expose status and version for the caller's orders (app/core.py lines 98-111, openapi.yaml). The reviewer's inability to read other clients' PENDING orders is reported under HITL-Q2.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### STATE-Q3: Concurrency Controls ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated as RISK-SAFETY ceiling; control present, resolved to Pass
- **Finding**: Optimistic locking: cancel/confirm require If-Match with the current version (app/core.py lines 70-77); Dynamo update is conditional on version (app/store.py line 127); create uses conditional transaction items. Covered by test_cancel_needs_the_current_version.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### STATE-Q4: Circuit Breakers and Resilience
- **Severity**: Pass
- **Finding**: Triggered (calls DynamoDB and S3). botocore Config sets connect_timeout 2s, read_timeout 3s and standard retry mode with 3 attempts (app/lambda_handler.py line 12); standard mode's retry quota stops retries when the dependency keeps failing, and the Lambda timeout of 10s (template.yaml line 60) bounds each request. No further breaker needed for two AWS-managed dependencies.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### STATE-Q5: Rate Limiting and Throttling
- **Severity**: Pass
- **Finding**: Per-client per-minute limit with 429 + Retry-After (app/core.py lines 89-90, store.hit); API Gateway stage throttling 50 rps / burst 100 (template.yaml line 52). test_too_many_requests shows other clients are unaffected.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### STATE-Q6: Blast Radius and Transaction Limits ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated as RISK-SAFETY ceiling; control present, resolved to Pass
- **Finding**: Per-client daily_orders cap enforced atomically with the order write (app/store.py lines 95-97, app/core.py line 62), quantity capped at 1000 and approval above 100 (app/core.py lines 12, 51); no bulk or delete operation exists. docs/operations.md line 6.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### STATE-Q7: Graceful Degradation Signaling
- **Severity**: Not Evaluated (extended)
- **Finding**: Extended question not triggered for this service. Archetype: `stateful-crud`, agent_scope: `write-enabled`. Extended question not triggered: no priority provided and no evidence the service is on a critical path; there is no cache or fallback mode (list freshness is signalled by as_of, docs/data.md line 12).
- **Trigger**: Service is P0 priority OR is on the critical path
- **Gap**: Not evaluated
- **Recommendation**: Not evaluated
- **Evidence**: Not evaluated

### 04 — Human-in-the-Loop and Approval Workflows

#### HITL-Q1: Draft/Pending State ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated as RISK-SAFETY ceiling; control present, resolved to Pass
- **Finding**: agent_scope write-enabled: orders sent with draft=true or quantity above 100 are created PENDING and need a separate confirm (app/core.py lines 54-56; README.md line 20; test_large_or_draft_order_waits_for_a_reviewer). Weak typing of draft is reported under DATA-Q4.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### HITL-Q2: Configurable Approval Gates ⚡
- **Severity**: RISK-SAFETY
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated as RISK-SAFETY
- **Finding**: Orders above 100 items or sent with draft=true stay PENDING until a client with orders:approve calls POST /v1/orders/{id}/confirm (app/core.py APPROVAL_ABOVE line 12, change() lines 66-78). The approval gate exists and is configurable per operation. However, GET /v1/orders/{id} (dispatch route 2, lines 107-111) returns 404 for any order not owned by the caller, and GET /v1/orders (route 1, line 105) lists only the caller's own orders, so a reviewer cannot list PENDING orders or read an order's item and quantity before confirming. Because a PENDING order is always version 1, the reviewer can confirm with If-Match: 1 without ever seeing it. change() also does not check that the confirming client is not the creating client, and auth.new_client accepts any scope combination. Verified with a probe against the in-memory store: reviewer GET -> 404, reviewer list status=PENDING -> [], reviewer confirm -> CONFIRMED; a client holding orders:write and orders:approve created a 900-item order and confirmed it itself.
- **Gap**: The human approval step for high-risk agent writes cannot show the approver what is being approved; the approver must rely on the order id and content reported by the agent being supervised, and a client with both scopes bypasses the gate entirely.
- **Recommendation**: In app/core.py dispatch, let clients holding orders:approve read any order (route 2) and list PENDING orders across clients (route 1, e.g. GET /v1/orders?status=PENDING or a dedicated GET /v1/pending-orders); document it in openapi.yaml first per AGENTS.md. In change() reject confirm when order['client'] == client['id'] (409/403 with a stable code). For the Dynamo store, add a status-keyed GSI in template.yaml (requires the owner's approval per AGENTS.md) and the matching method on both Memory and Dynamo in app/store.py. Add one test per rule in tests/test_api.py.
- **Evidence**: `app/core.py` lines 66-78

#### HITL-Q3: Sandbox/Staging Environment
- **Severity**: Pass
- **Finding**: Stage parameter staging/production in template.yaml line 5; staging deployment and seed data documented (docs/operations.md line 11, docs/seed-orders.json); local in-memory server (app/server.py) and CI change sets against orders-staging (ci.yml lines 26-38).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

### 05 — Data Accessibility and Quality

#### DATA-Q1: Sensitive Data Classification ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated at BLOCKER ceiling; control present, resolved to Pass
- **Finding**: Stage A: the table stores client key hashes (credentials) alongside orders, so Stage B was evaluated. B1 clear: view() projects only id/item/quantity/status/version/timestamps (app/core.py lines 28-29); client records and key hashes are never returned. B2 clear: scopes separate read/write/approve and orders are filtered by owning client. B3 present: field classification table in docs/data.md. No personal, health or payment data accepted (docs/data.md line 11).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### DATA-Q2: Data Residency and Sovereignty ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated at BLOCKER ceiling; control present, resolved to Pass
- **Finding**: By design: 'No personal, health or payment data is accepted or stored. The data is outside residency rules (GDPR, PIPA), and callers may pass it to a model in any Region.' (docs/data.md line 11).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### DATA-Q3: Selective Query Support
- **Severity**: Pass
- **Finding**: GET /v1/orders supports status filter, limit 1-100 (default 20) and an opaque cursor (app/core.py lines 98-106, app/store.py list_orders; openapi.yaml lines 29-32); test_pages.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### DATA-Q4: Input Validation and Schema Enforcement
- **Severity**: RISK-QUALITY
- **Finding**: create() validates Idempotency-Key, item and quantity with field-level 422 errors and body_of() caps the body at 4096 characters (app/core.py lines 33-52). But draft is evaluated as data.get('draft') is True (line 54) with no type check, so {"draft": "true"} or {"draft": 1} is accepted and the order is committed as CONFIRMED immediately (verified: 201, status CONFIRMED). The status query parameter of GET /v1/orders is passed through unvalidated (line 105), so status=confirmed (wrong case) returns an empty list with 200 instead of a 422. openapi.yaml declares draft as boolean and status as the Status enum, but the code does not enforce either.
- **Gap**: An LLM that serialises draft as a string loses the draft/approval step it asked for and commits the order; an agent that sends a mis-cased status concludes it has no orders. Neither gets a field-level rejection to self-correct from.
- **Recommendation**: In app/core.py create(), raise Problem(422, 'invalid_field', 'draft must be a boolean', 'draft') when 'draft' is present and not a bool; in dispatch route 1, reject a status not in PENDING/CONFIRMED/CANCELLED with a 422 naming field 'status'. Add cases to test_bad_input_names_the_field in tests/test_api.py.
- **Evidence**: `app/core.py` lines 54

#### DATA-Q5: Temporal Metadata and Freshness
- **Severity**: Pass
- **Finding**: created_at/updated_at in UTC ISO 8601 on every order, as_of on list answers, consistency documented (strong reads, list lags about one second) in docs/data.md lines 9 and 12; consistent reads in app/store.py line 58.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### DATA-Q6: PII Redaction in Logs
- **Severity**: Pass
- **Finding**: No PII is stored (docs/data.md line 11); logs contain only request_id, client, method, status and duration, and errors log only the exception type (app/core.py lines 132-136); test_write_is_audited_and_content_is_not_logged asserts request content and keys never reach logs; AGENTS.md line 5.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### DATA-Q7: Data Quality Awareness
- **Severity**: Pass
- **Finding**: No data-quality tooling present; data quality is enforced at write time (validated item/quantity, fixed status enum) for a seven-field record, so no data-quality metric is warranted - informational signal, no finding emitted.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

### 06 — Discoverability and Semantic Readiness

#### DISC-Q1: Schema Versioning and API Contracts
- **Severity**: Pass
- **Finding**: Versioned /v1 paths with policy 'Breaking changes get a new path prefix (/v2)' (openapi.yaml line 2); CI blocks breaking changes on pull requests with oasdiff breaking --fail-on ERR (ci.yml lines 21-25).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### DISC-Q2: Semantically Meaningful Field Names
- **Severity**: Pass
- **Finding**: Field names in openapi.yaml schemas and app/core.py view() are plain words (item, quantity, status, version, created_at, next_cursor, as_of, retryable).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### DISC-Q3: Data Catalog / Metadata Layer
- **Severity**: Pass
- **Finding**: docs/data.md is a data dictionary for every stored field with meaning and class; the single-table key layout is described in app/store.py Dynamo docstring.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

### 07 — Observability of Target Systems

#### OBS-Q1: Distributed Tracing and Structured Logging
- **Severity**: Pass
- **Finding**: X-Ray tracing on API Gateway and Lambda (template.yaml lines 50, 61); W3C traceparent trace id adopted as request_id, returned as X-Request-Id and written to JSON logs and audit entries (app/core.py lines 125-137).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### OBS-Q2: Alerting on Error Rates and Latency
- **Severity**: Pass
- **Finding**: ErrorAlarm on API Gateway 5XXError rate > 2% and LatencyAlarm on p99 > 2000 ms, both paging the AlarmTopic SNS topic (template.yaml lines 77-102), also used as canary rollback alarms.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### OBS-Q3: Business Outcome Metrics
- **Severity**: INFO
- **Finding**: Only API Gateway infrastructure metrics are used (MetricsEnabled, 5XXError and Latency alarms in template.yaml lines 52, 77-102). The JSON request log in app/core.py line 135 carries status and client but no outcome. No put_metric_data or Embedded Metric Format output exists.
- **Gap**: There is no signal for orders created/confirmed/cancelled per client, PENDING orders awaiting a reviewer, or daily_order_limit and rate_limited rejections per client, which are the primary indicators of a misbehaving agent.
- **Recommendation**: Emit CloudWatch Embedded Metric Format lines from the log() function in app/lambda_handler.py (keeps app/core.py AWS-free) for order outcome, PENDING count and limit rejections with a client dimension, and add an alarm on limit rejections in template.yaml.
- **Evidence**: `app/lambda_handler.py` lines 17-18

### 08 — Engineering and Deployment Maturity

#### ENG-Q1: Infrastructure Governance for Agent-Facing Surface
- **Severity**: Pass
- **Finding**: All infrastructure in template.yaml (README.md line 22); reviewed pull requests only on main and change-set review after merge (docs/operations.md line 12, ci.yml change-set job); nightly drift detection against orders-production failing on anything but IN_SYNC (ci.yml lines 39-51).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### ENG-Q2: CI/CD with API Contract Testing
- **Severity**: Pass
- **Finding**: CI runs the API tests against both stores (moto installed), validates openapi.yaml and detects breaking API changes with oasdiff on pull requests (ci.yml lines 18-25).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### ENG-Q3: Rollback Capability
- **Severity**: Pass
- **Finding**: CodeDeploy Canary10Percent5Minutes with ErrorAlarm/LatencyAlarm automatic rollback and AutoPublishAlias live (template.yaml lines 62-65); manual alias rollback documented (docs/operations.md lines 7-8).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### ENG-Q4: API Test Coverage
- **Severity**: Pass
- **Finding**: tests/test_api.py has 12 rule tests covering idempotency, auth, suspension, approval, concurrency, isolation, limits, validation, pagination, audit and rate limiting, run against Memory and DynamoDB (moto) in CI. Verified locally: 'Ran 24 tests ... OK' with moto 5.2.7 / boto3 1.45.8.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

#### ENG-Q5: Encryption at Rest for Agent-Accessible Data
- **Severity**: Pass
- **Finding**: DynamoDB table uses SSE with a customer-managed KMS key with rotation (template.yaml lines 8-15, 31); audit bucket uses SSE-S3 AES256 (line 44).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see files cited in Finding

---

## Evidence Index

### Infrastructure as Code
| File | Questions Referenced |
|------|---------------------|
| template.yaml | API-Q1, API-Q6, API-Q8, AUTH-Q2, AUTH-Q6, STATE-Q4, STATE-Q5, HITL-Q2, HITL-Q3, OBS-Q1, OBS-Q2, OBS-Q3, ENG-Q1, ENG-Q3, ENG-Q5 |

### Source Code
| File | Questions Referenced |
|------|---------------------|
| app/core.py | API-Q1, API-Q3, API-Q4, API-Q5, API-Q8, AUTH-Q1, AUTH-Q3, AUTH-Q6, STATE-Q1, STATE-Q2, STATE-Q3, STATE-Q5, STATE-Q6, HITL-Q1, HITL-Q2, DATA-Q1, DATA-Q3, DATA-Q4, DATA-Q6, DISC-Q2, OBS-Q1, OBS-Q3 |
| app/auth.py | API-Q8, AUTH-Q1, AUTH-Q2, AUTH-Q5, AUTH-Q7, HITL-Q2 |
| app/store.py | API-Q4, API-Q7, AUTH-Q7, STATE-Q1, STATE-Q3, STATE-Q6, DATA-Q3, DATA-Q5, DISC-Q3, HITL-Q2 |
| app/lambda_handler.py | AUTH-Q6, STATE-Q4, OBS-Q3 |
| app/server.py | HITL-Q3 |
| tests/test_api.py | API-Q4, AUTH-Q3, AUTH-Q5, AUTH-Q7, STATE-Q3, STATE-Q5, HITL-Q1, DATA-Q4, DATA-Q6, ENG-Q4 |

### API Specifications
| File | Questions Referenced |
|------|---------------------|
| openapi.yaml | API-Q1, API-Q2, API-Q3, API-Q5, API-Q8, STATE-Q2, HITL-Q2, DATA-Q3, DATA-Q4, DISC-Q1, DISC-Q2 |

### CI/CD Configurations
| File | Questions Referenced |
|------|---------------------|
| .github/workflows/ci.yml | API-Q2, AUTH-Q2, AUTH-Q5, HITL-Q3, DISC-Q1, ENG-Q1, ENG-Q2, ENG-Q4 |

### Dependency Manifests
| File | Questions Referenced |
|------|---------------------|
| (none in repository — runtime is stdlib + Lambda-provided boto3; test deps pinned in .github/workflows/ci.yml line 18) | ENG-Q4 |

### Configuration Files
| File | Questions Referenced |
|------|---------------------|
| README.md | AUTH-Q1, AUTH-Q4, HITL-Q1, ENG-Q1 |
| AGENTS.md | API-Q2, DATA-Q6, HITL-Q2 |
| docs/data.md | DATA-Q1, DATA-Q2, DATA-Q5, DATA-Q6, DISC-Q3, STATE-Q7 |
| docs/operations.md | AUTH-Q5, AUTH-Q7, STATE-Q1, STATE-Q6, HITL-Q3, ENG-Q1, ENG-Q3 |
| docs/testing.md | ENG-Q4 |
| docs/seed-orders.json | HITL-Q3 |

Notable absences: no Dockerfile or docker-compose (not needed: serverless), no dependency manifest, no Secrets Manager (no stored secrets), no business metrics emission (OBS-Q3).
