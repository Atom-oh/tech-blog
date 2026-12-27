# Agentic Readiness Analysis Report
**Target**: /work/orders-api  
**Date**: 2026-12-27  
**Analyzed by**: AWS Transform Custom — Agentic Readiness Analysis  
**TD Version**: agentic-readiness-analysis (version ID could not be resolved: `atx custom def get -n agentic-readiness-analysis` returned 'Access denied ... not authorized to perform: transform-custom:GetTransformationPackageUrl')  
**Repository Type**: application (auto-detected)  
**Repo Type Justification**: A single deployable service: Python source with a Lambda entry point (app/lambda_handler.py handler) and a local server (app/server.py __main__), plus SAM IaC for this one service in template.yaml. There is one service unit, and the package is not a library.  
**Service Archetype**: stateful-crud (auto-detected)  
**Archetype Justification**: The service owns DynamoDB state (app/store.py Dynamo, Table in template.yaml) and runs create, cancel and confirm operations through an order lifecycle (PENDING/CONFIRMED/CANCELLED) for each client. It calls only its own table and audit bucket, so it is not an orchestrator.  
**Agent Scope**: write-enabled (inferred): has_write_operations is true (POST /v1/orders, /cancel, /confirm).  
- **Surface flags**:
  - has_persistent_data_store: true
  - has_http_rpc_surface: true
  - has_auth_surface: true
  - has_write_operations: true
  - has_logging_of_user_data: false
- **Dev-library-application override**: not applied (has_http_rpc_surface is true).

### Build and dependency evidence
- Dependency manifests: None in the repository. app/ uses the Python standard library and boto3/botocore from the Lambda python3.13 runtime, which the repository does not pin. Test-only dependencies are installed by the CI command in .github/workflows/ci.yml.
- `python3 -m pip install --user "moto[dynamodb]==5.*" "openapi-spec-validator==0.7.*" (the CI's own install step)` → success; resolved moto 5.2.7, boto3 1.45.8, botocore 1.45.8, openapi-spec-validator 0.7.2
- `python3 -m unittest discover -s tests -v` → Ran 24 tests, OK (12 Memory + 12 DynamoDB/moto)
- `openapi-spec-validator openapi.yaml` → openapi.yaml: OK
- Not run: sam build and the oasdiff Docker step: the SAM CLI and Docker are not installed in the analysis environment. Neither is needed for any finding.
- The package registry was reachable, so every dependency and runtime statement here comes from the tool runs above, not from reading manifests.

---

## Readiness Profile: Pilot-Ready

**BLOCKERs**: 0 | **RISK-SAFETY**: 1 | **RISK-QUALITY**: 2 | **INFOs**: 2

**Classification rationale**: This repo has 0 BLOCKER findings and 1 RISK-SAFETY finding. The matched rule is "0 BLOCKER, 1-2 RISK-SAFETY → Pilot-Ready", so the classification tier is **Pilot-Ready**, which matches the Readiness Profile **Pilot-Ready**. Both come from the same severity counts. RISK-QUALITY (2) and INFO (2) findings do not affect the tier.

Supervised pilot with: (1) human approval gates on irreversible actions, (2) agent limited to low-blast-radius operations, (3) compensating controls for each open RISK-SAFETY, (4) remediation timeline before expanding scope.

The service already has most controls an agent integration needs. Every client has its own hashed key with scopes. Creates are idempotent, and changes use optimistic versioning. Each client has a rate limit and a daily order limit. Large orders and drafts wait for approval. The audit log is written before and after every write, to an S3 bucket with Object Lock. The API is a versioned OpenAPI contract that CI checks for breaking changes, and deployments are canaries with automatic rollback. The one safety gap is in the approval step. Reviewers cannot list or read the PENDING orders they confirm, and the code does not stop a client from confirming its own order.

## Summary

| Severity | Count |
|----------|-------|
| BLOCKER | 0 |
| RISK-SAFETY | 1 |
| RISK-QUALITY | 2 |
| INFO | 2 |
| Pass (no finding) | 36 |
| N/A | 0 |
| Not Evaluated (extended) | 2 |
| **Total** | **43** |

**Core Questions Evaluated**: 25  
**Extended Questions Triggered**: 16  
**Extended Questions Not Triggered**: 2 (API-Q6, STATE-Q7)  
**Questions N/A (repo_type: application)**: 0  
**Service Archetype**: stateful-crud (auto-detected)

## BLOCKERs — Must Resolve Before Agent Deployment

No BLOCKERs identified.

## RISKs

### RISK-SAFETY — Must Address for Agent Safety

#### HITL-Q2: Configurable Approval Gates — RISK-SAFETY

