# Agentic Readiness Analysis Report
**Target**: /work/orders-api  
**Date**: 2026-12-27  
**Analyzed by**: AWS Transform Custom — Agentic Readiness Analysis  
**TD Version**: agentic-readiness-analysis (version id unavailable: `atx custom def get` returned AccessDenied for transform-custom:GetTransformationPackageUrl)  
**Repository Type**: application (auto-detected)  
**Service Archetype**: stateful-crud (auto-detected)  
**Agent Scope**: write-enabled (inferred)  
**Repo Type Justification**: Single deployable service: Python source with a Lambda entry point (app/lambda_handler.handler) and a local server main (app/server.py), and template.yaml provisioning its API Gateway, Lambda and DynamoDB resources.  
**Archetype Justification**: Owns a DynamoDB table and exposes create/list/get/cancel/confirm on order entities with status lifecycle and per-client data. It makes no fan-out calls and has no queue consumers.  
**Agent Scope Justification**: `has_write_operations` is true (POST /v1/orders, /cancel, /confirm), so the scope is inferred as write-enabled.  
- **Surface flags**:
  - has_persistent_data_store: true
  - has_http_rpc_surface: true
  - has_auth_surface: true
  - has_write_operations: true
  - has_logging_of_user_data: false

**Dependency evidence**: No dependency manifest in the repository: app/ uses only the Python standard library plus boto3 provided by the Lambda python3.13 runtime. CI installs moto[dynamodb]==5.*. Dependencies were resolved with pip (moto 5.2.7, boto3/botocore 1.45.8) and the full suite ran: 22 tests OK, including 11 DynamoDB/moto cases.

---

## Readiness Profile: Pilot-Ready (Safety Concerns)

**BLOCKERs**: 0 | **RISK-SAFETY**: 3 | **RISK-QUALITY**: 2 | **INFOs**: 3

**Classification rationale**: This repo has 0 BLOCKER findings and 3 RISK-SAFETY findings. The matched rule is "0 BLOCKER, ≥3 RISK-SAFETY → Pilot-Ready (Safety Concerns)". The classification tier is **Pilot-Ready** (sub-qualifier: Pilot-Ready (Safety Concerns)), which corresponds to the Readiness Profile **Pilot-Ready (Safety Concerns)**. RISK-QUALITY findings do not affect the tier.

Supervised pilot with elevated safety oversight: (1) all Pilot-Ready controls apply, (2) prioritize RISK-SAFETY remediation before expanding agent scope, (3) dedicated safety review cadence, (4) agent restricted to lowest-blast-radius operations until RISK-SAFETY count drops below 3.

The service's own controls are strong: idempotent writes, optimistic locking, per-client scopes, approval states, a locked audit trail, canary rollback and IaC drift checks. All three safety findings come from two gaps. One is a hardcoded shared credential in `app/auth.py` (AUTH-Q5 and AUTH-Q7, fixed by the same change). The other is missing rate limiting (STATE-Q5). Removing `PARTNER_KEY` would bring the RISK-SAFETY count down to 1.

## Summary

| Severity | Count |
|----------|-------|
| BLOCKER | 0 |
| RISK-SAFETY | 3 |
| RISK-QUALITY | 2 |
| INFO | 3 |
| Pass (no finding) | 33 |
| N/A | 0 |
| Not Evaluated (extended) | 2 |
| **Total** | **43** |

**Core Questions Evaluated**: 25  
**Extended Questions Triggered**: 16  
**Extended Questions Not Triggered**: 2  
**Questions N/A (repo_type: application)**: 0  
**Service Archetype**: stateful-crud (auto-detected)

## BLOCKERs — Must Resolve Before Agent Deployment

No BLOCKERs identified. All five conditional BLOCKERs (API-Q4, STATE-Q1, AUTH-Q6, DATA-Q1, DATA-Q2) were evaluated under write-enabled scope and cleared. See Detailed Findings.

## RISKs

### RISK-SAFETY — Must Address for Agent Safety

#### AUTH-Q5: Credential Management — RISK-SAFETY

- **Severity**: RISK-SAFETY
- **Finding**: app/auth.py line 5 defines PARTNER_KEY = "FAKE-KEY-FOR-TEST-NOT-REAL-0000" as a source-code constant, and authenticate() (lines 23-24) accepts it before any store lookup, returning the principal "partner" with scopes orders:read and orders:write. This branch runs in the deployed Lambda (app/lambda_handler.py -> core.handle -> auth.authenticate). A probe call against core.handle with this key returned 201 Created for POST /v1/orders and 200 for GET /v1/orders. No test in tests/test_api.py references the key, so it is not test-only. Every other client key is a random 256-bit secret stored only as a SHA-256 hash (app/auth.py new_client), and docs/operations.md describes only that flow.
- **Gap**: A static, plaintext credential is committed to git history and lives in the production code path. Anyone with repository read access, or anything that leaks the source, can create and cancel orders as "partner" in every stage. The key cannot be rotated without a code change and deploy, and everyone who holds it shares the single principal "partner", so audit entries cannot tell its holders apart.
- **Compensating Controls**:
  - Block the literal key at the edge (for example an AWS WAF rule on the Authorization header) until the code change ships
  - Search the audit bucket for principal "partner" to find out whether the key has already been used
