# Stage E Netherlands Fresh Collection — Proposed Execution Runbook (N4)

> **PROPOSED ONLY — UNSIGNED — EXECUTION NOT AUTHORIZED**
>
> This document is a proposed plan. It grants **zero** execution authority, **zero** live-capture authority, **zero** purchase/rental authority, and **zero** production or retained writes. No evidence has been collected. The companion machine-readable manifest is `docs/audits/issue97/n4-fresh-capture-manifest-20261208.json`. Nothing in this runbook may be treated as an owner approval, a source authorization, a runtime authorization, or evidence.

| Field | Value |
| --- | --- |
| Artifact | `docs/audits/issue97/n4-fresh-capture-runbook-20261208.md` |
| Manifest | `docs/audits/issue97/n4-fresh-capture-manifest-20261208.json` |
| Date | 2026-12-08 (prepared 2026-12-07T23:14:00Z) |
| Baseline revision | `378b8008b2da2ca0093a110f4cd2ab9078c2f9c1` |
| Status | Proposed only / unsigned / not authorized |
| Execution authorized | **No** |
| Live capture authorized | **No** |
| Evidence collected | **No** |
| Live requests executed | **0** |
| Production writes | **0** |
| Reused pinned evidence packet | `f929c4b96ddc5e1da48377c6d7f323585ff4fc0c` |
| Reused N3 runbook | `docs/audits/issue97/stage-e-nl-provider-verification-runbooks.md` (2026-12-07) |

**Reading rule:** the first action in this runbook is to refuse to execute. A separate, signed, exact-scope approval is required before any step below is considered. If that approval is absent, stop at this document.

---

## 1. Purpose, scope, and non-goals

This runbook describes how a future, separately authorized collection would be preflighted, bounded, custodied, reviewed, reconciled, and stopped. It does not perform any collection.

The plan preserves two distinct frozen populations:

1. **The frozen 15-title Netherlands cohort** from `docs/audits/stage2b/nl_pilot_cohort_20261122_v2.csv` (SHA-256 `abcbb06161a5afc5896b507d4f1b1bf1c4fb9831d72973ed2be47487eb17d40b`).
2. **The separate 15-row independent comparison panel** from `docs/audits/issue97/stage-e-candidate-matrix.csv` (SHA-256 `ac1d37ecf5713e76ef7a146b2f9847e2312050890e769d2fa570ab3e46a4891d`).

The panel is not a title list. It has **15 rows across 7 typed titles**, using **8 first-party capture scopes** (`E-C1`–`E-C8`):

| Classification | Rows | Count |
| --- | ---: | ---: |
| Stage C comparison pair (has `stage_c_pair_id`) | E01–E07 | 7 |
| Unassigned free-class control (E08, E09) | E08, E09 | 2 |
| Batch B historical first-party-only, no index pair | E10–E15 | 6 |
| **Total panel rows** | | **15** |

**Title coverage is not comparison-pair eligibility.** Eight cohort titles have no panel row at all: The Godfather, Parasite, The Matrix, The Farewell, Coherence, Paddington, The Office US, and The Wire. Inclusion in the 15-title cohort, or in any proposed schedule slot, does not make a title or row comparison-eligible. Only a row with a valid Stage C pair ID, fresh temporally eligible evidence, and independent binary adjudication can become a comparison pair. E08/E09 are controls, not pairs; E10–E15 lack Stage C pair IDs.

The frozen evidence verdict remains **0 of 15 eligible**, with **0 confirmed negatives**, **0 fresh/temporally eligible Stage E observations**, and accuracy rates **`UNDEFINED`** because every denominator is zero. This plan does not change that verdict.

**Initial two-title batch, in this exact order:**

1. **Inception** — movie — TMDb `27205` — NL.
2. **Dune** — movie — TMDb `438631` — NL.

The initial batch covers panel rows E01–E05, E08 (Inception) and E06, E07, E09 (Dune): **9 rows**, **7 comparison pairs**, **2 controls**, **3 first-party GET ceilings** (`E-C1`, `E-C2`, `E-C3`), and **2 JustWatch attempt ceilings** (one per title).

**Remaining cohort schedule:** 13 additional cohort titles are listed in the manifest: five Batch B panel titles with proposed slots `N4-S3`–`N4-S7` (E10–E15; 6 rows), and eight out-of-panel cohort titles with optional review-only windows and **no capture**. Batch B requires a separate review and decision after Batch A review. No remaining title is authorized here.

**Out of scope, explicitly:** extra titles beyond the frozen fifteen; seasons or episodes; pagination; fallback transports; retries; redirects; paid spend; purchase or rental transactions; authenticated playback; login bypass; live captures; retained or production writes; activation; deployment; merge; closure. The frozen matrix contains `buy` and `rent` offer classes only as **advertised read-only observations**; transacting them is prohibited. Observing a buy or rent offer is not purchasing, renting, or playing.

---

## 2. Frozen inputs, source references, and hashes

| Source | SHA-256 / commit | Use |
| --- | --- | --- |
| `docs/audits/issue97/stage-e-nl-evidence-packet.md` | commit `f929c4b96ddc5e1da48377c6d7f323585ff4fc0c`, SHA-256 `e77fc0e17f911d0a2523a7bf7e3547b3f3658ca24bd6d5533ab314469041b3c3` | Pinned sanitized evidence packet; reuse, do not repeat |
| `docs/audits/issue97/stage-e-nl-provider-verification-runbooks.md` | SHA-256 `5f124ae3a9571380ddb13bdd0a0482ba0c5de1efe627bc286f82af0a6820d8b7` | N3 procedures; N1–N11 / P1–P11 / R1–R11 all `BLOCKED_PENDING_OWNER_SIGN_OFF` |
| `docs/audits/issue97/stage-e-candidate-matrix.csv` | SHA-256 `ac1d37ecf5713e76ef7a146b2f9847e2312050890e769d2fa570ab3e46a4891d` | Frozen 15-row panel |
| `docs/audits/stage2b/nl_pilot_cohort_20261122_v2.csv` | SHA-256 `abcbb06161a5afc5896b507d4f1b1bf1c4fb9831d72973ed2be47487eb17d40b` | Frozen 15-title NL cohort |
| `docs/audits/issue97/notte-cohort-proposal-20261205.json` | SHA-256 `2ea023280fa931cfede589a0cdfc47b909d59eb90e22e949e53019c30e14ffd8` | Frozen 15-title Notte search proposal; 2/5/8 batch title counts; max 15 title attempts, 20 combined, 0 retries, 0 extra pages, burst 1, 5-second minimum |
| `docs/audits/issue97/stage-e-batch-a-plan.md` | SHA-256 `7b3f4f4aa59894944386dd87c86bbb882c45ea27badec0b515143985461ddd7d` | Expired 2026-12-02 proposed slots; contemporaneity rules |
| `docs/audits/issue97/stage-e-authorization-request.md` | SHA-256 `10640ce4abbc5e8bd5714510d4924b58cac45cdae21f22d73cf2464bc5c0d045` | Batch A ceiling 3 GET / 2 JustWatch; proposed Batch B 5 GET / 5 JustWatch; separate Batch B decision |
| `docs/audits/issue97/stage-e-evidence-protocol.md` | SHA-256 `aaf2baf2f604b0110fb3f750a81f3db33743f929a3df05e4bffb9f5046910a93` | Contemporaneity, evidence, rejection, index-separation rules |
| `docs/audits/issue97/stage-e-source-authorization-readiness.md` | SHA-256 `0eae1ac9b3ef5b0a8519ce96414cb905a7b180246196e562508e9550277fbd71` | X1–X9 cross-source gates |
| `docs/audits/issue97/stage-e-frozen-candidate-reconciliation.md` | SHA-256 `87a2b7578879c6d9926ee03d13dc2c6cb30774c7b6eb3760bb9d7ae387770037` | Frozen 15-row / 8-scope / 7-title reconciliation |

