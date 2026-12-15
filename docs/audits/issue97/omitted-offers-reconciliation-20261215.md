# Issue #97 · Reconciliation of 40 omitted NL offers

The Phase 4 channel repair left **40 of 146 retained JustWatch offer records absent from the database and typed detail output**. Of these, **22** are missing mappings for Prime Video store transactions and **11** are supported offers skipped by the persistence resolver. **Six** streaming offers need a provider support decision, and **one** is a cinema listing outside the supported catalogue.

## Replay accounting

| Stage | Title records | Season records | Total |
|---|---:|---:|---:|
| Retained input | 62 | 84 | 146 |
| Adapter omitted a package with no mapping | 15 | 14 | 29 |
| Adapter emitted a canonical offer | 47 | 70 | 117 |
| Writer skipped the canonical offer as `unsupported_provider` | 11 | 0 | 11 |
| Persisted and presented in the post-repair replay | 36 | 70 | 106 |
| **Total omitted** | **26** | **14** | **40** |

P4A's baseline was `146 − 40 − 21 = 85`. The repaired replay added 11 `amazonskyshowtime` observations at the adapter and recovered 10 `max_amazon` observations at persistence. The 21 added add-ons were seven title-level and 14 season-level records. The remaining loss is `29 + 11 = 40`, so `146 − 40 = 106`. The post-repair report records equality between database row keys and the detail API's `source_reported_offers` across 15 title reads and 27 season reads. The channel-only change is present at the checked-out PR head. See P4A Markdown line 53, P4A JSON `accounting` and Phase 4 fix report lines 69–71.

## Evidence and failure paths

