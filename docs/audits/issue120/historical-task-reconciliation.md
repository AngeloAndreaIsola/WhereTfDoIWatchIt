# #120 — Historical Jules and WT task reconciliation (R5)

**Baseline:** original recovery at 3aea178539b2aad2eb8203e0754bb7f4506c6dae; read-only source audit reconciled on cfcf73b535ffcd6c3b363ab868889f240cecde01; documentation integrated on 51af2f82334ca93b7f92e94f25b5e4bf8e270a3d. No original task scripts, queue or historical permissions executed. No application changes, new implementation tickets, serving queries, or live calls. Keep #120 open.

## Evidence scope and disposition

Inspected 16 project-associated records from the owner-authorized Jules export and the current repository archive. Complete WT v2 manifest and 83 original briefs were not recovered. Exactly two original WT briefs were recovered: WT-003 (cross-source import provenance/idempotence) and WT-017 (market subscription tier). The brief SHA-256 values below are evidence references, not links into private exports. The archived scope proposal and its limited 24-ID historical observations are *not* full requirements or proof of acceptance. All 85 IDs are accounted for: **2 partial, 83 UNKNOWN_SPEC, none claimed fully accepted**. Historical observations, where present, are kept explicitly as historical, not a basis for dispatch. No unknown spec is assigned new work.

## Recoverable WT brief follow-up