All hashes above were recomputed from the pinned files at preparation time. They are source references, not evidence claims. No live request was made to obtain or refresh them.

**Expired proposed slots — must not be rolled forward:**

| Original slot | UTC window | Status | Replacement |
| --- | --- | --- | --- |
| N4-S1-20261202 | `[2026-12-02T14:00:00Z, 2026-12-02T14:30:00Z)` | expired / unexecuted | N4-S1 `[T0+00:00:00, T0+00:30:00)` |
| N4-S2-20261202 | `[2026-12-02T15:00:00Z, 2026-12-02T15:30:00Z)` | expired / unexecuted | N4-S2 `[T0+01:00:00, T0+01:30:00)` |

The original approval expired at `2026-12-02T15:30:00Z`. The frozen retention date `2026-12-09T14:00Z` is historical. No expired slot may be reused, shifted, or re-labeled. Any future collection requires a newly bound T0, a re-signed manifest, fresh clock evidence, and a new approval.

---

## 3. Effective model, provider, and reasoning route reported by Orca

The following values were reported by the Orca/Pi runtime environment at preparation time. They are recorded for provenance only; they are not evidence about any provider, and they do not affect the scientific status of the plan.

| Field | Reported value |
| --- | --- |
| Model ID | `nousfree/upstage/solar-mini4:free` |
| Provider | `omniroute` |
| Reasoning level | `off` |
| Pi coding agent | `true` |
| Orca app version | `1.4.294` |
| Orca agent session ID | `8d1e9833-594f-4a77-a4ae-2b10493ccae7` |

**Note:** these are runtime-reported values, not an independent provider attestation. No model or route claim is used as evidence about any source. No live inference or provider collection occurred for this plan.

---

## 4. Window model, UTC timestamps, and contemporaneity

All timestamps are **UTC**. `T0` is a UTC instant set by the owner at the first instant of slot `N4-S1`, only after signing the manifest and completing preflight. Every window below is a relative offset from `T0`; they are not absolute times and are not claims that capture occurred. The manifest's `T0.status` is `not_bound`.

| Slot | Batch | Title | Panel rows | Window (UTC relative to T0) | Target band | Scope(s) | GET ceiling | JustWatch ceiling |
| --- | --- | --- | --- | --- | --- | --- | ---: | ---: |
| `N4-S1` | A | Inception (movie 27205, 2010) | E01–E05, E08 | `[T0+00:00:00, T0+00:30:00)` | `[T0+00:05:00, T0+00:13:00)` | `E-C1`, `E-C2` | 2 | 1 |
| `N4-S2` | A | Dune (movie 438631, 2021) | E06, E07, E09 | `[T0+01:00:00, T0+01:30:00)` | `[T0+01:05:00, T0+01:13:00)` | `E-C3` | 1 | 1 |
| `N4-S3` | B | Breaking Bad (series 1396, 2008) | E10 | `[T0+02:00:00, T0+02:30:00)` | `[T0+02:05:00, T0+02:13:00)` | `E-C4` | 1 | 1 |
| `N4-S4` | B | Dark (series 70523, 2017) | E11 | `[T0+03:00:00, T0+03:30:00)` | `[T0+03:05:00, T0+03:13:00)` | `E-C5` | 1 | 1 |
| `N4-S5` | B | Stranger Things (series 66732, 2016) | E12 | `[T0+04:00:00, T0+04:30:00)` | `[T0+04:05:00, T0+04:13:00)` | `E-C6` | 1 | 1 |
| `N4-S6` | B | The Platform (movie 619264, 2019) | E13 | `[T0+05:00:00, T0+05:30:00)` | `[T0+05:05:00, T0+05:13:00)` | `E-C7` | 1 | 1 |
| `N4-S7` | B | The Holdovers (movie 840430, 2023) | E14, E15 | `[T0+06:00:00, T0+06:30:00)` | `[T0+06:05:00, T0+06:13:00)` | `E-C8` | 1 | 1 |

Contemporaneity requirements, preserved from the frozen protocol:

- **One half-open 30-minute UTC slot per typed title.** The outer slot end is excluded.
- **Target band:** 5–13 minutes after slot start, leaving room for clock uncertainty and pacing.
- **Maximum expanded span:** 10 minutes from the earliest expanded start to the latest expanded end.
- **Clock uncertainty:** at most 5 seconds per host, with dated measured offset and bounded uncertainty.
- **Expanded bounds:** `start − 5s` to `end + 5s` must remain inside the half-open slot.
- **Ordering:** Inception `N4-S1` before Dune `N4-S2`; Inception must be reconciled and accepted before any Dune attempt (X7).
- **Pacing:** at most one in-flight attempt; at least 3 seconds between first-party sends or stricter reviewed limits; serial ledger entry per attempt; no unrecorded attempts.
- **Index separation:** JustWatch index claims and application advertisement claims are separate runs with their own times and scopes. A comparison between them measures projection fidelity only. If the app projects the same JustWatch records, label `SAME_SOURCE_ECHO`; it is not independent corroboration.
- **Measurement:** UTC start and completion of each relevant request or local read; source event time where the underlying assertion is timestamped; original successful source response observation and provider response capture; monotonic elapsed time. Unknown observation time, unordered timestamps, unverifiable clock, or failed response makes the row ineligible.