- **Severity**: RISK-SAFETY (scope-calibrated: agent_scope is "write-enabled")
- **Finding**: The approval gate exists: create() keeps an order PENDING when it is sent with draft=true or its quantity is above APPROVAL_ABOVE['orders:write'] = 100 (app/core.py lines 12, 54-56), and POST /v1/orders/{id}/confirm needs the orders:approve scope (ROUTES, app/core.py lines 80-81). The approver cannot find or read what it approves: GET /v1/orders only lists the caller's own orders (app/core.py line 105, Memory/Dynamo.list_orders keyed on client), and GET /v1/orders/{id} returns 404 for another client's order (app/core.py lines 107-110). A local run against the in-memory store showed this: a reviewer client got an empty list for status=PENDING and a 404 on GET for an agent's PENDING order of 500 items, and the same reviewer then confirmed that order with If-Match "1". change() skips the ownership check for confirm (app/core.py line 68) without excluding the order's creator, so a client that holds both orders:write and orders:approve confirmed its own 500-item order (200, status CONFIRMED).
- **Gap**: Through the API the human approval step is blind. The reviewer needs the order id from somewhere else and cannot read item, quantity or version before it confirms. Nothing in the code separates the two duties, so an agent client given both scopes by mistake can approve its own high-quantity orders and skip the gate.
- **Compensating Controls**:
  - Never give orders:approve to a client that also holds orders:write. Add this to the client provisioning procedure in docs/operations.md.
  - Until the reviewer can read orders through the API, send each PENDING order's id, item and quantity to reviewers through a separate channel, such as a DynamoDB console query run by the operator.
- **Remediation Timeline**: 30-60 days
- **Recommendation**: In app/core.py dispatch(), let clients with orders:approve list PENDING orders of all clients (for example GET /v1/orders?status=PENDING, served from a new status index on Table in template.yaml) and read any PENDING order through GET /v1/orders/{id}. In change(), reject a confirm when order['client'] == client['id'] with a stable Problem code such as 403 self_approval. Update openapi.yaml first, as AGENTS.md requires, and add one test per rule in tests/test_api.py.
- **Evidence**: `app/core.py` lines 66-78

### RISK-QUALITY — Address as Capacity Allows

#### API-Q3: Structured Error Responses — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Finding**: Errors raised by the application are structured: Problem (app/core.py lines 15-21) returns {error: {code, message, retryable, field}}, and openapi.yaml documents this as the Error schema for 'Any error, including 429 with Retry-After'. API Gateway creates some responses itself. Stage throttling (template.yaml lines 51-52, ThrottlingRateLimit 50 / ThrottlingBurstLimit 100) returns API Gateway's default 429 {"message":"Too Many Requests"} with no Retry-After header. A Lambda timeout or crash returns the default 502/504 {"message":"Internal server error"}. The Api resource (template.yaml lines 46-52) defines no GatewayResponses. The function Timeout is 10 s (template.yaml line 60). The boto3 Config in app/lambda_handler.py line 12 allows a 2 s connect plus a 3 s read per attempt, with up to 3 attempts per call. So when DynamoDB or S3 is slow, the request times out as one of these unstructured gateway errors instead of the application's 500 with retryable=true.
- **Gap**: An agent tool generated from openapi.yaml reads error.code and error.retryable. On gateway throttling and on function timeouts it gets a body without those fields and a 429 without Retry-After, so it cannot tell whether to retry or when.
- **Compensating Controls**:
  - Configure agent tools to treat any 429 or 5xx without an error body as retryable, with exponential backoff.
  - Keep the number of agent clients low enough that their combined per-client limits (per_minute) stay below the 50 rps stage limit.
- **Remediation Timeline**: 15-30 days
- **Recommendation**: Add GatewayResponses to the Api resource in template.yaml: THROTTLED with a Retry-After header and the body {"error":{"code":"rate_limited","message":"too many requests","retryable":true}}, DEFAULT_5XX with retryable true, and DEFAULT_4XX. Also lower the boto3 timeouts and attempts in app/lambda_handler.py (for example a 1-2 s read_timeout and max_attempts 2) so a request's total dependency time stays below the 10 s function timeout. AGENTS.md asks contributors to agree template.yaml changes with the maintainers first.
- **Evidence**: `template.yaml` lines 46-52

#### DATA-Q4: Input Validation and Schema Enforcement — RISK-QUALITY