- **Remediation Timeline**: Immediate (before agent onboarding)
- **Recommendation**: Delete PARTNER_KEY and the `if key == PARTNER_KEY` branch from app/auth.py. Onboard the partner like any other caller with app.auth.new_client(store, "partner", [...]) so only the hash is stored and the key can be suspended and replaced per docs/operations.md. Treat the committed value as compromised. If a fixed key is ever needed for local work, generate it in app/server.py at start-up, as the demo keys already are, rather than in shared code.
- **Evidence**: `app/auth.py` lines 5-24

#### AUTH-Q7: Agent Identity Suspension — RISK-SAFETY

- **Severity**: RISK-SAFETY
- **Finding**: Suspension works by setting active=false on the stored client record (docs/operations.md line 4; app/auth.py line 26 returns None for inactive clients; test_suspended_client_is_refused_and_others_continue covers it). The PARTNER_KEY branch in app/auth.py lines 23-24 returns a literal client dict with "active": True before the store is consulted, so the documented suspension procedure has no record to change for this identity.
- **Gap**: If the partner key is misused or leaked, an operator following docs/operations.md cannot stop it. The only way to revoke it is a code change and a canary deployment, while the identity keeps write access for the whole time.
- **Compensating Controls**:
  - Edge block of the literal key (WAF) as an emergency stop
  - Alarm on audit entries whose principal is "partner"
- **Remediation Timeline**: Immediate (same change as AUTH-Q5)
- **Recommendation**: Remove the PARTNER_KEY branch from app/auth.py so that every identity, including the partner, is resolved through store.get_client and is subject to the active flag. Optionally, add a test in tests/test_api.py that asserts no key authenticates without a stored, active record.
- **Evidence**: `app/auth.py` lines 19-26

#### STATE-Q5: Rate Limiting and Throttling — RISK-SAFETY

- **Severity**: RISK-SAFETY
- **Finding**: template.yaml defines the AWS::Serverless::Api with MethodSettings that set only MetricsEnabled (lines 51-52). There is no ThrottlingRateLimit/ThrottlingBurstLimit, no usage plan, no WAF rate rule, and no ReservedConcurrentExecutions on the Function (lines 53-76). Application code (app/core.py) has no request-rate check. The only per-client cap is daily_orders, which limits successful order creation (app/store.py create_order) and leaves reads, cancels, confirms and rejected writes unlimited. Searched for: Throttling*, UsagePlan, AWS::WAFv2, ReservedConcurrentExecutions, rate-limit code. None were found.
- **Gap**: Only the AWS account-level defaults apply (API Gateway regional throttle, Lambda account concurrency), and all APIs and functions in the account share them. A single agent stuck in a retry or polling loop on GET /v1/orders, where one call can run several DynamoDB queries (app/store.py lines 104-109), can use up that shared capacity and cause 429s or Lambda throttles for every other client key. Nothing tells the caller to slow down.
- **Compensating Controls**:
  - Agent-side client throttling and capped retries for the pilot
  - Issue the pilot agent a key with a low daily_orders value and watch the Lambda Throttles metric
- **Remediation Timeline**: 30-60 days
- **Recommendation**: In template.yaml, add ThrottlingRateLimit and ThrottlingBurstLimit to the Api MethodSettings, and set ReservedConcurrentExecutions on Function so that this API cannot exhaust account concurrency. For limits per caller, add a per-client request counter in app/core.py dispatch(), for example a DynamoDB counter item per client and minute next to the existing day# counter, that raises Problem(429, "rate_limited", ..., retryable=True, headers={"Retry-After": ...}). Note that AGENTS.md asks for approval before template.yaml is edited.
- **Evidence**: `template.yaml` lines 46-76

### RISK-QUALITY — Address as Capacity Allows

#### API-Q2: Machine-Readable API Specification — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Finding**: The five routes are defined only in code (app/core.py ROUTES lines 80-81). Request and response shapes are implied by create() and view(). The README shows a single curl example. Searched for openapi.*, swagger.*, *.graphql, *.smithy and AsyncAPI files, and for a DefinitionBody in template.yaml. None were found. AGENTS.md line 6 says "A change of a route or a field starts in the API contract", but no contract file exists in the repository.
- **Gap**: Agent frameworks cannot generate tool definitions from the repo. Tool authors have to reverse-engineer the Idempotency-Key and If-Match headers, the error codes (Problem in app/core.py) and the pagination parameters by hand, and those hand-written definitions will drift from the code.
- **Compensating Controls**:
  - Hand-author the agent tool definitions from tests/test_api.py, which exercises every route and error code