**Binding T0:** the owner binds T0 only after signing the manifest and completing preflight. T0 must be later than manifest signing and all applicable source/live authorizations. Any T0 change requires re-signing this manifest and re-running preflight. No absolute T0 is asserted in this document or the manifest.

**Expired-slot handling:** if a proposed window is missed, the row is not captured late. The window is missed, the row becomes `not_captured` or `unknown`, and any future attempt requires a new signed scope and a new preflight.

---

## 5. Row identities, offer classes, and evidence streams

The frozen matrix is authoritative for provider slug, title, media type, year, offer class, evidence rule, prior observation ID, and Stage C pair ID. The manifest preserves all 15 rows exactly.

| Row | Batch | Scope | Typed title | Provider | Offer class | Row class | Frozen eligibility | Slot |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| E01 | A | E-C1 | Inception (movie 27205, 2010) | `netflix` | `subscription` | Stage C comparison pair | `ineligible_outside_window` | `N4-S1` |
| E02 | A | E-C2 | Inception (movie 27205, 2010) | `prime` | `subscription` | Stage C comparison pair | `ineligible_outside_window` | `N4-S1` |
| E03 | A | E-C2 | Inception (movie 27205, 2010) | `prime` | `rent` | Stage C comparison pair | `ineligible_outside_window` | `N4-S1` |
| E04 | A | E-C2 | Inception (movie 27205, 2010) | `prime` | `buy` | Stage C comparison pair | `ineligible_outside_window` | `N4-S1` |
| E05 | A | E-C2 | Inception (movie 27205, 2010) | `max_amazon` | `addon` | Stage C comparison pair | `ineligible_outside_window` | `N4-S1` |
| E06 | A | E-C3 | Dune (movie 438631, 2021) | `rakuten_tv` | `rent` | Stage C comparison pair | `ineligible_outside_window` | `N4-S2` |
| E07 | A | E-C3 | Dune (movie 438631, 2021) | `rakuten_tv` | `buy` | Stage C comparison pair | `ineligible_outside_window` | `N4-S2` |
| E08 | A | E-C2 | Inception (movie 27205, 2010) | `prime` | `free` | Unassigned control | `ineligible_unassigned_control` | `N4-S1` |
| E09 | A | E-C3 | Dune (movie 438631, 2021) | `rakuten_tv` | `free_with_ads` | Unassigned control | `ineligible_unassigned_control` | `N4-S2` |
| E10 | B | E-C4 | Breaking Bad (series 1396, 2008) | `netflix` | `subscription` | Historical first-party-only, no index pair | `ineligible_no_historical_index_pair` | `N4-S3` |
| E11 | B | E-C5 | Dark (series 70523, 2017) | `netflix` | `subscription` | Historical first-party-only, no index pair | `ineligible_no_historical_index_pair` | `N4-S4` |
| E12 | B | E-C6 | Stranger Things (series 66732, 2016) | `netflix` | `subscription` | Historical first-party-only, no index pair | `ineligible_no_historical_index_pair` | `N4-S5` |
| E13 | B | E-C7 | The Platform (movie 619264, 2019) | `netflix` | `subscription` | Historical first-party-only, no index pair | `ineligible_no_historical_index_pair` | `N4-S6` |
| E14 | B | E-C8 | The Holdovers (movie 840430, 2023) | `rakuten_tv` | `rent` | Historical first-party-only, no index pair | `ineligible_no_historical_index_pair` | `N4-S7` |
| E15 | B | E-C8 | The Holdovers (movie 840430, 2023) | `rakuten_tv` | `buy` | Historical first-party-only, no index pair | `ineligible_no_historical_index_pair` | `N4-S7` |

Identity rules:

- **Country/market:** `NL` (Netherlands). Locale or inferred geolocation is not sufficient; the anonymous request country or an equivalent explicit market identity must be established.
- **Title:** `(media_type, TMDb ID)` plus year and exact label. Recorded localized aliases are permitted only as frozen (The Platform / El hoyo; The Office US). An unresolved `latestYear` display (e.g., Breaking Bad 2013 for TMDb 1396/2008) is not a title match.
- **Provider:** exact provider slug plus native/child identity. `max_amazon` remains a Prime channel add-on with parent `prime`; it is not reassigned to standalone Max or another package. Rakuten TV is distinct from Amazon/Prime.
- **Offer class:** exact frozen class. `prime_transaction` covers rent and buy separately; `prime_channel` covers the `max_amazon` add-on; `free_class_control` covers E08/E09. No class merging or substitution.
- **One GET per scope, not per row.** A single exact HTTPS GET for `E-C2` may serve E02–E05 and E08 only if the document contains the exact title and each exact class. Otherwise each affected row is `unknown` or a row-specific affirmative negative; it does not justify an extra GET.
- **One JustWatch attempt per typed title** within the ceiling. A reused eligible, separately authorized observation adds zero Stage E requests and retains its original clock/ledger entry; it is not a new attempt.
- **Read-only observation of buy/rent offers is not purchase/rental.** No transaction, payment, rental checkout, playback, or account action is permitted.

---

## 6. Evidence requirements

### 6.1 Positive evidence

Positive evidence must be affirmative, current, attributable, and limited to the exact typed title, provider/child identity, NL market, and exact offer class. Minimum fields: provider and native/child identity; media type, TMDb ID, year, exact label; NL market; offer class and evidence rule; UTC start/completion with clock offset and uncertainty; request method and literal target digest; response digest; customer-visible offer or explicit class absence; operator/reviewer references; custody and sanitized digest references. If any required field is missing, the row is `unknown`, not positive.

### 6.2 Affirmative negative evidence

Affirmative negative evidence is required for every row, including controls. It is an affirmative, attributable, current assertion or document that the exact typed title is not available in NL for the exact offer class, or that the class is absent from the current offer set.

**Accepted forms:** an explicit provider statement or document that the title is unavailable in NL; an explicit current offer set for the exact title/class that does not include the class, where the provider document is complete enough to support that statement; for E08, an explicit full-film, zero-payment offer without membership or ads; for E09, an explicit full-feature, zero-payment ad-funded offer in NL.

**Not accepted:** empty result; no listings; generic error; 404 for a different document or route; login wall; CAPTCHA or bot challenge; truncated or shell-only response; absence in JustWatch alone; absence in a cache or stale index; absence inferred from a different title, year, provider, market, or class.

**Default:** if the evidence is insufficient, ambiguous, stale, or not affirmative, classify the row `unknown`. `unknown` is neither positive nor negative. Absence of a quote is not a negative.

**Row-specific controls:**

