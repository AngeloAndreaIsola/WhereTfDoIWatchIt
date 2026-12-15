# Issue #97 Phase 4 channel offer repair

The December NL replay under default bootstrap returned **7 AGREE, 0 DISAGREE and 0 APP-MISSING** for the seven clean advertised-offer comparisons. Paddington’s channel was present with the recorded year variance. The Dune Rakuten rental was present in the app and remains **MANUAL_PENDING** independently. Both new regression tests reproduced the defects on the base commit and passed after the repair.

## Placement and source verification

| Check | Verified value |
|---|---|
| Repository | `AngeloAndreaIsola/WhereTfDoIWatchIt` |
| Worktree | `/Users/angeloandreaisola/orca/workspaces/WhereTfDoIWatchIt/qs97103-fix` |
| Branch | `AngeloAndreaIsola/qs97103-fix` |
| Startup and final HEAD | `0f25c5ffa4b4882af5cf9c5324db2a291927e656` |
| Startup status | Clean |
| Final status | Four application files, one new regression module and this report, all uncommitted |

The P4A and P4R citations matched the checked-out code before edits. In the base commit, `provider_catalogue.py:99–122` persisted the `prime` parent and left `is_enabled=False`. `justwatch.py:572–616` emitted the canonical provider slug and normalized monetization without package context. `refresh.py:869–881, 1156–1184` skipped unresolved slugs and required enablement in the general slug fallback. `normalize.py:40–43` treated `FLATRATE` as subscription and `issue97_collection.py:152–158` converted subscriptions to add-ons for verified packages. `justwatch_providers.py:104–164` already mapped `amazonhbomax` and lacked both entries for `amazonskyshowtime`. The six baseline misses comprised four disabled HBO Max channel rows and two unmapped SkyShowtime channel rows.

## Changes