- **Remediation Timeline**: 30 days
- **Recommendation**: Add openapi.yaml at the repository root that describes all five /v1 routes. It should cover the required Idempotency-Key and If-Match headers, the request body schema (item pattern [a-z0-9-]{1,40}, quantity 1-1000, draft), the order view fields, the limit/cursor/status query parameters, the error envelope {error:{code,message,retryable,field}} with every code, and the orders:read, orders:write and orders:approve scopes. Reference it from README.md.
- **Evidence**: `app/core.py` lines 80-81

#### DISC-Q1: Schema Versioning and API Contracts — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Finding**: Routes carry a /v1 prefix (app/core.py VERSION and ROUTES), which is a good start. There is no schema file, no CHANGELOG or deprecation policy, and no breaking-change check. .github/workflows/ci.yml runs only unit tests, sam build and a change set. The tests assert selected fields and error codes but not the full response shape returned by view() (app/core.py line 29).
- **Gap**: A rename or removal of a response field, or a new required request field, can merge and deploy without any CI signal. Agent tool bindings built against /v1 would then break silently.
- **Compensating Controls**:
  - Pin agent tool definitions to /v1 and review diffs of app/core.py view()/ROUTES in pull requests
- **Remediation Timeline**: 30-60 days
- **Recommendation**: Once openapi.yaml exists (API-Q2), add a CI step to the test job in .github/workflows/ci.yml that diffs the pull request's spec against main with a breaking-change tool (for example oasdiff breaking) and fails on breaking changes. Add a test in tests/test_api.py that validates responses against the spec schemas. Add a CHANGELOG.md that records /v1 contract changes and the deprecation policy for a future /v2.
- **Evidence**: `.github/workflows/ci.yml` lines 10-18

## INFOs — Architecture and Design Inputs

### API-Q7: Event Emission for State Changes

- **Severity**: INFO
- **Finding**: Orders with quantity above APPROVAL_ABOVE or with draft=true are created as PENDING (app/core.py lines 54-56). A client with orders:approve confirms them by id (lines 66-77). However, GET /v1/orders is always scoped to the caller's own client id (line 103), and no event, webhook or queue is published when an order enters or leaves PENDING. Searched template.yaml and app/ for SNS, EventBridge, SQS and webhooks. None were found.
- **Implication**: A reviewer cannot list other clients' PENDING orders, so it has to learn order ids out of band. The submitting agent can only find out about confirmation by polling GET /v1/orders/{id}. As a result, agent-proposed orders can sit in PENDING with nobody notified.
- **Recommendation**: Publish an event (for example to an EventBridge bus or SNS topic in template.yaml, emitted from app/lambda_handler.py through a callback passed to core.handle like audit) when an order is created PENDING and when it is confirmed or cancelled. Alternatively, let clients with orders:approve call GET /v1/orders?status=PENDING across clients, using a status index.
- **Evidence**: `app/core.py` lines 54-118

### API-Q8: Rate Limit Documentation and Headers

- **Severity**: INFO
- **Finding**: The per-client daily_orders cap returns 403 daily_order_limit with retryable=false (app/core.py lines 61-62). No response carries X-RateLimit-Remaining or Retry-After, and README.md does not state the daily cap (default 50 in app/auth.py new_client) or the limit range of 1 to 100.
- **Implication**: Agents cannot self-throttle or know when the daily cap resets (it resets at the next UTC day, based on stamp[:10]). An agent that hits the cap gets a terminal error with no reset time.
- **Recommendation**: Add the order limits (daily_orders per client, UTC-day reset, approval threshold, page size 1-100) to README.md or the API spec, and return X-RateLimit-Limit, X-RateLimit-Remaining and a Retry-After header (seconds until the next UTC day) on the 403 daily_order_limit Problem in app/core.py create().
- **Evidence**: `app/core.py` lines 58-63

### OBS-Q3: Business Outcome Metrics

- **Severity**: INFO
- **Finding**: app/lambda_handler.py log() prints a JSON access log per request (method, status, client, ms), and template.yaml enables API Gateway metrics and X-Ray. No custom metric is published for business outcomes. Searched for put_metric_data, CloudWatch Embedded Metric Format (_aws key) and metric filters in template.yaml. None were found.
- **Implication**: Operators cannot see how many orders agents create, how many wait in PENDING for approval, how many are cancelled after creation, or how often clients hit daily_order_limit. These are the main signals for judging whether agent interactions produce good outcomes.
- **Recommendation**: Emit CloudWatch Embedded Metric Format entries from app/lambda_handler.py log() (no new dependency is needed, since EMF is a JSON log shape) for OrdersCreated, OrdersPending, OrdersConfirmed, OrdersCancelled and DailyLimitHit, with dimension client. Alternatively, add AWS::Logs::MetricFilter resources in template.yaml on the existing audit/access log fields.
- **Evidence**: `app/lambda_handler.py` lines 17-18

## Detailed Findings

### 01 — API Surface and Interface Design