- **Severity**: RISK-QUALITY
- **Finding**: Inputs are validated systematically at the boundary, with field-level 422 responses: the body size limit, JSON shape, item pattern, quantity range and Idempotency-Key format (app/core.py lines 32-52) and the list limit (lines 98-104). The status query parameter is passed to store.list_orders unchecked (app/core.py line 105), although openapi.yaml line 30 declares it as the Status enum (PENDING, CONFIRMED, CANCELLED). A local run showed that GET /v1/orders?status=pending (lowercase) returns 200 with an empty orders array while a PENDING order exists.
- **Gap**: When an LLM builds the call with a lowercase or misspelled status, it gets an empty page that looks authoritative instead of a 422 naming the field. The agent then concludes that no such orders exist.
- **Compensating Controls**:
  - In the agent tool definition, constrain status to the enum from openapi.yaml so the model cannot send other values.
- **Remediation Timeline**: 15-30 days
- **Recommendation**: In dispatch() route 1 (app/core.py lines 98-105), reject a status outside {PENDING, CONFIRMED, CANCELLED} with Problem(422, 'invalid_field', 'status must be PENDING, CONFIRMED or CANCELLED', 'status'), and add the case to test_bad_input_names_the_field in tests/test_api.py.
- **Evidence**: `app/core.py` lines 98-105

## INFOs — Architecture and Design Inputs

### API-Q7: Event Emission for State Changes

- **Severity**: INFO
- **Finding**: create() puts orders into PENDING (app/core.py lines 54-56), and change() moves them to CONFIRMED or CANCELLED (lines 66-78). Nothing is published on either transition: the function policy grants only DynamoDB, S3 and KMS actions (template.yaml lines 70-73), and Table has no stream. A reviewer cannot learn that an order is waiting (see HITL-Q2), and the creating agent has to poll GET /v1/orders/{id} to find out whether its order was confirmed.
- **Implication**: The approval workflow needs out-of-band coordination or polling.
- **Recommendation**: After the 'done' audit entry in dispatch() (app/core.py lines 118-120), publish OrderPendingApproval, OrderConfirmed and OrderCancelled events, either with EventBridge PutEvents (add a bus and the events:PutEvents permission in template.yaml) or with a DynamoDB Stream on Table. Document the events next to openapi.yaml, for example in an AsyncAPI file.
- **Evidence**: `app/core.py` lines 112-120

### OBS-Q3: Business Outcome Metrics

- **Severity**: INFO
- **Finding**: Only infrastructure metrics are watched: the ErrorAlarm and LatencyAlarm on AWS/ApiGateway (template.yaml lines 77-102). The request log in core.handle (app/core.py lines 135-136) records status and duration. No metric counts orders created by status, confirmations, cancellations or daily_order_limit refusals, and none measures how long orders wait in PENDING.
- **Implication**: When the approval backlog grows or an agent keeps reaching its daily limit, nothing signals it.
- **Recommendation**: Emit CloudWatch Embedded Metric Format entries from dispatch() through the log callback (app/lambda_handler.py log()): OrdersCreated by status, OrdersConfirmed, OrdersCancelled and DailyLimitReached by client. Add an alarm in template.yaml on the PENDING backlog.
- **Evidence**: `app/core.py` lines 123-137

## Detailed Findings

### 01 — API Surface and Interface Design

#### API-Q1: Documented API Interface
- **Severity**: Pass
- **Tier**: core
- **Finding**: Documented REST interface: openapi.yaml describes /v1/orders (create, list), /v1/orders/{id} (read), and /v1/orders/{id}/cancel and /confirm; app/core.py ROUTES (lines 80-81) implements exactly these routes. There is no database, file or UI integration path.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### API-Q2: Machine-Readable API Specification
- **Severity**: Pass
- **Tier**: core
- **Finding**: openapi.yaml (OpenAPI 3.0.3) is maintained contract-first (AGENTS.md: 'A change of a route or a field starts in the API contract, then the code'). CI validates it with openapi-spec-validator and blocks breaking changes with oasdiff (.github/workflows/ci.yml). Running openapi-spec-validator openapi.yaml locally returned OK.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### API-Q3: Structured Error Responses
- **Severity**: RISK-QUALITY
- **Tier**: core
- **Finding**: Errors raised by the application are structured: Problem (app/core.py lines 15-21) returns {error: {code, message, retryable, field}}, and openapi.yaml documents this as the Error schema for 'Any error, including 429 with Retry-After'. API Gateway creates some responses itself. Stage throttling (template.yaml lines 51-52, ThrottlingRateLimit 50 / ThrottlingBurstLimit 100) returns API Gateway's default 429 {"message":"Too Many Requests"} with no Retry-After header. A Lambda timeout or crash returns the default 502/504 {"message":"Internal server error"}. The Api resource (template.yaml lines 46-52) defines no GatewayResponses. The function Timeout is 10 s (template.yaml line 60). The boto3 Config in app/lambda_handler.py line 12 allows a 2 s connect plus a 3 s read per attempt, with up to 3 attempts per call. So when DynamoDB or S3 is slow, the request times out as one of these unstructured gateway errors instead of the application's 500 with retryable=true.
- **Gap**: An agent tool generated from openapi.yaml reads error.code and error.retryable. On gateway throttling and on function timeouts it gets a body without those fields and a 429 without Retry-After, so it cannot tell whether to retry or when.
- **Recommendation**: Add GatewayResponses to the Api resource in template.yaml: THROTTLED with a Retry-After header and the body {"error":{"code":"rate_limited","message":"too many requests","retryable":true}}, DEFAULT_5XX with retryable true, and DEFAULT_4XX. Also lower the boto3 timeouts and attempts in app/lambda_handler.py (for example a 1-2 s read_timeout and max_attempts 2) so a request's total dependency time stays below the 10 s function timeout. AGENTS.md asks contributors to agree template.yaml changes with the maintainers first.
- **Evidence**: `template.yaml` lines 46-52