- **Input join.** The baseline files are `qs97103-p4a/docs/audits/issue97/phase4-app-output-p4a-20261215.{md,json}`. The baseline JSON matched the SHA-256 pinned in the Markdown, `58c7c3992100e2c3cddf53a8a7e15eb01af57784e79bfb608ca47479165398a6`. The post-repair totals come from `qs97103-fix/docs/audits/issue97/phase4-fix-report-20261215.md`. All four input digests matched P4A's `custody_inputs`. The record locators below use the `canary`, `cohort` and `recovery` keys from that object and zero-based array indices. I matched the typed identity and exact offer lists for all 15 title nodes and 27 season nodes to their custody records, including the original two canary cases and recovery for Breaking Bad. Per-case baseline omission counts matched P4A's `unsupported_packages_by_offer_count` and `persistence_skips`. The post-repair report supplies aggregate runtime accounting and the checked-out source supplies the record-level trace.
- **Adapter omission, 29 records.** `JustWatchSource._fetch_title` calls `_offers_for` for the title and each valid season. `provider_slug_for_package` returns the empty string for `amazon`, `mejane`, `cinemember` and `kinepolis`. `_offers_for` logs `justwatch_provider_unmapped` and continues before classifying monetization or constructing a `ProviderOffer`. The collection replay helper similarly marks a missing provider unresolved and skips that record from its comparison output. [Title and season calls](../../../backend/availability/sources/justwatch.py#L251) · [Package lookup](../../../backend/availability/sources/justwatch_providers.py#L267) · [Adapter omission](../../../backend/availability/sources/justwatch.py#L581) · [Collection helper](../../../backend/availability/services/issue97_collection.py#L152)
- **Persistence resolver skip, 11 records.** P4A records that catalogue sync created `apple_tv_store`, `pathe_thuis` and `npo_plus` and mapped their respective NL external IDs `itunes`, `pathe` and `npoplus`. New providers are created disabled. The adapter sends the canonical slug as `ProviderOffer.provider_id`. `AvailabilityRefreshService._provider` matches its input against scoped and unscoped external IDs, so looking up any of these three canonical slugs misses the mappings keyed by technical name. The static fallback accepts technical names and canonical channel slugs, so it misses these three standalone canonical slugs. The final slug lookup requires `is_enabled=True`. A lookup by the raw technical name would resolve the same disabled provider through its mapping. `_persist_locked` logs `unsupported_provider` and continues before grouping or writing the offer. This drops source observations for mapped services under the default activation policy. The resolver documents that mapped-but-inactive observations should be kept, and the catalogue tests expect disabled discovered services to remain visible and selectable. [Bootstrap defaults and external IDs](../../../backend/tracker/services/provider_catalogue.py#L99) · [Adapter provider ID](../../../backend/availability/sources/justwatch.py#L617) · [Provider resolver](../../../backend/availability/services/refresh.py#L1156) · [Writer skip](../../../backend/availability/services/refresh.py#L869) · [Discovered-service contract](../../../backend/tracker/tests/test_provider_catalogue_sync.py#L159)

## Classification by exact package and class

| Custody package and class | Record numbers | Count | Classification | WTDW catalogue intent and evidence |
|---|---|---:|---|---|
| `amazon / RENT` | 2, 7, 14, 18, 23, 26 | 6 | CONFIRMED_MAPPING_DEFECT | Supported as Prime Video store rental. The catalogue classifier identifies bare `amazon` as the storefront, the NL review maps its independently identified transactions to `prime / rent`, and the exact entitlement tests exercise `prime / rent` as payable. The missing JustWatch alias drops all six movie rentals at adapter lookup. [Storefront identity](../../../backend/tracker/services/provider_catalogue.py#L173) · [NL provider decision](../stage2b/issue97-provider-mapping-decisions.md#L7) · [Prime rental test](../../../backend/tracker/tests/test_entitlement_exact.py#L168) |
| `amazon / BUY` | 8–13, 31–40 | 16 | CONFIRMED_MAPPING_DEFECT | Supported as `prime / buy` under the same reviewed NL store class policy. These are two series-title and 14 season purchases. A matching `amazonprimevideo / FLATRATE` entry covers subscription access only. The title and season buys each use a distinct typed scope. [NL provider decision](../stage2b/issue97-provider-mapping-decisions.md#L7) · [Class-specific comparator](../../../scripts/reconcile_watchmode_offline.py#L34) · [JustWatch monetization classes](../../../backend/availability/services/normalize.py#L40) |
| `itunes / RENT` | 1, 6, 17, 19, 22, 25, 28 | 7 | CONFIRMED_PERSISTENCE_DEFECT | Supported as `apple_tv_store / rent`. The explicit iTunes storefront mapping and NL `itu` catalogue entry establish support. The adapter and writer paths above locate the omission after translation. [Storefront mapping](../../../backend/availability/sources/justwatch_providers.py#L82) · [NL catalogue entry](../../../backend/availability/sources/justwatch_providers.py#L228) |
| `pathe / RENT` | 5, 16, 24 | 3 | CONFIRMED_PERSISTENCE_DEFECT | Supported as `pathe_thuis / rent`. The registry maps `pathe`, includes the NL `pth` catalogue entry and preserves the rental class. [Provider mapping](../../../backend/availability/sources/justwatch_providers.py#L81) · [NL catalogue entry](../../../backend/availability/sources/justwatch_providers.py#L227) · [NL provider decision](../stage2b/issue97-provider-mapping-decisions.md#L13) |
| `npoplus / FLATRATE` | 30 | 1 | CONFIRMED_PERSISTENCE_DEFECT | Supported as `npo_plus / subscription`, with NL catalogue entry `npp`. Paddington's retained `npostart / ADS` is a different provider and class. [Provider mappings](../../../backend/availability/sources/justwatch_providers.py#L56) · [NPO Plus mapping](../../../backend/availability/sources/justwatch_providers.py#L76) · [NL catalogue entry](../../../backend/availability/sources/justwatch_providers.py#L223) · [NL provider decision](../stage2b/issue97-provider-mapping-decisions.md#L19) |
| `mejane / RENT` | 3, 15, 21, 27, 29 | 5 | UNRESOLVED | The five HD rentals are legitimate source observations for a transactional streaming service. The prior NL review identifies the distributor and records the absence of a reviewed canonical slug. A reviewed NL catalogue identity and decision to register meJane as its own storefront would establish WTDW support. [Prior provider decision](../stage2b/issue97-provider-mapping-decisions.md#L20) · [Manual-review branch](../../../backend/tracker/services/provider_catalogue.py#L173) |
| `cinemember / FLATRATE` | 20 | 1 | UNRESOLVED | Parasite's HD `FLATRATE` is a subscription signal. Custody supplies the technical name and no package metadata that establishes a reviewed canonical identity or the intended support. A retained NL `GetProviders` identity or equivalent first-party evidence and a catalogue support decision would resolve it. [Mapping policy](../../../backend/availability/sources/justwatch_providers.py#L14) · [Manual-review branch](../../../backend/tracker/services/provider_catalogue.py#L168) |
| `kinepolis / CINEMA` | 4 | 1 | INTENTIONALLY_UNSUPPORTED | Dune's `CANVAS` cinema listing is explicitly outside the streaming and rental catalogue. The actual offer drops on the adapter mapping miss. Catalogue sync classifies cinema-only packages as `unsupported_offer_type`. [Cinema policy](../../../backend/tracker/services/provider_catalogue.py#L73) · [Cinema classification branch](../../../backend/tracker/services/provider_catalogue.py#L168) |
| **Total** | **1–40** | **40** | | **22 mapping defects + 11 persistence defects + 6 unresolved + 1 intentionally unsupported** |

`EXPECTED_EXCLUSION` and `DUPLICATE_OR_VARIANT` each account for zero records. The 40 source records have distinct title or season, package and class keys. Each confirmed defect also lacked a persisted row for its exact typed scope, canonical provider and class in P4A. The repair added the two channel slugs only. Those additions cannot substitute for any of the 33 missing facts. Rendition does not drive either omission branch.

## Exact custody records

All rows are NL. The title column gives the typed TMDb key, parent or movie JustWatch node and release year. Season scope gives the season number, JustWatch season node and season release year. Custody season nodes have a null season TMDb ID, and the app uses the parent series TMDb ID. `Package` is the verbatim `provider_technical_name`. Numeric package IDs, package node IDs, offer IDs, HDR/SDR technology, prices and URLs are absent from these retained offer summaries. Presentation values are verbatim. `_4K`, `HD` and `SD` correspond to the adapter's `4k`, `hd` and `sd` qualities. [Season identity and offer construction](../../../backend/availability/sources/justwatch.py#L263) · [Variant fields](../../../backend/availability/sources/justwatch.py#L126) · [Quality mapping](../../../backend/availability/services/normalize.py#L57)

| # | Typed title · JustWatch · release year | Scope | Package | Monetization | Presentation | Custody locator |
|---:|---|---|---|---|---|---|
| 1 | Inception · `movie/27205` · `tm92641` · 2010 | Title | `itunes` | `RENT` | `_4K` | `canary.cases[0].offers[4]` |
| 2 | Inception · `movie/27205` · `tm92641` · 2010 | Title | `amazon` | `RENT` | `_4K` | `canary.cases[0].offers[6]` |
| 3 | Inception · `movie/27205` · `tm92641` · 2010 | Title | `mejane` | `RENT` | `HD` | `canary.cases[0].offers[7]` |
| 4 | Dune · `movie/438631` · `tm305113` · 2021 | Title | `kinepolis` | `CINEMA` | `CANVAS` | `canary.cases[1].offers[1]` |
| 5 | Dune · `movie/438631` · `tm305113` · 2021 | Title | `pathe` | `RENT` | `HD` | `canary.cases[1].offers[3]` |
| 6 | Dune · `movie/438631` · `tm305113` · 2021 | Title | `itunes` | `RENT` | `_4K` | `canary.cases[1].offers[4]` |
| 7 | Dune · `movie/438631` · `tm305113` · 2021 | Title | `amazon` | `RENT` | `_4K` | `canary.cases[1].offers[6]` |
| 8 | Breaking Bad · `series/1396` · `ts4` · 2008 | Title | `amazon` | `BUY` | `HD` | `recovery.ops[0].offers[1]` |
| 9 | Breaking Bad · `series/1396` · `ts4` · 2008 | S1 · `tss26` · 2008 | `amazon` | `BUY` | `HD` | `recovery.ops[1].seasons[0].offers[1]` |
| 10 | Breaking Bad · `series/1396` · `ts4` · 2008 | S2 · `tss29` · 2009 | `amazon` | `BUY` | `HD` | `recovery.ops[1].seasons[1].offers[1]` |
| 11 | Breaking Bad · `series/1396` · `ts4` · 2008 | S3 · `tss28` · 2010 | `amazon` | `BUY` | `HD` | `recovery.ops[1].seasons[2].offers[1]` |
| 12 | Breaking Bad · `series/1396` · `ts4` · 2008 | S4 · `tss27` · 2011 | `amazon` | `BUY` | `HD` | `recovery.ops[1].seasons[3].offers[1]` |
| 13 | Breaking Bad · `series/1396` · `ts4` · 2008 | S5 · `tss25` · 2012 | `amazon` | `BUY` | `HD` | `recovery.ops[1].seasons[4].offers[1]` |
| 14 | The Holdovers · `movie/840430` · `tm1261131` · 2023 | Title | `amazon` | `RENT` | `_4K` | `cohort.cases[6].offers[0]` |
| 15 | The Holdovers · `movie/840430` · `tm1261131` · 2023 | Title | `mejane` | `RENT` | `HD` | `cohort.cases[6].offers[1]` |
| 16 | The Holdovers · `movie/840430` · `tm1261131` · 2023 | Title | `pathe` | `RENT` | `SD` | `cohort.cases[6].offers[2]` |
| 17 | The Holdovers · `movie/840430` · `tm1261131` · 2023 | Title | `itunes` | `RENT` | `_4K` | `cohort.cases[6].offers[3]` |
| 18 | The Godfather · `movie/238` · `tm155580` · 1972 | Title | `amazon` | `RENT` | `SD` | `cohort.cases[7].offers[3]` |
| 19 | The Godfather · `movie/238` · `tm155580` · 1972 | Title | `itunes` | `RENT` | `_4K` | `cohort.cases[7].offers[4]` |
| 20 | Parasite · `movie/496243` · `tm414170` · 2019 | Title | `cinemember` | `FLATRATE` | `HD` | `cohort.cases[8].offers[1]` |
| 21 | Parasite · `movie/496243` · `tm414170` · 2019 | Title | `mejane` | `RENT` | `HD` | `cohort.cases[8].offers[2]` |
| 22 | Parasite · `movie/496243` · `tm414170` · 2019 | Title | `itunes` | `RENT` | `HD` | `cohort.cases[8].offers[3]` |
| 23 | Parasite · `movie/496243` · `tm414170` · 2019 | Title | `amazon` | `RENT` | `HD` | `cohort.cases[8].offers[4]` |
| 24 | The Matrix · `movie/603` · `tm10` · 1999 | Title | `pathe` | `RENT` | `HD` | `cohort.cases[9].offers[3]` |
| 25 | The Matrix · `movie/603` · `tm10` · 1999 | Title | `itunes` | `RENT` | `_4K` | `cohort.cases[9].offers[4]` |
| 26 | The Matrix · `movie/603` · `tm10` · 1999 | Title | `amazon` | `RENT` | `_4K` | `cohort.cases[9].offers[6]` |
| 27 | The Matrix · `movie/603` · `tm10` · 1999 | Title | `mejane` | `RENT` | `HD` | `cohort.cases[9].offers[7]` |
| 28 | The Farewell · `movie/565310` · `tm445971` · 2019 | Title | `itunes` | `RENT` | `HD` | `cohort.cases[10].offers[1]` |
| 29 | The Farewell · `movie/565310` · `tm445971` · 2019 | Title | `mejane` | `RENT` | `HD` | `cohort.cases[10].offers[2]` |
| 30 | Paddington · `movie/116149` · `tm140389` · 2014 | Title | `npoplus` | `FLATRATE` | `HD` | `cohort.cases[12].offers[2]` |
| 31 | The Office · `series/2316` · `ts22138` · 2005 | Title | `amazon` | `BUY` | `HD` | `cohort.cases[13].offers[5]` |
| 32 | The Office · `series/2316` · `ts22138` · 2005 | S1 · `tss27124` · 2005 | `amazon` | `BUY` | `HD` | `cohort.season_cases[2].seasons[0].offers[6]` |
| 33 | The Office · `series/2316` · `ts22138` · 2005 | S2 · `tss27489` · 2005 | `amazon` | `BUY` | `HD` | `cohort.season_cases[2].seasons[1].offers[6]` |
| 34 | The Office · `series/2316` · `ts22138` · 2005 | S3 · `tss27832` · 2006 | `amazon` | `BUY` | `HD` | `cohort.season_cases[2].seasons[2].offers[5]` |
| 35 | The Office · `series/2316` · `ts22138` · 2005 | S4 · `tss27797` · 2007 | `amazon` | `BUY` | `HD` | `cohort.season_cases[2].seasons[3].offers[5]` |
| 36 | The Office · `series/2316` · `ts22138` · 2005 | S5 · `tss27310` · 2008 | `amazon` | `BUY` | `HD` | `cohort.season_cases[2].seasons[4].offers[5]` |
| 37 | The Office · `series/2316` · `ts22138` · 2005 | S6 · `tss27032` · 2009 | `amazon` | `BUY` | `HD` | `cohort.season_cases[2].seasons[5].offers[5]` |
| 38 | The Office · `series/2316` · `ts22138` · 2005 | S7 · `tss27445` · 2010 | `amazon` | `BUY` | `HD` | `cohort.season_cases[2].seasons[6].offers[5]` |
| 39 | The Office · `series/2316` · `ts22138` · 2005 | S8 · `tss27190` · 2011 | `amazon` | `BUY` | `HD` | `cohort.season_cases[2].seasons[7].offers[5]` |
| 40 | The Office · `series/2316` · `ts22138` · 2005 | S9 · `tss26971` · 2012 | `amazon` | `BUY` | `HD` | `cohort.season_cases[2].seasons[8].offers[5]` |

## Proposal

1. **Restore the 22 Prime Video store offers.** In [`justwatch_providers.py`](../../../backend/availability/sources/justwatch_providers.py#L267), add a catalogue rule for the exact NL offer signature `amazon` plus `RENT` or `BUY` that resolves to `prime`. Use the same rule in [`JustWatchSource._offers_for`](../../../backend/availability/sources/justwatch.py#L581) and [`replay_scope.record_offers`](../../../backend/availability/services/issue97_collection.py#L152). Keep the provider catalogue's existing `amazonprimevideo` mapping slot and `prv` partition filter for NL. The shared rule should require the transactional class and preserve the original package in the offer variant. Test a movie with both `amazon / RENT / _4K` and `amazonprimevideo / FLATRATE / HD`, a series with both title and season `amazon / BUY / HD`, an NL `amazon / FLATRATE` negative case, and an out-of-scope market. Exercise targeted DB and typed API output, the collection helper, and existing Prime purchase-only entitlement behavior. Replay the cohort and expect exactly six added movie rentals, two added series-title buys and 14 added season buys.
2. **Restore the 11 mapped standalone offers.** In [`AvailabilityRefreshService._provider`](../../../backend/availability/services/refresh.py#L1135), let canonical JustWatch slugs resolve through an existing scoped or unscoped JustWatch mapping on the same provider whose external ID maps back to that slug. Use the existing [`technical_names_for`](../../../backend/availability/sources/justwatch_providers.py#L338) registry lookup and preserve market precedence, the raw technical-name path and the existing channel case. This makes source observation ingestion independent of enablement for these registered identities. Extend the [default catalogue bootstrap regression](../../../backend/availability/tests/test_justwatch_channel_offers.py#L53) pattern with NL `itunes / RENT`, `pathe / RENT` and `npoplus / FLATRATE`. Assert that freshly synced providers stay disabled, each canonical slug and its raw ID resolve to the same FK, and the typed API reports the exact classes. Include `npostart / ADS` in the NPO case and check both rows, plus a disabled unmapped slug and a mapping in another market as negative cases. The full replay should add seven Apple TV Store rentals, three Pathé Thuis rentals and one NPO Plus subscription.

The expected replay total after both proposals is **139 persisted and presented** if all listed regressions pass, with six provider decisions open and one cinema listing excluded. This audit used retained artifacts and source inspection. Current availability, entitlement and playback were outside its scope.

## Placement handshake

| Check | Startup and final |
|---|---|
| Repository | `AngeloAndreaIsola/WhereTfDoIWatchIt` |
| Git worktree | `qs97103-om1 (local review worktree)` |
| Branch | `AngeloAndreaIsola/qs97103-om1` |
| HEAD | `81735396b6a40c05d3425eac0d9c33ddd5d13ede` |
| Startup Git status | Clean |
| Final changed path | `docs/audits/issue97/omitted-offers-reconciliation-20261215.md` |