- WT-003: same-source duplicate/reimport tests exist (tracker/tests/test_letterboxd.py:164,177,876; test_import_exact_title.py:289); typed identity and reconciliation work covered by cited PRs. No explicit ImportedItem/ImportSource model located; current WatchlistItem uniqueness is movie+source, not per-owner. Cross-source per-item provenance and two-owner acceptance remain unproven (#96/#106/#179). Keep partial; no invented importer rewrite.
- WT-017: EntitlementPlan, ViewerMarketSelection and ViewerChannelDeclaration exist; test_issue103_api.py:102,125,164,430,508,523 test market selection, validation, viewer, territory and expiry. Full original tier and live market parity were not verified. Related #103; keep partial, no live collection.

## WT-001 through WT-085

| ID | Current disposition | Evidence / limitation |
|---|---|---|
| WT-001 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-002 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-003 | PARTIAL_NEEDS_VERIFICATION | Recovered Jules original brief; PRs #132 #137 #138 #139 #141 #274 implement typed/dedupe/ambiguity/reuse; no source-level ImportedItem/ImportSource model found in current tracker models; cross-source per-item provenance and two-owner acceptance not proven; related #96/#106/#179; do not duplicate or implement without review; recovered brief SHA-256 8b0e0af0ab13e09ab1c379b5a25388bed6ab82524cbe4a4255ef5e5ed9f0bd90 |
| WT-004 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-005 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Owner-model design decision document absent; original acceptance criteria not available. |
| WT-006 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Implemented — Merged [PR #71](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/pull/71); EN/IT/JA locale modules and messages are in master. Historical scope only. |
| WT-007 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-008 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-009 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-010 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Partially implemented — Catalog, watchlist and watched pages have URL-state handling; proposed `frontend/lib/url_state.ts` is absent. Shared-helper requirement unverified. |
| WT-011 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-012 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Proposed `AlphabetStrip.tsx` absent; no task-specific PR found. Feature need not established. |
| WT-013 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-014 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-015 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-016 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-017 | IMPLEMENTED_NEEDS_VERIFICATION | Recovered Jules original brief; current subscriptions page has market plan/channel selection and billing/location caveat; merged #220 contract, #224 closed not merged; current entitlement service/fixtures/docs and OfferRowEntitlement tests exist; exact acceptance not yet rerun; recovered brief SHA-256 7bd9b5114ff44e12bdaeffdaeeb73df81bacafcff9cca00edff2b2b6bfa7c576 |
| WT-018 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-019 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-020 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-021 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-022 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Ratings-rights research document absent; no task-specific PR found. |
| WT-023 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-024 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-025 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-026 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-027 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-028 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Google-lists feasibility document absent; no task-specific PR found. |
| WT-029 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-030 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-031 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Prime-import research document absent; no task-specific PR found. |
| WT-032 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-033 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-034 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-035 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-036 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Still relevant (candidate) — Proposed `tag_search.py` and dedicated test absent. Potential future tag-search work; requires a new spec and migration review, not an old grant. |
| WT-037 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-038 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-039 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Semantic-retrieval research document absent; no task-specific PR found. |
| WT-040 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Implemented — Merged [PR #72](https://github.com/AngeloAndreaIsola/WhereTfDoIWatchIt/pull/72); public-domain source, catalogue service and tests are in master. Historical scope only. |
| WT-041 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-042 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Specialist-sources research document absent; no task-specific PR found. |
| WT-043 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Worker-architecture research document absent; broader existing worker implementation not assessed. |
| WT-044 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-045 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-046 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-047 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-048 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-049 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-050 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-051 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-052 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-053 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-054 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Reel-recognition research document absent; no task-specific PR found. |
| WT-055 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-056 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Plex/NAS-boundary research document absent; no task-specific PR found. |
| WT-057 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-058 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — App-direction design document absent; prior design decisions not verified. |
| WT-059 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Two proposed WT-059-specific regression files absent; equivalent generic test coverage not verified. |
| WT-060 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Partially implemented — `availability_metrics.py`, `/availability-metrics` page and `test_availability_metrics.py` exist in master. Original WT-060 task acceptance/coverage not verified. |
| WT-061 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-062 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-063 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-064 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-065 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-066 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-067 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Partially implemented — `unified_catalogue.py`, `catalogue_query.py` and unified view exist; proposed `test_catalogue_coverage_wt067.py` absent. Scope/acceptance not verified. |
| WT-068 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-069 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Unofficial-URL-policy research document absent; no task-specific PR found. |
| WT-070 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Two proposed aggregator-specific WT-070 test files absent; equivalent coverage not verified. |
| WT-071 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Proposed WT-071 broadcaster-normalization test file absent; equivalent coverage not verified. |
| WT-072 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Subtitle-rights research document absent; no task-specific PR found. |
| WT-073 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-074 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Still relevant (candidate) — Proposed `streaming_changes.py`, tests and fixtures absent. Reevaluate as an independent offline parser only if still useful. |
| WT-075 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-076 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-077 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-078 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-079 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-080 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-081 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-082 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance. Archived observation only: Unknown — Proposed seed command, WT-082 fixtures, regression test and documentation absent; future need not verified. |
| WT-083 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-084 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |
| WT-085 | UNKNOWN_SPEC | original manifest/brief not found in inspected project export; historical observations do not verify acceptance |

## Legacy task numbering (separate histories)

Do not conflate `docs/DELEGATION.md` and `docs/PLAN.md`.

- Delegation Tasks 1–15: Aug 18 summary explicitly records completion/merge; historical implementation context. No independent task-by-task acceptance rerun here.
- Delegation Task 16 CI #17; Task 17 home search #18; Task 18 ambiguous-match posters #19; Task 19 unhappy-path tests #22; Task 20 dependency audit #20; Task 21 language-entry UX #21. These are historical merged implementation references, not new tasks.

| Older PLAN task (unchecked list) | Current evidence and remaining issue |
|---|---|
| 20 Manual poster/title editing | Existing MovieEditModal and detail edit path; #112 identity safety. Poster serving evidence #129 unverified. |
| 21 Movie detail / cast / rating | Existing movie detail and cast (#109 / PR #114). #110 editable personal rating remains open; distinct from above Task 21 language UX. |
| 22 Actor/category search | Catalog actor/genre/provider-category filters; #89/#92. Exact old acceptance scope unknown. |
| 23 Series import/display | PRs #38/#41; MAL TV-specific #107. Exact old acceptance not rerun. |
| 24 Subscription provider click scroll | In-place subscription UI toggles; browser-level non-regression not independently rerun. |
| 25 Free vs major provider display | Grouped provider UI, PRs #37/#39; historical equivalence unverified. |
| 26 Only watchable home titles | #119: current homepage still consumes raw popular endpoints while /api/homepage applies existing watchability filter; bounded fix authorized separately. |

Historical source: docs/DELEGATION.md, docs/PLAN.md, docs/orchestration/WT_PARALLEL_REFACTOR_PROPOSAL.md and WT_PARALLEL_SCOPE_PATCH.json. See #120 for original scope. No new issue or duplicate dispatch from old write-scope guesses. If original manifest is recovered, cross-reference against the then-current master and update these rows with exact acceptance criteria and verifiable current evidence. No closure until independently reviewed.