#### API-Q4: Idempotent Write Operations ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled". The question was evaluated at BLOCKER severity, and the control is present, so there is no finding.
- **Tier**: core
- **Finding**: POST /v1/orders requires an Idempotency-Key (app/core.py lines 45-47). The key is scoped per client and stored with a body digest. Dynamo.create_order writes the order, the key and the daily counter in one transact_write_items call with attribute_not_exists(pk) on the key (app/store.py lines 79-101). Repeating a request returns the first order (200), and the same key with a different body returns 409. Cancel and confirm need If-Match, so a repeated call cannot apply twice (412/409). Covered by test_same_key_makes_one_order for both the Memory and the moto DynamoDB store.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### API-Q5: Structured Response Format
- **Severity**: Pass
- **Tier**: extended
- **Finding**: Every response is application/json (app/core.py line 137) with typed fields matching the Order and Error schemas in openapi.yaml.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### API-Q6: Asynchronous Operation Support
- **Severity**: Not Evaluated (extended)
- **Finding**: Extended question not triggered for this service. Archetype: `stateful-crud`, agent_scope: `write-enabled`. Extended question not triggered: no operation runs longer than 30 s. The function Timeout is 10 s (template.yaml line 60), and every route is one request with one transaction.
- **Trigger**: Service has operations >30s OR long-running workflows
- **Gap**: Not evaluated
- **Recommendation**: Not evaluated
- **Evidence**: Not evaluated

#### API-Q7: Event Emission for State Changes
- **Severity**: INFO
- **Tier**: extended
- **Finding**: create() puts orders into PENDING (app/core.py lines 54-56), and change() moves them to CONFIRMED or CANCELLED (lines 66-78). Nothing is published on either transition: the function policy grants only DynamoDB, S3 and KMS actions (template.yaml lines 70-73), and Table has no stream. A reviewer cannot learn that an order is waiting (see HITL-Q2), and the creating agent has to poll GET /v1/orders/{id} to find out whether its order was confirmed.
- **Gap**: The approval workflow needs out-of-band coordination or polling.
- **Recommendation**: After the 'done' audit entry in dispatch() (app/core.py lines 118-120), publish OrderPendingApproval, OrderConfirmed and OrderCancelled events, either with EventBridge PutEvents (add a bus and the events:PutEvents permission in template.yaml) or with a DynamoDB Stream on Table. Document the events next to openapi.yaml, for example in an AsyncAPI file.
- **Evidence**: `app/core.py` lines 112-120

#### API-Q8: Rate Limit Documentation and Headers
- **Severity**: Pass
- **Tier**: extended
- **Finding**: The application returns 429 with Retry-After: 60 when a client exceeds its per_minute limit (app/core.py lines 89-90), and openapi.yaml documents the 429 with Retry-After in the Error response. The gateway's own 429 is reported under API-Q3.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

### 02 — Authentication, Authorization, and Identity

