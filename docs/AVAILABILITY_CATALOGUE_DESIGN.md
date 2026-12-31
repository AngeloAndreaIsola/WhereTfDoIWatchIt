# Availability catalogue: design

Issue #161 asks for a view of everything the app knows to be available, beyond the watchlist. This document is based on commit `218f9b5`. It is a design only: nothing here has been built, and no database was measured. Anything not checked in the code is marked "unverified".

The short version: most of the browsing page already exists. Two things are missing. The app never says how much of a service it has actually read, and titles read from an official service stay hidden until the app has its own record for them. The first slice fixes the first problem and puts a number on the second.

Backend paths below are relative to `backend/`.

## 1. What exists today

### What you can already do

- **Browse beyond the watchlist.** The Catalog page calls `/api/catalog/unified/` (`frontend/lib/api.ts:461-474`). Its official half starts from every visible `Movie` record, which includes series, and not from the watchlist (`tracker/views.py:319`).
- **See scraper titles in the same list.** The unofficial half reads stored `ProviderContent` rows (`availability/persistence/repositories.py:701-756`).
- **Filter.** The page sends search text, type, genre, year, service, service category, country, status, quality, score, watched state, languages, access type, duration and actors (`frontend/app/catalog/page.tsx:137-172`).
- **Sort and page.** You can sort by rating, year or title (`tracker/views.py:427-464`). The page asks for 24 results at a time (`page.tsx:140`), and the server allows at most 100 (`tracker/views.py:82`).
- **See counts on service cards.** Each card has one available-items number per service (`tracker/services/provider_status.py:241-253`). Unofficial catalogues with a discovery record also show discovered and pending counts (`frontend/components/ProviderGrid.tsx:241-249`).
- **Browse without outside traffic.** `test_unified_catalog_never_fetches_refreshes_or_searches` checks that the list does not fetch, refresh or search (`tracker/tests/test_unified_catalog_canonical.py:329`).

### What is missing

| The issue asks for | Today |
|---|---|
| Baseline audit | This section provides it. `docs/CAPABILITY_MATRIX.md` covers only three unofficial scrapers and has no country information. |
| Coverage counters per service and country | Missing. Card counts are per service only, and they include season and episode rows because the query has no type filter (`provider_status.py:241-253`). |
| A complete view of stored provider titles | Partly there. See the gap below. |
| Source and freshness | Partly there. Results name their source, but a last-seen label appears only on some official titles (`page.tsx:634-641`). Unofficial entries have a `last_seen` value (`availability/services/catalogue_query.py:299`), which the response drops (`tracker/services/unified_catalogue.py:283-306`). |
| No claim of completeness | Missing. The page says "Browse all titles" (`page.tsx:496`), which promises too much. |

### The main gap: titles that are stored but never listed

The official half needs a `Movie` record. The unofficial half accepts only scraper services or rows from the old scraper import (`repositories.py:728-731`). A title read from an official service that has no `Movie` record therefore appears in neither half.

Reading a catalogue does not create `Movie` records by itself: the only place in `availability/services` that creates one is the acceptance of a reviewed match (`availability/services/candidate_acceptance.py:166`). How many titles are hidden this way is unverified.

**Update (second slice):** the main list now also shows these titles when they have a trusted mapping, each with its last-seen date (`matched_catalogue_items` in `tracker/services/unified_catalogue.py`). Still not listed: unmatched entries, entries whose `Movie` is quarantined, and entries of disabled services.

## 2. Coverage counters

### Two levels, because the data has two levels

A `ProviderContent` row says "this service lists this title". It has no country column (`availability/models.py:327-407`). An `Offer` row has a service, a country and a TMDb number, and the number is required (`availability/models.py:436-449`). An entry without a match can therefore never have an offer (`availability/services/refresh.py:888-892`).

So unmatched entries can be counted per service, but **not per country**. The page must say this and must not show a zero for each country.

### Counters per service

| Counter | Source table | Query in words |
|---|---|---|
| Catalogue entries | `ProviderContent` | Count this service's rows that are marked available and have type movie or series. |
| Unmatched entries | `ProviderContent`, `ContentMapping` | Of those entries, count the ones with no trusted mapping for the same service and the same service-side ID. Use `trusted_mapping_query` (`availability/services/identity_policy.py:55-80`), because an automatic title match is not trusted for Mediaset and YouTube. |
| Entries not listed | The same, plus `Movie` | Of those entries, leave out scraper services and `legacy_scraper` rows. Count the rest that have no trusted mapping to a visible `Movie` of the same type and that the list does not show as matched titles either. The list and this counter share one rule, `listable_matched_entries`. This is what remains of the gap from section 1. |