- **E08 (Prime / free):** requires explicit full-film, zero-payment offer without membership or ads. A free trial, channel-only subscription, ads-only offer, or unrelated edition is not a negative.
- **E09 (Rakuten TV / free_with_ads):** requires explicit full-feature, zero-payment ad-funded offer in NL. A generic AVOD/FAST page without the exact title/class is not a negative.

### 6.3 Rejection criteria

Any hard rejection stops the row or scope, quarantines the material, and records the rejection. Do not retry to obtain a different result.

| ID | Rejection |
| --- | --- |
| R1 | Wrong typed identity: media type, TMDb ID, year, or exact label mismatch, including an unresolved `latestYear` display. |
| R2 | Wrong provider or parent: provider slug, native/child identity, or parent/child relationship differs (e.g., `max_amazon` must remain a Prime child add-on). |
| R3 | Wrong market: market is not explicitly NL, or locale/geolocation inference is used instead of explicit evidence. |
| R4 | Wrong offer class: class differs, is merged with another class, or a trial/channel-only/unrelated edition is substituted. |
| R5 | Outside slot: any expanded UTC bound falls outside the approved half-open slot. |
| R6 | Span too large: earliest expanded start to latest expanded end exceeds 10 minutes. |
| R7 | Clock unverified: clock offset or uncertainty is missing, unverifiable, or exceeds 5 seconds. |
| R8 | Attempt or ceiling breach: attempts exceed the per-title/scope ceiling, more than one attempt is in flight, or sends are closer than 3 seconds (or a stricter reviewed limit). |
| R9 | Retry, redirect, or paid: retry, redirect/follow, paid/purchase/rental transaction, or a non-approved transport is observed or attempted. |
| R10 | Unauthenticated or playback: authenticated playback, login bypass, purchase/rental execution, or other non-public interaction is required. |
| R11 | Non-affirmative negative: negative evidence is empty, generic, stale, ambiguous, or not attributable to the exact title/class/market. |
| R12 | Contradiction or unresolved conflict: fresh evidence contradicts a prior observation or another required source without documented adjudication. |
| R13 | Custody or digest failure: raw/sanitized separation, hash, custody, access, or deletion rules are violated, or a digest does not verify. |
| R14 | Review or sign-off missing: operator, independent reviewer, second reviewer, or owner sign-off is missing, conflicted, or not recorded. |
| R15 | Stale or expired: evidence is past its `evidence_expires_at`, source terms require earlier deletion/publication, or the approval/slot has expired. |
| R16 | Unresolved unknown: any required field is unknown, unordered, unverifiable, or classified unknown where an affirmative claim is required. |

**Unknown policy:** `unknown` is the default when evidence is insufficient, ambiguous, contradictory, or not affirmative. `unknown` is not a negative and not a positive.

### 6.4 Expiry and retention

| Item | Proposed limit | Notes |
| --- | ---: | --- |
| First-party raw retention | 7 days from slot start | Source terms may shorten; if retention is prohibited, capture is prohibited. |
| JustWatch/app raw retention | 14 days from receipt | Separate source-specific approval required; stricter terms prevail. |
| Raw hard deletion | 30 days after final audit / post-audit | Unless retention is explicitly re-authorized; deletion certificate required. |
| Sanitized evidence | 30 days from final review | No longer than raw unless separately authorized. |
| Effective deadline | Earliest applicable raw deadline, 30-day post-audit hard deletion, and any stricter source-term deadline | Any retention beyond 30 days post-audit is not authorized. |

`evidence_expires_at` is calculated at execution: first-party `observed_at_utc + 7 days`; JustWatch/app `received_at_utc + 14 days`; or the stricter source-term deadline. A row is stale if now exceeds its expiry, source terms require earlier deletion/publication, the slot/approval expired, clock uncertainty exceeds 5 seconds, the span exceeds 10 minutes, or any R1–R16 rejection applies. The frozen 2026-12-02 slots and their 2026-12-09 retention are historical and expired; they are not rolled into this plan.

---

## 7. Custody, sanitized evidence, and immutable digests

### 7.1 Raw custody (separate from sanitized evidence)

Raw captures live in an owner-controlled encrypted vault **outside** the repository, Git, GitHub, email, chat, public issue trackers, shared drives, and production databases. Raw storage is encrypted at rest and in transit, access is limited to named authorized readers, and roles are conflict-checked. Raw storage is write-once or append-only hash-chained; there are no edits or silent renames. Every raw artifact and every raw manifest carries a SHA-256. Raw retention is governed by §6.4, with a deletion certificate containing date, scope, method, custodian, and verification.

### 7.2 Sanitized evidence (separate from raw)

Sanitized evidence is derived in a separate evidence store with different access. Its content allowlist is: schema version; typed title identity; provider slug and parent/child identity; NL market; offer class and evidence rule; observation UTC start/completion, clock offset/uncertainty, expanded span; binary classification (positive / affirmative_negative / contradictory / unknown / not_captured); source document reference and sanitized field list; provenance reference and raw digest reference; operator/reviewer references and review status; retention/deletion deadline.

Sanitized evidence must **not** contain cookies, session tokens, authorization headers, personal data, IP addresses, device identifiers, private offer URIs, internal account data, full raw HTML/JSON, or unredacted provider headers. Sanitization is deterministic and records the raw-to-sanitized digest binding. Sanitized evidence must be independently verifiable against the recorded raw digest. No raw payload may enter the sanitized store.

### 7.3 Chain of custody

1. Plan and manifest signature.
2. Preflight and clock receipt.
3. Acquisition/attempt with serial and ledger entry.
4. Raw capture and immediate SHA-256.
5. Transfer to restricted custody with access log.
6. Sanitization with raw-to-sanitized digest binding.
7. Independent review and second review.
8. Reconciliation and decision.
9. Retention clock and deletion certificate.

### 7.4 Immutable digests

- **Per-artifact:** SHA-256 for every raw and sanitized artifact.
- **Manifest:** SHA-256 over the final canonical manifest after signing inputs are fixed. The manifest omits its own self-digest because including it would change the file; the signed final file's SHA-256 is recorded in the append-only custody ledger.
- **Ledger:** append-only entry per attempt, artifact, and decision; no silent rewrites.
- **Verification:** a digest mismatch stops the row/scope, quarantines the material, and records the failure.
- **Immutability:** raw is write-once; corrections are new linked entries and the original is retained until deletion. Sanitized changes create a new sanitized digest and a new linked entry. Any manifest edit invalidates the signature and digest.

---

## 8. Provenance and independent review

### 8.1 Required provenance fields