#### AUTH-Q1: Machine Identity Authentication
- **Severity**: Pass
- **Tier**: core
- **Finding**: Each machine client has its own bearer key: auth.new_client stores only the SHA-256 of a random 256-bit key with a client id and scopes (app/auth.py). authenticate() resolves the key to the principal (app/core.py line 86), and the principal is written to every audit entry (lines 113, 118) and to the request log.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### AUTH-Q2: Scoped Permissions (Least Privilege)
- **Severity**: Pass
- **Tier**: core
- **Finding**: Scopes are set per client (orders:read, orders:write, orders:approve; app/auth.py new_client), so a client can be read-only. The function role allows only GetItem, PutItem and UpdateItem on the table, Query on the by-client index, s3:PutObject on the audit bucket, and Decrypt/GenerateDataKey on DataKey (template.yaml lines 70-73). The CI roles are separate: a staging change-set role and a production drift-detection role (.github/workflows/ci.yml).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### AUTH-Q3: Action-Level Authorization
- **Severity**: Pass
- **Tier**: core
- **Finding**: Each route checks its own scope (ROUTES, app/core.py lines 80-81, check at lines 95-96): read, write (create and cancel) and approve (confirm) are separate. Covered by test_client_without_a_valid_key_or_scope_is_refused.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### AUTH-Q4: Identity Propagation and Delegation
- **Severity**: Pass
- **Tier**: core
- **Finding**: By design: README.md line 3, 'Callers are programs, not people: each one has its own key'. Every caller acts under its own machine identity, there is no human subject whose permissions would need to be propagated, and the service calls no downstream services that would need a propagated identity.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### AUTH-Q5: Credential Management
- **Severity**: Pass
- **Tier**: core
- **Finding**: No secrets in the repository. Client keys are stored only as hashes (app/auth.py), AWS access comes from the Lambda execution role, and CI uses GitHub OIDC role assumption (aws-actions/configure-aws-credentials with id-token: write). docs/operations.md documents key replacement without downtime: create a second client record with the same id, switch the caller, suspend the first record.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### AUTH-Q6: Immutable Audit Logging ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled". The question was evaluated at BLOCKER severity, and the control is present, so there is no finding.
- **Tier**: core
- **Finding**: Every write records an 'attempt' entry before the change and a 'done' entry after it, with the principal, request_id, action, order and version (app/core.py lines 112-119). The entries go to AuditBucket, which has S3 Object Lock in COMPLIANCE mode for 90 days, versioning and blocked public access (template.yaml lines 34-45). Each entry is uploaded with a SHA256 checksum (app/lambda_handler.py lines 21-23), and the function can only call s3:PutObject. A failed audit write stops the change (test_failed_audit_stops_the_change).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### AUTH-Q7: Agent Identity Suspension
- **Severity**: Pass
- **Tier**: core
- **Finding**: To suspend a client, set active=false on its record (docs/operations.md). authenticate() refuses inactive clients (app/auth.py line 22), and the lookup is a consistent read (app/store.py line 60), so the client stops at its next request while other clients continue (test_suspended_client_is_refused_and_others_continue).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

### 03 — State Management and Transactional Integrity

#### STATE-Q1: Compensation and Rollback ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled". The question was evaluated at BLOCKER severity, and the control is present, so there is no finding.
- **Tier**: core
- **Finding**: No request has more than one step: each one changes one order in one DynamoDB transaction (app/store.py lines 90-101), and docs/operations.md records this ('One request changes one order in one transaction, so there is no half-finished state'). Cancel is the documented compensating action for an order.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### STATE-Q2: Queryable Current State
- **Severity**: Pass
- **Tier**: extended
- **Finding**: Owning clients can read the current state through GET /v1/orders/{id} and GET /v1/orders (status, version, updated_at), with strongly consistent reads (app/store.py line 60). The reviewer's missing read access is reported under HITL-Q2.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### STATE-Q3: Concurrency Controls ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled". The question was evaluated at RISK-SAFETY severity, and the control is present, so there is no finding.
- **Tier**: extended
- **Finding**: Optimistic locking: cancel and confirm require If-Match with the current version (app/core.py lines 70-71), and Dynamo.update_status writes with ConditionExpression version = :v (app/store.py lines 124-131). A race returns 412 with retryable=true (test_cancel_needs_the_current_version).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### STATE-Q4: Circuit Breakers and Resilience
- **Severity**: Pass
- **Tier**: extended
- **Finding**: The only dependencies are DynamoDB and S3. Both use a botocore Config with connect and read timeouts and the 'standard' retry mode with max_attempts 3 (app/lambda_handler.py line 12). Standard mode adds a client-side retry quota that stops retrying when many calls fail, which acts as a circuit breaker. The total time budget is reported under API-Q3.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### STATE-Q5: Rate Limiting and Throttling
- **Severity**: Pass
- **Tier**: core
- **Finding**: Rate limits work at two levels: each client has a per_minute limit counted in the table (app/core.py lines 89-90; Dynamo.hit), returning 429 with Retry-After, and the API Gateway stage allows 50 rps with bursts of 100 (template.yaml lines 51-52). Covered by test_too_many_requests, which also shows other clients are not affected.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### STATE-Q6: Blast Radius and Transaction Limits ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled". The question was evaluated at RISK-SAFETY severity, and the control is present, so there is no finding.
- **Tier**: core
- **Finding**: Business limits per client: daily_orders (default 50, app/auth.py) is enforced inside the order transaction (app/store.py lines 94-97), and orders above 100 items need approval (app/core.py line 12). docs/operations.md: 'daily_orders and the approval threshold bound what one client can do in a day'. Covered by test_daily_limit.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### STATE-Q7: Graceful Degradation Signaling
- **Severity**: Not Evaluated (extended)
- **Finding**: Extended question not triggered for this service. Archetype: `stateful-crud`, agent_scope: `write-enabled`. Extended question not triggered: no priority was provided, and the repository does not mark the service as P0 or as part of a critical path.
- **Trigger**: Service is P0 priority OR is on the critical path
- **Gap**: Not evaluated
- **Recommendation**: Not evaluated
- **Evidence**: Not evaluated