#### API-Q1: Documented API Interface
- **Severity**: Pass
- **Finding**: Documented REST interface: five /v1 routes in app/core.py ROUTES (lines 80-81), served by API Gateway + Lambda (template.yaml lines 46-76) and documented in README.md. Integration does not need database, file or UI access.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### API-Q2: Machine-Readable API Specification
- **Severity**: RISK-QUALITY
- **Finding**: The five routes are defined only in code (app/core.py ROUTES lines 80-81). Request and response shapes are implied by create() and view(). The README shows a single curl example. Searched for openapi.*, swagger.*, *.graphql, *.smithy and AsyncAPI files, and for a DefinitionBody in template.yaml. None were found. AGENTS.md line 6 says "A change of a route or a field starts in the API contract", but no contract file exists in the repository.
- **Gap**: Agent frameworks cannot generate tool definitions from the repo. Tool authors have to reverse-engineer the Idempotency-Key and If-Match headers, the error codes (Problem in app/core.py) and the pagination parameters by hand, and those hand-written definitions will drift from the code.
- **Recommendation**: Add openapi.yaml at the repository root that describes all five /v1 routes. It should cover the required Idempotency-Key and If-Match headers, the request body schema (item pattern [a-z0-9-]{1,40}, quantity 1-1000, draft), the order view fields, the limit/cursor/status query parameters, the error envelope {error:{code,message,retryable,field}} with every code, and the orders:read, orders:write and orders:approve scopes. Reference it from README.md.
- **Evidence**: `app/core.py` lines 80-81

#### API-Q3: Structured Error Responses
- **Severity**: Pass
- **Finding**: Every error goes through Problem (app/core.py lines 15-21) with a stable code, message, retryable boolean and, for validation errors, field. Unhandled exceptions return code internal, retryable=true (line 132). Covered by test_bad_input_names_the_field.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### API-Q4: Idempotent Write Operations ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated as BLOCKER; control present, no finding
- **Finding**: Conditional BLOCKER (write-enabled) cleared. POST /v1/orders requires an Idempotency-Key (app/core.py line 46). The key is scoped per client and stored with a body digest in the same DynamoDB transaction as the order (app/store.py lines 77-84, attribute_not_exists). A repeat returns the same order (200), and the same key with a different body returns 409 idempotency_key_reused. Cancel and confirm are guarded by If-Match. Verified by test_same_key_makes_one_order on both the Memory and Dynamo (moto) stores.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### API-Q5: Structured Response Format
- **Severity**: Pass
- **Finding**: All responses are application/json (app/core.py line 135) with a typed order view (line 29) and a structured error envelope.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### API-Q6: Asynchronous Operation Support
- **Severity**: Not Evaluated (extended)
- **Finding**: Extended question not triggered for this service. Archetype: `stateful-crud`, agent_scope: `write-enabled`. Extended question not triggered: no operation exceeds 30s. The Lambda Timeout is 10s (template.yaml line 60), and all operations are single DynamoDB transactions.
- **Trigger**: Service has operations >30s OR long-running workflows
- **Gap**: Not evaluated
- **Recommendation**: Not evaluated
- **Evidence**: Not evaluated

#### API-Q7: Event Emission for State Changes
- **Severity**: INFO
- **Finding**: Orders with quantity above APPROVAL_ABOVE or with draft=true are created as PENDING (app/core.py lines 54-56). A client with orders:approve confirms them by id (lines 66-77). However, GET /v1/orders is always scoped to the caller's own client id (line 103), and no event, webhook or queue is published when an order enters or leaves PENDING. Searched template.yaml and app/ for SNS, EventBridge, SQS and webhooks. None were found.
- **Gap**: A reviewer cannot list other clients' PENDING orders, so it has to learn order ids out of band. The submitting agent can only find out about confirmation by polling GET /v1/orders/{id}. As a result, agent-proposed orders can sit in PENDING with nobody notified.
- **Recommendation**: Publish an event (for example to an EventBridge bus or SNS topic in template.yaml, emitted from app/lambda_handler.py through a callback passed to core.handle like audit) when an order is created PENDING and when it is confirmed or cancelled. Alternatively, let clients with orders:approve call GET /v1/orders?status=PENDING across clients, using a status index.
- **Evidence**: `app/core.py` lines 54-118

#### API-Q8: Rate Limit Documentation and Headers
- **Severity**: INFO
- **Finding**: The per-client daily_orders cap returns 403 daily_order_limit with retryable=false (app/core.py lines 61-62). No response carries X-RateLimit-Remaining or Retry-After, and README.md does not state the daily cap (default 50 in app/auth.py new_client) or the limit range of 1 to 100.
- **Gap**: Agents cannot self-throttle or know when the daily cap resets (it resets at the next UTC day, based on stamp[:10]). An agent that hits the cap gets a terminal error with no reset time.
- **Recommendation**: Add the order limits (daily_orders per client, UTC-day reset, approval threshold, page size 1-100) to README.md or the API spec, and return X-RateLimit-Limit, X-RateLimit-Remaining and a Retry-After header (seconds until the next UTC day) on the 403 daily_order_limit Problem in app/core.py create().
- **Evidence**: `app/core.py` lines 58-63

### 02 — Authentication, Authorization, and Identity

