# Supersession Ledger (Task A2 — independent patch-equivalence verification)

- Repository: `AngeloAndreaIsola/WhereTfDoIWatchIt`
- Verification base: `master` = `16ee85af8b30a63e9787a7018e8681fbc80d5f62` (matches the task base)
- Worker head checked out: `16ee85a` on `AngeloAndreaIsola/swarm-a2`
- Scope: PRs #207, #210, #218, #219, #226, #243
- Authority: read-only. No branch, PR, label, remote, or merge was modified. No PR was closed, approved, merged, or pushed. The only file written is this ledger. PR #245/#246 were read (metadata only) and were not touched; no Notte architecture was selected or implemented.

## Method and evidence commands

All PR heads were resolved with `gh pr view <n> --json number,title,state,headRefOid,baseRefName,mergedAt,mergeCommit,labels,body` and compared with local objects. None of the six heads is an ancestor of `master`; each survives only by patch-equivalent content that landed through other merged PRs/commits. Deterministic checks used:

- `git merge-base --is-ancestor <sha> master` for heads and for candidate replacement commits.
- `git merge-base <head> master`, `git log --oneline master..<head>`, `git rev-list --count`.
- `git diff --name-only <base> <head>`, `git diff --numstat <head>:<path> master:<path>`, and byte-level `git diff --quiet` per path.
- `git diff --diff-filter=A` to enumerate added paths, then `git cat-file -e master:<path>` for survival.
- `git log --merges --ancestry-path --reverse --format=%H <commit>..master` to identify the first merge carrying a commit.
- `git log --oneline master -- <path>`, `git ls-tree -r --name-only master`, `git grep -n <symbol> master -- <path>`.
- `git show <head>:<doc>` to read the report-only PR content.
- One targeted backend run on `master` (see "Executed test evidence").

A1's audit (`swarm-a1/swarm/A1-historical-audit.md`) was read and independently re-derived; where my evidence disagrees it is marked **Correction to A1**.

## Executed test evidence (current master)

Command (ephemeral PostgreSQL 16 via `docker-compose.test.yml`; run from repo root on `master` = `16ee85a`):

```
./scripts/test-backend-isolated.sh \
  availability.tests.test_issue97_stage_d_runner \
  availability.tests.test_issue97_stage_e_adjudication \
  availability.tests.test_issue97_stage_e_app_replay \
  availability.tests.test_offer_prices \
  availability.tests.test_justwatch_regression \
  tracker.tests.test_issue103_api \
  tracker.tests.test_issue103_fixtures \
  -v 1
```

Result: `Ran 172 tests in 13.323s` — **OK, 0 failures, 0 errors, 0 skipped** (test database destroyed after run). This exercises the surviving #207 offer/reconciliation code, the #210 Stage D tests, the #219 display-denominator fix, and the #226 backend regressions.

Frontend assertions were **not executed** in this pass: `frontend/node_modules` is absent and installing dependencies would violate the read-only authority. Frontend expectations for #226/U1–U3 are cited below as present at master and were previously covered by merged #225 evidence; this ledger does not claim a fresh frontend run.

---

## PR #207

- **Original PR / head:** #207 `Integrate issue #97 offer variants, identity fixes and Stage D/E verification`; head `2ce0eb7d42068cf686d377271937d7bbe7cdf7f3` (`integration/97-phase3-final`); state OPEN, unmerged; PR base `54bd2480`.
- **A1 mapping:** "integrated constituent PRs #198, #205, #192, #206, #204; superseded by subsequent integration flows." **Confirmed.**
- **Replacement PRs/commits (verified):** The five constituent PRs merged independently on 2026-11-25 and their heads are all ancestors of `master`:
  - #198 head `85774f4` -> merge `96d9b90` (`Merge pull request #198: JustWatch offer variants and typed identity`)
  - #205 head `c0f2e6a` -> merged
  - #192 head `0cd03f3` -> merged
  - #206 head `ff04092` -> merged
  - #204 head `3de895b` -> merge `0b6d632` (`Merge pull request #204: Stage E evidence protocol`)
  - Later evolution: `ddba3f0` (offer variants), `eb4c159` (Stage D runner), `c5d1469` (sanitize projections), and the #103 entitlement work (`f9a4431` and later).