### 04 — Human-in-the-Loop and Approval Workflows

#### HITL-Q1: Draft/Pending State ⚡
- **Severity**: Pass
- **Scope-Calibrated**: agent_scope is "write-enabled". The question was evaluated at RISK-SAFETY severity, and the control is present, so there is no finding.
- **Tier**: extended
- **Finding**: Orders sent with draft=true, or with more than 100 items, are created as PENDING and wait for a confirmation (app/core.py lines 54-56; README.md). Covered by test_large_or_draft_order_waits_for_a_reviewer.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### HITL-Q2: Configurable Approval Gates ⚡
- **Severity**: RISK-SAFETY
- **Scope-Calibrated**: agent_scope is "write-enabled" — evaluated as RISK-SAFETY
- **Tier**: extended
- **Finding**: The approval gate exists: create() keeps an order PENDING when it is sent with draft=true or its quantity is above APPROVAL_ABOVE['orders:write'] = 100 (app/core.py lines 12, 54-56), and POST /v1/orders/{id}/confirm needs the orders:approve scope (ROUTES, app/core.py lines 80-81). The approver cannot find or read what it approves: GET /v1/orders only lists the caller's own orders (app/core.py line 105, Memory/Dynamo.list_orders keyed on client), and GET /v1/orders/{id} returns 404 for another client's order (app/core.py lines 107-110). A local run against the in-memory store showed this: a reviewer client got an empty list for status=PENDING and a 404 on GET for an agent's PENDING order of 500 items, and the same reviewer then confirmed that order with If-Match "1". change() skips the ownership check for confirm (app/core.py line 68) without excluding the order's creator, so a client that holds both orders:write and orders:approve confirmed its own 500-item order (200, status CONFIRMED).
- **Gap**: Through the API the human approval step is blind. The reviewer needs the order id from somewhere else and cannot read item, quantity or version before it confirms. Nothing in the code separates the two duties, so an agent client given both scopes by mistake can approve its own high-quantity orders and skip the gate.
- **Recommendation**: In app/core.py dispatch(), let clients with orders:approve list PENDING orders of all clients (for example GET /v1/orders?status=PENDING, served from a new status index on Table in template.yaml) and read any PENDING order through GET /v1/orders/{id}. In change(), reject a confirm when order['client'] == client['id'] with a stable Problem code such as 403 self_approval. Update openapi.yaml first, as AGENTS.md requires, and add one test per rule in tests/test_api.py.
- **Evidence**: `app/core.py` lines 66-78

#### HITL-Q3: Sandbox/Staging Environment
- **Severity**: Pass
- **Tier**: core
- **Finding**: template.yaml has a Stage parameter (staging or production, default staging). docs/operations.md describes the staging deployment with seed data from docs/seed-orders.json, CI prints the orders-staging change set, and app/server.py runs a local in-memory copy.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

### 05 — Data Accessibility and Quality

#### DATA-Q1: Sensitive Data Classification ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled". The question was evaluated at BLOCKER severity, and the control is present, so there is no finding.
- **Tier**: core
- **Finding**: Stage A = Yes, but only because client key hashes (credential material) are stored in Table. docs/data.md records that no personal, health or payment data is stored. B1 clear: view() (app/core.py line 29) returns only id, item, quantity, status, version and the timestamps. Client records cannot be reached through the order routes, because ids are prefixed with order# and limited to \w+. B2 clear: scopes are separate and orders are limited to their owner. B3 present: docs/data.md classifies every field.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### DATA-Q2: Data Residency and Sovereignty ⚡
- **Severity**: Pass
- **Conditional**: agent_scope is "write-enabled". The question was evaluated at BLOCKER severity, and the control is present, so there is no finding.
- **Tier**: core
- **Finding**: By design: docs/data.md says 'The data is outside residency rules (GDPR, PIPA), and callers may pass it to a model in any Region'.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### DATA-Q3: Selective Query Support
- **Severity**: Pass
- **Tier**: extended
- **Finding**: GET /v1/orders uses cursor pagination with limit 1-100 (default 20) and a status filter (app/core.py lines 98-106). Dynamo.list_orders queries the by-client index page by page. Covered by test_pages.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### DATA-Q4: Input Validation and Schema Enforcement
- **Severity**: RISK-QUALITY
- **Tier**: core
- **Finding**: Inputs are validated systematically at the boundary, with field-level 422 responses: the body size limit, JSON shape, item pattern, quantity range and Idempotency-Key format (app/core.py lines 32-52) and the list limit (lines 98-104). The status query parameter is passed to store.list_orders unchecked (app/core.py line 105), although openapi.yaml line 30 declares it as the Status enum (PENDING, CONFIRMED, CANCELLED). A local run showed that GET /v1/orders?status=pending (lowercase) returns 200 with an empty orders array while a PENDING order exists.
- **Gap**: When an LLM builds the call with a lowercase or misspelled status, it gets an empty page that looks authoritative instead of a 422 naming the field. The agent then concludes that no such orders exist.
- **Recommendation**: In dispatch() route 1 (app/core.py lines 98-105), reject a status outside {PENDING, CONFIRMED, CANCELLED} with Problem(422, 'invalid_field', 'status must be PENDING, CONFIRMED or CANCELLED', 'status'), and add the case to test_bad_input_names_the_field in tests/test_api.py.
- **Evidence**: `app/core.py` lines 98-105

