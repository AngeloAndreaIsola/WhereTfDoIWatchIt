# Consolidated Operational-Readiness Report — Issue #97/#103 (WTDW #97/#103 Operational Readiness Wave)

**Report date:** 2026-12-08

**Location:** `qs-ops-n3`

**Baseline revision:** `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1` (merged PR #249)

**Status:** Offline consolidation. **No live execution, no owner approval, no authorization.**

This is an offline consolidation of the N0–N6 work and the related Orca item 30 record. It is not new research and is not operational authorization. It performs no live Notte, JustWatch, provider, retained/production database, paid-spend, evidence-capture, authenticated playback/purchase, activation, deployment, merge, issue/PR closure, credential-disclosure, or scope-expansion action. Public read-only checks are allowed. No full backend suite was run unless a concrete defect or revision change justified it; that exception does not apply here. No evidence was captured and no production or retained database was written.

The report records original assignments, current actual routes, fallback history, quota/cost unknowns, artifact hashes, provider readiness, proposed windows, the exact two-title execution manifest, the unsigned authorization packet, independent review findings, remaining blockers, owner decisions, and a proposed next execution wave. It ends with `BLOCKED_PENDING_EXTERNAL_EVIDENCE`. That verdict is not authorization.

**Source access:** All accessible N0–N6 artifacts, Orca item 30 output, the quota-scout event log, and the specified worktree reports were read. The specified `n0-reconciliation-report.md` was not present; N0 report/source gaps are recorded explicitly rather than invented.

---

## 1. Worker completion matrix

| Worker | Task/dispatch(s) | Status | Effective model / provider / reasoning | Requested model / provider / reasoning | Artifacts | Verification | Blockers |
|---|---|---|---|---|---|---|---|
| Orchestrator (Quota Scout) | Item 30 v38; consolidated dispatch `ctx_ca884a4d7304` | In progress / needs owner dispatch | `HY4 Flash` (Low) via OpenCode Zen; event log records `opencode/hy4-flash-free` / `opencode-zen` / Low | HY4 Flash/Low; fallbacks DeepSeek V4.1 Flash/Low; Gemini 3.5 Flash Lite/Low | Item 30 record; quota-scout event log `events-operational-20261207.jsonl`; consolidated handoff `memory/consolidated-handoff-20261207.md`; this report | Source reconciliation; item 30 state; hash and artifact checks; no live calls | External evidence; owner dispatch/approval; no live execution |
| N0 — Repository/environment reconciliation | `task_adfce818ac80` / `ctx_415d95da3585` | Completed | `opencode/hy4-flash-free` / `opencode-zen` / model-default (OpenCode effort unsupported; requested Low); route `direct-opencode-free` | HY4 Flash/Low; fallbacks DeepSeek V4.1 Flash/Low; Gemini 3.5 Flash Lite/Low | No N0 report, terminal migration report, or DB-identity artifact found; migration `0022_issue97_notte_cohort.py` present and hashed `1f580009c6df1087f81b3f4b7974351f157b8f529e8f49d53893f53676a25cfc`; disposable DB `n0_reconcile_1796641398`; quota-scout event log | Baseline `378b8008` on origin/master and worktree; artifacts `f929c4b96ddc5e1da48377c6d7f323585ff4fc0c`, `fccd1fd98ee06d4b0c28a55cd5a63a092cb70a5f`, `70ab9c47967221066f215a92ad752c48ac5fa352`, `8fb5a82fe5bafc774120231c99f2b915f4a04470` clean; proposal digest `e6db5f5999eeeaa77e57a6e5b65d1612b133ce36a034d66658deb1ee29f14e72`; canary SHA-256SUMS OK; migration 0022 applied only on fresh disposable DB; retained tracker DB has zero 0022/experiment/attempt rows and no Notte tables; production backend crash-looping but untouched; no grant/activation/paid spend; no retained/production DB writes | N0 report/source gaps; local Notte billing/pacing unverified; external handoff path only; retained DB lacks migration 0022 |
| N1 — Notte account readiness | Stopped dispatches `ctx_3633d1aa8d26`, `ctx_a9ba391abd0e`, `ctx_43b6e45dc6e0`; completed directly by Quota Scout `task_35fef1d98899` via Codex chat | Three stopped dispatches; completed directly. No final restart. | Codex chat; canonical route UNKNOWN; reasoning effort not recorded/UNKNOWN in Orca metadata | HY4 Flash/Medium; fallbacks DeepSeek V4.1 Flash/Medium; Gemini 3.5 Flash Lite/Medium | Actual final report `notte-account-readiness-20261207.md` (`qs-ops-n1/docs/audits/issue97/`), SHA-256 `8d5844f1d0891c8b66c61b74111469642b61ea729b7dddfa7a3d7c0b8c48de6a`; original stopped dispatch reports are not the final report; no N1 swarm artifact substituted | Local read-only inspection: `notte`, `notte-sdk`, `notte-core` all `1.10.20`; no `NOTTE` env; no `.env.example` Notte variable; `~/.notte/cli` only `update_check.json`; no auth/config; credential names only, no values; no live Notte calls; auth/tier/quota/billing/remote function UNKNOWN | No usable local auth/config; remote function/version/origin/published/behavior state UNKNOWN; no credentials/quota; no live probe |
| N2 — Notte billing and counter reconciliation | `ctx_baaa3fb8b320` | Completed | `omniroute/ag-gemini-3.5-flash-lite` / `omniroute` or reported `ag-gemini-3.5-flash-lite` / high | Gemini 3.5 Flash Lite/High; fallbacks HY4 Flash/High; Claude Sonnet 4.6/Medium | `notte-billing-operating-terms.md` (`qs-ops-n2/docs/audits/issue97/`), SHA-256 `a73e23f0ecf38dec698b26670c903daf42506bad7b44356e81f316a837cfb906`; historical probes `runs/notte-probe-20261128/`, `runs/notte-probe-20261129/` | Historical/evidence-backed operating terms; probes 2026-11-28 and 2026-11-29; `monitors_limit=100`, `monitors_used=0`, free plan, no timestamps; expected counters 2/6/2/2 with 0 retries and 0 extra; max incremental paid spend proposed `0`; no current runtime receipt | Historical evidence is separate and not current; no current quota/billing/zero-cost proof; remote function/version/origin/published/behavior unverified; billing/account-specific quota UNKNOWN; N2 is not live authorization |
| N3 — Independent first-party provider verification | `ctx_7c05253db21b` | Completed | `omniroute/ag-claude-sonnet-4-6-medium` / `antigravity-via-pi` or `omniroute` / medium | Claude Sonnet 4.6/Medium; fallbacks GPT-6.2 Sol/Medium; GPT-6.2 Astra/Medium | `stage-e-nl-provider-verification-runbooks.md`, SHA-256 `5f124ae3a9571380ddb13bdd0a0482ba0c5de1efe627bc286f82af0a6820d8b7`; frozen `stage-e-nl-evidence-packet.md`, SHA-256 `e77fc0e17f911d0a2523a7bf7e3547b3f3658ca24bd6d5533ab314469041b3c3`; frozen proposal `2ea023280fa931cfede589a0cdfc47b909d59eb90e22e949e53019c30e14ffd8` / embedded `proposal_sha256` `e6db5f5999eeeaa77e57a6e5b65d1612b133ce36a034d66658deb1ee29f14e72`; matrix `ac1d37ecf5713e76ef7a146b2f9847e2312050890e769d2fa570ab3e46a4891d`; cohort `abcbb06161a5afc5896b507d4f1b1bf1c4fb9831d72973ed2be47487eb17d40b`; identities `ae78a757272aecbb9824d9ef3cea4d8f125bd5e150cc6abafcc96e50e2737925`; Batch A plan `7b3f4f4aa59894944386dd87c86bbb882c45ea27badec0b515143985461ddd7d`; authorization request `10640ce4abbc5e8bd5714510d4924b58cac45cdae21f22d73cf2464bc5c0d045` | 33 provider gates N1–N11/P1–P11/R1–R11 all `BLOCKED_PENDING_OWNER_SIGN_OFF`; 0 released; 0/15 frozen rows eligible (7 `outside_window`, 2 `unassigned_control`, 6 `no_historical_index_pair`); 7 comparison pairs / 2 controls / 6 no-index-pair rows; accuracy `UNDEFINED`; 0 confirmed negatives; 15 rows `pending_authorization`; Activation B `UNKNOWN`; no live capture; no inference from JustWatch | All 33 provider gates blocked; no remote function/version/published/behavior verification; no live probe; no authenticated playback/purchase; no capture; provider terms/capture restrictions unresolved; source permissions NL Netflix/Prime/Rakuten not substantiated |
| N4 — Fresh evidence windows and manifests | `ctx_d7f356cd56b8` | Completed; worker_done. Proposed only; no execution. | Runtime-reported `nousfree/upstage/solar-mini4:free` / `omniroute` / `off`; Orca app `1.4.294`; agent session `8d1e9833-594f-4a77-a4ae-2b10493ccae7`; runtime-reported only, not independent attestation | HY4 Flash/Medium; fallbacks DeepSeek V4.1 Flash/Medium; Claude Sonnet 4.6/Medium | `n4-fresh-capture-manifest-20261208.json`, SHA-256 `251338e142208cc7d65f8fe7ca8fa60b475331bd09ed268cb8f8c9430ce25bc9`; `n4-fresh-capture-runbook-20261208.md`, SHA-256 `f77da6a8a40566aa58f90406864a31efd5dad5173885fa7eaf7affb65747cf12`; frozen cohort/panel/schedule; N4-BATCH-A-INITIAL C02/C05; rows E01–E05/E08 and E06/E07/E09 | Proposed-only; `execution_authorized=false`; `live_collection_authorized=false`; `live_capture_authorized=false`; `evidence_collected=false`; `zero_live_requests_during_preparation=true`; `production_writes=0`; `database_writes=0`; N4 `overall.execution_ready=false`; X1–X9 and B1–B10 recorded; frozen cohort 15 / panel 15 / 8 scopes / 7 slots / 13 remaining entries; initial batch 9 rows / 7 pairs / 2 controls / 3 first-party GET ceilings / 2 JustWatch ceilings; no live requests | X1–X9 (including X9 runtime authorization), U1–U12, remote function/current JustWatch receipt, T0/clock/allowlist, roles/custody, source terms, N4 Batch B is separate and not included in N5; no execution authorization; no evidence |
| N5 — Operational authorization packet | `ctx_54f6239c50cd` | Completed as an unsigned packet; F1/F3–F9 corrections applied to N5; N6 re-review returned `BLOCKED_PENDING_EXTERNAL_EVIDENCE`. No execution. | Pi current selection with no explicit model/effort; effective provider/model/reasoning UNKNOWN (not verifiable from Orca in this packet; no claim) | GPT-6.2 Sol/High; fallbacks Claude Sonnet 4.6/High; GPT-6.2 Astra/Medium | `n5-operational-authorization-packet-20261208.md`, SHA-256 `e43246c6c6dea31699f04da2438cb8e68477b036e4d331dc3d18fe4f4e684110`; N6 original review `2f843f6141b38c8710c3fccba08a6c552d457a5a28063b906d2fa0d8995c8f6b`; N6 re-review `5f7ce36895e1874e6d3a3a95011b988ac12874f606442faf5e73ceab2ffad2b4`; corrected packet has F1/F3–F9 applied and F2 rejected/resolved | Exact reviewed revision; exactly Inception then Dune; full ordered request digests and proposal digest; zero paid spend; `execution_authorized=false`; `live_activation_authorized=false`; `paid_spend_authorized=false`; `maximum_incremental_paid_spend=0`; `initial_batch_size=2`; `scope_expansion=false`; retained/production untouched; no live execution; required sections and formatting; offline packet completeness `COMPLETE_FOR_PROPOSAL`, not operational readiness; no N5 edits by N6 re-review | Unsigned; no signature/HMAC/key/timestamp/owner approval; no packet expiry or T0; no issuance/renewal; external evidence/owner gates; no runtime authorization; no remote function/quota/first-party evidence; no live execution |
| N6 original independent review | `ctx_7b66937356ca` (later `ctx_fec5fd8b0aeb` for the F2 re-review) | Completed. Verdict `CHANGES_REQUIRED`. F1–F9 findings; F2 rejected/resolved. | Pi runtime-reported `provider=omniroute`, `model=nousfree/upstage/solar-mini4:free`, `reasoning=off` (N6 §13; runtime-reported, not independently attested); independent effective verification UNKNOWN | GPT-6.2 Astra/High; fallbacks GPT-6.2 Sol/High; Claude Sonnet 4.6/High | `n6-operational-readiness-review-20261208.md` (`qs-ops-n2/docs/audits/issue97/`), SHA-256 `2f843f6141b38c8710c3fccba08a6c552d457a5a28063b906d2fa0d8995c8f6b`; N5 hash before correction recorded as `1f5bf018934a62c969ec19ca69ec4a384bcc9aa9bd21079b40f07d77ba4c7d89`; no N5 edit by N6 | Exact revision; N4 baseline; N4 15 cohort/15 panel/8 scopes/7 slots/13 remaining; N4 initial rows/ceilings; frozen hashes; N5 source-register hashes match; F1–F9 findings; 8 verified findings; F2 rejected after actual `batch_policy()` runtime check; no live execution; no full backend suite; no N5 edits | External evidence/owner gates; N6 verdict is `CHANGES_REQUIRED`, not authorization; no internal packet defects remain only after the later re-review and corrections |
| N6 re-review | `ctx_451843544c9e`; `ctx_fec5fd8b0aeb` | Completed. Verdict `BLOCKED_PENDING_EXTERNAL_EVIDENCE`. F1/F3–F9 corrected/resolved; F2 rejected/resolved. No internal packet defects remain. | Pi current selection with no explicit model/effort; N6 §13 runtime-reported `omniroute` / `nousfree/upstage/solar-mini4:free` / `off`; independent effective verification UNKNOWN | GPT-6.2 Astra/High; fallbacks GPT-6.2 Sol/High; Claude Sonnet 4.6/High | `n6-operational-readiness-rereview-20261208.md` (`qs-ops-n2/docs/audits/issue97/`), SHA-256 `5f7ce36895e1874e6d3a3a95011b988ac12874f606442faf5e73ceab2ffad2b4`; only this rereport created; N5 and original N6 not edited | Re-review after N5 F1/F3–F9 corrections; F1/F3–F9 corrected/resolved; F2 rejected/resolved; runtime `batch_policy()` PASSED with ordered scope IDs `movie-27205-nl` then `movie-438631-nl` and request digests `ee850ff3...`/`5084750f...`; search `997e0b1f...`, season `1a25d9a6...`, proposal digest and INPUTS file hashes match; N5's own `BLOCKED_PENDING_EXTERNAL_EVIDENCE` is the correct verdict category; no live execution; no full backend suite; no P1–P20 run; no authorization | External evidence/owner gates; N6 verdict is not authorization; no remaining internal packet defects |

### Matrix notes

- **N1:** three stopped dispatches plus direct completion. N1's original dispatch reports are superseded by the actual final report `notte-account-readiness-20261207.md`; no N1 swarm artifact was substituted.
- **N4:** artifacts are the manifest and runbook listed above; N4 proposed windows/manifests are proposals only and were not executed.
- **N5:** the packet is unsigned and was corrected for F1/F3–F9 after N6's original review; N6's re-review verified the corrected packet without editing it.
- **N6:** F1/F3–F9 were corrected; F2 was rejected, not left outstanding. The N6 verdict is `BLOCKED_PENDING_EXTERNAL_EVIDENCE`, which is not authorization.
- **N0:** production backend is crash-looping but was not touched; retained/production DB was not touched; migration 0022 was applied only on the fresh disposable `n0_reconcile_1796641398`; no N0 report/terminal migration/DB identity artifact was found (source gap).
- **N2:** historical evidence is separate and not current; it is not current Inception/Dune evidence.
- **N3:** 33 provider gates; no live capture.
- **N4–N6:** no fallback model was used unless verified; none was used. No silent model substitutions occurred.
- **No live** Notte, JustWatch, provider, retained/production DB, paid spend, evidence capture, authenticated playback/purchase, activation, deployment, merge, issue/PR closure, credential disclosure, or scope expansion occurred in any N0–N6 artifact.

---

## 2. Requested versus effective model and reasoning assignments

### Original policy table

| Worker | Original requested model / reasoning | Fallbacks (in order) |
|---|---|---|
| Orchestrator | HY4 Flash / Low | DeepSeek V4.1 Flash / Low; Gemini 3.5 Flash Lite / Low |
| N0 | HY4 Flash / Low | DeepSeek V4.1 Flash / Low; Gemini 3.5 Flash Lite / Low |
| N1 | HY4 Flash / Medium | DeepSeek V4.1 Flash / Medium; Gemini 3.5 Flash Lite / Medium |
| N2 | Gemini 3.5 Flash Lite / High | HY4 Flash / High; Claude Sonnet 4.6 / Medium |
| N3 | Claude Sonnet 4.6 / Medium | GPT-6.2 Sol / Medium; GPT-6.2 Astra / Medium |
| N4 | HY4 Flash / Medium | DeepSeek V4.1 Flash / Medium; Claude Sonnet 4.6 / Medium |
| N5 | GPT-6.2 Sol / High | Claude Sonnet 4.6 / High; GPT-6.2 Astra / Medium |
| N6 | GPT-6.2 Astra / High | GPT-6.2 Sol / High; Claude Sonnet 4.6 / High |

### Owner routing note

Pi is used for everything else; OpenCode is used for `oz-`; Codex is used for OpenAI; OpenCode only for `oz-`/free IDs; DeepSeek is used only free in OpenCode if used; there are no `oz-free` or `ag-*` pinned substitutes; OmniRoute family pools are preferred. N4/N5/N6 current selection is Pi with no explicit model/effort. N4's runtime route `omniroute/nousfree/upstage/solar-mini4:free` conflicts with the requested HY4 Flash/Medium assignment and is recorded as a runtime-reported conflict. There were no silent model substitutions.

### Original assignment versus actual/recorded route

| Worker | Original assignment | Effective/recorded route | Provider | Reasoning | Record/status note |
|---|---|---|---|---|---|
| Orchestrator | HY4 Flash / Low | `opencode/hy4-flash-free` | `opencode-zen` | Low (event log) | Effective inventory record; fallbacks as policy |
| N0 | HY4 Flash / Low | `opencode/hy4-flash-free` | `opencode-zen` | model-default (OpenCode effort unsupported; requested Low) | `direct-opencode-free`; effective route recorded |
| N1 | HY4 Flash / Medium | Attempted `omniroute/nousfree/tencent/hy4-flash:free` failed; final direct Quota Scout completion | Codex chat / local inspection | unknown in Orca metadata; canonical route UNKNOWN | HY4 free attempt HTTP 404 twice/free period ended; DeepSeek free dispatch waited; OpenCode effort unsupported; no canonical model ID/reasoning. Final effective: Codex chat, canonical route UNKNOWN |
| N2 | Gemini 3.5 Flash Lite / High | `omniroute/ag-gemini-3.5-flash-lite` | `omniroute` or reported `ag-gemini-3.5-flash-lite` | high | Model-ID notation discrepancy: full route versus reported short ID; provider `omniroute`; reasoning normalized to High |
| N3 | Claude Sonnet 4.6 / Medium | `omniroute/ag-claude-sonnet-4-6-medium` | `antigravity-via-pi` or `omniroute` | medium | Model/provider notation may be recorded in either form; reasoning Medium |
| N4 | HY4 Flash / Medium | Runtime-reported `nousfree/upstage/solar-mini4:free` | `omniroute` | `off` | Pi current selection with no explicit model/effort; runtime-reported, not independent attestation; runtime conflict with requested HY4/Medium noted |
| N5 | GPT-6.2 Sol / High | UNKNOWN | UNKNOWN | UNKNOWN | Pi current selection with no explicit model/effort; N5 §19 records actual Pi provider/model/reasoning as UNKNOWN; no claim |
| N6 | GPT-6.2 Astra / High | N6 §13 runtime-reported `nousfree/upstage/solar-mini4:free` | `omniroute` | `off` | Runtime-reported only, not independently attested; independent effective verification UNKNOWN; original assignment remains Astra/High |

**Reasoning normalization/mismatches:** N0 requested Low but OpenCode exposes no effort, so reasoning is recorded as model-default. N1 requested Medium, but the HY4 free route failed and the final direct completion has no Orca reasoning metadata; canonical route is UNKNOWN. N2 requested High and recorded High, with a short-ID/full-route notation discrepancy only. N3 requested Medium and recorded Medium. N4 requested Medium, but runtime reported `off`; this is a recorded mismatch, not a silent substitution. N5 requested High, but its actual route is UNKNOWN. N6 requested High, with runtime-reported `off` and independent verification UNKNOWN. No unknown was invented.

**Independent attestation:** No worker's effective model is claimed as independently provider-attested. N4/N6 values are runtime-reported; N5 is UNKNOWN; N0/N1/N2/N3 are recorded routes with notation or dispatch discrepancies noted. No independent provider attestation is claimed.

---

## 3. Connection and model fallback history

- **N0:** Inventory inspected 79 connections with no numeric quota totals; an expired cursor was excluded; origin/master and worktree baseline `378b8008` confirmed; local master was stale at `16ee85a`. N0 used the isolated worktree and direct OpenCode Free route; no fallback model was used. Migration 0022 was applied only on fresh disposable `n0_reconcile_1796641398`; production backend was crash-looping but untouched; retained/production DB was not written. No live calls or paid spend.
- **N1:** The HY4 Flash/Medium dispatch used a Pi attempt with `omniroute/nousfree/tencent/hy4-flash:free` at Medium. It failed twice with HTTP 404; the response reported that the free period had ended; paid credentials were excluded. The owner stopped the dispatch before replacement. A separate free DeepSeek dispatch remained waiting. OpenCode effort was unsupported. The final report was completed directly by the Quota Scout via Codex chat; no canonical model ID or reasoning effort is recorded. There was no final restart. Earlier Pi, OpenCode, and direct attempts were retained; there was no ambiguous re-dispatch; session reconciliation was performed. The three stopped dispatches plus direct completion are the actual N1 history.
- **N2:** No fallback model was used. The requested Gemini 3.5 Flash Lite/High route was effective/recorded as `omniroute/ag-gemini-3.5-flash-lite` / High, with a short-ID/full-route notation discrepancy. The packet is historical/separate and not current.
- **N3:** No fallback model was used. The requested Claude Sonnet 4.6/Medium route was effective/recorded as `omniroute/ag-claude-sonnet-4-6-medium` / Medium, with provider notation `antigravity-via-pi` or `omniroute`.
- **N4:** The first N4 attempt hit a `consumer_fenced` state; it was verified that no dispatch occurred, then a new run was created. N4 produced no progress escalations while the worker remained live; it eventually reached worker_done. No progress model fallback was used and no fallback model was used in N4. N4's runtime-reported route is `omniroute/nousfree/upstage/solar-mini4:free` / `off`, not the requested HY4 Flash/Medium; the conflict is noted, not silently corrected.
- **N5:** The N5 worker showed no progress. An independently verified scratch output was checked; the stalled worker was not restarted. No fallback model was used in N5. The packet was completed, then corrected for F1/F3–F9 after N6's original review; N6's re-review verified the corrected packet without editing it.
- **N6:** The N6 original review and the later re-review are the final N6 outputs. An earlier salvage output was overwritten by the N6 worker_done and is not used. N6 follow-ups reopened the same dispatch with new dispatch IDs `ctx_451843544c9e` and `ctx_fec5fd8b0aeb`; no new model was used. N6's original review produced `CHANGES_REQUIRED` with F1–F9; F2 was investigated and rejected after an actual `batch_policy()` runtime check; F1/F3–F9 were corrected and the re-review returned `BLOCKED_PENDING_EXTERNAL_EVIDENCE`.
- **No fallback model was used in N4–N6 unless verified; none was used.** N0/N1/N2/N3 fallback history is limited to the attempts recorded above. No fallback model is claimed for any of N4–N6.
- **Infrastructure/connection history:** A failed Docker compose invocation was corrected; no database was used. Package downloads occurred in a disposable test container; they do not imply model/provider quota. A host connection failure `ModuleNotFoundError: Django` was corrected by disposable Docker. The `consumer_fenced` event was verified as no dispatch before a new N4 run. No live calls or paid spend occurred.
- **Model capacity:** `BLOCKED_MODEL_CAPACITY` is not claimed unless verified. The current verdict is external evidence/owner approval, not a model-capacity block.

---

## 4. Known quota and cost consumption; unknowns

| Scope | Known/observed | Status/unknown |
|---|---|---|
| N0 inventory | 79 connections inspected; no numeric quota totals; excluded expired cursor; origin/master `378b8008` confirmed; local master stale at `16ee85a` | No numeric quota totals; current provider inventory freshness unknown |
| N1 | No credentials/quota data; auth/tier/quota/billing/remote function UNKNOWN | UNKNOWN/BLOCKED |
| N2 | Historical `monitors_limit=100`, `monitors_used=0`, plan `free`, no timestamps; free plan is not a numeric budget; not current; unrelated to Inception/Dune | Historical only; current quota/billing UNKNOWN/BLOCKED |
| N3 | No live calls; no quota data | UNKNOWN/BLOCKED |
| N4 | No live calls; current JustWatch runtime receipt/quota/endpoint/operation/ledger binding UNKNOWN (U5); proposal ceilings only | UNKNOWN/BLOCKED |
| N5 | No live calls; current quota evidence UNKNOWN | UNKNOWN/BLOCKED |
| N6 | No live calls; no quota data | UNKNOWN/BLOCKED |
| No paid spend | No paid spend authorized or reported as occurring in N0–N6 according to reports; no live calls; maximum incremental paid spend proposed `0` | Actual external ledger/cost UNKNOWN; known `0` means no authorized paid call, not verified zero-charge |
| Proposed two-title batch | Separate budgets for request/function/upstream/credit/session/compute/creation-execution; expected 2/6/2/2 with 0 retries/extra; 0/0/0 for denied budgets; 0 creation/execution | Expected, not verified billing; not verified |
| Preparation cost | No paid spend reported; provider-side consumption unmeasured | UNKNOWN |

Quota, spend, billing, and cost are distinct fields. Quota limits are not budgets; a free plan is not a numeric budget; historical monitor counts are not current budgets; a `0` paid-spend field means no authorized paid call, not a verified zero-charge. N6 disposable Docker package downloads do not imply model/provider quota. Current provider inventory freshness is unknown. Actual external ledger/cost is unknown. No paid spend is claimed.

---

## 5. Exact repository and artifact revisions

### Git/commit revisions

| Item | Revision |
|---|---|
| Full baseline / merged head | `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1` |
| Merge PR | PR #249, `AngeloAndreaIsola/audit/97-103-acceptance-20261205` |
| Reviewed PR head | `8fb5a82fe5bafc774120231c99f2b915f4a04470` |
| Implementation | `70ab9c47967221066f215a92ad752c48ac5fa352` |
| Merged head | `378b8008` |
| Consolidated handoff | `memory/consolidated-handoff-20261207.md` |
| Stage E base | `a30b668` |
| Stage E branch | `AngeloAndreaIsola/qs-evidence-97-panel` |
| Frozen Stage E packet commit | `f929c4b96ddc5e1da48377c6d7f323585ff4fc0c` |
| Other artifacts | `fccd1fd98ee06d4b0c28a55cd5a63a092cb70a5f`, `70ab9c4`, `8fb5a82` |
| N0 migration | `0022_issue97_notte_cohort.py`, hash `1f580009c6df1087f81b3f4b7974351f157b8f529e8f49d53893f53676a25cfc` |

### Frozen proposal hashes and ordered identities

| Item | Value |
|---|---|
| Frozen cohort source | `docs/audits/stage2b/nl_pilot_cohort_20261122_v2.csv`, SHA-256 `abcbb06161a5afc5896b507d4f1b1bf1c4fb9831d72973ed2be47487eb17d40b` |
| Frozen candidate matrix | `docs/audits/issue97/stage-e-candidate-matrix.csv`, SHA-256 `ac1d37ecf5713e76ef7a146b2f9847e2312050890e769d2fa570ab3e46a4891d` |
| Cohort identities | `ae78a757272aecbb9824d9ef3cea4d8f125bd5e150cc6abafcc96e50e2737925` |
| Batch A plan | `7b3f4f4aa59894944386dd87c86bbb882c45ea27badec0b515143985461ddd7d` |
| Authorization request | `10640ce4abbc5e8bd5714510d4924b58cac45cdae21f22d73cf2464bc5c0d045` |
| Physical proposal-file SHA-256 | `2ea023280fa931cfede589a0cdfc47b909d59eb90e22e949e53019c30e14ffd8` |
| Embedded `proposal_sha256` | `e6db5f5999eeeaa77e57a6e5b65d1612b133ce36a034d66658deb1ee29f14e72` (full, not truncated; equal to `manifest_digest` of the proposal with only the `proposal_sha256` key removed; not the physical-file SHA-256) |
| Search document SHA-256 | `997e0b1f6ce3bafba0fd722cf62936762a2dfd5d0c2ad3305ad9a382da373f51` |
| Season document SHA-256 | `1a25d9a644109f471a6a8e3e5c48130339478d9d9967768a7808b6df2b63f859` |
| Inception request digest | `ee850ff3a768d81bd83f7a88cccfd09328223e80149fb43a2a76630c0b8845be` |
| Dune request digest | `5084750f4a1423099805b2d99f866dc3578c13a401de1801ebd21f76a211ff81` |

### Artifact hashes (computed from accessible files)

| Artifact | SHA-256 |
|---|---|
| N1 `notte-account-readiness-20261207.md` | `8d5844f1d0891c8b66c61b74111469642b61ea729b7dddfa7a3d7c0b8c48de6a` |
| N2 `notte-billing-operating-terms.md` | `a73e23f0ecf38dec698b26670c903daf42506bad7b44356e81f316a837cfb906` |
| N3 frozen `stage-e-nl-evidence-packet.md` | `e77fc0e17f911d0a2523a7bf7e3547b3f3658ca24bd6d5533ab314469041b3c3` |
| N3 `stage-e-nl-provider-verification-runbooks.md` | `5f124ae3a9571380ddb13bdd0a0482ba0c5de1efe627bc286f82af0a6820d8b7` |
| N4 `n4-fresh-capture-manifest-20261208.json` | `251338e142208cc7d65f8fe7ca8fa60b475331bd09ed268cb8f8c9430ce25bc9` |
| N4 `n4-fresh-capture-runbook-20261208.md` | `f77da6a8a40566aa58f90406864a31efd5dad5173885fa7eaf7affb65747cf12` |
| N5 `n5-operational-authorization-packet-20261208.md` | `e43246c6c6dea31699f04da2438cb8e68477b036e4d331dc3d18fe4f4e684110` |
| N6 original review | `2f843f6141b38c8710c3fccba08a6c552d457a5a28063b906d2fa0d8995c8f6b` |
| N6 re-review | `5f7ce36895e1874e6d3a3a95011b988ac12874f606442faf5e73ceab2ffad2b4` |

N6's original review recorded the pre-correction N5 hash as `1f5bf018934a62c969ec19ca69ec4a384bcc9aa9bd21079b40f07d77ba4c7d89`. The F1/F3–F9 corrections changed N5 to the current `e43246c6...`; N6's re-review did not edit N5. The current N5 hash was recomputed for this report. No other hashes are invented. N0 has no report/DB-identity artifact; its only available file evidence is the migration and the item/event record. Any value that could not be read is marked UNKNOWN; all required hashes above were readable.

Repository state: N0/N1/N2/N3 HEAD is at `378b8008`; N2 has the pre-existing staged N2 document and N6 reports; N3 has untracked N4/N5/stage-E proposal files. This report is the only new file. No commits were made. Repo files were not modified except by adding this consolidated report. Unknowns are explicit: no N0 report/DB identity; no independent provider attestation; no N6 §9 independently attested effective route; no live runtime receipt for N5/N6; no N0 source artifact. N6's original review recorded N5 hash before correction; the current hash is after F1/F3–F9.

---

## 6. Notte account readiness

| Area | Finding | Status |
|---|---|---|
| Installed packages | `notte`, `notte-sdk`, and `notte-core` are all `1.10.20` in the host Python 3.15 site-packages (N1 observed 2026-12-07 19:08 UTC; N5 re-verified local metadata) | Current local installation |
| Environment/configuration | No `NOTTE`-named environment variables were present in the inspection shell. `worktree/.env.example` has no Notte credential variable. `~/.notte/cli` contains only `update_check.json`; no auth/config file was found in the inspected Notte CLI directory. No usable local credential reference was found. | No usable auth/config; account authentication **UNKNOWN**. No values were read. |
| Credential custody | The only file under `~/.notte/cli` was `update_check.json` (`0600`). `~/.notte/.cache` contained telemetry metadata filenames only; their contents were not read. Local credential custody is unknown; no secret was disclosed. | UNKNOWN; no secret |
| Account tier/quota/billing | No account tier, quota usage, billing history, or remote function state was available. | UNKNOWN/BLOCKED |
| API origin / endpoint | Proposal/API origin `https://api.notte.cc`; JustWatch endpoint `https://apis.justwatch.com/graphql`. | Proposed/proposed endpoint; no live call |
| Pinned SDK/function | Pinned SDK `1.10.20`; function ID `09303f5b-32b0-4fc3-8ae9-332838cbc53b`; pinned remote version `v20261201_085723`. N1 observed older function `fe1b97b6-4d60-4371-ab9c-5a52f4f2d973`, version `v20261124_150434`, status active, published false, observed 2026-11-24 15:04 UTC. The older unpublished observation conflicts with the pinned current version; remote state is **UNKNOWN**. | Pinned vs N1 older/unpublished conflict unresolved; no remote verification |
| N4 gate | N4 X9 is `BLOCKED_RUNTIME_AUTHORIZATION`; no current runtime receipt/authorization. | BLOCKED |
| Verification | No remote function/version/published/behavior verification; no live probe; no authenticated access; no capture. | Not performed |
| Secrets | No credential values, tokens, keys, or secrets were disclosed. Local credential custody is unknown. | UNKNOWN; no secret |

N1's older-version attribution was corrected in the N6 review (F7): N1 observed the older unpublished function/version, not the pinned current one. The consolidated report records both and does not treat the older observation as current. The pinned SDK wrapper enforces `max_retries=0`, fixes the client origin to `https://api.notte.cc`, and rejects any broker exchange that is not the reviewed three-call sequence. `check_runtime()` requires installed `notte-sdk`/`notte-core` versions equal to `NOTTE_SDK_VERSION`, a non-blank `NOTTE_API_KEY`, and rejects `NOTTE_API_URL` different from `https://api.notte.cc`, `NOTTE_DB_PREVIEW_BRANCH`, or `NOTTE_AUTH_CAPABILITY`.

---

## 7. Verified operating terms and unresolved billing evidence

N2 is an evidence-backed proposed operating-terms packet based on historical probes and code review. It is **not** current live authorization and does not establish current account quota or zero cost. Its historical probes are separate and use different functions/titles: 2026-11-28 credit/transport probes and 2026-11-29 function run `The Matrix` plus Batch Mapping `The Godfather`/`Breaking Bad`; they are not current Inception/Dune.

### Sources and quotation

- `https://docs.notte.cc` (accessed December 2026)
- `https://api.notte.cc/openapi.json` (accessed December 2026)
- Local probe evidence repository: `runs/notte-probe-20261128/` and `runs/notte-probe-20261129/`

N2 records this Notte API authentication/errors quotation:

> “All API requests require a Bearer token in the `Authorization` header... HTTP 401: Authentication failed (invalid or missing API key, or an expired or revoked access token), or your plan's credits are exhausted... HTTP 429: Rate limit exceeded, or too many active sessions, agents, vaults, or personas for your plan... HTTP 529: Cluster overloaded - no browser capacity available. Includes a `Retry-After` header.”

### Counter taxonomy and expected implementation counters

| Dimension | N2 taxonomy / proposed terms | Expected two-title implementation counter | Verified billing/status |
|---|---|---|---|
| Broker API requests | Per search slot: metadata/init/status control-plane calls; N2 describes three calls per search; N5/N4 code-verified sequence is GET metadata, POST `/runs/create`, POST `/runs/{run_id}` run start | 3 per title, 6 batch | Expected, not observed; any fourth call/status poll is outside the verified sequence/hard stop |
| Function execution | Run initiation and execution status/polling in N2's generic description; N5/N4 code-verified run start returns result and reconciliation follows | 1 per title, 2 batch | Expected, not observed |
| Upstream HTTP | JustSearch/upstream JustWatch GraphQL searches | 1 per title, 2 batch | Expected, not observed |
| Credits | Per-monitor credits; credit attribution unavailable until costs can be attributed | 1 expected per title, 2 batch, or approved billing disposition | Expected per reviewed admission counters; billing UNKNOWN |
| Creation/execution | Separate creation calls required; extra creation is a contract violation/stop | 0 extra creation; 2 function runs | Expected; actual duration/compute UNKNOWN |
| Session/compute | 1 function run per title; actual duration/compute UNKNOWN | 1 per title, 2 function runs | Expected; actual duration/compute UNKNOWN |
| Rate/pacing | Pacing/rate limits; stricter source terms prevail; `minimum_seconds_between_sends=5`; max burst/in-flight 1; N4 first-party sends min 3s or stricter | 0 retries, 0 additional, 0 rejected invalid external requests | Required; not verified |
| Retries/polling/redirects | Retries/polling/redirects bounded; N5 treats any extra status poll as outside the sequence | 0 retries, 0 extra calls/polls, 0 redirects | Required; not observed |
| Free tier | Free plan not a numeric budget; `monitors_limit=100` is a plan limit, not a budget; no timestamps | 0 paid spend; max incremental `0` | Historical free plan only; current UNKNOWN/BLOCKED |
| Paid spend | Strict fail-closed; zero paid spend authorized | `maximum_incremental_paid_spend=0` | Proposed/required; not verified billing |

**Broker sequence discrepancy:** N2 describes three control-plane calls per search as metadata/init/status and generic function execution/status polling. The code-verified N5/N4 sequence is:

1. `GET /functions/{id}` — metadata.
2. `POST /functions/{id}/runs/create` — run creation; returns `run_id`.
3. `POST /functions/{id}/runs/{run_id}` — run start; returns the result.

Any fourth call, any status poll, any extra attempt, or any different method/path is outside the verified sequence and is a hard stop. N2's generic status-polling wording must not be silently changed into the runtime sequence; N5 treats the code-verified sequence as authoritative for the proposed execution. This discrepancy is a documentation/control distinction, not a runtime receipt or authorization.

### Historical probe evidence (separate, not current)

- **2026-11-28 analytics response:** request_id `13c0c011-6de7-45a3-8e33-fac335521646`; billing_entity_id `5c79519d-f90a-4ec1-a05e-d12a166d51f5`; `charges_final=false`; attribution `session_links_only`; missing attribution `stateless_llm`, `provider_cost`, `edge_delivery_cost`; `resources=[]`; `session_ledger=[]`. Credit-usage before/after: `data=[]`, `total_credits=null`, `credit_attribution=unavailable`.
- **2026-11-29 function run response:** function `fe1b97b6-4d60-4371-ab9c-5a52f4f2d973`, version `v20261124_150434`, `The Matrix`, NL; multiple providers/offers in the response. Limits before/after: `monitors_limit=100`, `monitors_used=0`, plan `free`, no timestamps.
- These probes are separate historical functions/batches (The Matrix plus Batch Mapping The Godfather/Breaking Bad), not current Inception/Dune. `monitors_limit=100` is not a budget. `charges_final=false`, empty `session_ledger`, empty `resources`, and missing attribution mean the data does not prove final charge or current zero cost. `$0.00`/empty data is not proof. No paid spend is claimed.

### Unresolved billing/account evidence

Account-specific quota/billing; current zero-cost proof; remote function/version/origin/published/behavior; operating-terms current freshness; account authentication; billing entity attribution; current JustWatch receipt/endpoint/operation/quota/ledger; current N2 terms freshness; any paid spend; actual external ledger/cost. N2 is not live authorization. The proposed counters are expected implementation counters, not verified billing units. Billing/quota remain `UNKNOWN / BLOCKED` until current evidence is provided.

---

## 8. First-party provider capture readiness

### Scope and verdict

N3 covers the frozen 15-title Netherlands cohort and a separate 15-row Stage E comparison panel. The frozen panel has 7 comparison pairs, 2 controls, and 6 `no_historical_index_pair` Batch B rows; 7 rows are `outside_window` Stage C pairs and 2 are `unassigned_control` Batch A rows. All 15 rows remain `pending_authorization`. Genuinely eligible rows: **0 of 15**. Confirmed negatives: **0**. Accuracy, precision, recall, FPR, FNR, display retrieval, and price agreement: **`UNDEFINED`** (0/0 denominators). Activation B disposition: **`UNKNOWN`** across all 15 rows. No inference from JustWatch or advertised availability is used. N4 first-party scopes E-C1/E-C2/E-C3, 3 proposed first-party GETs, and 2 Notte searches are separate from the two-title Notte batch and are not authorized.

### Provider-specific capture readiness

| Provider / title | Exact identity | Base subscription vs paid add-on | Rental/purchase/free-with-ads | Advertised vs actual entitlement | Capture restriction / negative evidence |
|---|---|---|---|---|---|
| Netflix NL — *Inception* (2010), TMDb 27205 / Netflix ID `70131314` | `/nl/title/70131314`; NL IP geofence/localized catalog | Flat-rate tiers Standard with ads, Standard, Premium. No transactional rentals, digital purchases, or paid channel add-ons for movies in the baseline subscription model. Standard with ads is a paid subscription plan, not free AVOD. | Rentals: none. Purchases: none. Free-with-ads: none. | Public storefront metadata indicates library inclusion; actual playback requires an active authenticated subscriber session matching the required tier/device capability. | Anonymous single HTTPS GET where permitted; N1–N11 gates blocked pending owner sign-off. Negative evidence: no rent/purchase/free AVOD for Netflix movies. Terms/capture restrictions: automated scraping/realtime extraction restricted. |
| Prime Video NL — *Inception* (2010), TMDb 27205 / Amazon GTI/ASIN | Detail page `0FFJSDLK6HUWC5T8XJUQODMFJ3`; film GTI `amzn1.dv.gti.04a9f72c-f9c8-c4d1-f97b-6d7ad986a51f`; `max_amazon` child add-on parent `prime` | Included in base Amazon Prime membership OR accessible via paid channel add-ons (e.g., HBO Max under Prime, package `wbdmaxnl`, JustWatch `amazonhbomax`) OR standalone rental/purchase. E02 is base `PRIME`/`isPrime`; E05 is the `max_amazon` add-on; E08 is an unassigned control sharing the E-C2 document assignment only. | E02 base subscription; E05 add-on; rent/buy/freevee/channel offers may coexist on detail pages. Actual entitlement requires active account/Prime membership, completed VOD transaction, or specific add-on subscription. | Advertised detail-page metadata vs authenticated entitlement/playback. Authenticated NL account required; active Prime membership for channel add-ons; `untested` for actual playback. | Anonymous single HTTPS GET where permitted; P1–P11 gates blocked. Negative evidence: no inference from JustWatch; subscription-only/absence must be proven for the exact title/class/market. Terms/capture restrictions: scraping/realtime extraction restricted; legitimate anonymous GET only. |
| Rakuten TV NL — *Dune* (2021), TMDb 438631 / Rakuten TV NL Movie ID | 2021 Denis Villeneuve edition; `nl/movies/dune-2021/...`; localized labels unverified/reviewed separately | Flat-rate subscription generally not applicable to new releases; E15 is TVOD buy (`buy-details-button`, historical EUR 7.99); E09 is free-with-ads. | TVOD rent/buy and Free AVOD free-with-ads (`E09`). E15 is buy; E09 is free-with-ads control. Actual entitlement requires transaction or ad-playback initialization; `untested` for playback. | Advertised storefront metadata vs authenticated entitlement/playback. Authenticated account/tier requirements may apply; no login bypass. | Anonymous single HTTPS GET where permitted; R1–R11 gates blocked. Negative evidence: no inference from JustWatch; subscription-only absence/free-with-ads terms must be proven for exact class/market. R3 mandatory 2021 edition; R9 E09 zero-payment verification. Terms/capture restrictions: scraping/realtime extraction restricted. |

N1–N11/P1–P11/R1–R11 are all `BLOCKED_PENDING_OWNER_SIGN_OFF`: 33 gates, 0 released. They require anonymous single-request metadata extraction where permitted, exact typed provider identity, private allowlist, named roles, HMAC manifests, 60-second pacing per provider domain, one request per target path, 30-day deletion deadline, custody/readers, source terms/capture restrictions, and signed exact-scope owner approval. Playback verification procedures are documented only; they were not performed. No authenticated playback, purchase, login bypass, or capture occurred. N4 X1–X9 and N3 gates remain blocked. N4's first-party scopes are separate from the Notte batch; N4 Batch B is not included in N5.

Provenance and custody requirements: provider; exact native/child identity; market and offer class; exact method, literal target, and request digest; response digest and capture reference; client/runtime/collector revision and SDK version where applicable; NL egress verification and disposable database identity; UTC start/completion, clock offset/uncertainty, and monotonic elapsed; attempt serial, ledger entry, and scope/ceiling accounting; custody path and access-log reference; sanitized digest and review status. Raw and sanitized separation, append-only custody, retention/deletion, and sanitized retention digest follow section 9. Negative evidence must be affirmative, attributable to the exact title/class/market, and not generic, stale, empty, or inferred from JustWatch; 0 confirmed negatives currently exist.

---

## 9. Proposed capture windows

N4 prepared at `2026-12-07T23:14:00Z`; its `T0` is `not_bound`. N4 references the frozen 15-title cohort and a separate 15-row comparison panel (7 comparison pairs, 2 controls, 6 `no_historical_index_pair` rows). Title coverage is not comparison-pair eligibility: inclusion in the cohort or any proposed schedule slot does not make a title or row comparison-eligible. Only a row with a valid Stage C pair ID, fresh temporally eligible evidence, and independent binary adjudication can become a comparison pair. The frozen evidence verdict remains 0/15 eligible, 0 confirmed negatives, and accuracy `UNDEFINED`. N4's schedule is relative and proposed; it does not authorize execution. The initial two-title batch is ordered Inception then Dune. Remaining schedule entries are proposed Batch B/out-of-panel review-only and are not authorized by N5.

| Slot | Batch / phase | Title (cohort) | Panel rows | First-party scopes | Window (relative) | Target band | Rows | First-party GET ceiling | JustWatch attempt ceiling |
|---|---|---|---|---|---|---|---|---|---|
| N4-S1 | A / initial | Inception (C02) | E01,E02,E03,E04,E05,E08 | E-C1,E-C2 | `[T0+00:00:00, T0+00:30:00)` | `T0+00:05:00`–`T0+00:13:00` | 6 | 2 | 1 |
| N4-S2 | A / initial | Dune (C05) | E06,E07,E09 | E-C3 | `[T0+01:00:00, T0+01:30:00)` | `T0+01:05:00`–`T0+01:13:00` | 3 | 1 | 1 |
| N4-S3 | B / proposed | Breaking Bad (C11) | E10 | E-C4 | `[T0+02:00:00, T0+02:30:00)` | `T0+02:05:00`–`T0+02:13:00` | 1 | 1 | 1 |
| N4-S4 | B / proposed | Dark (C12) | E11 | E-C5 | `[T0+03:00:00, T0+03:30:00)` | `T0+03:05:00`–`T0+03:13:00` | 1 | 1 | 1 |
| N4-S5 | B / proposed | Stranger Things (C13) | E12 | E-C6 | `[T0+04:00:00, T0+04:30:00)` | `T0+04:05:00`–`T0+04:13:00` | 1 | 1 | 1 |
| N4-S6 | B / proposed | The Platform (C06) | E13 | E-C7 | `[T0+05:00:00, T0+05:30:00)` | `T0+05:05:00`–`T0+05:13:00` | 1 | 1 | 1 |
| N4-S7 | B / proposed | The Holdovers (C07) | E14,E15 | E-C8 | `[T0+06:00:00, T0+06:30:00)` | `T0+06:05:00`–`T0+06:13:00` | 2 | 1 | 1 |

The combined span must stay ≤10 minutes within each slot; expanded start−5s to end+5s must remain inside the half-open slot; clock uncertainty is at most 5 seconds per host. Order is fixed: Inception N4-S1 before Dune N4-S2; Inception reconciliation accepted before Dune capture (X7). S2 must not begin until S1 is reconciled and accepted; no partial retry, no resume from step 2, and no catch-up. If the first-slot outcome is unknown, stop; do not proceed to Dune.

**Expired original windows:** N4-S1-20261202 was `2026-12-02T14:00:00Z`–`14:30:00Z`; N4-S2-20261202 was `2026-12-02T15:00:00Z`–`15:30:00Z`. The approval expiry was `2026-12-02T15:30:00Z`; status `expired_unexecuted`; `must_not_roll_forward=true`. N4's `prepared_at_utc=2026-12-07T23:14:00Z` is a preparation timestamp, not an observation, not T0, and not evidence of current provider state. N5's 2026-12-08 artifact date is likewise not a current observation. No current/future-dated observation in this packet is presented as current.

**Freshness and retention:** first-party evidence expires at `observed_at_utc + 7 days`; JustWatch/app evidence at `received_at_utc + 14 days`, or the stricter source-term deadline. Raw first-party capture is retained at most 7 days from slot start; JustWatch/app raw evidence at most 14 days from receipt; raw hard deletion at most 30 days after audit completion; sanitized evidence at most 30 days after final review; the earliest/stricter rule and deletion certificate apply. The frozen 2026-12-02 slots and their 2026-12-09 retention are historical/expired and must not be used. Actual UTC windows are proposed only after the owner binds T0; any T0 change requires re-signing and re-running preflight. N5 does not bind T0 and has no packet expiry.

**Original timestamps (historical, not fresh):** N3/N4 historical first-party captures are `2026-11-23T15:12Z`–`15:32Z`; JustWatch canary is `2026-11-24T15:36:25.710Z–711Z`; app reads are `2026-11-23T15:44:41Z`. These are advertised-only, entitlement/playback `untested`, stale, and lack fresh/temporally eligible Stage E observations. Proposed UTC windows require owner-approved absolute T0; N4 `T0=not_bound`, X6 pending, and N5 P12 blocked on owner-approved T0/expiry.

---

## 10. Exact two-title execution manifest

**Scope:** exactly Inception then Dune, movie, TMDb `27205` / `438631`, NL, years 2010 / 2021, cohort C02 / C05, slots N4-S1 / N4-S2, rows E01–E05,E08 and E06,E07,E09: 9 rows, 7 comparison pairs, 2 controls. First-party scopes E-C1/E-C2 for Inception and E-C3 for Dune; 3 first-party GET ceilings; 2 JustWatch attempt ceilings. No extra titles, seasons, pagination, fallback transports, retries, redirects, paid variants, Batch B work, or out-of-panel rows. Maximum incremental paid spend `0`. Separate budgets: request 2, function 2, upstream 2, credit 2, session/compute 2 function runs, creation/execution 0, retries 0, additional 0. Pacing: minimum 5 seconds between sends, max burst/in-flight 1, first-party sends min 3s or stricter. Target disposable DB identity only; revision `378b8008`; function `09303f5b-32b0-4fc3-8ae9-332838cbc53b`, pinned version `v20261201_085723`; SDK `1.10.20`; no extra scope; no reservation/checkpoint reuse; no partial retry.

| Ordered identity | Scope | TMDb/year/media | Cohort/slot | Panel rows | First-party scopes | JustWatch attempt | Expected per title |
|---|---|---|---|---|---|---|---|
| 1. Inception | `movie-27205-nl` | 27205 / 2010 / movie | C02 / N4-S1 | E01,E02,E03,E04,E05,E08 | E-C1,E-C2 | 1 | 1 search, 3 broker calls, 1 function run, 1 upstream, expected 1 credit; 0 retries/additional/rejected/extra creation |
| 2. Dune | `movie-438631-nl` | 438631 / 2021 / movie | C05 / N4-S2 | E06,E07,E09 | E-C3 | 1 | 1 search, 3 broker calls, 1 function run, 1 upstream, expected 1 credit; 0 retries/additional/rejected/extra creation |
| Batch total | 2 scopes | 2 titles | 2 slots | 9 rows | E-C1/E-C2/E-C3 | 2 | 2 searches, 6 broker calls, 2 function runs, 2 upstream, expected 2 credits; 0 retries/additional/rejected/extra creation; 2 session/compute function runs |

**Proposal hashes and digests:** physical proposal-file SHA-256 `2ea023280fa931cfede589a0cdfc47b909d59eb90e22e949e53019c30e14ffd8`; embedded `proposal_sha256` `e6db5f5999eeeaa77e57a6e5b65d1612b133ce36a034d66658deb1ee29f14e72` (full; `manifest_digest` with only the `proposal_sha256` key removed; not the physical-file hash); search `997e0b1f6ce3bafba0fd722cf62936762a2dfd5d0c2ad3305ad9a382da373f51`; season `1a25d9a644109f471a6a8e3e5c48130339478d9d9967768a7808b6df2b63f859`; Inception request `ee850ff3a768d81bd83f7a88cccfd09328223e80149fb43a2a76630c0b8845be`; Dune request `5084750f4a1423099805b2d99f866dc3578c13a401de1801ebd21f76a211ff81`. Identity evidence hashes: Inception `4d4a57db6b0686ea7f2b3de9f95eb9467e11becefd551cd96de6091bd908589c`; Dune `03fd27dc34b2711dc8aaaca1cdc66a02d00d080a93a3c981fd818e6f422a9230`. Search/season/request/proposal digests match the pinned values; the physical proposal hash and the embedded proposal digest are different notions (physical file vs canonical proposal without its own hash field).

**N4 reference:** N4-BATCH-A-INITIAL order `["C02","C05"]`; rows E01,E02,E03,E04,E05,E08 for Inception and E06,E07,E09 for Dune; 9 rows, 7 comparison pairs, 2 controls; first-party GET ceiling 3; JustWatch attempt ceiling 2. E-C1 is Netflix subscription Inception; E-C2 is Prime base/rent/buy/add-on Inception; E-C3 is Rakuten TVD/free-with-ads Dune. E08/E09 are unassigned controls sharing E-C2/E-C3 document assignments only, with no prior observation and no index pair. E10–E15 are Batch B/no-index rows outside the two-title manifest.

**N5 reference:** N5 P1–P20 and §13 (preflight/execution), §14 (expected accounting/DB ledger), §15 (first-slot reconciliation/Dune/final reconciliation), §16 (stop/recovery), §17 (sanitized output/retention), and §18 (owner approvals). P11 was corrected to use the proposal mapping rather than the policy string. `batch_policy()` was verified on the current source in a disposable Docker network-disabled container; that is a code/scope check, not target operational readiness or authorization. Execution remains blocked. No command itself grants authority; preflight/execution syntax is proposed only. No live execution, no paid spend, no DB writes, no evidence capture.

**Expected DB ledger balances:** before execution, 0 cohort attempts/runs/broker calls/captures/reconciliations for the two ordered digests; no orphan reservation/checkpoint; no duplicate admission. After clean Inception: 1 attempt, 1 run, 3 broker-call rows ordinals 1–3 with unique `(attempt, ordinal)`, 1 capture, 1 reconciliation, no unknown/outstanding broker outcome, no upstream-awaiting-reconciliation, no orphan/unreconciled reservation. After clean Dune: 2 attempts, 2 runs, 6 broker rows (3 per attempt), 2 captures, 2 reconciliations, no unknown/outstanding broker outcome, no upstream-awaiting-reconciliation, no orphan/unreconciled reservation, no duplicate admission. These are expected balances, not observed facts.

---

## 11. Unsigned authorization packet

N5's final status fields are proposed and unsigned:

```text
authorization_status=UNSIGNED
execution_authorized=false
live_activation_authorized=false
paid_spend_authorized=false
maximum_incremental_paid_spend=0
initial_batch_size=2
scope_expansion=false
retained_database_untouched=true
production_database_untouched=true
no_live_execution=true
```

No signature, HMAC, key, timestamp, owner approval, issuance, renewal, or cryptographic execution grant is attached. There is no packet expiry and no owner-approved T0. The packet does not sign, issue, activate, renew, or grant anything. Preflight/execution syntax is proposed only; no runtime authorization exists. N5's verdict is `BLOCKED_PENDING_EXTERNAL_EVIDENCE`; N6's re-review verdict is also `BLOCKED_PENDING_EXTERNAL_EVIDENCE`; N6's original verdict was `CHANGES_REQUIRED`. The N6 verdict is not authorization. The corrected offline packet completeness is `COMPLETE_FOR_PROPOSAL`, not operational readiness. No live execution, activation, deployment, merge, issue/PR closure, paid spend, production/retained write, credential disclosure, or scope expansion occurred. No packet expiry/T0 was set; no issuance/renewal was performed.

---

## 12. Independent review findings

N6's original review found 8 verified findings across F1–F9, with F2 rejected. Its verdict was `CHANGES_REQUIRED`. N6's re-review after N5's F1/F3–F9 corrections found no remaining internal packet defects and returned `BLOCKED_PENDING_EXTERNAL_EVIDENCE`. F2 was investigated and rejected after an actual `batch_policy()` runtime check in a disposable Docker network-disabled container, not because a new defect remained. N6 did not edit N5 or the original N6 report; only the rereport was created. No full backend suite or P1–P20 was repeated; `batch_policy()` was a read-only check and no database was used.

| Finding | Original N6 issue | Disposition after corrections/re-review | Evidence/result |
|---|---|---|---|
| F1 | P11 used `manifest_digest(p["policy"])` instead of the proposal mapping | Corrected/resolved | P11 uses the proposal mapping; runtime `batch_policy()` PASSED with ordered scope IDs and request digests |
| F2 | Source-digest claim was rejected after investigation | Rejected/resolved; not remaining | Runtime check printed search `997e0b1f...`, season `1a25d9a6...`; proposal digest and all pinned INPUTS/source-register file hashes matched; physical file vs embedded `proposal_sha256` explained |
| F3 | Overbroad unqualified no-live/no-evidence claims contradicted by N2's historical live evidence | Scoped correction applied | Claims now preserve N2's historical/separate status; no current live-evidence claim; N2 not current for Inception/Dune |
| F4 | Unsupported `different account` assertion | Corrected/resolved | N2 account-specific billing entity/attribution is not evidenced as a different account; qualification applied, no equivalence invented |
| F5 | N4 O9 independent review / X9 runtime authorization / X5 roles misattribution | Corrected/resolved | N4 O9 is independent review/sign-off; X9 is runtime authorization; X5 is role identification; attributions corrected |
| F6 | N3 stricter 60s vs N4 later permits 3s-or-stricter | Corrected/resolved | N3 60s governs; N4 later permits 3s-or-stricter only; no silent relaxation |
| F7 | N1 older-version attribution / canary artifact reference | Corrected/resolved | N1 observed older unpublished function/version; canary artifact reference corrected; pinned current version remains separate/UNKNOWN |
| F8 | N0 baseline overbreadth | Corrected/resolved | N0 baseline `378b8008` confirmed; N0 report/DB-identity source gap remains; migration 0022 only on disposable DB |
| F9 | e6db/2ea023 hash labeling | Corrected/resolved | Physical proposal-file hash `2ea023...` vs embedded `proposal_sha256` `e6db...` distinguished; search/season/request digests pinned |

No remaining internal packet defects are identified. External blockers remain: disposable target/migration/N0 report, pending migrations, source locks, remote function/version/origin/published/auth/behavior, current quota/billing/free-tier/zero-cost, current JustWatch receipt, runtime authorization, source permissions, N1–N11/P1–P11/R1–R11, N4 X1–X9, roles, independent reviewers, custody/retention, T0/clock/allowlist, schedule, preflight, expiry, first-party evidence, and owner approvals A1–A24/A19b. The final verdict is `BLOCKED_PENDING_EXTERNAL_EVIDENCE`; it is not authorization.

---

## 13. Remaining blockers

**Packet corrections vs external evidence.** N6 packet corrections F1/F3–F9 were applied/resolved; F2 was rejected after investigation and is not remaining. No internal packet defect remains identified. External blockers remain and cannot be resolved by packet edits.

**N4 blockers B1–B10 / X1–X9.** N4 `overall.execution_ready=false` with B1 (0/15 eligible: 7 outside_window, 2 unassigned_control, 6 no_historical_index_pair), B2 (33 provider gates all blocked), B3 (X1/X3 signatures, X4 integrated preflight, X5 roles, X6 T0/clock, X9 runtime authorization outstanding; X2/X7/X8 only partially recorded), B4 (no substantiated source-specific access/extraction/retention/publication decisions), B5 (owner/operator/independent reviewer/custodian/deletion supervisor not identified), B6 (no current JustWatch runtime receipt/endpoint/operation/quota binding or clean runtime preflight; fixed runtime rejects Stage E first-party scopes and can retry HTTP 503), B7 (no absolute T0 or dated clock synchronization), B8 (source terms may impose stricter limits, none reviewed), B9 (some native/child identities, Rakuten plan/time fields, localized labels unverified/reviewed), and B10 (no execution authority; future execution requires separate signed scope/exact-scope approval). X1 owner signature, X2 recorded/binding pending, X3 pending signature, X4 pending integrated preflight, X5 pending identification, X6 windows proposed/absolute T0 and clock evidence pending, X7 protocol recorded/exact-scope verification pending, X8 ceilings proposed/exact-scope approval pending, and X9 blocked runtime authorization.

**Other external blockers:** disposable independently confirmed PostgreSQL target/migration-0022 readiness and N0 terminal migration/DB-identity report; pending migrations; source locks; remote function/version/origin/published/auth/behavior; current JustWatch runtime receipt/quota/endpoint/operation/ledger binding; current quota/billing/free-tier/zero-cost proof; operating-terms current freshness; account authentication; billing entity attribution; runtime authorization; source permissions NL Netflix/Prime/Rakuten; N1–N11/P1–P11/R1–R11; N4 X1–X9; named roles; independent second reviewers; custody/retention; T0/clock/allowlist; schedule; preflight; expiry; first-party evidence; owner approvals A1–A24/A19b; packet expiry; explicit two-title scope; no blanket waiver; no activation; no paid spend; no production/retained writes; no live execution.

**Environment/state constraints:** production backend is crash-looping but untouched; retained/production DB lacks migration 0022 and was not applied; no retained/production DB writes; no N0 report/DB identity artifact; N0 report/source gaps remain; N4 `overall.execution_ready=false`; N4 Batch B is separate and not included in N5; N2 historical evidence is separate and not current; N6's re-review verdict is not authorization. No live calls, paid spend, evidence capture, authenticated playback/purchase, activation, deployment, merge, closure, credential disclosure, or scope expansion occurred.

---

## 14. Owner decisions required

Each N5 approval is separate; approving one does not approve another. The packet is unsigned; no approval has been granted. The owner must sign a separate operational authorization; this packet does not sign, issue, activate, renew, or grant anything.

| ID | Approval requested (summary) | Related blocker | What it unlocks / does not authorize |
|---|---|---|---|
| A1 | Accept named blockers remain resolved or explicitly accepted; no blanket waiver | N4 B1–B10, U1–U12; N3 gates | Documented blocker disposition; not execution/scope/T0/authorization |
| A2 | Exact reviewed revision `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1` | N1/N2/N4 baseline | Re-review at that revision only; not later commits/scope/execution |
| A3 | Disposable DB identity and migration-0022 readiness on a newly created/independently confirmed disposable DB | N4 X4; N0 source gap; item 2 | Disposable-only migration/preflight; not production/retained DB/rollback/retained writes |
| A4 | Frozen cohort C02/C05 and full ordered request digests (`ee850ff3...`, `5084750f...`, proposal `e6db5f59...`) | N4 X2/X3; item 3 | Exact-scope review/recomputation; not extra titles/Batch B/retries/expansion |
| A5 | N4 fresh T0, absolute half-open 30-minute slots, contemporaneity, clock synchronization, and per-slot windows | N4 X6; N5 P12 | Owner-approved T0/windows; not rollover/expired slots or execution |
| A6 | Frozen cohort/panel matrix and separate-15 panel review | N4 X2/X7; N3 | Exact panel/frozen cohort; not new rows/scope expansion |
| A7 | First-party provider access/extraction/retention/publication decisions and source terms | N3 gates; N4 B4/U1 | Source-specific decisions; not capture/playback/purchase/expansion |
| A8 | Named roles: owner/operator/independent reviewer/second reviewer/custodian/deletion supervisor; conflict checks | N4 X5/B5/U2 | Role designations; not authorization or identity invention |
| A9 | Separate Batch B decision or prune; remaining N4 schedule | N4 B3/X7; remaining schedule | Batch B decision; not Batch A execution or N5 scope |
| A10 | Integrated preflight receipt on disposable infrastructure with exact revisions, NL egress, disposable DB identity | N4 X4/U4 | Preflight receipt; not execution/authorization |
| A11 | Runtime authorization / current JustWatch receipt | N4 X9/B6/U5; N5 | Runtime/JustWatch authorization or receipt; not inference/capture |
| A12 | Remote function/version/origin/published/behavior verification and pinned SDK | N1/N2/N4/N5 blockers | Remote verification; not live execution or capture |
| A13 | Current quota/billing/free-tier/zero-cost proof and current operating terms | N2/N4/N5; N6 | Current billing/quota evidence; not paid spend or authorization |
| A14 | Zero incremental paid spend and separate budgets/ceilings/denied budgets | N5 §6; N4 ceilings | Budget approval; not a waiver or paid spend |
| A15 | Pacing/rate limits: 5s minimum between sends, max 1 in flight/burst, 3s-or-stricter first-party sends | N5 §6; N4 evidence rules | Pacing approval; not silent relaxation |
| A16 | Credentials/keys: NOTTE API key, HMAC/key custody, allowlist, ledger custody | N6/N5; N4 | Credential/key custody arrangements; no secret disclosure or bypass |
| A17 | Custody/retention: raw/sanitized separation, 7/14/30-day deadlines, deletion certificates, access controls | N4 B4/B7; N5 §17 | Custody/retention plan; not execution or indefinite retention |
| A18 | First-party separate from Notte; E-C1/E-C2/E-C3 and 3 GETs + 2 searches; separate Batch B | N3/N4; N5 §17 | First-party scope separation; not combined expansion or capture authorization |
| A19 | Preflight/execution commands, output schema, accounting, reconciliation, stop/recovery, sanitized outputs, ledger | N5 §12–§17; N6 | Proposed command/output/accounting/reconciliation/stop/recovery approval; not execution authority |
| A19b | Packet expiry, T0, signatures/HMAC/key custody, signing/reconciliation roles | N5 P12/P13; N6 | Expiry/T0/signature/custody approval; not a grant by itself |
| A20 | Explicit two-title scope: exactly Inception then Dune, 2 searches, 2 slot executions only if all approvals granted, no expansion | N5 scope; N4 initial batch | Exact-scope approval; not Batch B/extra titles/retries/expansion |
| A21 | N4 schedule S1–S7 and owner-approved absolute windows after T0; no rollover of expired 2026-12-02 slots | N4 X6; N5 P12 | Schedule/window approval; not execution or rollover |
| A22 | Provider gates N1–N11/P1–P11/R1–R11, X1–X9, N4 O1–O10, N4 B1–B10 | N3/N4 | Gate resolutions/pruning; not automatic release or capture |
| A23 | Independent review/second review, roles, custody/retention, outputs, ledger, deletion certificates | N4 O8–O10; N5 §17 | Review/custody/output approval; not publication or execution |
| A24 | Production/retained safety: no production/retained DB writes/rollback, no deployment/merge/closure, no paid spend, no live execution | All; N0/N4/N5 | Safety constraints; not a waiver or authorization |

**Explicit owner decisions/constraints:** accept the corrected packet at the exact revision; confirm disposable DB/migration readiness; accept frozen digests/schedule; resolve or prune provider gates/X1–X9; verify remote function/current quota/billing; approve zero incremental paid spend and separate budgets; approve pacing; arrange credentials/custody; keep first-party separate; approve commands/accounting/reconciliation/stop/recovery/outputs; set packet expiry/T0; approve the explicit two-title scope. No blanket waiver; no activation; no paid spend; no production/retained writes; no live execution; no deployment/merge/closure; no credential disclosure; no scope expansion.

---

## 15. Proposed next execution wave

**Proposed, not authorized.** Suggested sequence:

1. Close packet external evidence and N0/disposable DB/migration readiness: independently confirm disposable PostgreSQL identity, apply/reapply migration 0022 only there, produce an N0 terminal migration/DB-identity report or keep the item BLOCKED, and clear pending migrations/source locks.
2. Verify remote function/version/origin/published/auth/behavior against pinned SDK `1.10.20` and function `09303f5b-32b0-4fc3-8ae9-332838cbc53b` / `v20261201_085723`; reconcile N1's older unpublished `fe1b97b6...` / `v20261124_150434` observation.
3. Verify current quota/billing/free-tier/zero-cost and current operating terms; confirm no paid spend and no authorized live call; separate quota/spend/billing/cost.
4. Owner signs a separate scoped operational authorization for only Inception then Dune, exactly two searches, with fresh T0, expiry, digests, budgets, pacing, custody, stop/recovery, and explicit no-expansion conditions.
5. Run P1–P20 preflight on the exact revision/scope with the disposable DB and NL egress; require independent review and reconcile any external transmission outcome before proceeding.
6. Execute Inception slot, reconcile, accept/reject, and only then execute Dune; final reconciliation; sanitized outputs; independent review; deletion certificates as applicable.

Keep the remaining N4 schedule (Batch B/out-of-panel review-only entries) and #103 in a later separately reviewed wave. Do not roll forward expired 2026-12-02 slots or approvals. No scope expansion, live execution, owner approval, paid spend, activation, deployment, merge, closure, or production/retained write is authorized by this proposal.

**N0 disposable recheck addendum.** `ctx_21d6352e296a` created a temporary PostgreSQL 16 tmpfs disposable target, applied migration `0022`, verified no pending migrations, required schema/trigger/accounting/lock checks, frozen proposal/artifact digests, `batch_policy()`, `proposal()`, and read-only `inspect_target(proposal())`; ordered scope checks Inception then Dune passed; all checks passed on that disposable target. Disposable `database_identity` hash `dcf91c057d31c4185a5203e31c01fdeb8da63515b8d1666dff479b540420812e` applies only to the removed temporary target. Original N0 terminal report and N0 DB-identity artifacts remain unavailable; `n0_reconcile_1796641398` was not accessed; no runtime receipt, live grant/activation, typed Movie rows for execution, remote evidence, or external blocker was resolved. Retained/production untouched. Artifact `qs-ops-n0/n0-disposable-recheck-20261208.md`; verdict unchanged.

Final verdict

BLOCKED_PENDING_EXTERNAL_EVIDENCE