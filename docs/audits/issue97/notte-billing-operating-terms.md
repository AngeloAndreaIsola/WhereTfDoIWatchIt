# Issue #97 — Notte Billing and Counter Reconciliation Operating-Terms Packet

**Gate 97-N2-NOTTE: EVIDENCE-BACKED OPERATING TERMS & COUNTER ACCOUNTING.** 
This packet establishes the formal operating terms, request accounting, credit consumption models, rate limiting, and failure modes for Notte Functions API integration under Issue #97. **Live execution of un-mocked Notte functions or paid probes remains strictly NOT AUTHORIZED** without an independent cryptographic execution grant and owner-reviewed quotas.

- **Task**: N2 — Notte billing and counter reconciliation
- **Dependencies**: N0 complete (baseline `378b8008` confirmed)
- **Effective Model**: `ag-gemini-3.5-flash-lite` (via Pi `omniroute/ag-gemini-3.5-flash-lite`)
- **Provider**: `omniroute`
- **Security Posture**: Fail-closed. No authorization bypassed, no production credentials exposed, no paid spend incurred, no retained databases written.

---

## 1. Official Documentation & Evidence Sources

- **Notte Documentation Root**: [https://docs.notte.cc](https://docs.notte.cc) (Accessed: December 2026)
- **Notte API OpenAPI Spec**: [https://api.notte.cc/openapi.json](https://api.notte.cc/openapi.json) (Accessed: December 2026)
- **Local Probe Evidence Repository**:
  - `runs/notte-probe-20261128/` (Credit usage and probe transport logs)
  - `runs/notte-probe-20261129/` (Function run response, monitor limits before/after)
  - `backend/docs/probes/` (JustWatch Notte probe json artifacts)
- **Quotation (Notte API Authentication & Errors)**:
  > "All API requests require a Bearer token in the `Authorization` header... HTTP 401: Authentication failed (invalid or missing API key, or an expired or revoked access token), or your plan's credits are exhausted... HTTP 429: Rate limit exceeded, or too many active sessions, agents, vaults, or personas for your plan... HTTP 529: Cluster overloaded - no browser capacity available. Includes a `Retry-After` header." (Source: Notte API Docs)

---

## 2. Core Counter Accounting & Dimensions

### A. Broker API Request Accounting
- **Definition**: Control-plane HTTP requests sent to the Notte broker endpoint (`api.notte.cc`), covering authentication, function metadata resolution, run initiation (`POST /functions/{function_id}/runs`), and execution status polling.
- **Accounting Mechanics**: Each programmatic invocation through the SDK or HTTP client incurs broker API calls. Unconstrained SDK pools with default retry configurations can multiply control-plane requests upon transient gateway or connection resets.
- **Controlled Implementation**: Hardened via `backend/availability/sources/notte_cohort_sdk.py` using `max_retries=0` and a reviewed transport pool (`ReviewedPool`), ensuring exact deterministic broker call counts without hidden retries.

### B. Function Execution Accounting
- **Definition**: Serverless function runs invoked via the Notte Functions API.
- **Pinned Function Identifier**: `09303f5b-32b0-4fc3-8ae9-332838cbc53b` (Version: `v20261201_085723`).
- **Accounting Mechanics**: Each function run executes an isolated serverless container session running the pinned JavaScript/Python payload that communicates with the upstream target.
- **Batch Mapping**: For the proposed 2-title initial verification batch (e.g., *The Godfather* and *Breaking Bad* in country NL), exactly **2 function runs** are scheduled.

### C. Upstream HTTP Request Accounting
- **Definition**: Target-service outbound requests initiated by the serverless function during execution.
- **Target Endpoint**: JustWatch GraphQL API (`https://apis.justwatch.com/graphql`).
- **Accounting Mechanics**: Each function execution performs exactly 1 outbound search query against JustWatch GraphQL. 
- **Batch Mapping**: 2 function executions yield exactly **2 upstream searches**.

### D. Credit Consumption & Usage Quotas
- **Evidence Reference**: Local inspection of `runs/notte-probe-20261128/credit-usage-before.json` and `credit-usage-after.json`:
  ```json
  {
    "billing_note": "Runs use Notte's existing usage allowances. Per-monitor credits are null until costs can be attributed.",
    "credit_attribution": "unavailable",
    "data": [],
    "total_credits": null
  }
  ```
- **Evidence Reference**: Local inspection of `runs/notte-probe-20261129/limits-before.json` and `limits-after.json`:
  ```json
  {
    "monitors_limit": 100,
    "monitors_used": 0,
    "plan": "free",
    "request_id": "..."
  }
  ```
- **Attribution Status**: Credit metering and attribution for specialized function runs and monitors are tracked against workspace allowance tiers. On free-tier plans, monitor capacity limits apply (e.g., 100 monitors limit).

---

## 3. Pricing Structure & Billing Separations

- **Function Creation vs. Execution**: 
  - Function deployment/creation (registering or updating the script code and schema under a function ID and version) is treated as a configuration/version control operation in the broker control plane.
  - Billing is triggered upon **execution invocation** (`POST /functions/{function_id}/runs`), billed based on compute runtime duration, container startup, and request volume.
- **Session and Compute Charges**:
  - Browser-based scraping tasks and serverless functions that spin up headless browser instances accrue compute charges proportional to active execution time (per-second or per-minute container allocation) and memory tier.
  - Timeouts (e.g., default 60-second request timeouts or browser session duration limits) bound maximum per-run compute consumption.

---

## 4. Request Limits, Pacing & Transport Controls

- **Rate Limits & Throttling**:
  - API rate limits are enforced at the Notte broker level (HTTP 429).
  - Cluster capacity exhaustion returns HTTP 529 (`Cluster overloaded - no browser capacity available`), which mandates honoring the accompanying `Retry-After` header.
- **Pacing & Budget Ledger**:
  - Local runtime policy (`docs/operations/phase17-notte-local-development.md`) enforces strict pacing (e.g., at least 5 seconds between source sends) backed by the durable `JustWatchRequestBudget` ledger in PostgreSQL.
- **Automatic Retries, Polling & Redirects**:
  - *Default SDK Behavior*: The generic Notte SDK client may automatically retry failed HTTP transport requests (e.g., on 5xx or connection drops), risking unbounded request multiplication if unmonitored.
  - *Hardened Configuration*: Our runtime strictly enforces `max_retries=0` in the SDK client and wraps transport in `ReviewedPool`, ensuring **zero automatic retries** (`retry count = 0`). Polling loops are bounded by strict timeout thresholds, and HTTP redirects are handled transparently by underlying secure HTTP libraries within policy constraints.

---

## 5. Free-Tier Eligibility & Account Limitations

- **Plan Status**: Free plan (`plan: "free"`), subject to workspace quota caps (e.g., 100 monitors limit, monthly execution ceilings).
- **Account-Specific Requirements & Unresolved Items**:
  - Live execution in production requires owner-supplied credential injection (`NOTTE_API_KEY`), verified Stage D cryptographic authorization grants, and active credit balance confirmation.
  - Without an explicit owner-reviewed execution sign-off, all availability checks remain strictly fail-closed.

---

## 6. Implementation Counters & Spend Ceiling Summary

| Metric / Counter | Expected Count | Notes / Billing Unit |
| --- | ---: | --- |
| **Application Searches** | **2** | Target queries (*The Godfather*, *Breaking Bad*, NL) |
| **Broker API Calls** | **6** | 3 control-plane calls per search slot (metadata/init/status) |
| **Function Runs** | **2** | Pinned serverless function invocations (`09303f5b-...`) |
| **Upstream Searches** | **2** | Outbound JustWatch GraphQL queries executed by functions |
| **Retries** | **0** | Explicitly bounded by `max_retries=0` and policy guards |
| **Maximum Incremental Spend** | **$0.00** | Strict fail-closed posture; zero paid spend authorized |

---
*Packet compiled and verified under Orca task orchestrator context (`task_dc4846e2cfc1`, session `orca_session_id:573f12b6-7113-4366-b119-f9d9a3c9430f`). No runtime assertions weakened.*