The last two counters overlap, so never add them together. These are entries, not unique titles. Two sources can store the same film under different service-side IDs. "Marked available" is also not proof: a normal read that does not see a title leaves the old mark in place (`availability/models.py:344-347`).

### Counters per service and country

First collect the offers for one service and one country, including inactive ones. Turn each offer into a title: the TMDb number plus "movie" or "series". Season and episode offers count towards their series, because they carry the series number (`availability/domain/enums.py:10-12`). **Titles known** is the number of different titles.

Then reconcile those offers with the existing service, and put each title in the first group that fits:

| Group | Rule |
|---|---|
| Confirmed, included or free | An offer has evidence `VERIFIED` and type `subscription`, `free` or `free_with_ads`. |
| Confirmed, extra payment only | An offer has evidence `VERIFIED` and type `rent`, `buy` or `addon`. |
| Reported by a source | An offer has evidence `SOURCE_REPORTED`. |
| Last seen earlier | An offer has evidence `STALE`. |
| Uncertain | An offer has evidence `UNKNOWN`, or is verified with type `unknown`, or reconciliation returned nothing for the title. |
| Not available now | Everything else. |

The groups always add up to titles known. Do not count `Offer.currently_available` directly: it says nothing about age, whether the offer period is open, or doubt about the match (`availability/domain/reconciliation.py:131-149`). "Included" here describes the offer. It does not mean that you have the subscription.

### Last successful read

The source table is `SyncRun`. For the chosen service and country, take the newest `completed_at` among runs with status `SUCCEEDED`. Do this separately for title checks (mode `TARGETED`) and catalogue reads (every other mode), and separately for each source.

This date has three limits, and the page must respect them:

1. A successful run means that something was read, not that everything was read. JustWatch, for example, reads its catalogue in batches.
2. A run is recorded only for service and country pairs that produced offers (`availability/services/refresh.py:950-964`). A read that found nothing usable leaves no run, so a missing run means "no recorded read", not "never tried".
3. The date a whole source last finished comes from `RefreshRun`, which has no country (`tracker/services/bulk_refresh.py:970-1008`). It must not be shown as a country date.

Do not use `SyncCursor` to decide whether a read was complete. Ordinary walks delete their row when they finish (`bulk_refresh.py:976-985`), while JustWatch keeps a marker in the row (`tracker/services/justwatch_sync.py:89-95`). A present or missing row therefore has no single meaning.

### How to show services that are partly read or never read

The API returns one of three read states. None of them means "complete", because the data cannot prove that.

| State | Rule | Text on the page |
|---|---|---|
| `no_recorded_read` | No successful run for this service and country. | "No recorded catalogue read for this country. Titles may be missing." |
| `title_checks_only` | Successful runs exist, but all are title checks. | "Only individual titles were checked. This is not the service's full catalogue." |
| `catalogue_read` | At least one successful catalogue run. | "Catalogue last read on [date]. Some titles may still be missing." |

If the newest run failed or was partial, the page adds "The latest read did not finish properly." A state of `no_recorded_read` can still come with known titles, so the page shows both. With no titles at all, it says "No titles known yet", never "Nothing available". It never shows a percentage, because the real size of a service's catalogue is not known.

## 3. Browsing by service and country

Keep the current Catalog page and endpoint. A second catalogue page would duplicate the filters and paging for little gain.

- **Filters.** Keep the current ones. When you choose both a service and a country, the same offer must match both (`tracker/services/filtering.py:345-352`). That is already right for this view.
- **Country for unofficial titles.** That filter uses the service's home country or a country stored on the row (`repositories.py:748-751`), not an offer. The page should not call such a result confirmed in that country.
- **Sorting.** Keep rating, year and title. Do not sort by freshness: a recent check does not make a title a better choice.
- **Paging.** Keep page numbers and 24 results per page until the measurements in section 4 show a problem.
- **Subscription, rent and buy.** The access filter already offers included, free, rent and buy choices (`frontend/components/AccessTypeFilter.tsx:14-19`). Keep extra payment in its own group in the counters, and never add it to "included or free".
- **Unknown availability.** Show "Not confirmed" with the last-seen date if there is one. Never turn an unknown into "not available".
- **Entries without a matched title.** Show them in a separate "Not matched yet" list for one service, with the service's own title, year, link and last-seen date. They have no country, so a country filter must not apply to them. Mixing them into the main list would break its rule of one result per title.