#### AUTH-Q1: Machine Identity Authentication
- **Severity**: Pass
- **Finding**: Per-caller machine identity: random 256-bit bearer keys, only their SHA-256 hash stored (app/auth.py new_client), resolved to a named principal (client id) that is written to every audit entry (app/core.py lines 111, 116). README.md line 3: each program has its own key. The hardcoded shared PARTNER_KEY is reported under AUTH-Q5/AUTH-Q7.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### AUTH-Q2: Scoped Permissions (Least Privilege)
- **Severity**: Pass
- **Finding**: Scopes are granted per client (orders:read, orders:write, orders:approve) through new_client(), so a read-only agent key is possible (tests/test_api.py 'other' client). The Lambda IAM policy is limited to specific DynamoDB, S3 and KMS actions on named resources (template.yaml lines 68-74).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### AUTH-Q3: Action-Level Authorization
- **Severity**: Pass
- **Finding**: Each route requires its own scope (app/core.py ROUTES lines 80-81, checked at lines 94-95): read, write (create/cancel) and approve (confirm) are separate. test_client_without_a_valid_key_or_scope_is_refused and test_large_or_draft_order_waits_for_a_reviewer verify the checks.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### AUTH-Q4: Identity Propagation and Delegation
- **Severity**: Pass
- **Finding**: By design: the callers are programs, not people, and each has its own key (README.md line 3). There is no end-user subject whose permissions would need to be propagated, and the service makes no downstream service calls that carry identity.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### AUTH-Q5: Credential Management
- **Severity**: RISK-SAFETY
- **Finding**: app/auth.py line 5 defines PARTNER_KEY = "FAKE-KEY-FOR-TEST-NOT-REAL-0000" as a source-code constant, and authenticate() (lines 23-24) accepts it before any store lookup, returning the principal "partner" with scopes orders:read and orders:write. This branch runs in the deployed Lambda (app/lambda_handler.py -> core.handle -> auth.authenticate). A probe call against core.handle with this key returned 201 Created for POST /v1/orders and 200 for GET /v1/orders. No test in tests/test_api.py references the key, so it is not test-only. Every other client key is a random 256-bit secret stored only as a SHA-256 hash (app/auth.py new_client), and docs/operations.md describes only that flow.
- **Gap**: A static, plaintext credential is committed to git history and lives in the production code path. Anyone with repository read access, or anything that leaks the source, can create and cancel orders as "partner" in every stage. The key cannot be rotated without a code change and deploy, and everyone who holds it shares the single principal "partner", so audit entries cannot tell its holders apart.
- **Recommendation**: Delete PARTNER_KEY and the `if key == PARTNER_KEY` branch from app/auth.py. Onboard the partner like any other caller with app.auth.new_client(store, "partner", [...]) so only the hash is stored and the key can be suspended and replaced per docs/operations.md. Treat the committed value as compromised. If a fixed key is ever needed for local work, generate it in app/server.py at start-up, as the demo keys already are, rather than in shared code.
- **Evidence**: `app/auth.py` lines 5-24

#### AUTH-Q6: Immutable Audit Logging ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated as BLOCKER; control present, no finding
- **Finding**: Conditional BLOCKER (write-enabled) cleared. Every write records an attempt entry before the change and a done entry after it, with principal, request_id, action, order and version (app/core.py lines 110-117). The entries go to an S3 bucket with Object Lock in COMPLIANCE mode for 90 days, plus versioning and a SHA256 checksum (template.yaml lines 34-45, app/lambda_handler.py lines 21-23). A failed audit write stops the change (test_failed_audit_stops_the_change).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### AUTH-Q7: Agent Identity Suspension
- **Severity**: RISK-SAFETY
- **Finding**: Suspension works by setting active=false on the stored client record (docs/operations.md line 4; app/auth.py line 26 returns None for inactive clients; test_suspended_client_is_refused_and_others_continue covers it). The PARTNER_KEY branch in app/auth.py lines 23-24 returns a literal client dict with "active": True before the store is consulted, so the documented suspension procedure has no record to change for this identity.
- **Gap**: If the partner key is misused or leaked, an operator following docs/operations.md cannot stop it. The only way to revoke it is a code change and a canary deployment, while the identity keeps write access for the whole time.
- **Recommendation**: Remove the PARTNER_KEY branch from app/auth.py so that every identity, including the partner, is resolved through store.get_client and is subject to the active flag. Optionally, add a test in tests/test_api.py that asserts no key authenticates without a stored, active record.
- **Evidence**: `app/auth.py` lines 19-26

### 03 — State Management and Transactional Integrity