Provider; exact native/child identity; market and offer class; exact method, literal target, and request digest; response digest and capture reference; client/runtime/collector revision and SDK version where applicable; NL egress verification and disposable database identity; UTC start/completion, clock offset/uncertainty, and monotonic elapsed; attempt serial, ledger entry, and scope/ceiling accounting; custody path and access-log reference; sanitized digest and review status.

### 8.2 Review roles and independence

| Role | Responsibility |
| --- | --- |
| Operator | Performs the bounded attempt and records raw provenance; may not be the sole reviewer. |
| Independent reviewer | Reviews identity, timestamp, class, source, and rejection without operating the attempt. |
| Second reviewer | Independent second review required before any affirmative or negative claim is published. |
| Custodian | Owns raw custody, access, and deletion. |
| Deletion supervisor | Verifies the deletion certificate. |

`review_status` is `not_started` and `signoffs` are `null` in the manifest. Publication is blocked until independent review and second review are recorded. No operator may review their own attempt as the independent reviewer. Any conflict invalidates the review. Evidence claims must cite the exact source artifact, native/child identity, class, UTC observation time, clock uncertainty, custody/digest reference, and review status.

---

## 9. X1–X9 operational gate classification

N3's N1–N11, P1–P11, and R1–R11 provider gates are all `BLOCKED_PENDING_OWNER_SIGN_OFF` (33 gates, 0 released). This runbook does not release them. The X1–X9 cross-source gates are classified as follows.

| ID | Requirement | N4 status | Outstanding | Blocks capture? | Owner action |
| --- | --- | --- | --- | --- | --- |
| X1 | Bind approved scopes to the exact private allowlist and sign its digest. | `OUTSTANDING_OWNER_SIGNATURE` | Owner signature on the private allowlist digest; binding of the signed manifest to the exact allowlist. | Yes | Owner signs the private allowlist and records its digest in the signed scope. |
| X2 | Record the frozen candidate matrix digest in the scope. | `RECORDED_BUT_BINDING_PENDING` | Recording the frozen matrix digest (`ac1d37ec…891d`) in the signed scope. | Yes | Owner records the frozen matrix digest in the signed scope. |
| X3 | Record the signed scoped manifest digest, with typed identity bindings. | `PENDING_SIGNATURE` | Owner signature and digest of this manifest. | Yes | Owner signs the final manifest and records its SHA-256. |
| X4 | Verify exact runner/app revisions, NL egress, disposable DB identity; run integrated preflight against the reviewed allowlist and exact scope. | `PENDING_INTEGRATED_PREFLIGHT` | Exact revisions; NL egress; disposable DB identity; integrated live preflight. Offline fixtures use mocked transport and supply no live readiness. | Yes | Run the integrated preflight on disposable infrastructure; record the receipt. |
| X5 | Identify owner, operator, independent reviewer, and custodian. | `PENDING_IDENTIFICATION` | Named owner, operator, independent reviewer, custodian, and deletion supervisor; conflict checks. No names are invented. | Yes | Owner names the roles and performs conflict checks. |
| X6 | Bind expiry and one absolute half-open 30-minute UTC slot per title; attach dated clock synchronization evidence with offset/uncertainty ≤5 s; combined span ≤10 min. | `WINDOWS_PROPOSED_ABSOLUTE_T0_AND_CLOCK_EVIDENCE_PENDING` | Absolute T0 binding; dated clock synchronization; per-title expanded bounds inside the slot. | Yes | Owner binds T0 after signing/preflight and attaches clock evidence. |
| X7 | Verify serial accounting, at most one in-flight attempt, ≥3 seconds between first-party sends or stricter limits, and Inception reconciliation before Dune. | `PROTOCOL_RECORDED_EXACT_SCOPE_VERIFICATION_PENDING` | Exact-scope runtime verification of accounting/ordering; Inception reconciliation receipt before any Dune attempt. | Yes | Verify runtime accounting/ordering; record Inception reconciliation before Dune. |
| X8 | Bind ceilings of 3 first-party GETs and 2 JustWatch attempts, zero retries/redirects/paid, subject to stricter reviewed limits. | `CEILINGS_PROPOSED_EXACT_SCOPE_APPROVAL_PENDING` | Exact-scope approval of ceilings; stricter source-specific limits. | Yes | Approve or revise ceilings in the signed scope; stricter limits prevail. |
| X9 | Verify current JustWatch runtime receipt, endpoint/operation binding, quota/accounting controls, manifest/database/expiry bindings, and clean read-only preflight; pin any separately authorized eligible reuse to its original clock/ledger. | `BLOCKED_RUNTIME_AUTHORIZATION` | Current JustWatch runtime receipt; endpoint/operation/quota/accounting binding; clean read-only preflight; manifest/database/expiry binding. | Yes | Resolve runtime authorization or prune the affected scope. Historical and mocked evidence supply zero runtime authority. |

**Overall:** `execution_ready: false`; no gate is released. The initial two-title batch and the remaining schedule are proposed only. Any attempt to begin before all gates are released and separately approved is itself a stop condition.

---

## 10. Initial two-title batch — exact order and ceilings

**Order: 1. Inception, then 2. Dune.** This order is mandatory.

| Order | Title | TMDb | Type | Year | Country | Slot | Panel rows | GET ceiling | JustWatch ceiling |
| ---: | --- | ---: | --- | --- | --- | --- | --- | ---: | ---: |
| 1 | Inception | 27205 | movie | 2010 | NL | `N4-S1` | E01, E02, E03, E04, E05, E08 | 2 (`E-C1`, `E-C2`) | 1 |
| 2 | Dune | 438631 | movie | 2021 | NL | `N4-S2` | E06, E07, E09 | 1 (`E-C3`) | 1 |

Batch A totals: **9 panel rows**, **7 comparison pairs**, **2 controls**, **3 first-party GETs**, **2 JustWatch attempts**, **zero retries/redirects/paid**.

**Ordering constraint:** `N4-S2` must not begin until `N4-S1` is reconciled and accepted. The Inception reconciliation must include E01–E05 and E08, the E-C1 and E-C2 scope results, the ledger entries, the raw/sanitized digests, and the independent review status. Only then may the Dune slot start. If Inception is incomplete, conflicted, or unreconciled, Dune does not start.

This is a proposed batch only. It is not authorized, and no attempt may be made until the gates, owner actions, and a separate exact-scope approval are satisfied.

---

## 11. Remaining cohort schedule — no execution authority

The remaining schedule contains 13 titles: five Batch B panel titles with proposed slots and eight out-of-panel cohort titles with review-only windows. Every entry is unauthorized.

### 11.1 Batch B — proposed, separate decision required

