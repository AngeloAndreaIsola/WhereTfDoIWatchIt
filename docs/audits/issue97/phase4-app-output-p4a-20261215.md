# Issue #97 Phase 4 application output for the December NL cohort

The offline run loaded all 15 December titles through the application’s JustWatch adapter, canonical PostgreSQL persistence and typed detail API. The default provider setup produced **1 AGREE, 0 DISAGREE and 6 APP-MISSING** across the seven eligible independent advertised offers. Paddington’s channel was also missing in the separate year-variance row. Dune’s Rakuten rental appeared in the app and remains **MANUAL_PENDING** on the independent side. A one-offer probe with `max_amazon` enabled exposed a class discrepancy for Inception.

The [machine-readable application output](phase4-app-output-p4a-20261215.json) contains the actual database rows, typed API output, custody identity fields, reconciliation and diagnostic probes. Its SHA-256 is `58c7c3992100e2c3cddf53a8a7e15eb01af57784e79bfb608ca47479165398a6`.

## Application-output comparison

All rows use market `NL` and title-level scope. `offer_type` is the class stored by the application, serialized by the API and rendered in the offer badge. The API also returns `access_type`. The table identifies the canonical provider by the database slug and records the API service label when present. An empty field for the target package means the app had zero rows for that service in the measured scope. [API serialization](../../../backend/tracker/views.py#L2954) [Offer badge](../../../frontend/components/OfferRow.tsx#L238)

| Row | Title and typed TMDb key | Independent provider and advertised class | Custody package and token | Database provider and `offer_type` | API service, `offer_type`, `access_type` | Result |
|---|---|---|---|---|---|---|
| C02 | Inception · `movie/27205` | HBO Max via Prime Video Channels · `addon` | `amazonhbomax / FLATRATE` | Empty for `max_amazon` | Empty | **APP-MISSING** |
| C03 | Dune · `movie/438631` | HBO Max via Prime Video Channels · `addon` | `amazonhbomax / FLATRATE` | Empty for `max_amazon` | Empty | **APP-MISSING** |
| C04 | The Matrix · `movie/603` | HBO Max via Prime Video Channels · `addon` | `amazonhbomax / FLATRATE` | Empty for `max_amazon` | Empty | **APP-MISSING** |
| C06 | The Wire · `series/1438` | HBO Max via Prime Video Channels · `addon` | `amazonhbomax / FLATRATE` | Empty for `max_amazon` | Empty | **APP-MISSING** |
| C07 | The Godfather · `movie/238` | SkyShowtime via Prime Video Channels · `addon` | `amazonskyshowtime / FLATRATE` | Empty, canonical channel slug unresolved | Empty | **APP-MISSING** |
| C08 | The Office (US) · `series/2316` | SkyShowtime via Prime Video Channels · `addon` | `amazonskyshowtime / FLATRATE` | Empty, canonical channel slug unresolved | Empty | **APP-MISSING** |
| B3 | Inception · `movie/27205` | Netflix NL · `subscription` | `netflix / FLATRATE` | FK `2`, `netflix / subscription` | `Netflix / subscription / subscription` | **AGREE** |
| C05, variance | Paddington · `movie/116149` | HBO Max via Prime Video Channels · `addon`, Prime display year `2015` | `amazonhbomax / FLATRATE`, release year `2014` | Empty for `max_amazon` | Empty, title metadata year `2014` | **APP-MISSING** within **MATCH-WITH-VARIANCE** |
| B3, manual | Dune · `movie/438631` | Rakuten TV NL · rental class unobserved, separate `buy` owner attestation | `wuaki / RENT` | FK `50`, `rakuten_tv / rent` | `Rakuten TV / rent / rent` | **MANUAL_PENDING**, app rental present |

B1 supplies the six eligible channel observations. B2 confirmed Paddington’s identity as the same work with a one-year display-label variance. B3 supplies the Netflix match and the unresolved Dune rental. The restricted owner attestation for Dune/Rakuten confirms `buy` at the message time, `2026-12-15T12:01:20Z`. The retained Dune input and app output each contain one Rakuten `rent` and zero Rakuten `buy` rows. The buy attestation remains outside the rental comparison. Direct `max` and `skyshowtime` subscriptions visible in the cohort are different services from the Prime Video Channels offers.

## Missing rows and class discrepancy

1. **Mapped HBO Max channel skipped under the default setup.** The offline provider catalogue recognized `amazonhbomax`, created `max_amazon` with `addon_parent=prime` and `is_enabled=False`, and stored the NL mapping with external ID `amazonhbomax`. The title adapter emits `provider_id=max_amazon`. The refresh resolver finds the disabled provider from the raw external ID but returns no provider for the canonical ID, whose final fallback requires `is_enabled=True`. The run logged `unsupported_provider` for ten HBO Max channel observations, five title-level and five Wire season-level. Replaying only the retained Inception `amazonhbomax / FLATRATE / _4K` offer reproduced zero stored rows and an empty `source_reported_offers` array with HTTP 200. This is a provider resolution candidate because the fallback’s behavior depends on which representation reaches the writer. [Provider bootstrap defaults](../../../backend/tracker/services/provider_catalogue.py#L99) [Adapter translation](../../../backend/availability/sources/justwatch.py#L572) [Refresh skip](../../../backend/availability/services/refresh.py#L869) [Provider resolution](../../../backend/availability/services/refresh.py#L1156)
2. **HBO Max class discrepancy with the provider enabled.** In a second disposable database, the one-offer Inception probe flipped only `Provider.is_enabled` for `max_amazon`. The canonical slug then resolved. PostgreSQL stored FK `51`, `max_amazon / subscription`, and the HTTP 200 response exposed `service=max_amazon`, `offer_type=subscription`, `access_type=subscription`, `is_addon=false` and `required_base=""`. The independent class is `addon`, so this probe is **DISAGREE** under the enabled configuration. The production adapter normalizes `FLATRATE` directly to `subscription`. The Issue #97 collection helper has an additional conversion for verified channel packages. The probe reproduced the offer class discrepancy with one retained input and changed no application code. The API seam lacked variant identifiers in custody, which limits interpretation of the additional access fields. [Production normalization](../../../backend/availability/sources/justwatch.py#L602) [FLATRATE mapping](../../../backend/availability/services/normalize.py#L40) [Collection helper channel conversion](../../../backend/availability/services/issue97_collection.py#L152)
3. **SkyShowtime channel mapping absent.** The package maps to an empty slug and has no channel-parent entry. The adapter skipped both title rows and nine Office season rows. Replaying only the retained Godfather `amazonskyshowtime / FLATRATE / HD` offer reproduced the unmapped warning, zero stored rows and an empty `source_reported_offers` array with HTTP 200. [Channel alias and parent tables](../../../backend/availability/sources/justwatch_providers.py#L104) [Adapter package lookup and skip](../../../backend/availability/sources/justwatch.py#L572)

## Cohort output

The default run returned HTTP 200 for 15 title reads and 27 season reads. All 85 persisted offers appeared as `source_reported_offers`, with 29 title rows and 56 season rows. Each stored offer has a numeric provider FK, canonical provider slug, market, typed TMDb key, JustWatch node ID, class and season or episode slot in the artifact. The API projection includes its source and observed fields. The custody identity retains IMDb ID and release year, and the artifact also records the `ProviderContent` identity metadata written by the app where available.

| Title | Typed TMDb key | JustWatch / IMDb / release year | Title output by stored slug and API `offer_type` | Season offers |
|---|---|---|---|---:|
| Inception | `movie/27205` | `tm92641 / tt1375666 / 2010` | `netflix/subscription`, `prime/subscription`, `max/subscription`, `rakuten_tv/rent` | 0 |
| Dune | `movie/438631` | `tm305113 / tt1160419 / 2021` | `max/subscription`, `rakuten_tv/rent` | 0 |
| Dark | `series/70523` | `ts55668 / tt5753856 / 2017` | `netflix/subscription` | 3 |
| Breaking Bad | `series/1396` | `ts4 / tt0903747 / 2008` | `netflix/subscription` | 5 |
| Stranger Things | `series/66732` | `ts38796 / tt4574334 / 2016` | `netflix/subscription` | 5 |
| The Platform | `movie/619264` | `tm824398 / tt8228288 / 2019` | `netflix/subscription` | 0 |
| The Holdovers | `movie/840430` | `tm1261131 / tt14849194 / 2023` | `rakuten_tv/rent` | 0 |
| The Godfather | `movie/238` | `tm155580 / tt0068646 / 1972` | `prime/subscription`, `skyshowtime/subscription` | 0 |
| Parasite | `movie/496243` | `tm414170 / tt6751668 / 2019` | `videoland/subscription`, `rakuten_tv/buy` | 0 |
| The Matrix | `movie/603` | `tm10 / tt0133093 / 1999` | `prime/subscription`, `max/subscription`, `rakuten_tv/rent` | 0 |
| The Farewell | `movie/565310` | `tm445971 / tt8637428 / 2019` | `prime/subscription`, `rakuten_tv/buy` | 0 |
| Coherence | `movie/220289` | `tm165603 / tt2866360 / 2014` | Empty, retained search passed with zero offers | 0 |
| Paddington | `movie/116149` | `tm140389 / tt1109624 / 2014` | `videoland/subscription`, `npo_start/free_with_ads`, `max/subscription` | 0 |
| The Office | `series/2316` | `ts22138 / tt0386676 / 2005` | `netflix/subscription`, `prime/subscription`, `disney/subscription`, `skyshowtime/subscription`, `nlziet/subscription` | 38 |
| The Wire | `series/1438` | `ts22047 / tt0306414 / 2002` | `max/subscription` | 5 |

All title ingestions completed. Of the 146 retained offer records, 62 were title-level and 84 season-level. The adapter omitted 40 records for unmapped packages (`amazon` 22, `amazonskyshowtime` 11, `mejane` 5, `cinemember` 1 and `kinepolis` 1). The persistence resolver skipped 21 of the 106 translated records as `unsupported_provider` (`max_amazon` 10, `apple_tv_store` 7, `pathe_thuis` 3 and `npo_plus` 1). The per-case artifact lists both counts and the corresponding packages or provider slugs. Coherence contributes a resolved title and an empty app response. Its retained empty search supports no claim about availability elsewhere.

## Replay method and boundaries

The run followed A5’s isolated PostgreSQL and in-process HTTP pattern. It used the cached backend-test image for dependencies, a read-only mount of the manifest worktree’s `backend`, a read-only custody mount and PostgreSQL `16.15` on a private internal Docker network with tmpfs storage and no published port. The app’s `DisposableDatabaseRunner` verified the isolated `db-test` configuration and created `test_wtdwi_test`. The replay verified the database name, user and tracker migration `0065` within the disposable cluster. Both clusters and their networks were removed. The request transport was blocked and the guard recorded zero attempted requests through it. A targeted harness ran the operations below without rerunning the A5 or full test suite.

1. Read the restricted JSON files by pinned SHA-256. Use the original canary cases for Inception and Dune after confirming identical market, identity, offers and provenance in the cohort copies. Use the 12 other retained cohort search results in their original order, including Dark and Coherence. Replace the cohort’s lost Breaking Bad search with the recovery search and use its recovery seasons. Keep all four retained cohort season groups and the Breaking Bad group under their original series IDs. The artifact records every input reference. B1, B2, B3 and the owner attestation supply comparison evidence only.
2. Project the retained title into one search edge at `data.popularTitles.edges[].node`. Copy the JustWatch ID to `id`, preserve `objectType` verbatim, and map title, year, TMDb and IMDb IDs to `content.title`, `content.originalReleaseYear` and `content.externalIds`. For seasons use `data.node.seasons` under the original show ID and copy the recorded season number to `content.seasonNumber`. Use the one retained typed search hit for each title. The custody summaries lack the complete ranked search responses.
3. Copy each offer’s retained technical name, verbatim monetization and presentation type to `package.technicalName`, `monetizationType` and `presentationType`. Feed those fields to the parser unchanged. Leave unavailable fields absent, including package and offer IDs, user-facing package names, source URLs, dates beyond the retained year, languages, prices and availability windows. The application supplies its own defaults and normalizations. In particular, names of newly created providers can be literal slugs in this replay.
4. Bootstrap NL providers through `run_sync_provider_catalogue` using one local `GetProviders` response containing the distinct observed technical names and their observed monetization tokens. Those sets are a projection of the retained offers. Preserve the app’s migrated provider rows and default enabled flags. No package alias or parent was added by the harness. The separate configuration probe explicitly enabled only `max_amazon` after this bootstrap.
5. Seed the local tracked identity from each retained title’s TMDb ID, type, title and year. Set the test viewer’s market to NL. Follow `record_title_attempt → AvailabilityRefreshService(JustWatchSource(JustWatchClient(http_post=...))).refresh_content(..., country="NL") → record_title_completion` for each case. The in-memory transport checks the country, operation and search title or parent ID. The normal adapter and writer produced canonical offers without manual offer insertion. Use the latest retained timestamp per title refresh, including its season captures, as the persistence clock. Keep each original capture time separately, including the per-node times for seasons. The write path sets `last_seen` from the replay clock and left `observed_at` null in these rows.
6. With the app read clock fixed at `2026-12-15T12:01:20Z`, query `/api/prime/{movie|series}/{tmdb_id}/?current_country=NL` and the corresponding `&season=N` routes through Django’s in-process client. Record the typed title fields and `source_reported_offers` output. Verify the market and identity on the response and join the reported service to its canonical slug from `get_title_offer_evidence`. Verify equality between displayed and stored keys by provider, type, season and class per title. Keep numeric primary keys as observed in the disposable database. Capture the two default single-offer diagnostics with transaction rollback and the enabled-provider probe in the second disposable database. [Normal targeted write](../../../backend/availability/services/refresh.py#L260) [Normal refresh bookkeeping](../../../backend/tracker/services/refresh_requests.py#L1162) [Typed detail routes](../../../backend/tracker/views.py#L3015)

## Accounting and scope of findings

| Layer | Result |
|---|---|
| Collection | **15/15 NL title observations**, including the Coherence empty result. Canary 2 attempts, cohort 17 including its initial 3, Breaking Bad recovery 2. Total **21 transmitted attempts**. The cohort count includes the lost Breaking Bad search. Canary reuse added zero attempts to the cohort. Cost **$0.00** based on canary provenance `cost_class=free` and the cohort and recovery `cost_usd=0.0` records. |
| Application output | **15/15** typed title responses, **14/15** with a title-level source-reported offer. The cohort harness used 1 mocked provider lookup, 15 mocked searches and 5 mocked season lookups. The two baseline one-offer probes used 2 additional mocked searches. The enabled-provider probe used 1 mocked provider lookup and 1 mocked search. Replay spend **$0.00**, external requests **0**. |
| Advertised-offer agreement | Independent panel **7 clean + 1 variance + 1 manual = 9**. The clean application comparison is **1 AGREE, 0 DISAGREE, 6 APP-MISSING** with default provider setup. The separate variance is **APP-MISSING** for the channel. The manual rental has an app row and an unresolved independent class. The enabled-provider probe is outside these denominators. |
| Entitlement | Unmeasured. |
| Playback | Unmeasured. |

The counts describe the retained cohort and the tested provider configuration. Catalogue-wide accuracy, precision and recall remain unestablished.

## Placement handshake

| Check | Startup and final |
|---|---|
| Repository | `AngeloAndreaIsola/WhereTfDoIWatchIt` |
| Git worktree | `local-review-worktree` |
| Branch | `AngeloAndreaIsola/qs97103-p4a` |
| HEAD | `0f25c5ffa4b4882af5cf9c5324db2a291927e656` |
| Startup Git status | Clean |
| Final changed paths | `docs/audits/issue97/phase4-app-output-p4a-20261215.md` and `docs/audits/issue97/phase4-app-output-p4a-20261215.json` |
