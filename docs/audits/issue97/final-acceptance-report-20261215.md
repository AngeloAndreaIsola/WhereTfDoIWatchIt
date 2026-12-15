# Issue #97 final acceptance report · 2026-12-15

The representative NL assessment is complete at PR #262 head `81735396b6a40c05d3425eac0d9c33ddd5d13ede`. The December local diagnostic collected **15/15 typed titles** in **21 transmitted JustWatch attempts** for **$0**. Eight of nine selected storefront rows were independently judged, including one match with a year-label variance. The channel repair raised app agreement from **1/7 to 7/7** on the clean panel. The cohort replay still exposes **33 confirmed application omissions** in supported services. [Issue #97](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/issues/97) · [PR #262](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/pull/262)

The seven block quotes reproduce the original Phase 5 checklist from the read-only issue body. The dispositions refer to the bounded local diagnostic, the independent December panel, and the isolated application replay at the recorded revisions. All observation times below are UTC.

## 1. JustWatch scope, limits, preflight and ledger

> - [ ] Publish the exact JustWatch scope, available quota/rate evidence, current runtime-gate status, preflight result, attempt ledger totals and stop or retry outcomes. No separate written upstream permission reference is required as a #97 acceptance artifact.

**Met for the December local diagnostic.** The exact capture scope was NL, the 15 typed titles listed below, and five separately counted season lookups for Dark, Stranger Things, The Office (US), The Wire and Breaking Bad. The self-hosted direct client sent POSTs to `https://apis.justwatch.com/graphql`, using `GetSearchTitles` (**16 transmitted attempts**, including the lost Breaking Bad search) and `GetTitleNode` (**5 transmitted attempts**) — **16 searches + 5 season lookups = 21 transmitted attempts total** (Correction 2026-12-15: earlier drafts conflated invocation-ledger segments (canary 2 + cohort 17 + BB recovery 2) with transmitted sends; the transmitted count is 21). The prior [PR #86](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/pull/86) fixed experiment retains its two-movie, search-only scope, three attempts per title and six overall (PR #86 fixed experiment; `retries=1` there means **one attempt total per operation slot, not one additional retry** — Correction 2026-12-15). The December local runs used their own development diagnostic scopes and ledgers. [Local diagnostic policy](../../../backend/availability/services/source_permissions.py#L302) · [Fixed experiment and preflight](../../operations/issue97_justwatch_collection_preflight.md)

- **Runtime gate and preflight.** The retained December run records show `selfhosted` egress, DEBUG/open development mode, zero-cost admission, an explicitly disposable PostgreSQL target and no Notte credentials. The canary's initial checks passed for the `db-test` configuration, database and role identity, enabled JustWatch source and unused diagnostic budget. Cohort recovery retained and reconciled the initial three reservations, and the separate Breaking Bad recovery recorded a verified disposable database and role and a fresh two-send ledger. Reservations used `local-dev:justwatch-nl`. That receipt is local-only, NL/search-and-seasons, capped at 40 requests per diagnostic window, valid for 12 hours from the initial reservation, with a five-second minimum interval. The local run records show those December windows have elapsed. The strict/HMAC route remains gated. The separate read-only Stage D trial was `blocked`, and the reviewed material supplies no current strict runtime receipt, upstream quota balance, effective upstream rate policy or successful strict preflight for a current target. Any new strict capture or cutover requires those operational decisions and checks. [Local receipt and strict gate](../../../backend/availability/services/source_permissions.py#L302) · [Stage D preflight result](stage-d-runtime-authorization-verification.md)
- **Pacing and outcomes.** Requests were serialized, with no concurrent request burst and at least five seconds between reservations under the local guard. The two-title canary client allowed one eligible retry per operation and used none. No extra automatic HTTP retries are recorded in the cohort/recovery totals. The separate re-observation of Breaking Bad was charged as a new search after a local runner crash. The archived ledger snapshots show no HTTP denial or active rate-limit stop. The upstream quota class, balance and rate limits remain **UNKNOWN**. Free direct transport is the observed cost class. [Transport reservation and stop handling](../../../backend/availability/sources/justwatch_transport.py#L197) · [B4 request and cost notes](metrics-assessment-b4-20261215.md)

| December activity | Transmitted | Reserved | Result |
|---|---:|---:|---|
| Two-title canary | 2 | 2 | One successful search each for Inception and Dune. Their reused copies cost zero additional sends. Canary provenance records `cost_class=free`. |
| Cohort (\`reuse18`) | 17 | 17 | Initial three comprise the lost Breaking Bad search, Dark search and Dark season lookup. The resumed segment added 11 searches and three season lookups. The ledger advanced 3→17, so the 17 already include the first three. `FAILED_PARTIAL` preserves the crash and the unusable response. Recorded cost $0. |
| Breaking Bad recovery | 2 | 2 | One search and one season lookup under a two-send ceiling. Both passed and the capture recovered the existing 15th slot. Recorded cost $0. |
| **Aggregate** | **21** | **21** | **16 searches + 5 season lookups, $0**. The aggregate combines separate local ledgers. |
| Application replays and this consolidation | **0** | **0** | Mock operations are counted separately below. This task made the requested read-only GitHub metadata checks and incurred $0. |

December collection transmitted zero Notte, Watchmode or Streaming Availability requests. The JP provider verification has 55 attempt records and seven skipped rows, covering 50 distinct attempted provider URLs plus cross-checks. The exact low-level storefront request count for the JP run, NL sessions and B3 browsing was unrecorded. The NL and B3 sessions reused their JustWatch legs and added zero JustWatch requests. B3 records attempts on two storefront legs and $0 API fees. November's distinct ledger records three of six Notte collection invocations (including one failed Inception call and its retry) and one of three validation invocations (failed before the browser session). Its internal JustWatch HTTP attempt count remains **UNKNOWN**. [B4 accounting](metrics-assessment-b4-20261215.md) · [B3 execution](b3-execution-results-20261215.md) · [November invocation ledger](jw-canary-2026-11-24-evidence/sanitized/attempt_accounting.json)

## 2. Fresh 15-title collection and sanitized snapshot

> - [ ] Publish the fresh collection report and sanitized offer snapshot for the 15-title cohort, with coverage, gaps, provenance and UTC timestamps.

**Met.** The collection covers **10 movies and five series**, with observations for 14 titles returning offers and Coherence returning a valid typed empty result. The composition is two original canary observations, 12 usable new cohort searches, and one recovered Breaking Bad search. Coherence contributes coverage only. The sanitized December snapshot retains **62 title-level and 84 season-level JustWatch offer records**, across 27 season nodes. The snapshot preserves typed identity, release year, market, raw package and monetization tokens, presentation type and original observation time. Its title and season sections are separate. [Corrected cohort](../stage2b/nl_pilot_cohort_20261122_v2.csv) · [P4A sanitized machine-readable snapshot and baseline app output](phase4-app-output-p4a-20261215.json)

All rows below were observed December 14 in NL. The season column counts retained offers across the separately captured season nodes. The machine-readable snapshot carries the individual season observations and raw offer classes. The recovery contributes two title offers and ten season offers.

| Title · typed TMDb key | JustWatch ID | Title observation UTC | Title offers | Season offers |
|---|---|---|---:|---:|
| Inception · `movie/27205` | `tm92641` | 18:08:53.966188 | 8 | — |
| Dune · `movie/438631` | `tm305113` | 18:08:58.931380 | 7 | — |
| Dark · `series/70523` | `ts55668` | 19:00:43.743604 | 1 | 3 |
| Breaking Bad · `series/1396` | `ts4` | 19:13:38.684114 | 2 | 10 |
| Stranger Things · `series/66732` | `ts38796` | 19:02:23.281980 | 1 | 5 |
| The Platform · `movie/619264` | `tm824398` | 19:02:33.158546 | 1 | — |
| The Holdovers · `movie/840430` | `tm1261131` | 19:02:38.219011 | 5 | — |
| The Godfather · `movie/238` | `tm155580` | 19:02:43.263998 | 5 | — |
| Parasite · `movie/496243` | `tm414170` | 19:02:48.240900 | 6 | — |
| The Matrix · `movie/603` | `tm10` | 19:02:53.215792 | 8 | — |
| The Farewell · `movie/565310` | `tm445971` | 19:02:58.267933 | 4 | — |
| Coherence · `movie/220289` | `tm165603` | 19:03:03.244654 | 0 | — |
| Paddington · `movie/116149` | `tm140389` | 19:03:08.180823 | 5 | — |
| The Office (US) · `series/2316` | `ts22138` | 19:03:13.201541 | 7 | 56 |
| The Wire · `series/1438` | `ts22047` | 19:03:23.297611 | 2 | 10 |
| **Total** | | | **62** | **84** |

The following SHA-256 digests were verified from the local files. Restricted paths are relative to the quota-scout custody root. The P4A JSON is the sanitized reviewable snapshot in its sibling worktree. Credentials, account data and private provider payloads stay in restricted custody. The source summaries lack complete ranked search responses and fields such as raw offer IDs, package node IDs, prices and availability windows. [P4A snapshot methodology](phase4-app-output-p4a-20261215.md#replay-method-and-boundaries) · [B1 source provenance](final-reconciliation-b1-20261215.md#custody-and-comparison-inputs)

| Record | SHA-256 |
|---|---|
| P4A `phase4-app-output-p4a-20261215.json` | `58c7c3992100e2c3cddf53a8a7e15eb01af57784e79bfb608ca47479165398a6` |
| `issue97-canary-20261213/evidence.json` | `e4b0c988b36f3dfe31e1771c2f513e29180927c8e8db380b8a24963359090ee5` |
| `issue97-cohort-reuse18-20261214/evidence.json` | `5f388729c73deae02297c5e63b891816ffdaf93e6fb034a10d76001648b27bbf` |
| `issue97-bb-recovery-20261214/evidence.json` | `44f4bb05f0a2b5bf71c779864e656303c4a1f79c6206a69a62351798038b47e2` |

## 3. Exact revisions, reproducibility and hosted verification

> - [ ] Record the exact baseline revision, disposable PostgreSQL environment, reproducible commands and test results with credentials and user data excluded.

**Met.** The baseline was `0f25c5ffa4b4882af5cf9c5324db2a291927e656` (the merge of #261). PR #262's verified head is `81735396b6a40c05d3425eac0d9c33ddd5d13ede`, based on `master`. At review it was open, mergeable, clean and out of draft. The reports record the baseline and repaired replays on disposable PostgreSQL **16.15**, with `test_wtdwi_test`, role `wtdwi_test` and tracker migration `0065`. The test backend and PostgreSQL images were cached, the source mount was read-only, and the isolated internal Docker network and tmpfs database exposed zero ports. The collection target `wtdwi_test` and the replay test database have separate roles in the evidence. [P4A replay](phase4-app-output-p4a-20261215.md#replay-method-and-boundaries) · [PR #262 fix report](phase4-fix-report-20261215.md) · [PR #262](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/pull/262)

Recorded reproduction commands and outcomes are below. The Phase 4 fix report gives the seven-module invocation and temporary harness path for the 190-test run. For the December replay, P4A documents how to reconstruct the local transport from the pinned input JSON, bootstrap default providers, run the normal refresh path and call the typed detail API. The replay serves one mocked `GetProviders`, 15 mocked searches and five mocked season lookups. P4A separately ran two single-offer searches and one enabled-provider probe (one simulated provider lookup and one search). Both cohort runs compared DB keys to `source_reported_offers` on 15 title reads and 27 season reads, all HTTP 200, at the replay clock `2026-12-15T12:01:20Z`. The captures preserve original source times separately from replay persistence times. [A3 reconciliation](final-acceptance-97-reconciliation-20261215.md) · [A5 replay](final-acceptance-97-replay-20261215.md) · [Baseline and focused probes](phase4-app-output-p4a-20261215.md) · [Repaired replay](phase4-fix-report-20261215.md#default-setup-december-replay)

```sh
./scripts/test-backend-isolated.sh tracker availability -v 2
./scripts/test-backend-isolated.sh \
  availability.tests.test_issue97_stage_e_app_replay \
  tracker.tests.test_issue97_availability_contract \
  availability.tests.test_issue97_stage_d_runner \
  availability.tests.test_issue97_stage_e_adjudication -v 2
sh <local-harness-dir>/offline-pg.sh manage.py test --noinput -v 2 \
  availability.tests.test_justwatch_channel_offers
```

- A3 reported 4,259 tests run with two skips. A5 reported 88 passing tests including current and last-known provider evidence. The two channel regressions failed as intended on the base, then passed in the repair report's 190-test run on the change. These local runs and replays are attributed to their source reports. This consolidation independently verified custody digests and CI metadata.
- I verified [hosted CI run `49541112584`](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/actions/runs/49541112584) directly with `gh run view` and matched all job IDs to `gh pr view 262`. Run attempt 1 was triggered by `pull_request`, recorded the full head SHA above, and completed **success** at **2026-12-15 12:38:20Z**.

| CI job | Status / conclusion | Verified completed steps | Completed UTC |
|---|---|---|---|
| [Backend Tests · 152530244935](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/actions/runs/49541112584/job/152530244935) | completed / success | PostgreSQL containers, migration consistency, database migrations, backend tests | 12:38:19 |
| [Frontend Lint, Build & Test · 152530245606](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/actions/runs/49541112584/job/152530245606) | completed / success | lint, application build, frontend tests | 12:36:17 |
| [Browser Extension Build, Typecheck & Tests · 152530245381](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/actions/runs/49541112584/job/152530245381) | completed / success | typecheck, tests, installable package build and packaged Manifest V3 validation | 12:34:49 |

## 4. Independent reconciliation

> - [ ] Publish the independent reconciliation with pair-level evidence, provenance decisions, comparison window and access/playback limits.

**Met for the selected advertised-offer panel.** Compare exact title/type, NL market, service/package, class and time. The independent side is the official NL storefront seen signed out. The December window is **72 hours** ordinarily and **24 hours** for fast-churn checks. Each of the eight judged pairs passed both windows. The Prime notes supply the Dec 14 evening session bounds (~21:00–23:53) and the Wire completion by the Dec 15 08:55 follow-up. Those summaries lack exact per-row provider timestamps. The December JustWatch capture, its reuse, and app output sourced from it are `SAME_SOURCE_ECHO` for independence purposes. [B1 pair reconciliation](final-reconciliation-b1-20261215.md) · [B2 identity adjudication](paddington-identity-b2-20261215.md) · [B3 capture](b3-execution-results-20261215.md)

| Pair · typed identity | NL service / class | Dec 14 JustWatch UTC | Independent storefront UTC and class evidence | Pair verdict |
|---|---|---|---|---|
| C02 Inception · `movie/27205` | HBO Max via Prime · `max_amazon / addon` | 18:08:53.966188 | Dec 14 evening · Prime NL HBO Max subscription option | **MATCH** |
| C03 Dune · `movie/438631` | HBO Max via Prime · `max_amazon / addon` | 18:08:58.931380 | Dec 14 evening · Prime NL HBO Max option under more ways to watch | **MATCH** |
| C04 The Matrix · `movie/603` | HBO Max via Prime · `max_amazon / addon` | 19:02:53.215792 | Dec 14 evening · Prime NL title subscription path names HBO Max | **MATCH** |
| C05 Paddington · `movie/116149` | HBO Max via Prime · `max_amazon / addon` | 19:03:08.180823 | Dec 14 evening · Prime NL monthly channel option, display year 2015 vs retained 2014. B2 confirmed the work using stable IDs on the index side, matching cast, director and synopsis. | **MATCH-WITH-VARIANCE** |
| C06 The Wire · `series/1438` | HBO Max via Prime · `max_amazon / addon` | 19:03:23.297611 | Dec 15 by 08:55 · Prime NL S1 revisit completed the series-level subscription evidence | **MATCH** |
| C07 The Godfather · `movie/238` | SkyShowtime via Prime · `skyshowtime_amazon / addon` | 19:02:43.263998 | Dec 14 evening · Prime NL explicitly names SkyShowtime as a subscription option | **MATCH** |
| C08 The Office (US) · `series/2316` | SkyShowtime via Prime · `skyshowtime_amazon / addon` | 19:03:13.201541 | Dec 14 evening · Prime NL US series detail identifies SkyShowtime as an alternative to Prime or purchase | **MATCH** |
| B3 Inception · `movie/27205` | Netflix · `netflix / subscription` | 18:08:53.966188 | Dec 15 11:53 · Netflix NL title `70131314`, correct film and advertised subscription | **MATCH** |
| B3 Dune · `movie/438631` | Rakuten TV · `rakuten_tv / rent` | 18:08:58.931380 | Dec 15 11:51 · NL proxy denial wall, capture stopped, rent class unobserved | **MANUAL_PENDING** |

The separately owner-attested Dune/Rakuten NL **buy** option was recorded at `2026-12-15T12:01:20Z`. The retained index and app each carry a Rakuten rent row and no corresponding Dune buy row. The owner statement supplies no verdict on rent and remains outside the nine-row panel counts. The C01 Prime-included contrast, direct Max/SkyShowtime, separate store actions and the Wire season revisit beyond its original series row add no scored pairs. The retained B3 rent index leg can support a new timestamped first-party NL rent verdict through **Dec 17 18:08:58.931380 UTC** under the 72-hour rule, or **Dec 15 18:08:58.931380 UTC** where the 24-hour rule applies. A later judgment would need a separately authorized fresh index observation. [B1 exclusions](final-reconciliation-b1-20261215.md#excluded-legs-and-variance) · [B4 post-B3 assessment](metrics-assessment-b4-20261215.md#update--b3-execution-on-2026-12-15)

| Independent evidence in restricted custody | Verified SHA-256 |
|---|---|
| `issue97-verification-20261214/panel-results-20261215.md` | `9b019a8fe9af9748a2c65702dbcf41d07d53c5b08e3deef9866f5f7cc08960f7` |
| `issue97-verification-20261214/results.json` (JP run) | `b613dc2cd77d91cc07581e26dd5dd6bbaaad55a36d5b2baeb13aa95634e3158e` |
| `issue97-paired-20261215/row2_inception_netflix.json` | `ea9a24da3675b34b0fb110b908e31a1c71e0399565caa79773917448fa949c93` |
| `issue97-paired-20261215/row1_dune_rakuten.json` | `ca3f8801507d90de48ba75abf16c618acab84950e44d80be338dbc318c0e1d33` |
| `issue97-paired-20261215/owner-attestation-dune-rakuten.json` | `76bba85466876b2185fb4c0fcb8a60c939adf1c31a38cb29cff2448462609972` |

## 5. Agreement, conflict, unknowns and metric limits

> - [ ] Publish agreement, conflict, unknown and needs-recheck counts, supported accuracy metrics and their limitations.

**Met.** The independent panel has **nine tracked rows across seven of 15 titles**. The clean eligible sample is **7 MATCH / 0 MISMATCH**. The eight judged cases comprise those seven plus **1 MATCH-WITH-VARIANCE**. The ninth is **1 unknown and needs recheck** (Rakuten rent). Of 62 title-level inventory rows, 53 sit outside the nine tracked rows. Consequently **54/62** lack a judged comparison in this reconciliation, including the pending rent row. The 26-check panel plan and its optional extensions were capture priorities. The original issue specifies selected observations and explicit exclusions, with no fixed minimum count per provider or class. [B4 panel accounting and B3 update](metrics-assessment-b4-20261215.md) · [Earlier panel scoring](../issue97-103/final-acceptance-97-panel-scoring-20261215.md) · [Issue #97, Phases 3–4](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/issues/97)

| Same retained input, default app setup | Baseline `0f25c5f` | PR #262 `8173539` |
|---|---:|---:|
| Persisted and presented / 146 retained offers | 85 (29 title + 56 season) | 106 (36 title + 70 season) |
| Seven clean independent pairs | 1 AGREE, 0 DISAGREE, 6 APP-MISSING | 7 AGREE, 0 DISAGREE, 0 APP-MISSING |
| C05 year variance | Channel absent | Correct channel and class present, 2014/2015 variance retained |
| Dune / Rakuten rent | App rent present, manual pending independently | App rent present, manual pending independently |

The seven clean app comparisons measure agreement for **selected advertised positives**. Eligible affirmative negatives number **zero**. Cohort accuracy, precision, recall and false-negative rate are **UNDEFINED**. Empty searches, blocks, and app retrieval omissions yield no confirmed negative about first-party availability. The 33 confirmed omissions below measure source-to-app retrieval defects against the retained inventory. Personal entitlement and playback were untested. Catalogue-wide accuracy remains unestablished. [P4A output](phase4-app-output-p4a-20261215.md) · [PR #262 output](phase4-fix-report-20261215.md#default-setup-december-replay)

## 6. Confirmed defects, reproductions, fixes and follow-ups

> - [ ] Publish the confirmed defect list and linked reproductions, fixes and follow-ups. Put code changes in a focused draft PR.

**Met.** The focused repair in PR #262 is at its reviewed merge-ready stage. On the baseline, the default resolver skipped a mapped HBO Max channel (max_amazon`), and the missing `amazonskyshowtime` alias dropped the SkyShowtime channel. Enabling only the HBO Max channel reproduced a third symptom: a stored `subscription` where the expected advertised class was `addon`. The PR maps `amazonskyshowtime` to `skyshowtime_amazon`, registers its Prime parent, resolves known channels at ingest with catalogue activation still opt-in, and shares the verified-channel `FLATRATE` → `addon` classifier between production and replay. The post-fix replay restores 21 offers (10 HBO Max and 11 SkyShowtime, seven title and 14 season). Existing older observations retain their stored classes until refresh. Dedicated SkyShowtime channel catalogue partition support still needs a verified filter `shortName`. [Baseline diagnostic probes](phase4-app-output-p4a-20261215.md#missing-rows-and-class-discrepancy) · [Fix and regression tests](phase4-fix-report-20261215.md) · [PR #262](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/pull/262)

OM2 independently concluded `PR_262_READY_FOR_MERGE`. It verified distinct channel and standalone identities, opt-in catalogue activation, region and aggregator provenance, and preserved fail-closed entitlement handling. The empty API `required_base` is correct presentation in the unauthenticated/unscoped replay. The channel provider still has `addon_parent=prime`. Personal base holding and channel access need account-specific evaluation. No remedy or extra PR #262 test is required for the empty display field. [OM2 review](pr262-exact-head-review-20261215.md)

OM1 traced all 40 remaining omissions from the retained transport summaries through the adapter and writer. Of 146 input rows (62 title, 84 season), **29** were dropped at package lookup and **11** were emitted by the adapter but skipped at persistence. The 40 comprise **26 title rows and 14 season rows**. Duplicate or variant exclusions account for zero. [OM1 row-level reproductions and fix proposals](omitted-offers-reconciliation-20261215.md)

| Count and classification | Expected vs. observed on `8173539` | Disposition |
|---|---|---|
| **22 CONFIRMED_MAPPING_DEFECT** | NL `amazon / RENT` (6 movie rentals) and `amazon / BUY` (2 series-title and 14 season purchases) should map to `prime / rent` or `prime / buy`. The bare storefront alias is absent and the adapter drops the records. | Focused mapping follow-up. Add a shared, exact NL `amazon` + `RENT`/`BUY` rule for the adapter and replay. Preserve `amazonprimevideo` subscription/catalogue behavior and raw package lineage. Cover both classes and scope levels, coexisting subscription, wrong class/market rejection, typed DB/API reads and payable entitlement behavior. |
| **11 CONFIRMED_PERSISTENCE_DEFECT** | `itunes / RENT` ×7 → `apple_tv_store`, `pathe / RENT` ×3 → `pathe_thuis`, `npoplus / FLATRATE` ×1 → `npo_plus`. The adapter emits canonical slugs, but the mappings key on raw names and the default disabled providers fail the slug fallback. The writer emits `unsupported_provider` and skips them. | Focused resolver follow-up. Resolve a canonical JustWatch slug through its same-provider registered external mapping, with market precedence. Preserve activation and existing raw-name/channel behavior. Regress default-disabled bootstrap, raw/canonical FK equality, exact classes, separate NPO Start ads and rejection of unmapped or wrong-market cases. |
| **6 UNRESOLVED** | `mejane / RENT` ×5 and `cinemember / FLATRATE` ×1 have no reviewed canonical support decision. | Decide meJane's own NL storefront identity and support. Obtain a retained NL package identity or equivalent evidence for CineMember and review catalogue support. Keep both out of confirmed defect counts pending the decisions. |
| **1 INTENTIONALLY_UNSUPPORTED** | `kinepolis / CINEMA` for Dune is a cinema listing outside the supported streaming/transactional catalogue. | Preserve the exclusion. |

OM1's follow-up replay target is **139/146** persisted and presented (55 title and 84 season) after both fixes. The seven remaining source rows are the six provider decisions and one cinema exclusion. [OM1 proposal](omitted-offers-reconciliation-20261215.md#proposal) · [Historical BBC mapping follow-up #190](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/issues/190)

## 7. Representative completion and downstream limits

> - [ ] State whether the representative assessment is complete, with any remaining evidence gates and downstream limitations. Keep catalogue rollout separate.

**Met.** The assessment includes a working bounded local collection, reviewable sanitized evidence, independently adjudicated selected pairs, application output on the same captured dataset, exact-head CI and prioritized defect reproductions. Catalogue rollout, production refresh and strict runtime activation are separate operational decisions. This readiness assessment is for issue closure review at the exact head above. Merge and closure each require separate authorization under the issue body. [Issue #97](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/issues/97)

### Historical and current dispositions

The November/Notte-era checklist remains part of the issue's history. December evidence supersedes its acceptance dispositions for the representative assessment as follows.

| November disposition | December disposition |
|---|---|
| Scope/ledger partial, current strict receipt and preflight blocked | The December direct diagnostic verifies local scope, target, ledger, pacing and recovery. Strict receipts, upstream quota/rate status and strict preflight remain operational gates. |
| Two-title canary and no complete snapshot | 15/15 December typed NL titles and a sanitized snapshot, including the Coherence empty result and Breaking Bad recovery. The November Notte two-title canary remains separately hashed. |
| Local tests passed, hosted CI billing-blocked | Disposable replay and focused regressions recorded. All three jobs passed in hosted run `49541112584` for the PR head. |
| Seven November overlaps, no eligible pairs | Still **0/15** eligible in November. Seven overlaps fell 23h50m–24h24m apart and failed that run's same-slot and ≤10-minute combined-span rule. December's eight judgments use December evidence and its documented windows. |
| Historical or undefined accuracy | Selected December comparisons yield seven clean matches and one accounted variance. Cohort metrics remain undefined. |
| Defect work partial | Focused channel fix and exact-head review complete. Residual omissions reproduced, counted and assigned follow-up dispositions above. |
| Representative acceptance held | The current evidence satisfies the checklist for the bounded representative assessment. Deployment, cutover, strict Stage D/E and catalogue rollout keep their independent gates. |

The JP-egress run retains its original **55 UNVERIFIABLE + 7 MANUAL_ATTESTATION_PENDING** records. The seven NL Prime channel rows supersede the corresponding seven JP manual dispositions. B3 supersedes two original JP-unverifiable dispositions with an eligible Netflix subscription match and a newly attempted Rakuten rent row still pending. The other 53 JP-unverifiable rows have no adjudication in this nine-row panel. The earlier consolidated offline-only verdict and pre-execution scoring applied before the December evidence was joined. Updated B4 correctly left rent pending and identified a concrete app-output gap. P4A and PR #262 supply that output. Updated B5 correctly requires actual first-party evidence for any individual match and keeps rent unjudged. Its closure block adds a full-pair and defined cohort accuracy requirement where the original issue asks for selected pairs, known unknowns and undefined rates where evidence is absent. [November disposition and prerequisites](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/issues/97) · [Historical pair status](stage-e-frozen-candidate-reconciliation.md) · [Earlier consolidated verdict](../issue97-103/final-acceptance-consolidated-20261215.md) · [B4 update](metrics-assessment-b4-20261215.md#update--b3-execution-on-2026-12-15) · [B5 update](final-acceptance-review-b5-20261215.md#8-b5-update--post-execution-adjudication-2026-12-15)

### Verdict

**The original representative-assessment criteria have no outstanding correctness blocker.** The six clean channel misses and observed enabled-channel class error affected Phase 4's comparison directly. They are repaired and regression-tested at the reviewed PR head. OM1's other 33 omissions are genuine correctness defects in app retrieval on the captured cohort. They remain reportable gaps in supported offer coverage. Phases 2 and 4 explicitly require gaps, unmapped outcomes, defect reproduction and focused fixes where warranted. Phase 5 requires publishing confirmed defects, fixes and follow-ups. The observed result is available for assessment with each omission accounted for and the clean panel outcomes reproducible. The issue sets no all-offers retrieval threshold. [Original Phases 2–5](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/issues/97) · [OM1 inventory](omitted-offers-reconciliation-20261215.md)

**Follow-ups and limitations carried with readiness.** The 22-row mapping and 11-row persistence repairs are two focused follow-up issues to file under separate write authorization. Neither is a PR #262 pre-merge requirement. Carry the six provider decisions and the documented Kinepolis exclusion with the snapshot. The nine-row panel retains the pending Rakuten rent leg, the separate buy attestation, and Paddington's adjudicated display-year variance. The positive-only sample leaves cohort accuracy and false-negative rates undefined. Entitlement, playback and catalogue-wide accuracy remain unclaimed. OM2's correct `required_base` presentation needs no follow-up. Any future strict run or rollout must pass its own current runtime, quota, preflight and authorization gates. [B4 metrics and limitations](metrics-assessment-b4-20261215.md) · [OM1 proposal](omitted-offers-reconciliation-20261215.md#proposal) · [OM2 exact-head review](pr262-exact-head-review-20261215.md)

### Final handshake

- Repository `AngeloAndreaIsola/WhereTfDoIWatchIt` · worktree `qs97103-t3 (local review worktree)` · branch `AngeloAndreaIsola/qs97103-t3` · startup and final HEAD `81735396b6a40c05d3425eac0d9c33ddd5d13ede`.
- Startup worktree clean. Sole changed path `docs/audits/issue97/final-acceptance-report-20261215.md`. This report is uncommitted. T3 performed zero availability or storefront requests and zero GitHub writes. Direct spend **$0**.

ISSUE_97_READY_FOR_CLOSURE


## FINAL DISPOSITION (2026-12-15)

- **PR #262 MERGED** 2026-12-15T13:16:41Z, merge commit `747d96525b0ce9fd57d22e422550fbac15bedff9` (= master at closure). Hosted CI run 49541112584: all three jobs SUCCESS.
- **Issue #97 CLOSED COMPLETED** 2026-12-15T14:02:02Z as completion of the bounded December representative assessment (not catalogue-wide accuracy proof).
- **Follow-ups filed:** #263 (Prime storefront mapping, 22), #264 (persistence resolver, 11), #265 (Mejane/Cinemember decisions, 6). Kinepolis cinema intentionally unsupported.
- **Ledger correction:** 16 transmitted searches + 5 transmitted season lookups = 21 transmitted attempts, $0.
- Historical November/Notte dispositions above preserved unchanged.