- **Unique surviving changes at current master (per-path head-vs-master comparison; local merge-base `2a832ed8`, 49 changed paths):**
  - 39 paths are byte-identical at `master`, including the substantive code:
    - `backend/availability/migrations/0018_offerprice_variants.py`, `0019_stage_d_run_ledger.py`, `0020_merge_stage_d_offerprice_variants.py`
    - `backend/availability/services/offer_variant_projection.py` (`public_offer_variant` at line 6)
    - `backend/availability/services/issue97_stage_d_runner.py`
    - `backend/availability/services/issue97_stage_d_policy.py`, `issue97_stage_d_observation.py`, `issue97_stage_d_titles.json`
    - `backend/availability/domain/enums.py`, `domain/models.py`, `models.py`, `persistence/repositories.py`, `normalize.py`, `refresh.py`
    - `backend/availability/sources/justwatch.py`, `justwatch_client.py`, `justwatch_transport.py`, `streaming_availability.py`
    - tests `test_issue97_collection.py`, `test_issue97_stage_e_rehearsal.py`, `test_justwatch_integrity.py`, `test_justwatch_season_identity.py`, `test_offerprice_migration.py`, `test_reconciliation.py`
    - docs `http-variant-projection-verification.md`, `justwatch-season-identity.md`, `justwatch-season-inventory.sql`, `pr198-integration-verification.md`, `stage-e-*`, `docs/operations/issue97_*`, and `scripts/rehearse_issue97_stage_e.sh`.
  - 9 paths differ only because master has since evolved (master-side additions or intentional supersession by #103), not because #207 content was lost. Removed lines are refactors/supersessions; the exercised tests pass:
    - `backend/availability/domain/reconciliation.py`, `backend/availability/services/reconciliation.py` (added `offer_identity`)
    - `backend/availability/tests/test_justwatch_regression.py`, `test_offer_prices.py` (superseded by #103 plan/entitlement semantics)
    - `backend/tracker/services/availability_reads.py` (restructured; #103)
    - `backend/availability/tests/test_issue97_stage_d_runner.py` (helper refactors; 33 tests pass)
    - `docs/audits/issue97/stage-e-authorization-request.md`, `scripts/audit_issue97_stage_e.py`, `scripts/test_issue97_stage_d.py` (additions).
  - **1 path added by #207 is absent from master:** `docs/audits/issue97/final-integration-report.md`. It exists only on the #207 branch (`git log --all -- <path>` shows only `2ce0eb7`). The remaining 25 of 26 added paths are present at master.
  - **Correction to A1:** A1 listed the "combined final integration report" as a surviving change. It is **not** on current master. The report is the single #207 artifact that did not survive; all substantive code and the regression suites did.
- **Test evidence:** No fresh full-history run (historical branch). Surviving code exercised on master by the 172-test run above (`test_offer_prices`, `test_justwatch_regression`, `test_issue97_stage_d_runner` all passed). PR body's historical totals (3,861 backend / 2,173 tracker / 403 frontend) were not re-run and are not treated as current.
- **Recommended disposition:** `READY_FOR_SUPERSESSION`.
- **Remaining closure conditions:** None blocking. Both hosted and local evidence agree #207's application delta is fully on master via the constituent merges. The integration report is historical-only; if the owner wants it preserved, the minimal forward-port is to add `docs/audits/issue97/final-integration-report.md` verbatim from `2ce0eb7d` onto a current reviewed head and run that head's checks (not implemented here, and not required for supersession).
- **Forward-port (not implemented):** optional, report-only; no application code.

## PR #210

- **Original PR / head:** #210 `Verify merged Stage D runner offline for #97`; head `abaf501f8743cc4a48d80e36061e554117e1efac` (`stage-d/97-offline-verify`); state OPEN, unmerged; base `0b6d6325`.
- **A1 mapping:** "Merged PR #214 explicitly supersedes #210." **Confirmed.**
- **Replacement PRs/commits (verified):** #214 merged at `4387676` (`Merge PR #214: verify Stage D typed Batch 1 scope`). Its heads `6f68bb7` and `deed4b1` are ancestors of `master`, and both of #210's changed paths at master descend from #214.
- **Unique surviving changes at current master:**
  - `backend/availability/tests/test_issue97_stage_d_runner.py`: master is a **strict superset** of #210's head — `git diff --numstat abaf501f:<path> master:<path>` = `60 0` (60 added, 0 removed). #210 head had 31 `def test_`; master has 33. #210's added tests survive verbatim, including `test_preflight_without_catalogue_rows_and_receipt_reports_thirteen_blockers` (`master:...:474`) and `test_database_movie_identity_mismatch_blocks_execution` (`master:...:498`).
  - `docs/audits/issue97/stage-d-offline-verification.md`: master **replaces** #210's wording (`44 31` numstat; master diff explicitly states it "replace[s] the misleading `READY_FOR_OWNER_AUTHORIZATION` wording from PR #210 head `abaf501f...`"). The corrected readiness language is #214's contribution, not #210's.
  - **Correction to A1:** A1 credited #210 with "corrected operational-readiness language." That language is #214's replacement; #210's headline was the text being corrected. #210's surviving artifact is the strengthened offline test suite (as a subset of master).
- **Test evidence:** `availability.tests.test_issue97_stage_d_runner` ran in the 172-test master pass: **33 tests, 0 failures, 0 skips**. Static: #210 head 31 tests; master 33; numstat 60/0 confirms no #210 test line was dropped.
- **Recommended disposition:** `READY_FOR_SUPERSESSION`.
- **Remaining closure conditions:** Formal archival only; no code or doc forward-port needed for the tests. The report text is intentionally superseded by #214 and should not be re-forward-ported.

## PR #218

- **Original PR / head:** #218 `Independent final review of issue #97 combined tree and live authorization holds`; head `20a4fb80d1aee8b3db406cb7868716e4359bb275` (`integration/97-final-review-f`); state OPEN, unmerged; base `0b45d6e7`.
- **A1 mapping:** "Independent offline review for #97, mapped findings to subsequent repair PRs (#219, etc.)." **Confirmed** as to role; mapping detail expanded below.
- **Replacement PRs/commits (verified):** The report's requested corrections were consumed by merged successors:
  - #213 (`2876a2e`) merged at `1282be1`.
  - #214 (`deed4b1`) merged at `4387676` (see #210).
  - #216 (`cce03f5` plus fixes `cb764d8`, `0c61c7f`) merged at `f9a4431`.
  - #217 (`abe035c`) merged at `a62ed36`.
  - #219 is the successor review (see below) and reproduces/replaces #218's open display-denominator finding.
  - #207 and #210 are handled in their own sections.
- **Unique surviving changes at current master:** **None as a file.** `docs/audits/issue97/independent-final-review-f.md` is absent from `master` (`git log --all -- <path>` shows only `20a4fb8`). Its value is historical review, not a mergeable artifact.
  - **Correction to A1:** A1 listed the report itself as a surviving change. It is **not** on master. The findings that mattered were implemented elsewhere; the report did not merge.
- **Test evidence:** Report-only PR; no code to retest. Its corrected gates are covered by the merged #213/#214/#216/#217 heads and the master 172-test run (`test_issue97_stage_e_*`, `test_issue97_stage_d_runner`).
- **Recommended disposition:** `READY_FOR_ARCHIVAL`.
- **Remaining closure conditions:** **Correction to A1** ("None"). One #218 finding concerns #215's public-history security report. #215 remains **OPEN and unmerged**; its report `docs/audits/issue97/public-git-history-security-inventory.md` is not on master. #218 can be archived as a historical review, but the #215 report disposition is a separate owner decision and is not resolved here. No #215 recommendation beyond that is made.

## PR #219

- **Original PR / head:** #219 `Issue #97 independent repair review: Stage E display misses still undercounted`; head `ee9ba5c7303a8fb9a553e4f23fa328b08cb248ba` (`integration/97-repair-review`); state OPEN, unmerged; base `0b45d6e7`.
- **A1 mapping:** "Verified Stage E empty HTTP 200 display-denominator defect against merged #216." **Confirmed.** A1's disposition was CONDITIONAL pending denominator confirmation.
- **Replacement PRs/commits (verified):** The defect was fixed inside #216 before merge. `git log --oneline cce03f5..f9a4431` shows:
  - `cb764d8` `Count verified Stage E display misses when the index abstains`
  - `0c61c7f` `Count independently traced Stage E displays when the index abstains`
  - merged by `f9a4431` `Merge PR #216: correct Stage E adjudication and display retrieval`.
  Both commits are ancestors of `master`.
- **Unique surviving changes at current master (the fix, not the report):**
  - `backend/availability/services/issue97_stage_e_adjudication.py`: `source_report_retrieval` (line 477, now takes `report_source` and treats an abstaining fresh index with a verified typed display as an eligible read) and `display_rate` (line 518).
  - `backend/availability/tests/test_issue97_stage_e_adjudication.py`: `test_abstaining_misses_reduce_retrieval_without_changing_index_accuracy` (line 472) asserts `(numerator, denominator) = (1, 1 + len(statuses))` for `200`, `404`, and mixed `200/404` — i.e., the abstain cases count as display misses, not 0/0.
  - `backend/availability/tests/test_issue97_stage_e_app_replay.py`: `reviewed_display_with_abstention` (line 128) and the traced-display regressions.
  - `docs/audits/issue97/stage-e-adjudication-replay.md` updated.
  - The report file `docs/audits/issue97/independent-repair-review-e.md` is **absent from master** (branch-only); its requested correction is what survives, not the document.
- **Test evidence:** `availability.tests.test_issue97_stage_e_adjudication` and `...test_issue97_stage_e_app_replay` ran in the 172-test master pass: **0 failures, 0 skips**, including the abstention-denominator test above.
- **Recommended disposition:** `READY_FOR_SUPERSESSION` — **Correction to A1** (was `CONDITIONAL_SUPERSESSION`). The condition ("confirm denominator semantics") is now satisfied by `test_abstaining_misses_reduce_retrieval_without_changing_index_accuracy` passing at master.
- **Remaining closure conditions:** None for the reported defect. The report document itself is archival-only and does not need to merge.

## PR #226

- **Original PR / head:** #226 `Independent review of #103 entitlement implementation`; head `c5dbae111431e30665f252f8d8da87d4dcf95d6e` (`review/103-independent`); state OPEN, unmerged; base `f9a4431e`.
- **A1 mapping:** "Mapped all ten entitlement review findings to merged #225, #229, or later fixes." **Confirmed** in outcome; specifics verified below.
- **Replacement PRs/commits (verified):** #225 merged at `488654a` (validated market entitlement integration for #103); its branch carried the repair commits `aa6db9b` (`Repair exact-offer entitlement projections and selection writes`) and `351e281` (`feat(#103): complete frontend repairs for U1-U5 entitlement regressions`), both ancestors of `master`. #229 (`8f2a5e7`) is also an ancestor of `master` for caveat wording.
- **Unique surviving changes at current master (findings B1–B5, U1–U5 repaired):**
  - B1 — `backend/tracker/tests/test_issue103_api.py:280` `test_missing_audio_cannot_be_borrowed_from_an_unreviewed_package`.
  - B2 — `backend/tracker/tests/test_issue103_api.py:306` `test_covered_package_survives_denied_alternative_in_either_order`.
  - B5 — `backend/tracker/tests/test_issue103_api.py:380` `test_invalid_only_language_filter_excludes_official_and_unofficial_entries`.
  - B3/B4 — covered by `test_issue103_api.py` market/selection regressions (run in the 172-test pass).
  - U1 — `frontend/__tests__/series-page.test.tsx:245` `renders season transaction-only case when season has offers=[] and purchase_offers (U1)`.
  - U2 — `frontend/components/__tests__/MarketPlanSelector.test.tsx:166` `preserves conflict draft through subsequent catalogue polling (U2)`.
  - U3 — `frontend/components/__tests__/MarketPlanSelector.test.tsx:211` `preserves retired plan ID on unrelated channel edit instead of sending null (U3)`.
  - U4/U5 — covered in the same selector/detail suites at master.
  - The report file `docs/audits/issue103-independent-review.md` is **absent from master** (branch-only). The findings survive as implemented regressions and fixes, not as the document.
  - **Correction to A1:** A1 listed the review document as the surviving change; it is not on master. Also A1's closure condition "resolve lingering edge cases where a later package is blocked" is already satisfied by B2's `test_covered_package_survives_denied_alternative_in_either_order`.
- **Test evidence:** `tracker.tests.test_issue103_api` and `tracker.tests.test_issue103_fixtures` ran in the 172-test master pass: **0 failures, 0 skips**. Frontend U1–U3 were **not executed** here (no `node_modules`; no installs under read-only authority) but are present at master and were part of the merged #225 verification.
- **Recommended disposition:** `READY_FOR_ARCHIVAL`.
- **Remaining closure conditions:** The #226 report is fully consumed; no specific finding closure remains. Issue #103 itself remains OPEN, which is a tracker-level condition outside this report's closure.

## PR #243

- **Original PR / head:** #243 `feat(availability): Notte brokered egress and v2 global extraction contract`; head `cc86b48fa8767e11c362b90e429e25cc8a0eaa9a` (`stage-d-notte-intermediary`); state OPEN, unmerged; base `1d06238` (#242 merge).
- **A1 mapping:** "Compared against #244, #245, #246" and disposition `BLOCKED_WITH_EVIDENCE` (HOLD_ARCHITECTURE_OWNER_DECISION). **Confirmed.**
- **Replacement PRs/commits (verified):** None merged. #243 was split into three still-open drafts:
  - #244 head `1a9b3b0` — network-free v2 extraction contract (`backend/availability/services/notte_global_contract.py`, tests).
  - #245 head `b9e08c8` — Notte source/guard/permission command/receipt (`grant_notte_stage_d_permission.py`, migration `0021_seed_notte_intermediary_source.py`, tests).
  - #246 head `4b12d8e` — pinned Notte egress / open-mode probe review (draft, do not merge).
  #243's own commits `e3756f0`, `41dfc9e`, `cc86b48` exist locally but are not ancestors of `master` or of the split heads (the split branches were rebuilt, not fast-forwarded).
- **Unique surviving changes at current master:** **None.**
  - All concrete source paths from #243 are absent at master: `backend/availability/services/notte_global_contract.py`, `backend/availability/management/commands/grant_notte_stage_d_permission.py`, `backend/availability/migrations/0021_seed_notte_intermediary_source.py`, `test_notte_global_contract.py`, `test_notte_intermediary_permission.py`, `test_grant_notte_stage_d_permission.py`.
  - `backend/availability/services/source_permissions.py` exists at master but is the pre-#243 version: `git diff --numstat cc86b48f:<path> master:<path>` = `11 135` (master lacks #243's ~124 added permission lines).
  - Master has 13 `notte`-named paths, but they are Phase 8 docs/probe JSON only (`runs/notte-probe-20261128/`, `runs/notte-probe-20261129/`, `docs/audits/...notte...`); `git ls-tree master | grep -E 'notte_global_contract|grant_notte|0021_seed_notte|test_notte_intermediary'` returns nothing.
  - The network-free v2 contract on #244 (`1a9b3b0`) has since evolved substantially from #243 (`cc86b48` contract diff: `305 insertions, 80 deletions`), confirming #243 is not the forward-port vehicle.
- **Test evidence:** Not re-run: the code is not on master and running the branch would not establish master behaviour. #243's PR body reports `./scripts/test-backend-isolated.sh availability -v 2` = **1,781 passed, 1 skipped** at `cc86b48`; this is historical and not independently re-executed here.
- **Recommended disposition:** `BLOCKED_WITH_EVIDENCE`.
- **Remaining closure conditions:** Requires the architecture-owner decision (HOLD_ARCHITECTURE_OWNER_DECISION). Any Notte permission/transport functionality is deferred to the architecture handoff (B0); this ledger does not select or implement it. No forward-port is proposed beyond the already-open split drafts #244/#245/#246. **If** B0 later adopts the network-free contract path, the minimal forward-port is the schema-v2 contract only (`notte_global_contract.py` + tests) from the current #244 head `1a9b3b0`, not #243's `cc86b48`; that is B0's decision, not this task's, and was not implemented.

---

## Summary table

| PR | Head | Replacement landed at master | Unique surviving change at master | Executed evidence | Disposition | A1 vs A2 |
| --- | --- | --- | --- | --- | --- | --- |
| #207 | `2ce0eb7d` | #198/#205/#192/#206/#204 merges (`96d9b90`, `0b6d632`, ...) | All application code + 25/26 added paths; report `final-integration-report.md` NOT on master | 172-test run incl. offer/reconciliation/Stage D | READY_FOR_SUPERSESSION | mapping confirmed; report claim corrected |
| #210 | `abaf501f` | #214 merge `4387676` | Stage D test additions (strict superset `60/0`; 31→33 tests); corrected doc is #214's | Stage D runner 33 pass | READY_FOR_SUPERSESSION | mapping confirmed; attribution corrected |
| #218 | `20a4fb80` | #213 `1282be1`, #214 `4387676`, #216 `f9a4431`, #217 `a62ed36`, #219 successor | Report doc NOT on master; findings consumed | 172-test run | READY_FOR_ARCHIVAL | doc-survival corrected; closure adds #215-open note |
| #219 | `ee9ba5c7` | #216 fixes `cb764d8`,`0c61c7f` via `f9a4431` | Abstention display-denominator fix + tests | Stage E adjudication/app-replay pass | READY_FOR_SUPERSESSION | upgraded from CONDITIONAL (condition met) |
| #226 | `c5dbae11` | #225 `488654a` (repairs `aa6db9b`, `351e281`); #229 | B1–B5/U1–U5 regressions/fixes; report doc NOT on master | issue103 API/fixtures pass | READY_FOR_ARCHIVAL | doc-survival corrected; closure condition met |
| #243 | `cc86b48f` | none (split drafts #244/#245/#246 open) | None; no Notte source at master | not re-run (code absent) | BLOCKED_WITH_EVIDENCE | confirmed; defer to B0 |

## Net corrections to A1

1. **#207:** the combined final integration report does **not** survive on master; only code and regression suites do.
2. **#210:** the "corrected operational-readiness language" is #214's; #210's surviving artifact is the test additions.
3. **#218:** the review document is **not** on master; closure is not "None" because #215 remains open/unmerged.
4. **#219:** disposition upgraded from `CONDITIONAL_SUPERSESSION` to `READY_FOR_SUPERSESSION`; the denominator fix is merged and tested at master.
5. **#226:** the review document is **not** on master; the B2 "later package blocked" edge case is fixed and tested, so the closure condition is met.

No PR was closed; no branch, label, remote, or architecture was changed. Artifact path: `supersession-ledger.md` (worktree root).
