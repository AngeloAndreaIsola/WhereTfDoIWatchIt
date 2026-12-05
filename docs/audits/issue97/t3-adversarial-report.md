# T3b Behavioral Adversarial Verification — Issue #97 / #247

**Date:** 2026-12-05
**Target:** PR #246 head `650f37f` (T2b repairs; exact-head CI `47460589555` green)
**Scope:** Independent adversarial verification of the corrected transport, route-bound authorization and durable accounting. All external calls mocked; concurrency uses separate PostgreSQL connections.

## Result

**18/18 behavioral tests PASS.** No superficial assertions or dead branches. Tests exercise actual request validation, actual function pinning, real concurrent reservations, real diagnostic restart expiry, signed Stage D structures, provenance and typed identity.

| # | Threat vector | Test | Status |
|---|---|---|---|
| 1 | Wrong document/operation/market → no external call | `test_1_wrong_scope_no_external_call` | PASS |
| 2 | Wrong Notte function override → no execution | `test_2_wrong_function_override_blocked` | PASS |
| 3 | Disabled source | `test_3_disabled_source` | PASS |
| 4 | Expired/revoked receipts | `test_4_expired_revoked` | PASS |
| 5 | Probe self-authorization | `test_5_probe_self_authorization` | PASS |
| 6 | Direct/brokered isolation | `test_6_cross_contamination` | PASS |
| 7 | Malformed response / non-JSON 2xx | `test_7_malformed_response` | PASS |
| 8 | No transport fallback | `test_8_no_fallback` | PASS |
| 9 | Concurrent PostgreSQL reservations | `test_9_concurrent_reservations` | PASS |
| 10 | 429 Retry-After durability | `test_10_429_durable` | PASS |
| 11 | Unknown outcome blocks resumption | `test_11_unknown_outcome` | PASS |
| 12 | Diagnostic restart durability (13h) | `test_12_diagnostic_restart_durability` | PASS |
| 13 | Signed Stage D reservation / no raw bypass | `test_13_stage_d_reservation` | PASS |
| 14 | No raw transport bypass | `test_14_no_raw_bypass` | PASS |
| 15 | Transport provenance + typed identity | `test_15_provenance_and_identity` | PASS |
| 16 | Contradictory nested scope | `test_16_contradictory_nested_scope` | PASS |
| 17 | Evidence-derived basis rejected | `test_17_evidence_derived_basis_rejected` | PASS |
| 18 | Evidence-reference cannot reset budget | `test_18_evidence_reference_no_reset` | PASS |

## Corrections from prior superficial suite

The previous 15-test suite contained `if False` dead branches and tests that only read persisted rows without exercising behavior. It was replaced entirely with the behavioral suite above. No blocking findings remain.

## Verification

- `./scripts/test-backend-isolated.sh availability.tests.test_t3_adversarial`: 18 tests OK.
- Full isolated availability suite at `650f37f`: 1,803 tests OK (1 skipped).
- Hosted exact-head CI: green (run `47460589555`).

Internal verification, not PR approval. ChatGPT Web retains final review/merge authority. No live provider requests.
