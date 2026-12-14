# Issue #97 — Phase B Vertical Slice Report (offline)

- **Date:** 2026-12-13 (tests executed 2026-12-14 local)
- **Branch:** `feat/97-vertical-slice` (off `origin/master` @ `b3dd341`)
- **Scope:** VERTICAL SLICE ONLY. Offline. No live/provider/Notte calls, no U1 probe, no spend, no push/PR/merge, no production activation, no dependency changes.
- **Design authority:** B7 overlay (`madtom/docs/audits/issue97/phaseB-B7-corrections-20261213.md`) supersedes conflicting lines; B1–B6/B8/B10 as noted.

## What was proven

1. **Self-hosted transport route selection (no new subclass).** `AVAILABILITY_EGRESS`/`get_transport` accepts `"selfhosted"` and selects the existing `DirectHTTPTransport`, behind the same `post()` wrapper and reservation → egress ordering. `"direct"` is unchanged; unknown routes still raise `ValueError` with no fallback.
2. **Pure extractor stub + contract parity.** A test-only extractor parses the recorded `TransportResponse` fixture (`issue97_synthetic_justwatch.json`, case `movie-27205-nl` / `GetSearchTitles`), then the trusted builder produces a valid schema-v2 envelope. All 8 recorded offers survive with the expected classification (see golden list below), `coverage.complete == true`, `total_offers == 8`.
3. **Zero-cost, fail-closed negatives (offline).**
   - `resolve_cost_policy`: `justwatch` = free + allowed; `watchmode`/`streaming_availability` = metered + denied; unknown/blank = unknown + denied. `require_zero_cost` raises `SourceFetchStopped` before any reservation/egress.
   - Egress to a non-allowlisted host is denied by both `post()` and `DirectHTTPTransport._send` before `requests.Session.post` is touched.
   - Offline sandbox denies sockets (counted), scrubs `NOTTE_API_KEY` from the process env, and records Zero `NotteClient`/`Session` constructions.
4. **B5 provenance record.** Per-execution record of function id/version, contract version, market, transport, cost class, input/output SHA-256 + byte sizes, and `run_id`. Deterministically derived `provenance_id`; no session id, fingerprint, proxy, signed URL, or API key. `assert_no_restricted_fields` enforces this.
5. **B3 registry candidate, unpromoted.** In-memory `RegistryCandidate` with `state=CANDIDATE`, `status=CREATED_UNEXECUTED`, `transport_kind=passthrough`, `executed_transport=DirectHTTPTransport/selfhosted`, `runtime_profile=trusted-direct-http-v1`. Contract pin (`FUNCTION_ID`/`FUNCTION_VERSION`, `fe1b97b6…`) is carried separately from the Notte passthrough lineage id/version. `InMemoryExtractionRegistry` refuses `ACTIVE`; `active()` returns `None`. No migrations.

## Golden offer set (fixture replay)

| # | provider_technical_name | monetization_type | offer_type |
|---|---|---|---|
| 1 | netflix | FLATRATE | subscription |
| 2 | amazonmubi | FLATRATE | subscription |
| 3 | amazonprimevideo | RENT | rent |
| 4 | amazonprimevideo | BUY | buy |
| 5 | wuaki | ADS | free_with_ads |
| 6 | youtubefree | FREE | free |
| 7 | fixtureunknown | FLATRATE | subscription |
| 8 | netflix | fixture_unknown | unknown |

All offers carry the injected requested market `NL`. The two `netflix` rows and two `amazonprimevideo` rows survive dedupe because the full-observation variant key differs.

## Minimal production surface changed

- `backend/availability/sources/justwatch_transport.py` — `get_transport`: add `"selfhosted"` alias → `DirectHTTPTransport()` (no second `AvailabilityTransport` subclass; admission treats it like `direct`, `intermediary is None`).
- `backend/availability/services/source_permissions.py` — add `CostPolicy`, `resolve_cost_policy`, `require_zero_cost` (lazy `SourceFetchStopped` import; no cycle).
- Test-only: `backend/availability/tests/issue97_slice_support.py`, `backend/availability/tests/test_issue97_vertical_slice_offline.py`.

### F-B10 justification (new helpers)

`resolve_cost_policy` / `CostPolicy` / `require_zero_cost` did not previously exist (grep-confirmed). They are the smallest fail-closed seam that lets admission refuse metered/unknown sources before any reservation, without touching the existing permission/budget machinery. Selector reuse needed no abstraction: `selfhosted` maps onto the already-shipped `DirectHTTPTransport`.

## Verification (verbatim)

- New slice module: `Ran 12 tests in 0.195s` — `OK`
- Adjacent transport/contract suites: `Ran 78 tests in 2.484s` — `OK`
- `availability` app: `Ran 1981 tests in 78.522s` — `OK (skipped=1)`
- `tracker` app: `Ran 2202 tests in 94.817s` — `OK`

All runs used `./scripts/test-backend-isolated.sh` (ephemeral Postgres; network disabled in the slice harness).

## Explicit non-actions

- No live provider/JustWatch/Notte call; no U1 probe; no spend.
- No push, PR, or merge.
- No production activation: registry candidate is `CANDIDATE`/`CREATED_UNEXECUTED`, never `ACTIVE`.
- No dependency changes (`requirements`/`Dockerfile` untouched); stdlib-only test doubles.
- Notte downtime/fallback paths untouched.

## Completion

Vertical slice completed on branch `feat/97-vertical-slice` at HEAD `e6d6c32`. Commits:

- `62d01ca` feat(#97): add selfhosted transport alias and zero-cost admission gate
- `5f73253` test(#97): offline vertical slice for selfhosted route, parity, provenance
- `196736e` docs(#97): record offline vertical slice report
- `00ac60d` test(#97): P04 container-level egress enforcement for offline workers
- `1d87bc8` feat(#97): wire zero-cost policy into real post() admission (P01)
- `519248d` refactor(#97): P02 SDK-free default runtime — notte deps opt-in only
- `e6d6c32` test(#97): P05/P06 permission, reservation, adversarial and provenance boundaries