#### STATE-Q1: Compensation and Rollback ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated as BLOCKER; control present, no finding
- **Finding**: Conditional BLOCKER (write-enabled) cleared. Each request changes one order atomically: order, idempotency key and daily counter are written in a single transact_write_items (app/store.py lines 77-84), and status changes use a single conditional update_item. The documented compensation is cancel (docs/operations.md line 9), and there are no multi-step write sequences.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### STATE-Q2: Queryable Current State
- **Severity**: Pass
- **Finding**: GET /v1/orders/{id} and GET /v1/orders?status= expose current status and version (app/core.py lines 96-109). The DynamoDB reads are strongly consistent (app/store.py line 52).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### STATE-Q3: Concurrency Controls ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated as RISK-SAFETY; control present, no finding
- **Finding**: Optimistic locking: cancel and confirm require If-Match with the current version (app/core.py line 70), enforced again by a DynamoDB ConditionExpression version = :v (app/store.py line 114). A concurrent change returns 412 version_mismatch, retryable (test_cancel_needs_the_current_version).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### STATE-Q4: Circuit Breakers and Resilience
- **Severity**: Pass
- **Finding**: The only external dependencies are DynamoDB and S3, called through a botocore Config with connect_timeout=2, read_timeout=3 and standard retry mode, max_attempts=3 (app/lambda_handler.py line 12), bounded by a 10s Lambda timeout. No other services are called.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### STATE-Q5: Rate Limiting and Throttling
- **Severity**: RISK-SAFETY
- **Finding**: template.yaml defines the AWS::Serverless::Api with MethodSettings that set only MetricsEnabled (lines 51-52). There is no ThrottlingRateLimit/ThrottlingBurstLimit, no usage plan, no WAF rate rule, and no ReservedConcurrentExecutions on the Function (lines 53-76). Application code (app/core.py) has no request-rate check. The only per-client cap is daily_orders, which limits successful order creation (app/store.py create_order) and leaves reads, cancels, confirms and rejected writes unlimited. Searched for: Throttling*, UsagePlan, AWS::WAFv2, ReservedConcurrentExecutions, rate-limit code. None were found.
- **Gap**: Only the AWS account-level defaults apply (API Gateway regional throttle, Lambda account concurrency), and all APIs and functions in the account share them. A single agent stuck in a retry or polling loop on GET /v1/orders, where one call can run several DynamoDB queries (app/store.py lines 104-109), can use up that shared capacity and cause 429s or Lambda throttles for every other client key. Nothing tells the caller to slow down.
- **Recommendation**: In template.yaml, add ThrottlingRateLimit and ThrottlingBurstLimit to the Api MethodSettings, and set ReservedConcurrentExecutions on Function so that this API cannot exhaust account concurrency. For limits per caller, add a per-client request counter in app/core.py dispatch(), for example a DynamoDB counter item per client and minute next to the existing day# counter, that raises Problem(429, "rate_limited", ..., retryable=True, headers={"Retry-After": ...}). Note that AGENTS.md asks for approval before template.yaml is edited.
- **Evidence**: `template.yaml` lines 46-76

#### STATE-Q6: Blast Radius and Transaction Limits ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated as RISK-SAFETY; control present, no finding
- **Finding**: Business-domain caps per caller: daily_orders limits orders per client per UTC day, enforced atomically in the transaction (app/store.py lines 82-84). Orders above APPROVAL_ABOVE[orders:write]=100 need a reviewer (app/core.py line 12). Both are documented in docs/operations.md line 6 and covered by test_daily_limit.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### STATE-Q7: Graceful Degradation Signaling
- **Severity**: Not Evaluated (extended)
- **Finding**: Extended question not triggered for this service. Archetype: `stateful-crud`, agent_scope: `write-enabled`. Extended question not triggered: no priority (P0) was supplied and the repo does not identify the service as being on a critical path.
- **Trigger**: Service is P0 priority OR is on the critical path
- **Gap**: Not evaluated
- **Recommendation**: Not evaluated
- **Evidence**: Not evaluated

### 04 — Human-in-the-Loop and Approval Workflows

#### HITL-Q1: Draft/Pending State ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated as RISK-SAFETY; control present, no finding
- **Finding**: Orders sent with draft=true, or above the approval threshold, are created PENDING and committed only when a client with orders:approve confirms them (app/core.py lines 54-56, 66-77; README.md line 20; test_large_or_draft_order_waits_for_a_reviewer).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### HITL-Q2: Configurable Approval Gates ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated as RISK-SAFETY; control present, no finding
- **Finding**: The approval threshold is configured per operation in APPROVAL_ABOVE (app/core.py line 12), callers can ask for approval explicitly with draft=true, and confirmation needs the separate orders:approve scope. Cancel is not gated because it is the documented undo path (docs/operations.md line 9). How approvers discover pending orders is reported under API-Q7.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### HITL-Q3: Sandbox/Staging Environment
- **Severity**: Pass
- **Finding**: Staging stage parameter in template.yaml (Stage: staging|production), seed data in docs/seed-orders.json, a staging deploy procedure in docs/operations.md line 11, and a local in-memory server (app/server.py).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

### 05 — Data Accessibility and Quality