The specification and the code disagree about rent and buy. `docs/SPEC.md:57` says that these offers are never stored, but a test requires a stored rent offer (`availability/tests/test_justwatch_provider_resolution.py:17-18, 92-96`). This design follows the code. The owner should settle the rule (section 6).

## 4. Performance

### Indexes that exist

| Table | Useful indexes |
|---|---|
| `Offer` | service + country; type + TMDb number; `currently_available` (`availability/models.py:448-471, 497-500`) |
| `ProviderContent` | service + service-side ID; type; `currently_available`; unique identity (`availability/models.py:373-393, 409-430`) |
| `ContentMapping` | unique service + service-side ID (`availability/models.py:758-764`) |
| `SyncRun` | status, plus the automatic indexes on service, source and country (`availability/models.py:295-306`) |

The counters start from service + country on `Offer` and from service on `ProviderContent`. Both have an index, so the first slice needs no migration.

### Work that grows with the catalogue

- **The current list.** Every request loads and reconciles offers for all `Movie` records left after the title filters (`filtering.py:300-318`). It then merges, sorts and cuts the page in Python (`views.py:427-510`). Asking for page 1 costs about as much as asking for the last page.
- **Title search.** It looks for text anywhere in the title (`repositories.py:746-747`). An ordinary index does not help with that.
- **The new counters.** They reconcile every offer of one service in one country, including season and episode offers. That is why the endpoint accepts one pair at a time and why the page loads the counters separately from the list.

### What to measure before changing anything

Measure on a copy of real data, without outside traffic: the number of `Movie`, `ProviderContent` and `Offer` rows; the size of the largest service and country pair; the number of queries, total time and memory for one counter request on that pair; and the time for page 1 of the list with and without a service filter.

As a proposed limit, not a measured one: if the largest pair takes more than one second, store the counters after each refresh instead of adding indexes by guesswork.

## 5. First slice: a coverage panel on the Catalog page

One PR, with no migration, no new dependency and no outside traffic. When you filter on exactly one service and one country, the page shows what the app knows about that pair and what it does not know. The result list itself does not change.

### Endpoint

`GET /api/catalog/coverage/?provider=<slug>&country=<two letters>`, added next to `catalog/unified/` in `tracker/urls.py:19`.

- Both parameters are required. A missing or badly formed one gives 400. An unknown service or country gives 404.
- Accept services with `is_enabled=False`: they can have stored offers (`availability/tests/test_justwatch_provider_resolution.py:80-96`).
- Match the service slug and the country without regard to upper or lower case.
- The endpoint only reads the database. It never starts a refresh.

| Field | Meaning |
|---|---|
| `provider` | Object with `slug` and `name`. |
| `country` | Two-letter code in capitals. |
| `generated_at` | Time of the calculation, also used as "now" for every freshness check. |
| `titles.known` | Number of different titles with a stored offer for this pair. |
| `titles.confirmed_included_or_free`, `titles.confirmed_extra_payment`, `titles.source_reported`, `titles.last_seen_earlier`, `titles.uncertain`, `titles.not_available_now` | The six groups from section 2, in that order. Together they equal `titles.known`. |
| `service_wide.catalogue_entries`, `service_wide.unmatched_entries`, `service_wide.entries_not_listed` | The three service counters from section 2, for all countries together. |
| `reads.state` | `no_recorded_read`, `title_checks_only` or `catalogue_read`. |
| `reads.last_catalogue_read_at`, `reads.last_title_check_at` | Newest successful date of each kind, or null. |
| `reads.latest_incomplete` | True if any source's newest finished run for this pair is `PARTIAL` or `FAILED`. |
| `reads.sources` | One object per source with a successful run: `slug`, `name`, `last_catalogue_read_at`, `last_title_check_at`. |

There is deliberately no `complete` field and no percentage.

### Backend work

1. In `OfferRepository`, add a read that returns all offers for one service and country, with the same related rows and order as `observations_for_contents` (`repositories.py:398-414`).
2. In `AvailabilityQueryService`, add a method that reconciles those rows in one pass, as `get_reconciled_for_contents` does (`availability/services/query.py:193-221`). Unlike that method, keep offers that are not available now, because the counters need them.
3. Add `availability/services/coverage.py` for the title groups, unmatched entries and reads. Compute `entries_not_listed` in a small `tracker/services/catalogue_coverage.py`, because it needs `Movie`, and build the response there.
4. Add a thin view next to `unified_catalog` in `tracker/views.py`, and one row in `docs/API.md` next to line 70.

### Page change