| Path | Change |
|---|---|
| [`justwatch_providers.py:128`](../../../backend/availability/sources/justwatch_providers.py#L128) | Map the retained `amazonskyshowtime` identity to the distinct `skyshowtime_amazon` slug and add its `prime` host. Derive canonical channel slugs from the same package and parent tables. P4A and B1 C07/C08 identify the NL channel independently of direct SkyShowtime. |
| [`refresh.py:1171`](../../../backend/availability/services/refresh.py#L1171) | Resolve existing canonical JustWatch channel providers through the same static identity fallback that already accepts their technical names. The exception is limited to verified channels. |
| [`justwatch.py:118`](../../../backend/availability/sources/justwatch.py#L118) | Apply the collection helper’s verified-package rule in shared `justwatch_offer_type`. The production adapter calls it for each offer. It converts subscriptions on verified channels to `addon` and preserves other classes, including standalone `FLATRATE` as `subscription`. |
| [`issue97_collection.py:156`](../../../backend/availability/services/issue97_collection.py#L156) | Use the same classifier in collection replay. |
| [`test_justwatch_channel_offers.py:41`](../../../backend/availability/tests/test_justwatch_channel_offers.py#L41) | Exercise the production adapter against a mocked GraphQL search and exercise default provider sync through normal title refresh and persistence for both channels. The bootstrap test also checks each channel’s parent and activation state. |

Provider catalogue sync explicitly leaves new services disabled, and registered mappings already allow ingestion for disabled providers. That contract supports resolving the canonical channel slug during refresh while keeping catalogue activation opt-in. The channel’s `addon_parent` is `prime`, the delivery platform. Max and SkyShowtime each have their own distinct standalone provider. Both channel rows were created with `is_enabled=False` and `addon_parent=prime` in the replay. [Provider bootstrap policy](../../../backend/tracker/services/provider_catalogue.py#L12) · [Provider relationship](../../../backend/tracker/models.py#L233) · [Existing catalogue sync test](../../../backend/tracker/tests/test_provider_catalogue_sync.py#L48)

## RED and GREEN

The runs used the repository’s `DisposableDatabaseRunner` and the test environment values from `docker-compose.test.yml`. The local harness `/tmp/qs97103-fix.YJ0HuG/offline-pg.sh` runs cached images `wtdwi-test-63837-backend-test:latest` and `postgres:16-alpine` with pulls disabled. Each invocation uses a fresh internal Docker network and tmpfs PostgreSQL, publishes zero ports, mounts the checkout read-only and removes its database container and network on exit. PostgreSQL reported `16.15`.

```sh
sh /tmp/qs97103-fix.YJ0HuG/offline-pg.sh manage.py test --noinput -v 2 \
  availability.tests.test_justwatch_channel_offers
```

On the original application code, this ran two tests and exited `1`. The captured output shows both failures.

```text
availability_offer_skipped source=justwatch provider=max_amazon country=NL tmdb_id=481992 reason=unsupported_provider
justwatch_provider_unmapped title=tm481992 country=NL package=amazonskyshowtime ... monetization=FLATRATE
AssertionError: Items in the second set but not the first:
'max_amazon'
'skyshowtime_amazon'
- {'max_amazon': OfferType.SUBSCRIPTION, 'netflix': OfferType.SUBSCRIPTION}
+ {'max_amazon': OfferType.ADDON,
+  'netflix': OfferType.SUBSCRIPTION,
+  'skyshowtime_amazon': OfferType.ADDON}
Ran 2 tests in 0.042s
FAILED (failures=2)
```

The post-fix run used the same harness and these test labels in one invocation. It exited `0` with `Ran 190 tests in 3.387s` and `OK`.

| Test module | Passed |
|---|---:|
| `availability.tests.test_justwatch_channel_offers` | 2 |
| `availability.tests.test_issue97_collection` | 8 |
| `availability.tests.test_issue97_stage_e_app_replay` | 14 |
| `tracker.tests.test_issue97_availability_contract` | 12 |
| `tracker.tests.test_entitlement_exact` | 25 |
| `tracker.tests.test_provider_catalogue_sync` | 10 |
| `availability.tests.test_aggregators` | 119 |

## Default-setup December replay

The replay used the same pinned P4A artifact and four custody digests. It verified the original two canary cases against the reused copies, used the Breaking Bad recovery title and seasons, and checked the retained title and season inputs against P4A. The script projected the same retained identity, technical package name, monetization token and rendition into the mocked `GetSearchTitles` and `GetTitleNode` responses. It left absent IDs, URLs, prices, languages and windows outside the payload. The `GetProviders` response used the same distinct package and monetization sets as P4A. It preserved migrated provider rows and automatic bootstrap defaults, then ran `record_title_attempt → refresh_content → record_title_completion` at the P4A clocks. The read clock was `2026-12-15T12:01:20Z`. The temporary invocation was `sh /tmp/qs97103-fix.YJ0HuG/offline-pg.sh /audit/replay.py`.

The replay verified `test_wtdwi_test`, user `wtdwi_test` and tracker migration `0065` inside the disposable cluster. It matched the persisted provider, class and scope to `source_reported_offers` from all 15 typed title responses and 27 season responses, each HTTP 200. It persisted and presented **106 rows** from 146 retained offers, up from P4A’s 85. The 21 added rows were seven title-level and 14 season-level add-ons. The adapter logged 29 unmapped offers and the writer logged 11 unsupported-provider skips. Total output comprised 36 title rows and 70 season rows. Fourteen titles had a title-level offer. Coherence remained empty. The transport served one provider lookup, 15 title searches and five season lookups locally. The external request guard recorded **zero attempts** and replay spend was **$0**.

| Row | Typed TMDb key | Independent advertised class | Default DB provider FK, slug and class | HTTP `service / offer_type / access_type` | Result |
|---|---|---|---|---|---|
| C02 Inception | `movie/27205` | `addon` | `51 / max_amazon / addon` | `max_amazon / addon / addon` | AGREE |
| C03 Dune | `movie/438631` | `addon` | `51 / max_amazon / addon` | `max_amazon / addon / addon` | AGREE |
| C04 The Matrix | `movie/603` | `addon` | `51 / max_amazon / addon` | `max_amazon / addon / addon` | AGREE |
| C06 The Wire | `series/1438` | `addon` | `51 / max_amazon / addon` | `max_amazon / addon / addon` | AGREE |
| C07 The Godfather | `movie/238` | `addon` | `52 / skyshowtime_amazon / addon` | `skyshowtime_amazon / addon / addon` | AGREE |
| C08 The Office (US) | `series/2316` | `addon` | `52 / skyshowtime_amazon / addon` | `skyshowtime_amazon / addon / addon` | AGREE |
| B3 Inception Netflix | `movie/27205` | `subscription` | `2 / netflix / subscription` | `Netflix / subscription / subscription` | AGREE |
| C05 Paddington | `movie/116149` | `addon`, Prime display year 2015 | `51 / max_amazon / addon` | `max_amazon / addon / addon`, app year 2014 | MATCH-WITH-VARIANCE, channel present |
| B3 Dune Rakuten | `movie/438631` | Rent unobserved, `buy` separately attested | `50 / rakuten_tv / rent` | `Rakuten TV / rent / rent` | MANUAL_PENDING, app rent present |

## Limits

- The December observations verify the two channels’ advertised classes in the measured NL cohort. The custody lacks the exact package and offer identifiers used in entitlement resolution. The API returns `is_addon=true` for the channel rows and `required_base=""` in this replay, while the provider catalogue stores `addon_parent=prime`. Entitlement, playback and catalogue-wide accuracy remain unmeasured.
- The SkyShowtime channel mapping covers the title and season intake tested here. Custody supplies no verified package filter `shortName` for a dedicated SkyShowtime channel catalogue partition.
- Older observations retain their stored classes. The corrected class is written on subsequent refresh, and normal targeted-read provenance keeps positives from earlier runs in history. This repair contains no data migration or backfill. [Targeted-read provenance](../../../backend/availability/services/reconciliation.py#L336)