| Slot | Title | TMDb | Type | Year | Panel rows | Scope | GET ceiling | JustWatch ceiling | Status |
| --- | --- | --- | ---: | --- | --- | --- | ---: | ---: | --- |
| `N4-S3` | Breaking Bad | 1396 | series | 2008 | E10 | `E-C4` | 1 | 1 | proposed, separate decision |
| `N4-S4` | Dark | 70523 | series | 2017 | E11 | `E-C5` | 1 | 1 | proposed, separate decision |
| `N4-S5` | Stranger Things | 66732 | series | 2016 | E12 | `E-C6` | 1 | 1 | proposed, separate decision |
| `N4-S6` | The Platform | 619264 | movie | 2019 | E13 | `E-C7` | 1 | 1 | proposed, separate decision |
| `N4-S7` | The Holdovers | 840430 | movie | 2023 | E14, E15 | `E-C8` | 1 | 1 | proposed, separate decision |

Batch B proposed totals: **6 panel rows**, **0 Stage C pair IDs**, **5 first-party GETs**, **5 JustWatch attempts**, subject to a separate review and decision after Batch A review. Batch B rows have no Stage C pair IDs; they are not comparison pairs. A separate scope and decision are required.

### 11.2 Out-of-panel cohort — review only, no capture

These eight cohort titles have no panel row. They are included only to preserve the frozen 15-title cohort. They are **not** comparison pairs and are **not** capture-scoped by this plan. Any future collection would require a new scope and a separate decision.

| Cohort ID | Title | TMDb | Type | Year | Review window (UTC relative to T0) | Capture |
| --- | --- | ---: | --- | ---: | --- | --- |
| C01 | The Godfather | 238 | movie | 1972 | `[T0+08:00:00, T0+08:30:00)` | No capture |
| C03 | Parasite | 496243 | movie | 2019 | `[T0+09:00:00, T0+09:30:00)` | No capture |
| C04 | The Matrix | 603 | movie | 1999 | `[T0+10:00:00, T0+10:30:00)` | No capture |
| C08 | The Farewell | 565310 | movie | 2019 | `[T0+11:00:00, T0+11:30:00)` | No capture |
| C09 | Coherence | 220289 | movie | 2013 | `[T0+12:00:00, T0+12:30:00)` | No capture |
| C10 | Paddington | 116149 | movie | 2014 | `[T0+13:00:00, T0+13:30:00)` | No capture |
| C14 | The Office US | 2316 | series | 2005 | `[T0+14:00:00, T0+14:30:00)` | No capture |
| C15 | The Wire | 1438 | series | 2002 | `[T0+15:00:00, T0+15:30:00)` | No capture |

These review windows are optional cohort-review markers, not capture slots. They do not grant execution, do not create comparison pairs, and do not expand scope. The manifest's `remaining_schedule` has 13 entries: 5 proposed Batch B and 8 review-only out-of-panel titles.

---

## 12. Preflight

No capture step may begin until every preflight check passes. A single failed check stops the plan. Preflight is not a formality and cannot be waived by urgency. Offline fixtures with mocked transport exercise controls but supply no live readiness.

| ID | Preflight check | Required evidence | Pass condition |
| --- | --- | --- | --- |
| P1 | Manifest and private allowlist signed; X1/X2/X3 bound. | Signature, allowlist digest, manifest digest, scope binding record. | All three bindings present and verified. |
| P2 | Source decisions N1–N11 / P1–P11 / R1–R11 current and independent. | Dated source terms/access/extraction/retention/publication decisions; source review records. | No gate remains `BLOCKED_PENDING_OWNER_SIGN_OFF` for the selected scope, or the scope is formally pruned. |
| P3 | Exact runner/app/collector revisions, SDK version, NL egress, disposable DB identity. | Build revisions, runtime receipt, egress proof, disposable DB identity, no production credentials. | Exact revisions match the signed scope; egress is NL; DB is disposable and isolated. |
| P4 | Integrated preflight against the reviewed allowlist and exact scope. | Preflight receipt, clean read-only result, no production writes. | All controls pass; no attempt is spent; no production write occurs. |
| P5 | T0 bound; dated clock synchronization; offset and bounded uncertainty. | Clock receipt, measured offset, uncertainty ≤5 s, UTC host clock, monotonic elapsed. | T0 is set after signing/preflight; uncertainty ≤5 s; all bounds can fit the slot. |
| P6 | Custody access list, encryption, write-once, deletion supervisor. | Custody roster, key/access policy, immutability configuration, deletion certificate plan. | Named readers only; no conflicts; raw/sanitized separation verified. |
| P7 | JustWatch current runtime receipt, endpoint/operation/quota/accounting binding, clean read-only preflight. | Runtime receipt, endpoint/operation binding, quota state, ledger state, no 503 retry behavior. | Current binding matches the approved payload; quota/accounting are clean; no uncontrolled retry. |
| P8 | Serial accounting, one in-flight, ≥3 s between first-party sends, Inception-before-Dune, no unrecorded attempts. | Accounting config, ledger template, reconciliation receipt for Inception. | Runtime enforces the ceiling and ordering; no unrecorded attempt path exists. |
| P9 | Evidence rules, affirmative negative definition, rejection R1–R16, expiry/retention. | Signed rule set, reviewer checklist, sanitizer allowlist. | Rules are loaded and active; no rule is missing or overridden. |
| P10 | Stop conditions, abort/quarantine, owner/reviewer availability. | Stop checklist, quarantine procedure, named contacts. | All required people are available to stop and quarantine. |
| P11 | Independent reviewer and second reviewer named/conflict-checked. | Reviewer roster, conflict checks, sign-off slots. | Independence is documented; no operator reviews own attempt. |
| P12 | Separate exact-scope approval and live-capture decision. | Signed scope, owner approval, explicit go/no-go. | Approval exists and covers only the selected rows/scopes. |
| P13 | No live capture authorized until P1–P12 pass. | Go/no-go record. | No live capture occurs on a failed or incomplete preflight. |

If P1–P12 are not all satisfied, the correct action is to stop, record the blocker, and report it. Do not start with a “small” attempt.

---

## 13. Execution procedure — only if a separate authorization exists

This section is a proposed procedure. It is not an instruction to act now. No step is authorized by this runbook.

For each authorized slot, in order:

1. **Re-check gates:** X1–X9, N/P/R gates, owner sign-off, and the separate exact-scope approval. If any gate is not released, stop.
2. **Bind/verify T0 and clock:** confirm T0, the slot, the expanded bounds, the ≤5 s uncertainty, and the ≤10-minute span. If the clock is unverified or the span would exceed 10 minutes, stop.
3. **Confirm the exact scope:** one GET per capture scope, exact typed title, exact provider/child identity, NL, exact offer class, no retries/redirects/paid. Confirm the ledger has capacity and no unrecorded attempts.
4. **Execute the bounded read only:** exact approved transport and target; no pagination, fallback transport, retry, redirect follow, purchase/rental, authenticated playback, or live-capture expansion. Record start/completion, clock, response digest, and ledger entry.
5. **Sanitize:** derive sanitized evidence from the raw artifact; bind raw and sanitized digests; do not include raw payloads in sanitized evidence.
6. **Review:** independent reviewer and second reviewer. No publication without both. Record any rejection R1–R16.
7. **Reconcile:** compare the scope result against every row in the scope; identify missing classes as `unknown` or row-specific affirmative negative only if the evidence supports it. Do not infer a class from another class or from JustWatch alone.
8. **Complete the slot:** verify ledger totals, digests, custody, review, and the slot span. Only then proceed to the next slot.
9. **Inception gate:** before any Dune attempt, the Inception slot must be reconciled and accepted. If not, stop.
10. **Batch B gate:** Batch B requires a separate review and decision after Batch A review. Do not use Batch A approval as Batch B approval.

If a step cannot be completed exactly, stop the row/scope, quarantine, and report. Do not retry to obtain a different result.

---

## 14. Stop conditions, abort, and quarantine

Stop immediately, do not retry, and do not proceed to the next slot if any of the following occurs:

- Any X1–X9 gate, N/P/R gate, owner sign-off, or separate exact-scope approval is missing, expired, or not released.
- T0 is unbound, clock offset/uncertainty exceeds 5 seconds, the expanded span exceeds 10 minutes, or any bound falls outside the slot.
- Attempts exceed the per-title/scope ceiling; more than one attempt is in flight; sends are closer than 3 seconds (or a stricter limit); or any unrecorded attempt occurs.
- Any retry, redirect/follow, paid request, purchase/rental transaction, authenticated playback, login bypass, non-approved transport, pagination, fallback transport, live-capture expansion, or production/retained write occurs or is attempted.
- Any identity/market/provider/class mismatch, including unresolved `latestYear` or wrong parent/child relationship.
- Any negative evidence is empty, generic, stale, ambiguous, or not attributable; or the evidence is nonaffirmative where a positive/negative claim is required.
- Any contradiction or unresolved conflict remains without documented adjudication.
- Any custody, access, hash, sanitized/raw separation, or deletion-rule failure occurs; any digest does not verify.
- Any review, second review, or owner sign-off is missing, conflicted, or late.
- Source terms are stricter than the plan or prohibit retention/publication.
- Any unexpected status, truncated/shell-only response, login wall, CAPTCHA, or ambiguous result occurs.
- Any required person is unavailable to stop and quarantine.

**On stop:** freeze the row/scope; do not retry; preserve raw and ledger evidence; record the stop reason, timestamps, clock, attempt serial, and digest; quarantine the material; notify the owner and independent reviewer; reconcile the ledger; and delete only under the approved retention/deletion procedure with a deletion certificate. Report the stop and its effects; do not close the batch or claim eligibility.

---

## 15. Reconciliation and reporting

Reconcile at three levels: scope, row, and slot.

- **Scope:** one exact GET per scope; row count; offer classes present; classes absent; no extra GET; request/response digests; ledger entry; raw custody reference; review status.
- **Row:** typed identity; provider/child; NL; offer class; planned and actual UTC observation; clock offset/uncertainty; expanded span; classification (positive / affirmative_negative / contradictory / unknown / not_captured); negative-evidence reference if applicable; rejection code if any; review status; sanitized digest.
- **Slot:** window, target band, expanded bounds, span, attempts, ledger, ordering (Inception before Dune), reconciliation receipt, and whether the slot completed or stopped.

Proposed totals, if everything were executed (it is not): 8 first-party GETs, 7 JustWatch attempts, 15 panel rows, 7 comparison-pair rows, 2 controls, 0 frozen eligible pairs. Any actual totals must come from the ledger, not from this document.

**Rates:** with zero eligible pairs, all rates (accuracy, precision, recall, FPR, FNR, display retrieval, price agreement) remain `UNDEFINED`. Do not calculate a rate from a zero or undetermined denominator. If fresh evidence produces a denominator, report the numerator, denominator, definition, and date; do not present a rate without the frozen baseline comparison.

**Index separation:** keep JustWatch index claims and application advertisement claims separate. Report `SAME_SOURCE_ECHO` where applicable. Do not count an app projection of JustWatch as independent first-party corroboration. Compare each index separately with the first-party evidence.

**Entitlement and playback:** remain `untested`. The plan observes public advertised documents only; it does not test entitlement, playback, purchases, rentals, or authenticated access. Any claim that a user can watch is out of scope and unsupported.

**Evidence claims:** every claim must cite the exact source artifact, native/child identity, offer class, UTC observation time, clock uncertainty, custody/digest reference, and review status. No claim may rest on an expired slot, a mocked fixture, a historical observation, an unverified index row, or a nonaffirmative negative. If the evidence is insufficient, report `unknown` with the reason.

---

## 16. Evidence requirements and acceptance

Acceptance requires, for each row:

- Exact typed identity, provider/child identity, NL market, and offer class.
- A UTC observation inside the approved slot, with clock offset/uncertainty and expanded span within limits.
- An affirmative positive or affirmative negative; otherwise `unknown`.
- A valid source reference and digest; raw/sanitized separation; custody entry.
- Independent review and second review where a claim is published.
- No R1–R16 rejection; if any applies, the row is rejected and quarantined.
- A ledger entry and reconciliation receipt.
- A retention/deletion deadline and, at the end, a deletion certificate.

No acceptance may rely on: an expired slot; a mocked fixture; a historical observation; a JustWatch-only absence; a generic error; a login wall; a CAPTCHA; a shell-only/truncated response; an unverified clock; an attempt outside the ceiling; an unapproved transport; a production write; or a sign-off from a conflicted reviewer. If acceptance cannot be documented, the row remains `unknown` or `rejected`, not eligible.

---

## 17. Owner actions required before any execution

