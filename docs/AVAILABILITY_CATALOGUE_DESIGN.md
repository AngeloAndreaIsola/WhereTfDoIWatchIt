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

## 2. Coverage counters

### Two levels, because the data has two levels

A `ProviderContent` row says "this service lists this title". It has no country column (`availability/models.py:327-407`). An `Offer` row has a service, a country and a TMDb number, and the number is required (`availability/models.py:436-449`). An entry without a match can therefore never have an offer (`availability/services/refresh.py:888-892`).

So unmatched entries can be counted per service, but **not per country**. The page must say this and must not show a zero for each country.

### Counters per service

| Counter | Source table | Query in words |
|---|---|---|
| Catalogue entries | `ProviderContent` | Count this service's rows that are marked available and have type movie or series. |
| Unmatched entries | `ProviderContent`, `ContentMapping` | Of those entries, count the ones with no trusted mapping for the same service and the same service-side ID. Use `trusted_mapping_query` (`availability/services/identity_policy.py:55-80`), because an automatic title match is not trusted for Mediaset and YouTube. |
| Entries not listed | The same, plus `Movie` | Of those entries, leave out scraper services and `legacy_scraper` rows. Count the rest that have no trusted mapping to a visible `Movie` of the same type. This is the gap from section 1. |

These are entries, not unique titles. Two sources can store the same film under different service-side IDs. "Marked available" is also not proof: a normal read that does not see a title leaves the old mark in place (`availability/models.py:344-347`).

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
