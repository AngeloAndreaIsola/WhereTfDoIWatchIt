# T3 Adversarial Verification Report — Issue #97 / #247

**Date:** 2026-12-04
**Target:** PR #246 head `54b3031` (T1+T2 implementation)
**Scope:** Independent adversarial verification of the #247 transport abstraction, route-bound authorization and durable accounting. All external calls mocked; concurrency/accounting tests use disposable PostgreSQL.

## Result

**15/15 adversarial vectors verified (PASS).** No blocking authorization or accounting bypasses. One real hardening gap was found and fixed during verification (see below).

| # | Threat vector | Test | Status |
|---|---|---|---|
| 1 | Wrong route/destination/operation/market | `test_1_wrong_scope_fails_closed` | PASS |
| 2 | Wrong Notte function identity/version | `test_2_wrong_function_identity_version` | PASS |
| 3 | Disabled source | `test_3_disabled_source_fails` | PASS |
| 4 | Missing/expired/revoked authorization | `test_4_missing_expired_revoked` | PASS |
| 5 | Probe evidence self-authorization | `test_5_probe_self_authorization_rejected` | PASS |
| 6 | Direct/brokered cross-contamination | `test_6_direct_brokered_isolation` | PASS |
| 7 | Malformed SDK responses / non-JSON 2xx | `test_7_malformed_responses_fail_closed` | PASS |
| 8 | No automatic transport fallback | `test_8_no_transport_fallback` | PASS |
| 9 | Budget exhaustion / concurrent reservation | `test_9_budget_and_concurrency` | PASS |
| 10 | 429 Retry-After durability | `test_10_429_durability` | PASS |
| 11 | Unknown outcome blocks resumption | `test_11_unknown_outcome_blocks` | PASS |
| 12 | Reservation restart durability | `test_12_restart_durability` | PASS |
| 13 | Production open diagnostics rejected | `test_13_production_open_rejected` | PASS |
| 14 | Stage D boundaries / no double accounting | `test_14_stage_d_no_double_accounting` | PASS |
| 15 | Transport provenance / pinned function id | `test_15_provenance` | PASS |

## Finding and repair (during T3)

**HARDENING GAP (fixed):** `NotteFunctionTransport.execute()` called `NotteClient(...)` outside the `try/except`, so an SDK construction/configuration error (e.g. missing API key or failed import) propagated as a raw exception instead of failing closed as `SourceFetchStopped`. This could leak SDK internals and did not present a controlled stop. Repaired by wrapping client construction with fail-closed handling; verified by `test_7`.

## Verification evidence

- `./scripts/test-backend-isolated.sh availability.tests.test_t3_adversarial`: 15 tests OK.
- Full isolated availability suite on the implementation branch: 1,787 tests OK (1 skipped).

This is internal verification, not PR approval. ChatGPT Web retains final review/merge authority. No live provider/Notte/JustWatch requests were made.