| ID | Owner action | Gate/blocking |
| --- | --- | --- |
| O1 | Sign this manifest and the private allowlist digest; bind X1, X2, and X3. | Blocks all capture. |
| O2 | Designate owner, operator, independent reviewer, second reviewer, custodian, and deletion supervisor; perform conflict checks. | X5; blocks all capture. |
| O3 | Provide current, dated source terms and independent source decisions for NL Netflix, Prime Video, and Rakuten TV, including extraction, retention, and publication. | N/P/R gates; blocks all capture. |
| O4 | Approve or revise the ceilings; make the separate Batch B decision or prune Batch B. | X8; Batch B only. |
| O5 | Bind T0 after signing and preflight; attach dated clock synchronization evidence with measured offset and uncertainty ≤5 s. | X6; blocks all capture. |
| O6 | Run the integrated preflight against the reviewed allowlist and exact scope with exact revisions, NL egress, and disposable DB identity; record the receipt. | X4; blocks all capture. |
| O7 | Resolve or prune N1–N11, P1–P11, R1–R11, and X9 runtime authorization/current JustWatch receipt. | Provider gates and X9; blocks all capture. |
| O8 | Decide whether to proceed with the initial two-title batch, stop, or prune; do not execute until then. | Separate approval; blocks all capture. |
| O9 | Review and independently second-review any sanitized evidence before publication; no publication without sign-off. | Review rule; blocks publication. |
| O10 | Record manifest and artifact digests in the append-only ledger and issue deletion certificates at the applicable deadlines. | Custody/retention; blocks closure. |

No owner action in this table is performed by this runbook. This runbook is unsigned and does not act as any approval.

---

## 18. Blockers and unresolved unknowns

**Blockers:**

| ID | Description | Blocks capture? |
| --- | --- | --- |
| B1 | N3 found 0 of 15 frozen panel rows eligible: 7 outside_window Stage C pairs, 2 unassigned_control Batch A rows, 6 no_historical_index_pair Batch B rows. | Yes. |
| B2 | All N1–N11, P1–P11, and R1–R11 provider gates are `BLOCKED_PENDING_OWNER_SIGN_OFF`. | Yes. |
| B3 | X1/X3 signatures, X4 integrated preflight, X5 role identification, X6 T0/clock evidence, and X9 runtime authorization remain outstanding; X2/X7/X8 are only partially recorded. | Yes. |
| B4 | No source-specific access, extraction, retention, or publication decisions are substantiated for NL Netflix, Prime Video, or Rakuten TV; historical access supports feasibility only. | Yes. |
| B5 | Owner, operator, independent reviewer, custodian, and deletion supervisor are not identified; names must not be invented. | Yes. |
| B6 | No current JustWatch runtime receipt, endpoint/operation/quota binding, or clean read-only runtime preflight exists; the fixed runtime rejects Stage E first-party scopes and can retry HTTP 503. | Yes. |
| B7 | No absolute T0 and no dated clock synchronization evidence are bound; windows are relative only. | Yes. |
| B8 | Source terms may impose stricter extraction, retention, publication, or rate limits; none are reviewed here. | Yes. |
| B9 | Some native/child identities, Rakuten plan/time fields, and localized labels remain unverified or unreviewed; only frozen recorded values are reproduced. | Yes. |
| B10 | This manifest grants no execution authority and no live capture; any future execution requires a separate signed scope and exact-scope owner approval. | Yes. |

**Unknowns (remain explicit):**

| ID | Item | Status |
| --- | --- | --- |
| U1 | Current provider terms, retention, and publication decisions for NL Netflix, Prime Video, and Rakuten TV | unknown |
| U2 | Named owner, operator, independent reviewer, custodian, deletion supervisor | unknown_by_policy_not_invented |
| U3 | Absolute T0 and measured clock offset/uncertainty | not_captured |
| U4 | Integrated live preflight result on disposable infrastructure with exact revisions and NL egress | not_run |
| U5 | Current JustWatch runtime receipt, quota, endpoint/operation binding, and ledger state | unknown |
| U6 | Whether each frozen historical document still serves its exact classes today | unknown |
| U7 | Exact private allowlist bindings for all capture scopes | pending |
| U8 | Rakuten `plan_id` and `starts_at`/`ends_at` without Worker C product review | unknown |
| U9 | Whether E08/E09 have explicit full-film zero-payment or full-feature zero-payment ad-funded offers | unknown |
| U10 | Whether the proposed Batch B ceilings remain acceptable | separate_decision_required |
| U11 | Whether any out-of-panel cohort title should ever be in a Stage E comparison | not_applicable_no_panel_row |
| U12 | Exact current UI label for the frozen `max_amazon` Prime channel add-on | frozen_slug_retained |

If a requirement cannot be satisfied from existing evidence and permitted public documentation, report the blocker. Do not invent provider terms, retention limits, identities, T0 values, clock measurements, or evidence.

---

## 19. Change control and attestation

- This runbook and the companion manifest are a **proposal**. They are **unsigned** and grant no authority.
- Any change to T0, a window, an offer class, a provider/child identity, a ceiling, a gate status, a retention limit, or the manifest requires a new signed version, fresh preflight, and re-baselining. Do not edit a signed artifact in place.
- The manifest omits its own self-digest because it would change the file. After final edits, compute the SHA-256 of the exact final bytes, sign with the owner's authorized key or process, and record the digest in the append-only custody ledger. Any later edit invalidates the signature and digest.
- No merge, deployment, activation, closure, production write, retained write, or live capture is authorized by this runbook or the manifest.
- Attestation: the preparer has not executed any capture, collected no evidence, made no provider request, and written no production/retained data. The frozen evidence remains 0/15 eligible, with 0 confirmed negatives and `UNDEFINED` rates.

---

## Appendix A — Panel reference table

See the table in §5. The manifest `comparison_panel` is the authoritative machine-readable copy and preserves every frozen field, including `prior_observation_id`, `stage_c_pair_id`, `evidence_rule`, `row_classification`, and `frozen_eligibility`.

## Appendix B — Source references and hashes

See §2. The manifest's `evidence_claims.source_references` repeats these references with the same hashes. No evidence claim is made by this document.

## Appendix C — Signing and digest procedure

1. Freeze the final manifest and runbook text; make no further edits after signing.
2. Compute `sha256sum` over the exact final bytes of the manifest.
3. Record the digest in the append-only custody ledger, with the signer identity, timestamp, and the exact file path.
4. Sign the manifest with the owner's authorized key or approved signing process; verify the signature before use.
5. If any byte changes, recompute the digest, re-sign, and update the ledger. The prior signature/digest remains in the ledger as a historical entry; do not overwrite it.
6. Do not include the manifest's own SHA-256 inside itself. That is why the manifest records `"manifest_sha256": "omitted_self_referential"`.

## Appendix D — Effective route

See §3. Reported by Orca/Pi: `nousfree/upstage/solar-mini4:free`, provider `omniroute`, reasoning level `off`, Orca app `1.4.294`, agent session `8d1e9833-594f-4a77-a4ae-2b10493ccae7`. These are runtime-reported values, not independent provider attestations.
