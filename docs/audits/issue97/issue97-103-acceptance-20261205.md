# #97 and #103 acceptance status

**2026-12-05** — Offline verification is complete at the reviewed base and its draft review branch. Fresh cohort coverage is **0/15**. Stage E has **0/15** fresh independent pair decisions. Activation B has **zero eligible mappings**. Both issues remain open. [#97](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/issues/97) · [#103](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/issues/103)

## Runtime readiness

Fetched `origin/master` and confirmed `a30b66808b566548da3a3ab53d8cd30c9ff1e058`. GitHub reports CI run `47507562666` successful on that commit. Work continued in its own worktree. The user's existing branch was left in place. [Post-merge CI](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/actions/runs/47507562666)

| Check | Local evidence | Disposition |
| --- | --- | --- |
| Historical audit DB | `tracker_97_audit_20261122`, PostgreSQL 18.7, inspected read-only. Availability stops at 0016 and tracker at 0061. Seven exact typed titles present. NL and JustWatch enabled. Neither route-specific nor direct receipt key on JustWatch, and no legacy Notte row. No ordinary JustWatch budget or Stage D ownership tables at that schema. | Historic target only |
| Dedicated disposable rehearsal DB | `wtdwi_test` in `wtdwi-97-103-audit-db`, PostgreSQL 16.15, tmpfs, internal Docker network, separate from the local application. Database fingerprint `8a472b65890f5f5183fcba1cba43722b93360eebe124a3093b04fa617d0ec7b3`. Availability 0021 and tracker 0064 applied. Model and pending-migration checks passed. | Verified for offline rehearsal |
| Typed titles | Existing exact rows on the historic DB were Inception, Dune, The Holdovers, The Farewell, Paddington, Breaking Bad and The Office. Provisioned 15 exact typed rows from the frozen files on the disposable target; the recheck found zero identity blockers. Only the title identity rows were provisioned. | 15/15 offline |
| Availability source and route | Canonical JustWatch and NL enabled on the rehearsal target. Notte SDK 1.10.20 installed in the isolated backend. The existing workspace has a nonempty credential entry in its local environment file. The shell, isolated backend and running local application backend had no injected `NOTTE_API_KEY`; the active local backend had not selected Notte. | Reviewed injection and route selection pending |
| Function pin | Repo pin `09303f5b-32b0-4fc3-8ae9-332838cbc53b`, `v20261201_085723`. Offline SDK inspection shows a Functions API metadata GET, run-creation POST and run-start POST. The existing runtime receipt's broker field is `https://api.notte.cc/scrape`. Reproduced the SDK's default retry after a refused broker POST and disabled those retries in the candidate. | Code pin checked. Effective remote function, route scope and charge semantics pending |
| Receipt and budget | Canonical route-specific config absent on the rehearsal target, legacy Notte row absent, and the strict validator returned no runtime receipt. No applicable current expiry, quota window, request/credit balance, actual rates, or independently reviewed zero-charge terms were available. Five seconds and 20 source attempts are proposal limits. | Blocked |
| Execution ownership and preflight | Zero JustWatch budget rows, reservations, denied or cooling-down rows, active Stage D owners, or JustWatch experiment attempts. Title-drain and JustWatch advisory locks were clear and queues/sync runs had no blockers. The direct Stage D preflight remains blocked on its own direct receipt. Cohort review must separately establish exclusive process and grant ownership, observed broker and upstream counters, a signed batch grant and an approved live target. | Read-only checks pass where input exists. Live gate blocked |

The local provider ledgers saw zero requests and zero incremental paid spend. No credential value or raw response is in this packet. The [exact Notte review request](notte-cohort-review-20261205.md) lists the handoff inputs and stop conditions. The [collection preflight](../../operations/issue97_justwatch_collection_preflight.md), [direct Stage D runbook](../../operations/issue97_stage_d_bounded_runner.md) and [transport runbook](../../operations/phase17-notte-local-development.md) govern their existing scopes.

## Acceptance matrix

| Issue and scope | Offline verification | Fresh acceptance |
| --- | --- | --- |
| #97 frozen identity scope and attempts | 15 exact NL titles, immutable request digests, batches 2/5/8; five season candidates. Original fixture preflight replayed movie and series examples. Candidate projector validates typed identity, market, request payload and original time. | Blocked. All 15 searches and five optional seasons pending. Coverage 0/15. |
| #97 distinct offer observations | Synthetic tests retained variant prices, package, language and expiry. Unknown title and bad market/payload checks passed. The pinned source query reports expiry when supplied and lacks a start field. | Blocked on reconciled live capture. No provider, package, language, price, window or completeness assertion for this cohort. |
| #97 independent validation | Existing Stage E audit and adjudication passed against the frozen panel. All 15 planned pair dispositions are recorded. | Blocked on three reviewed first-party access and custody decisions, fresh comparison windows, signed scope and fresh source/app/provider evidence. Accuracy and retrieval undefined. |
| #97 title detail, watchlist, catalogue, provider/country filters | Isolated backend regression suite exercised typed routes, catalogue and watchlist behavior, filtering and Stage E typed app replay. Frontend suites covered the existing surfaces. | Pending replay on the newly collected isolated dataset. |
| #97 lifecycle and language | Synthetic current, source-reported and last-known partitions preserved. Price-variant, Leaving Soon and language regression suites ran. App display and eligibility were exercised at fixture scope. | Pending fresh lineage, timestamps, prices, audio/subtitles and window checks on the collected dataset. |
| #103 subscriptions, tier and add-on settings | Existing isolated API and frontend tests exercised catalogue options, market/host boundaries, saved and retired selections, revision conflict and concurrent updates. | Pending eligible real products. |
| #103 included/watchable filters and six verdicts | Existing fixture and API contracts exercised `INCLUDED`, `REQUIRES_ADDON`, `RENT_OR_BUY`, `FREE_WITH_ADS`, `BLOCKED` and `UNKNOWN`, with synthetic coverage and exclusions. | Pending independently approved title/product evidence. |
| #103 Activation B | Zero rows in the disposable entitlement product/channel/mapping/coverage tables. Candidate tuples, expiry, regression and activation steps are specified independently. | Blocked. Zero mappings eligible and zero activations. |
| Actual entitlement and playback | Evidence boundaries verified by deterministic tests and offline adjudication. | Untested. Both require separate authority and evidence. |

[Stage E pair-level status](stage-e-pair-status-20261205.md) · [Separate Activation B proposal](../issue103-activation-b-proposal-20261205.md) · [Entitlement contract](../../contracts/issue103-entitlement.md)

## Local verification

| Check | Result |
| --- | --- |
| Reviewed-base isolated PostgreSQL suite | 4,080 run, one skipped, zero failures |
| Full candidate isolated PostgreSQL suite | 4,087 run, one skipped, zero failures |
| Focused candidate PostgreSQL regressions | 252 passed |
| Frontend | 454 tests passed, lint and production build passed. Existing lint warnings in `LeavingSoonSection.tsx` and `UnofficialCatalogItem.tsx`. |
| Migration checks | Fresh migrate, `migrate --check` and `makemigrations --check --dry-run` passed. |
| Stage E audits | Frozen matrix/provenance checks and adjudicator replay passed. Additional #97 script regressions ran 29 tests with one skip for private raw TMDb evidence. |

The focused and full backend suites used PostgreSQL 16.15 on an internal Docker network. Synthetic fixtures supplied the only availability examples used for application acceptance tests. The review draft can advance before fresh evidence, while execution and activation require the completed approval inputs.
