# #97 NL cohort prep packet — 2026-12-14 (PREPARATION ONLY, zero requests)

Branch `feat/97-vertical-slice` @ `1df2e9f` (local ahead-of-master lineage; `origin/master`/`017a41f` = merge #253). No live/provider/Notte calls, no cohort execution, no spend, no push/PR/merge, no code changes for this packet. Factory #254–#260 untouched. Prompt score: n/a — claude-roast skill unavailable in this worker context; stated explicitly rather than invented.

## 1. Exact cohort manifest (verified from file)

File `docs/audits/issue97/notte-cohort-proposal-20261205.json`
- file sha256 `2ea023280fa931cfede589a0cdfc47b909d59eb90e22e949e53019c30e14ffd8` (recomputed, matches task)
- `proposal_sha256=e6db5f5999eeeaa77e57a6e5b65d1612b133ce36a034d66658deb1ee29f14e72`
- `search_document_sha256=997e0b1f6ce3bafba0fd722cf62936762a2dfd5d0c2ad3305ad9a382da373f51`
- `season_document_sha256=1a25d9a644109f471a6a8e3e5c48130339478d9d9967768a7808b6df2b63f859`
- `maximum_combined_attempts=20`, `maximum_title_attempts=15`, `maximum_separately_reviewed_season_attempts=5`, `minimum_seconds_between_sends=5`, `maximum_retries=0`, `maximum_burst=1`, `maximum_in_flight=1`, `maximum_additional_pages=0`, `maximum_incremental_paid_spend=0`, `authorized_attempts=0`, `policy=issue97-notte-nl-cohort-v1`, `market=NL`, `endpoint=https://apis.justwatch.com/graphql`, `transport=notte`, sdk `1.10.20`, function `09303f5b-…` v`v20261201_085723`.
- Batches `[2,5,8]` = 15 titles (10 movies, 5 series). All `country=NL`, `live_attempts_allocated=0`, `proposed_search_operation=GetSearchTitles`, movies `pending_season_operation=null`, series `pending_season_operation=GetTitleNode`.

| scope_id | title | year | tmdb | media_type | operations | request_sha256 | identity_evidence_sha256 |
|---|---|---|---|---|---|---|---|
| movie-27205-nl | Inception | 2010 | 27205 | movie | search | ee850ff3a768d81bd83f7a88cccfd09328223e80149fb43a2a76630c0b8845be | 4d4a57db6b0686ea7f2b3de9f95eb9467e11becefd551cd96de6091bd908589c |
| movie-438631-nl | Dune | 2021 | 438631 | movie | search | 5084750f4a1423099805b2d99f866dc3578c13a401de1801ebd21f76a211ff81 | 03fd27dc34b2711dc8aaaca1cdc66a02d00d080a93a3c981fd818e6f422a9230 |
| series-1396-nl | Breaking Bad | 2008 | 1396 | series | search+seasons | 514b7f62863c2f02ed7a071c93d7b642ba869977b7f27df12f12122af17d2aa9 | 7685411f05c8b2389ac7379f72b03912c5b3ce49f36b3a21c9e61fd6674c1f14 |
| series-70523-nl | Dark | 2017 | 70523 | series | search+seasons | a766457fed5281f439d9b25be7150c607a1c404de1ef49b9273d17ffecbada15 | e029ca87bbb50a427bc545986c4e60a39f7301debbdc1d9f97973a9f3ae949f9 |
| series-66732-nl | Stranger Things | 2016 | 66732 | series | search+seasons | 996faba46a432c8131c198b2c3794f767fab779111102ebaeb241958ea05409d | 444e7addf56f5fea77d732bda4a0952b70e5ad67aa404987125e0b3ffb8fa220 |
| movie-619264-nl | The Platform | 2019 | 619264 | movie | search | 5c67dfa1e63580c1255cf582c5a742a381e022c1e3706cd95ee81c2b465c08f3 | ed42eb367dcde44e78a4e44cecf28f65dd0ddcbfb1b6fdc9131fc27a3de57200 |
| movie-840430-nl | The Holdovers | 2023 | 840430 | movie | search | 69a5070dd25d8782ac6e0ee420d7ee3436023636c75e06eba7b85d8b20874413 | b4ba95858b37471f0c0821bf901f78346e189e8706e1bf0fb75014eb9d9a3db2 |
| movie-238-nl | The Godfather | 1972 | 238 | movie | search | 8ab853f7d9bdd5a20ea6ec8e51a97d91130fdff3584df8e1cf035f75541ee923 | f81b13ca6d16aa8029de1cfeb83c3bb02cfc691c4a4b3ebbd9f39f4ca8f8ee2b |
| movie-496243-nl | Parasite | 2019 | 496243 | movie | search | 12253cbce7e91fb9a48e5856ff4be3f36b58d4c6c888ae7b80972c2be41cece8 | 2abf986aa2a804acf87a7261b737b2a53b63b0f2c64d955c4b233bb52efd5e1c |
| movie-603-nl | The Matrix | 1999 | 603 | movie | search | 4e713475b78e9a4678bfba9fbea821b09a9ed2308e91e16939a4defc1bc2663b | 56b9dac0a197019f736dacffbaf3c4e1cfb1eb817d580c282421b75ae3ae0597 |
| movie-565310-nl | The Farewell | 2019 | 565310 | movie | search | 04c149a5a47dbddb36b76f48452b244fce5a7166b772b7ae480ec06ba2d58cc0 | 3ed2c0c878ca14e9def342178d1927f2bf32a9ee739fec69ec1258ba5a9a9004 |
| movie-220289-nl | Coherence | 2014 | 220289 | movie | search | 0d7eab774e4e6d938a64c5cfc933cefc8aa2e8121f55e72f487a0f523b999f55 | e33f4aba5e64cb5de4cb23285bacaa107d962f5f9ef6b705abc40f0fd188eaaa |
| movie-116149-nl | Paddington | 2014 | 116149 | movie | search | 6be4549c74815c274c9b54bf41de4fbc6ee1b3b78b017a2d4bd3f2a15ca681a5 | f6279b0663a8e62c1706f87f20c872030d0e9a8e7b94b71b711220b334ce4da1 |
| series-2316-nl | The Office | 2005 | 2316 | series | search+seasons | 66de7a5799f3b015f9170300491c5cefc7beec8ef9e776109b245a8ae814e8cf | 02188370e858933c0624382abf16edae9c5f7c0dd4a52586024a1ca8fa2af278 |
| series-1438-nl | The Wire | 2002 | 1438 | series | search+seasons | 25a0276e8ed6b070e11b24b101629a51326cfb71f7100028d19ef8624b8afaa1 | b15d8b5538d446f7794eb59c3baa66f8658efcafa709de37f5225e45f3bb62e4 |


Server code mirror: `backend/availability/services/issue97_notte_cohort.py:74` hard-caps `maximum_combined_attempts=20`.

## 2. Canary reuse / freshness + remaining budget

Canary custody `~/.orca/bots/quota-scout/restricted/issue97-canary-20261213/`:
- `evidence.json` sha256 `e4b0c988b36f3dfe31e1771c2f513e29180927c8e8db380b8a24963359090ee5` (verified), `runner.py` sha256 `42c46a53f1cfbaf129f60784e5c113df85f5fc922774f6093360690c706bb501` (verified).
- `verdict=LOCAL_REAL_TITLE_CANARY_PASSED`, `total_http_attempts=2`, `mode=live`, `started 2026-12-14T18:08:53Z`, `finished T18:08:58Z`.
- Inception: jw `tm92641`, MOVIE 2010, imdb `tt1375666`, tmdb 27205, 8 offers `{rent:4, subscription:4}`.
- Dune: jw `tm305113`, MOVIE 2021, imdb `tt1160419`, tmdb 438631, 7 offers `{rent:4, subscription:2, unknown:1}`.
- Per-offer sanitized keys: `provider_technical_name`, `monetization_type_verbatim`, `offer_type_normalized` (via `availability.services.normalize.normalize_justwatch_offer_type`), `presentation_type`. Provenance: `contract_schema=2`, `cost_class=free`, function id/version, market `[NL]`, output bytes+sha (e.g. Inception 6393 bytes `6c4eed7e…`), `recorded_at` per case.
- DB posture: disposable `wtdwi_test` @ `db-test`, DEBUG on — i.e. **diagnostic open-receipt path**, not the Notte cohort grant path. This is the central reuse caveat (see §7).

Freshness rule search: no numeric cohort freshness/reuse window found in `notte-cohort-review-20261205.md`, `issue97-103-acceptance-20261205.md` (which states fresh coverage 0/15 as of 2026-12-05), or client code. Availability staleness machinery (`last_checked_at`-style) exists for the product cache but is not a cohort-reuse rule. **Therefore no reuse is authorized by existing docs.** Recommendation for owner decision (do not adopt silently): reuse Inception+Dune **iff** cohort execution starts within 72h of canary `recorded_at` (2026-12-14T18:08Z → expires 2026-12-17T18:08Z) **and** #97 matrix records them as `reused-canary` with canary timestamps, otherwise re-search. This protects the `$0`/cap rationale while avoiding silent staleness. If owner rejects reuse, remaining searches = 15.

Remaining budget (proposal caps, retries=0, no extra pages):
- Reuse both: 13 searches + 5 season ops = **18 max HTTP attempts**. Pacing `minimum_seconds_between_sends=5`, burst/in-flight 1 → sequential floor `18×5s = 90s` of send-spacing (plus latency); timeline ≈ batch order (2,5,8) minus 2 reused = batches 5+8, seasons interleaved immediately after their series search resolves (never parallel).
- No reuse: 15 + 5 = **20 max** (proposal ceiling), pacing floor `20×5s = 100s`.
- Diagnostic receipt (if runner stays on diagnostic path) allows 40, so either fits (see §7); cohort grant path independently caps at 20 combined — runner must enforce the *lower* of the two and count reservations, not just transmitted (canary already did: `reservations_delta` vs `transmitted` via `capture_transport_attempts`).

Abort rule — recommendation: **abort-all on first hard failure** (inherited from canary: any `error`, `page is None`, `usable_matches != 1`, or acceptance failure sets `verdict=FAILED` and `break`s — runner.py `run_live`). Justification: cohort validity depends on uniform provenance; a hard transport/identity failure signals systemic breakage (auth, pacing, doc drift), and continuing would burn the 20-cap on low-trust rows. Soft per-title outcomes (empty offers with valid identity + envelope) are recorded and do **not** abort (see taxonomy §3). If owner prefers skip-and-continue, that must be explicit in approval — it changes denominators for #97 accuracy.

## 3. Runner adaptation delta vs canary runner (42c46a53…)

Canary runner (`run_live`, 481 lines): exactly 2 cases, loop `for case in CASES`, `JustWatchClient(retries=1)` (**note: retries=1 conflicts with cohort `maximum_retries=0`** — cohort runner must set `retries=0` and treat the client's internal `_execute` retry loop as a budget hazard: each retry is a real transmitted attempt; count via `capture_transport_attempts`, assert `transmitted == reservations_delta` or abort), `_reserve` enforces ≥5s pacing internally (no extra sleep), `match_titles` = exactly-one MOVIE+year+`tmdb_id_int`+`has_native_id`, `build_case_envelope` + `acceptance()` + provenance, break-on-first-failure, sanitized `offer_evidence()` (no URLs/prices).

Required cohort changes (minimal, no repo code change in this prep):
1. **Manifest-driven loop**: load 15 rows from proposal JSON (batches 2/5/8), assert file sha + `proposal_sha256` before any send; skip Inception/Dune rows iff reuse approved (§2).
2. **Series season op**: after a series search yields exactly-one usable SHOW match, call `JustWatchClient.seasons(node_id=title.id, country="NL")` (`justwatch_client.py:768ff`, operation `GetTitleNode`, `SEASONS_QUERY` at :311 selecting `... on Show { seasons(sortDirection: ASC) { ...TitleDetails } }`, variables = `_common_variables(country, language, best_only) + nodeId`). This is a **distinct document/variables** from search — proposal pins it via `season_document_sha256=1a25d9a6…` and accepts only 5 such ops. Match seasons by `season_number`; never substitute episode ops (`EPISODES_QUERY` :331 is out of cohort scope). Generalize `match_titles` by `object_type` (MOVIE vs SHOW) + tmdb + year (+ first-release year for shows); canary hardcodes MOVIE.
3. **Per-title acceptance**: identity (tmdb+year+type, exactly one usable), offers uncollapsed (preserve every offer incl. `unknown` class — Dune canary kept 1 unknown), envelope valid (`coverage.total_offers == offer_count`), provenance complete. Season rows: per-season identity + offers, parent show linkage recorded.
4. **Evidence schema extension**: add `price`/`currency` **only where the client exposes them** (canary deliberately omitted prices; do not fabricate), `season_number` where present, `request_sha256` echo from manifest, `reservations_before/after`, `transmitted`, `verdict` per case + cohort verdict. Keep verbatim monetization + normalized class pairs.
5. **Accounting table template** (per title): `scope_id | op | reservations_delta | transmitted | http_status | verdict | recorded_at`. Cohort totals must reconcile: transmitted ≤ 20 (or 18 reused), reservations == transmitted (retries=0), diagnostic `attempts` delta == transmitted.
6. **Disposable DB lifecycle**: fresh ephemeral Postgres (`wtdwi_test`-style, host asserted, DEBUG posture asserted), migrate, seed justwatch Source enabled, assert diagnostic/cohort budget row fresh (zero prior attempts — canary preflight), run, snapshot budgets before/after, tear down container/network, preserve only sanitized evidence JSON under restricted custody (0600). Never point at shared/prod DB.
7. **Failure taxonomy → action**: HTTP 401/403 denied, challenge/CAPTCHA HTML, 429, malformed JSON/GraphQL errors, zero-or-many identity matches, empty-offers-with-identity → record verbatim class + stop **only** for denied/challenge/429/malformed/no-identity (hard, abort-all per §2); empty-offers = soft record-and-continue (valid observation of unavailability, counts in denominator).

Transport admission on master: `post()` path via `JustWatchClient._execute(payload,label)` with label `search`/`seasons` → `justwatch_transport` budget check (`check_request_budget`/`charge_request_budget`); diagnostic receipt `_DEV_OPERATIONS={search,seasons}` so seasons are inside the diagnostic cap.

## 4. #97 verification matrix (independent first-party)

Per title × provider × offer (uncollapsed), compare cohort observation against first-party evidence the owner reports from the provider's own site/app (official provider pages/apps per owner-reported artifact — no scraping claims). One row per (title, provider, monetization class, presentation, season# for series):
- **source**: provider official page/app title page (owner-captured, timestamped, NL market, account-neutral landing view noted); JW side: cohort offer (provider technical name + verbatim/normalized monetization + price/currency if recorded).
- **comparison window**: first-party capture within 24h of cohort `recorded_at` (proposal for owner confirmation; no existing numeric window found — same caveat as §2). Canary rows use their 2026-12-14 timestamps.
- **classification**: `match` (provider+class agree), `mismatch-provider`, `mismatch-class`, `mismatch-season`, `jw-only` (no first-party counterpart), `firstparty-only` (missing JV offer), `unverifiable` (first-party inaccessible/login-walled).
- **denominators**: accuracy/retrieval computed **only over supported/verifiable rows** (`match`+`mismatch*`); `unverifiable` excluded from both numerator and denominator and reported separately. Empty-offer titles contribute one `no-offer` row each.
- **defect path**: any `mismatch-*`/`jw-only`/`firstparty-only` → GH issue with scope_id, both timestamps, sanitized offer pair, screenshot/URL of first-party page; no raw JW payload in issue.

Prepare the 15-title × provider grid now (providers unknown until execution — grid generated from evidence post-run; this packet defines columns/keys, not outcomes).

## 5. #103 offline entitlement audit scope (parallel, NO execution)

Dimensions × cohort offers: base subscription (`included`), ad-supported tier exclusion, add-ons (`addon`), free (`free`), rent/buy (`rent_buy`), not-owned (`none`), regional/market (NL), presentation (4K/HDR/SDR where recorded), season-level offers for series.

Backend verdict paths to audit (file:line, read-only):
- `backend/tracker/models.py:647` `Subscription.access_mode` choices `included/addon/free/rent_buy/none` + `uniq_user_provider_subscription`.
- `backend/tracker/services/entitlement.py:124` `evaluate_entitlement(fact, rules, selection, as_of)` (+ `in_window:70`, `latest_rule:192`, `project_title:196`).
- `backend/tracker/services/access.py:237` `UserAccess`, `:287 build_explicit_access`, `:297 build_user_access`, `AccessVerdict:80`.
- `backend/tracker/services/entitlement_selections.py` (viewer/selection normalization, used `api_v2.py:457`, `views.py:630`).
- `backend/tracker/api_v2.py:496` + `views.py:2884,2960` emission of `classified.entitlement_fields()`.
- Offer normalization: `backend/availability/services/normalize.py:40 JUSTWATCH_MONETIZATION_TYPES`, `:84 normalize_justwatch_offer_type` (unknown verbatim → `unknown` class must never silently become entitled).

Deterministic offline test plan (existing suites to extend, no live data): `test_issue103_api.py`, `test_watchability.py`, `tests/reviewed_entitlement.py`, `test_metered_gate_policy.py` — add matrix cases: each access_mode × each monetization class (subscription/free/rent/buy/unknown/ads?) × NL/other market × addon present/absent × season-vs-show offer. Assert verdict + `entitlement_fields()` output; unknown-class offers must be non-entitled or explicitly `unverifiable`, never `included`.

Evidence gaps needing first-party proof (offline audit cannot close): whether a given NL provider tier (ad-supported) is actually included in the owner's plan; addon ownership; regional catalogue differences. **No playback claims** — audit verdicts are catalogue-level only.

## 6. Exact owner approval sentence (not yet given — for signature)

> I authorize the #97 NL cohort execution exactly as prepared in `docs/audits/issue97/cohort-prep-packet-20261214.md` against proposal sha256 `e6db5f5999eeeaa77e57a6e5b65d1612b133ce36a034d66658deb1ee29f14e72`: at most 18 transmitted HTTP attempts (13 remaining searches + 5 GetTitleNode season operations, retries 0, ≥5s between sends, sequential/single-flight) reusing the two 2026-12-14 canary observations for Inception and Dune [or: 20 attempts / 15 searches if reuse is rejected], $0 incremental spend, disposable PostgreSQL only, abort-all on first denied/challenge/429/malformed/no-identity failure, sanitized evidence preserved under restricted custody, and no other live, provider, or Notte calls beyond those attempts.

## 7. Risks / blockers

- **Season-op contract**: `GetTitleNode` seasons document exists (`SEASONS_QUERY`, `season_document_sha256=1a25d9a6…`) with variables `nodeId+language+country+formatPoster+formatOfferIcon+profile+filter` via `_common_variables`; risk is document drift between pinned sha and deployed function v`v20261201_085723` — preflight must hash-verify the exact query string the client sends before spending op #16.
- **Diagnostic caps**: `_DEV_MAX_REQUESTS=40`, `_DEV_MIN_INTERVAL_SECONDS=5.0`, `_DEV_OPERATIONS={search,seasons}`, `_DEV_COUNTRIES={NL}` (`source_permissions.py:64-67`), receipt window 12h anchored at first committed reservation (`diagnostic_started_at`, `_open_receipt:302`). 18–20 fits under 40, but the anchor means a stale disposable DB with an old anchor silently denies — runner must assert fresh DB + unset anchor (canary preflight does). Cohort-grant path (non-diagnostic) caps at 20 combined and requires separate signed receipt — **decision needed: diagnostic vs cohort grant admission for the run**; canary used diagnostic, proposal describes Notte cohort grant. Do not mix ledgers.
- **search count=20 ambiguity**: `search_titles(count=20)` default returns up to 20 edges (`justwatch_client.py:736`) across remakes/series/movie same-name titles; exactly-one usable match by tmdb+year+type is the only safeguard — `usable_matches != 1` must hard-fail that title (abort-all if systemic).
- **Reuse freshness decision** (§2) + **comparison-window decision** (§4): both need explicit owner numbers; none exist in current docs.
- **Retries hazard**: canary client `retries=1` vs cohort `maximum_retries=0` — cohort runner must force 0 and assert transmitted==reservations.
- **Unknown monetization class** (Dune had 1): evidence must keep verbatim; #103 audit must not map unknown→entitled.

Statement: prep-only, zero requests sent, nothing pushed/merged. This file is the one local docs commit; `/tmp` scratch copy mirrors it.