#### DATA-Q5: Temporal Metadata and Freshness
- **Severity**: Pass
- **Tier**: extended
- **Finding**: created_at and updated_at are UTC ISO 8601 (app/core.py now()). The list response carries as_of, and docs/data.md documents that the list can lag by about a second while other reads are strongly consistent.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### DATA-Q6: PII Redaction in Logs
- **Severity**: Pass
- **Tier**: core
- **Finding**: Logs carry only request_id, client, method, status and duration. Exceptions log only the type name ('no request content in the log or in the answer', app/core.py lines 131-136). test_write_is_audited_and_content_is_not_logged checks that neither request content nor the key appears in the logs. No PII is stored (docs/data.md).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### DATA-Q7: Data Quality Awareness
- **Severity**: Pass
- **Tier**: extended
- **Finding**: Every write is validated against a small schema of five fields, and there is no derived or imported data whose quality would need a metric. No concrete change identified.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

### 06 — Discoverability and Semantic Readiness

#### DISC-Q1: Schema Versioning and API Contracts
- **Severity**: Pass
- **Tier**: core
- **Finding**: Versioned contract: /v1 path prefix, with the rule 'Breaking changes get a new path prefix (/v2)' in openapi.yaml info. CI runs oasdiff breaking with --fail-on ERR on pull requests (.github/workflows/ci.yml).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### DISC-Q2: Semantically Meaningful Field Names
- **Severity**: Pass
- **Tier**: extended
- **Finding**: Field names are plain words in openapi.yaml and docs/data.md (id, item, quantity, status, version, created_at, updated_at, next_cursor, as_of).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### DISC-Q3: Data Catalog / Metadata Layer
- **Severity**: Pass
- **Tier**: extended
- **Finding**: docs/data.md is the data dictionary: the meaning and class of each field, consistency and residency.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

### 07 — Observability of Target Systems

#### OBS-Q1: Distributed Tracing and Structured Logging
- **Severity**: Pass
- **Tier**: core
- **Finding**: X-Ray tracing is on for the API (TracingEnabled) and the function (Tracing: Active) in template.yaml lines 50 and 61. A W3C traceparent trace id becomes the request_id (app/core.py lines 125-126) and is used in the JSON logs, the audit entries and the X-Request-Id response header.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### OBS-Q2: Alerting on Error Rates and Latency
- **Severity**: Pass
- **Tier**: core
- **Finding**: ErrorAlarm (5XXError average > 2%) and LatencyAlarm (p99 > 2000 ms) notify the AlarmTopic on-call SNS topic and also guard the canary deployment (template.yaml lines 64 and 77-102).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### OBS-Q3: Business Outcome Metrics
- **Severity**: INFO
- **Tier**: extended
- **Finding**: Only infrastructure metrics are watched: the ErrorAlarm and LatencyAlarm on AWS/ApiGateway (template.yaml lines 77-102). The request log in core.handle (app/core.py lines 135-136) records status and duration. No metric counts orders created by status, confirmations, cancellations or daily_order_limit refusals, and none measures how long orders wait in PENDING.
- **Gap**: When the approval backlog grows or an agent keeps reaching its daily limit, nothing signals it.
- **Recommendation**: Emit CloudWatch Embedded Metric Format entries from dispatch() through the log callback (app/lambda_handler.py log()): OrdersCreated by status, OrdersConfirmed, OrdersCancelled and DailyLimitReached by client. Add an alarm in template.yaml on the PENDING backlog.
- **Evidence**: `app/core.py` lines 123-137

### 08 — Engineering and Deployment Maturity