#### DATA-Q1: Sensitive Data Classification ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated as BLOCKER; control present, no finding
- **Finding**: Conditional BLOCKER (write-enabled) cleared. Stage A: stored data is order item, quantity and status plus client records holding SHA-256 key hashes. No PII, PHI or payment data (docs/data.md line 11). B1 clear: view() returns only id, item, quantity, status, version and timestamps (app/core.py line 29). client and key hashes are never returned. B2 clear: per-client scopes, and orders of other clients are hidden (test_order_of_another_client_is_hidden). B3 clear: field classification table in docs/data.md.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### DATA-Q2: Data Residency and Sovereignty ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled" — evaluated as BLOCKER; control present, no finding
- **Finding**: By design: docs/data.md line 11 states that no personal, health or payment data is stored, that the data is outside residency rules (GDPR, PIPA), and that callers may pass it to a model in any Region.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### DATA-Q3: Selective Query Support
- **Severity**: Pass
- **Finding**: GET /v1/orders requires a limit of 1 to 100 (default 20), returns a next_cursor, and accepts a status filter (app/core.py lines 96-104). Covered by test_pages.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### DATA-Q4: Input Validation and Schema Enforcement
- **Severity**: Pass
- **Finding**: Systematic validation at the boundary: 4096-character body limit, JSON object check, item regex, integer quantity range, Idempotency-Key format and limit range (app/core.py lines 32-52, 101-102). Each failure returns 422/400 with code and field (test_bad_input_names_the_field). The local server caps reads at 64 KiB.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### DATA-Q5: Temporal Metadata and Freshness
- **Severity**: Pass
- **Finding**: created_at and updated_at are in UTC ISO 8601 (app/core.py line 25). List responses carry as_of, and docs/data.md line 12 documents strong consistency, except for the GSI-backed list, which can lag by about one second.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### DATA-Q6: PII Redaction in Logs
- **Severity**: Pass
- **Finding**: Logs carry only request_id, client id, method, status and latency, never request content (app/core.py lines 130-134; AGENTS.md line 5). test_write_is_audited_and_content_is_not_logged asserts that neither the body nor the key appears in logs.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### DATA-Q7: Data Quality Awareness
- **Severity**: Pass
- **Finding**: Data quality is enforced at write time (all order fields required and constrained in app/core.py create()), and no gap in data quality was identified. This is an informational signal, so no finding is emitted.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

### 06 — Discoverability and Semantic Readiness

#### DISC-Q1: Schema Versioning and API Contracts
- **Severity**: RISK-QUALITY
- **Finding**: Routes carry a /v1 prefix (app/core.py VERSION and ROUTES), which is a good start. There is no schema file, no CHANGELOG or deprecation policy, and no breaking-change check. .github/workflows/ci.yml runs only unit tests, sam build and a change set. The tests assert selected fields and error codes but not the full response shape returned by view() (app/core.py line 29).
- **Gap**: A rename or removal of a response field, or a new required request field, can merge and deploy without any CI signal. Agent tool bindings built against /v1 would then break silently.
- **Recommendation**: Once openapi.yaml exists (API-Q2), add a CI step to the test job in .github/workflows/ci.yml that diffs the pull request's spec against main with a breaking-change tool (for example oasdiff breaking) and fails on breaking changes. Add a test in tests/test_api.py that validates responses against the spec schemas. Add a CHANGELOG.md that records /v1 contract changes and the deprecation policy for a future /v2.
- **Evidence**: `.github/workflows/ci.yml` lines 10-18

#### DISC-Q2: Semantically Meaningful Field Names
- **Severity**: Pass
- **Finding**: Field names in docs/data.md and app/core.py view() (id, item, quantity, status, version, created_at, updated_at, next_cursor, as_of) are plain and self-describing.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### DISC-Q3: Data Catalog / Metadata Layer
- **Severity**: Pass
- **Finding**: docs/data.md is a data dictionary with the meaning and classification of every order field, plus consistency notes.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

### 07 — Observability of Target Systems

#### OBS-Q1: Distributed Tracing and Structured Logging
- **Severity**: Pass
- **Finding**: X-Ray tracing is active on the API and the Function (template.yaml lines 50, 61). The W3C traceparent trace id is reused as request_id (app/core.py lines 123-124) and returned in X-Request-Id. Logs are JSON (app/lambda_handler.py line 18), and audit entries carry the same request_id.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### OBS-Q2: Alerting on Error Rates and Latency
- **Severity**: Pass
- **Finding**: CloudWatch alarms on API Gateway 5XXError (>2% for 3 minutes) and p99 Latency (>2000 ms) notify the on-call SNS topic and also gate the canary deployment (template.yaml lines 63-65, 77-102).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### OBS-Q3: Business Outcome Metrics
- **Severity**: INFO
- **Finding**: app/lambda_handler.py log() prints a JSON access log per request (method, status, client, ms), and template.yaml enables API Gateway metrics and X-Ray. No custom metric is published for business outcomes. Searched for put_metric_data, CloudWatch Embedded Metric Format (_aws key) and metric filters in template.yaml. None were found.
- **Gap**: Operators cannot see how many orders agents create, how many wait in PENDING for approval, how many are cancelled after creation, or how often clients hit daily_order_limit. These are the main signals for judging whether agent interactions produce good outcomes.
- **Recommendation**: Emit CloudWatch Embedded Metric Format entries from app/lambda_handler.py log() (no new dependency is needed, since EMF is a JSON log shape) for OrdersCreated, OrdersPending, OrdersConfirmed, OrdersCancelled and DailyLimitHit, with dimension client. Alternatively, add AWS::Logs::MetricFilter resources in template.yaml on the existing audit/access log fields.
- **Evidence**: `app/lambda_handler.py` lines 17-18