- Add `fetchCatalogCoverage(provider, country, signal)` next to `fetchUnifiedCatalog` in `frontend/lib/api.ts:461`.
- Add `frontend/components/CatalogCoverage.tsx` and place it between the filter bar and the scrape panel (`page.tsx:506-508`).
- Use the chosen filters `filters.providers` and `filters.country`. Do not use `current_country`, which is where you are and not what you filtered on (`page.tsx:165-169`).
- Without exactly one service and one country, show "Choose one service and one country to see how much we know about it." and send no request.
- Show the read-state sentence from section 2 first, then the title groups, then the service-wide numbers under the heading "For this service in all countries".
- Explain `entries_not_listed` as "Stored entries that this page cannot show yet."
- If the request fails, show "Coverage could not be loaded." The result list must keep working.
- Cancel the old request when the filters change, so that an old answer never appears under a new service.
- Change the intro to "Browse the titles we know about. This is not a complete list of what each service offers." and update the test that expects the old text (`frontend/__tests__/unofficial-catalog.test.tsx:95`).

### Tests to write

All names below are new; none of these tests exist yet. Backend tests go in `tracker/tests/test_c161_catalogue_coverage.py` and can use `ReconciliationFixtureMixin` (`availability/tests/reconciliation_fixtures.py:24`). Its sources have no freshness period of their own, so set `expected_refresh_interval_seconds` in the source configuration (`availability/freshness.py:98-109`); without it nothing counts as confirmed.

| Test | What it proves |
|---|---|
| `test_requires_one_known_service_and_country` | 400 and 404 answers, and a disabled service still works. |
| `test_groups_add_up_to_known_titles` | One title per group, and the sum is right. |
| `test_stale_offer_is_not_confirmed` | An old offer lands in "last seen earlier". |
| `test_rent_only_title_is_extra_payment` | Rent never counts as included. |
| `test_included_offer_wins_over_rent` | A title with both counts once, as included. |
| `test_season_offers_count_as_one_series` | Several seasons give one title. |
| `test_same_number_movie_and_series_are_two_titles` | The two types stay separate. |
| `test_other_service_and_country_are_not_counted` | Offers outside the chosen pair are ignored. |
| `test_unmatched_entries_are_service_wide` | The number is the same for every country. |
| `test_untrusted_mapping_counts_as_unmatched` | The Mediaset and YouTube rule is used. |
| `test_official_entry_without_movie_is_not_listed` | The gap from section 1 is counted. |
| `test_no_recorded_read_is_not_reported_as_complete` | Known titles without a run keep the warning state. |
| `test_title_checks_are_not_a_catalogue_read` | Title checks have their own state. |
| `test_latest_failed_read_is_flagged` | A failure after a success stays visible. |
| `test_coverage_never_fetches_or_refreshes` | Uses the same approach as `test_unified_catalog_canonical.py:329`. |
| `test_query_count_does_not_grow_with_titles` | Two titles and twenty titles need the same number of queries. |

Run them with `./scripts/test-backend-isolated.sh tracker.tests.test_c161_catalogue_coverage -v 2`.

Page tests go in `frontend/components/__tests__/CatalogCoverage.test.tsx`: "asks for one service and one country without sending a request", "shows the warning when no read is recorded", "keeps extra payment apart from included titles", "labels unmatched entries as covering all countries", "shows an error without hiding the results" and "ignores an old answer after the filters change". The fifth one must render the whole Catalog page. Run them with `npm test` in `frontend/`.

### Done when

All these tests pass, `makemigrations --check` finds no change, and the PR states the measured time and query count for the largest pair available to the builder.

## 6. Later slices and open decisions

### Later slices

1. Add a paged "Not matched yet" list for one service.
2. **Built.** List matched titles from official services that have no `Movie` record, without creating records while someone browses.
3. Show the source and last-seen date on every result, starting with the `last_seen` value that is dropped today.
4. Record catalogue reads per service and country even when they produce no offers. This may need a model change.
5. Store the counters or move paging into the database, but only if the measurements show a need.

### Decisions for the owner

1. **Should offers to rent or buy be stored?** The specification says no, but the code stores them. Recommendation: keep them, show them separately, and correct the specification. The first slice works either way.
2. **Should titles without a match be visible to you, or only counted?** Showing them is more honest, but the names can be messy and may include duplicates. Recommendation: count them first, then decide when you have seen the number.
3. **Should titles from official services appear in the main list before the app has its own record for them?** They would have less information, such as no rating. Recommendation: decide after the first slice shows how many there are. **Decided:** yes, in the main list, each with its last-seen date.

None of these decisions blocks the first slice.