#### ENG-Q1: Infrastructure Governance for Agent-Facing Surface
- **Severity**: Pass
- **Tier**: core
- **Finding**: The API, function, role, KMS key, table and audit bucket are all defined in template.yaml. docs/operations.md: main accepts only reviewed pull requests. After a merge, CI prints the staging change set without applying it, and a nightly job checks drift on orders-production (.github/workflows/ci.yml jobs change-set and drift).
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### ENG-Q2: CI/CD with API Contract Testing
- **Severity**: Pass
- **Tier**: core
- **Finding**: CI runs the API tests against both stores (moto[dynamodb]), validates openapi.yaml and fails pull requests on breaking spec changes with oasdiff (.github/workflows/ci.yml). The missing check of the status value is reported under DATA-Q4.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### ENG-Q3: Rollback Capability
- **Severity**: Pass
- **Tier**: core
- **Finding**: AutoPublishAlias live with DeploymentPreference Canary10Percent5Minutes, rolled back automatically by ErrorAlarm and LatencyAlarm (template.yaml lines 62-64). docs/operations.md documents a manual rollback through aws lambda update-alias.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### ENG-Q4: API Test Coverage
- **Severity**: Pass
- **Tier**: extended
- **Finding**: tests/test_api.py has 12 tests, one per rule (idempotency, auth, suspension, approval, versioning, isolation, limits, validation, paging, audit, rate limit), and runs each against both the Memory and the DynamoDB (moto) store in CI. A local run passed all 24.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

#### ENG-Q5: Encryption at Rest for Agent-Accessible Data
- **Severity**: Pass
- **Tier**: extended
- **Finding**: Table uses SSE-KMS with the customer-managed DataKey, which has key rotation on (template.yaml lines 8-15 and 31). The audit bucket uses SSE-S3 (AES256). It holds only principal ids, request ids and order ids.
- **Gap**: N/A
- **Recommendation**: N/A
- **Evidence**: see the files cited in the finding

## Evidence Index

### Infrastructure as Code
| File | Questions Referenced |
|------|---------------------|
| template.yaml | API-Q3, API-Q6, API-Q7, AUTH-Q2, AUTH-Q6, STATE-Q5, HITL-Q3, OBS-Q1, OBS-Q2, OBS-Q3, ENG-Q1, ENG-Q3, ENG-Q5 |

### Source Code
| File | Questions Referenced |
|------|---------------------|
| app/core.py | API-Q1, API-Q3, API-Q4, API-Q5, API-Q7, API-Q8, AUTH-Q1, AUTH-Q3, AUTH-Q6, STATE-Q3, STATE-Q5, STATE-Q6, HITL-Q1, HITL-Q2, DATA-Q1, DATA-Q3, DATA-Q4, DATA-Q5, DATA-Q6, OBS-Q1, OBS-Q3 |
| app/store.py | API-Q4, AUTH-Q7, STATE-Q1, STATE-Q2, STATE-Q3, STATE-Q6, DATA-Q3 |
| app/auth.py | AUTH-Q1, AUTH-Q2, AUTH-Q5, AUTH-Q7, STATE-Q6 |
| app/lambda_handler.py | API-Q3, AUTH-Q6, STATE-Q4, OBS-Q3 |
| app/server.py | HITL-Q3 |
| tests/test_api.py | API-Q4, AUTH-Q3, AUTH-Q7, STATE-Q3, STATE-Q5, HITL-Q1, HITL-Q2, DATA-Q3, DATA-Q4, DATA-Q6, ENG-Q4 |

### API Specifications
| File | Questions Referenced |
|------|---------------------|
| openapi.yaml | API-Q1, API-Q2, API-Q3, API-Q8, DATA-Q4, DISC-Q1, DISC-Q2 |

### CI/CD Configurations
| File | Questions Referenced |
|------|---------------------|
| .github/workflows/ci.yml | API-Q2, AUTH-Q2, AUTH-Q5, DISC-Q1, ENG-Q1, ENG-Q2, ENG-Q4 |

### Configuration Files
| File | Questions Referenced |
|------|---------------------|
| README.md | AUTH-Q4, HITL-Q1 |
| AGENTS.md | API-Q2, API-Q3, HITL-Q2 |
| docs/data.md | DATA-Q1, DATA-Q2, DATA-Q5, DISC-Q3 |
| docs/operations.md | AUTH-Q5, AUTH-Q7, STATE-Q1, STATE-Q6, HITL-Q3, ENG-Q1, ENG-Q3 |
| docs/seed-orders.json | HITL-Q3 |
| docs/testing.md | ENG-Q4 |

Notable absences: no dependency manifest (requirements.txt or pyproject.toml), no Dockerfile (Lambda zip deployment through SAM), no AsyncAPI or event schema, no GatewayResponses in template.yaml.