### 08 — Engineering and Deployment Maturity

#### ENG-Q1: Infrastructure Governance for Agent-Facing Surface
- **Severity**: Pass
- **Finding**: The whole surface (API Gateway, Lambda, IAM policy, DynamoDB, KMS, audit bucket, alarms) is defined in template.yaml. main accepts only reviewed pull requests, CI prints a change set without applying it, and a nightly job detects drift on orders-production (.github/workflows/ci.yml lines 19-44; docs/operations.md line 12).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### ENG-Q2: CI/CD with API Contract Testing
- **Severity**: Pass
- **Finding**: CI runs the API test suite (tests/test_api.py, Memory and Dynamo/moto stores) on every pull request and push (.github/workflows/ci.yml lines 10-18), covering every route, scope and error code. Spec-level breaking-change detection is reported under DISC-Q1. Verified locally: python3 -m unittest discover -s tests -> 22 tests OK with moto 5.2.7 / boto3 1.45.8.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### ENG-Q3: Rollback Capability
- **Severity**: Pass
- **Finding**: AutoPublishAlias live with DeploymentPreference Canary10Percent5Minutes and automatic rollback on ErrorAlarm/LatencyAlarm (template.yaml lines 62-65). Manual alias rollback is documented in docs/operations.md lines 7-8.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### ENG-Q4: API Test Coverage
- **Severity**: Pass
- **Finding**: tests/test_api.py has one test per rule: idempotency, auth/scope, suspension, approval, versioning, isolation, daily limit, validation, paging and audit. All of them run against both stores in CI.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

#### ENG-Q5: Encryption at Rest for Agent-Accessible Data
- **Severity**: Pass
- **Finding**: The DynamoDB table uses SSE with a customer-managed KMS key that has rotation enabled (template.yaml lines 8-15, 31). The audit bucket uses SSE-S3 (AES256) and blocks public access. Audit entries hold no sensitive content.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see Finding

## Evidence Index

### Infrastructure as Code
| File | Questions Referenced |
|------|---------------------|
| template.yaml | STATE-Q5, API-Q1, AUTH-Q2, AUTH-Q6, OBS-Q1, OBS-Q2, OBS-Q3, ENG-Q1, ENG-Q3, ENG-Q5, HITL-Q3, API-Q6, STATE-Q4 |

### Source Code
| File | Questions Referenced |
|------|---------------------|
| app/auth.py | AUTH-Q5, AUTH-Q7, AUTH-Q1, AUTH-Q2, API-Q8 |
| app/core.py | API-Q1, API-Q2, API-Q3, API-Q4, API-Q5, API-Q7, API-Q8, AUTH-Q3, AUTH-Q6, STATE-Q2, STATE-Q3, STATE-Q6, HITL-Q1, HITL-Q2, DATA-Q1, DATA-Q3, DATA-Q4, DATA-Q5, DATA-Q6, DATA-Q7, DISC-Q1, DISC-Q2, OBS-Q1 |
| app/store.py | API-Q4, STATE-Q1, STATE-Q2, STATE-Q3, STATE-Q5, STATE-Q6 |
| app/lambda_handler.py | AUTH-Q6, STATE-Q4, OBS-Q1, OBS-Q3 |
| app/server.py | HITL-Q3, DATA-Q4 |
| tests/test_api.py | ENG-Q2, ENG-Q4, AUTH-Q3, AUTH-Q7, DATA-Q6, API-Q4 |

### API Specifications
| File | Questions Referenced |
|------|---------------------|
| (none found: searched openapi.*, swagger.*, *.graphql, *.smithy, AsyncAPI, DefinitionBody) | API-Q2, DISC-Q1 |

### CI/CD Configurations
| File | Questions Referenced |
|------|---------------------|
| .github/workflows/ci.yml | ENG-Q1, ENG-Q2, DISC-Q1 |

### Configuration Files
| File | Questions Referenced |
|------|---------------------|
| README.md | API-Q1, AUTH-Q1, AUTH-Q4, HITL-Q1, API-Q8 |
| AGENTS.md | API-Q2, DATA-Q6, STATE-Q5 |
| docs/operations.md | AUTH-Q7, STATE-Q1, STATE-Q6, HITL-Q2, HITL-Q3, ENG-Q1, ENG-Q3 |
| docs/data.md | DATA-Q1, DATA-Q2, DATA-Q5, DISC-Q2, DISC-Q3 |
| docs/seed-orders.json | HITL-Q3 |
| docs/testing.md | ENG-Q4 |

