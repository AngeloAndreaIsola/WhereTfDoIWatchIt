# WhereTfDoIWatchIt — Backend API Specification

This document provides the complete API contract specification for the **WhereTfDoIWatchIt** Django / Django REST Framework (DRF) backend service.

---

## Overview

- **Base URL Prefix**: `/api/`
- **Authentication**: Single-user mode (`user_id = 1`), no authentication or authorization headers required for v1.
- **Data Format**: `application/json` for request bodies and responses (except `POST /api/watchlist/` which requires `multipart/form-data`).

---

## POST `/api/subscriptions/refresh/`

Queues whole catalogues for the viewer's saved provider subscriptions. The body
is ignored. Subscriptions are unchanged. Name-only entries have no provider;
with no linked providers the response is **202** `{"results":[]}`.

**202** `results` contains one entry per provider with `slug`, `name` and `result`:

- `queued` (new or existing pending work) or `already_running` includes `work_id`.
  Providers sharing a source share that ID. Check provider cards for completion or errors.
- `skipped` includes a readable `reason` for disabled providers, missing collectors,
  metered sources and synchronous scrapers (refresh those from their own cards).

Admission is atomic across sources. Database errors return **503**
`{"error":"Could not confirm that the refresh was queued. Try again."}`. Like single-card refresh, this
creates no `AvailabilityRefresh`: there is no watchlist batch or title scope to attribute.

## Rate Limiting and Caching Rules

1. **Streaming Availability API Quota**:
   - The Streaming Availability API provider has a strict free-tier daily rate limit of **100 requests per day**.
   - The quota is consumed only by budgeted refreshes (the `refresh_availability` cron job and `POST /api/watchlist/refresh/`), never by a read and never by merely *requesting* a refresh: event-driven `RefreshRequest` rows (watchlist adds, imports, refresh-on-view, the manual `POST /api/movie/<tmdb_id>/refresh/`, the bulk `POST /api/watchlist/refresh-explicit/`) are drained inside those same budgeted runs and share their budget, rate limiter and `RefreshRun` audit row.

2. **Reads are local**:
   - Read endpoints (`GET /api/movie/<tmdb_id>/availability/`, `GET /api/watchlist/report/`, `GET /api/watch/<tmdb_id>/`, `GET /api/catalog/unified/`, …) answer from canonical Postgres rows — reconciled offers for availability, `ProviderContent`/`ContentMapping` for the catalogue. They never call an external API, never trigger a refresh, and cannot return HTTP 429 for rate-limit reasons.
   - Title-detail reads (`GET /api/movie/<pk>/`, `GET /api/prime/movie|series/<id>/`) may *queue* an asynchronous refresh for a stale or never-fetched title: that enqueue is a local database insert inside the request, so the response is still served entirely from local rows and never waits on a provider.
   - The availability response still carries a `cache` status block (`refreshed`, `reason`, `offers`); `reason` is `"local"` because the read is served from local canonical offers.

3. **Where 429 can still happen**:
   - `POST /api/watchlist/refresh/` performs a budgeted live refresh; when the daily quota is exhausted it returns HTTP **429 Too Many Requests** with a summary body whose `rate_limited` flag is `true`. Example: [`docs/examples/api/error_429_response.json`](examples/api/error_429_response.json)

4. **External API Calls**:
   - `GET /api/search/` makes external calls to TMDb API using `TMDB_API_KEY`. Network failures return HTTP **502 Bad Gateway**.
   - `POST /api/scrapers/run/` executes a scraper against its public site on demand; this is unrelated to the Streaming Availability quota.

---

## Endpoints Summary

| Method | Endpoint Path | Description |
|---|---|---|
| `GET` | `/api/health/` | Liveness and database connectivity check. |
| `GET` | `/api/health_full/` | Legacy / compatibility alias for `/api/health/`. |
| `GET` | `/api/search/` | Search TMDb for movies and TV series by title (optional `type`: `movie`/`series`/`all`). |
| `GET` | `/api/movie/<tmdb_id>/availability/` | Fetch cached, ranked streaming availability for a movie. |
| `POST` | `/api/movie/<tmdb_id>/refresh/` | Queue an explicit availability refresh for one movie or series (manual button; enqueue-only, `202`). |
| `GET` | `/api/preferences/` | Read user streaming preferences. |
| `PUT` | `/api/preferences/` | Update user streaming preferences. |
| `GET` | `/api/watchlist/` | List user watchlist items. |
| `GET` | `/api/watchlist/updates/` | List first-seen messages and count unread messages. |
| `PATCH` | `/api/watchlist/updates/<id>/` | Mark one message read or unread, or dismiss it. |
| `POST` | `/api/watchlist/updates/read-all/` | Mark all visible messages read. |
| `POST` | `/api/watchlist/` | Upload and parse Letterboxd CSV watchlist file. |
| `POST` | `/api/watchlist/resolve/` | Resolve selected ambiguous/confirmed movies into watchlist. |
| `POST` | `/api/importers/personal/preview/` | Read a plain text list or dated CSV without looking up titles. |
| `POST` | `/api/importers/personal/match/` | Find TMDb candidates for up to ten rows. |
| `POST` | `/api/importers/personal/confirm/` | Add selected titles to the watchlist or record dated watches. |
| `POST` | `/api/importers/personal/undo/` | Undo one confirmed group. |
| `GET` | `/api/watchlist/report/` | Generate aggregated availability report for watchlist items. |
| `POST` | `/api/watchlist/refresh/` | Run a budgeted live availability refresh (returns `429` when rate-limited). |
| `POST` | `/api/watchlist/refresh-explicit/` | Queue an explicit bulk refresh for every watchlisted title (enqueue-only, `202`). Returns a `batch` id for progress scoping and lists any stale catalogue sources queued alongside. |
| `GET` | `/api/watchlist/refresh-status/` | Progress counters (`pending` / `refreshed` / `failed`) for a bulk refresh — scoped by `since` epoch and/or `batch` id — plus the shared daily quota (`rate_limited` / `quota_*` / `resets_at`). |
| `GET` | `/api/catalog/unified/` | Unified catalogue: official titles with watchability merged with scraper sources and matched titles without a `Movie` row, filtered and paginated. |
| `GET` | `/api/catalog/coverage/` | What the stored data says about one service in one country (required `provider` slug and two-letter `country`): known titles by group, service-wide entry counts and recorded reads. Database only; it never claims a complete catalogue. Returns `400` for a missing or malformed parameter and `404` for an unknown one. |
| `GET` | `/api/prime/popular/` | Return trending/popular movies from TMDb for the homepage browse grid. |
| `GET` | `/api/prime/movie/<tmdb_id>/` | Return ranked Prime Video availability offers for a single movie. |
| `GET` | `/api/prime/series/<tmdb_id>/` | Return ranked Prime Video availability offers for a single TV series. |
| `GET` | `/api/watch/<tmdb_id>/` | Resolve the top-ranked watch destination for a movie or series. |

---

## Endpoints Detail

### Personal lists and viewing history

All four routes use `POST` under `/api/importers/personal/`. Responses are JSON.
Only preview takes multipart data. Send JSON for the other three steps.

#### Lists → watchlist

1. **`preview/`** — Send `kind=list` and `file` (UTF-8 text, one title per line).
   Send pasted text as a file too. Limits: 256 KiB, 2,000 lines, 512 characters per line.
   A final `(2004)` supplies a year. Consistent list numbering is stripped. Blank lines are ignored.
   Preview stores nothing and contacts no provider. Example response for two identical titles:
   `{"rows":[{"row":1,"lines":[1,2],"title":"Copper Sky","year":2004}],"rejected":[],"duplicate_count":1}`.
   Each rejection gives `line` (one-based) and `reason` (`blank_title`, `title_too_long`
   or `url_only_unsupported`). Keep `row` as the identifier through matching and confirmation.
2. **`match/`** — Send `{"content_type":"all","rows":[{"row":1,"title":"Copper Sky","year":2004}]}`.
   Choose `movie`, `series` or `all`. Send 1–10 rows with integer identifiers, titles up to
   200 characters and a nullable year (1870–2100). TMDb receives the search titles.
   Each type costs one request against the shared personal import budget of 2,000 per day.
   The response contains `limit_reached` and `results` with `row`, `status`, `reason`, `candidates`.
   `found` suggests the first candidate; `choose` requires an explicit selection. `not_found`
   has no match. On `not_looked_up` (`limit_reached` or `lookup_failed`), stop sending groups;
   earlier matches remain usable. Each of up to five candidates has `tmdb_id`, `content_type`,
   `title`, `year`, `overview`, `poster_path`, `in_watchlist` and `is_watched`.
3. **`confirm/`** — Send `{"kind":"list","items":[{"row":1,"tmdb_id":11,"content_type":"movie"}]}`.
   Include 1–10 selected items. Always pair a positive TMDb ID with `movie` or `series`.
   Unknown titles require a details request. Each item succeeds independently; inspect
   `results` (`row`, `status`: `added`, `already_there`, `failed` or `limit_reached`) even
   on HTTP 200. Existing memberships and watched data are preserved. Save `undo_receipt`
   after each group; it is null when nothing was added.
4. **`undo/`** — Send `{"undo_receipt":"<signed receipt from confirm>"}` once per group,
   newest first. The viewer-specific receipt lasts seven days. The page keeps receipts
   in session storage; closing the tab loses them. Undo removes only the original imported
   memberships. It returns `removed_count` and `kept_count` (still listed, including entries
   added again). Repeating an undo is safe. Title records and queued checks remain.

#### Viewing history → watched

Use the same endpoints, group sizes, request budget and receipt lifetime as for lists.

1. **`preview/`** — Send `kind=history` and `file` (UTF-8 CSV, exact header `Title,Date`,
   up to 2 MiB, 25,000 data records and 4,096 characters per field). `lines` and rejection
   `line` numbers count data records from 1, excluding the header. Only valid calendar dates
   written as `YYYY-MM-DD` qualify. `blank_date`, `invalid_iso_date`, `date_unresolved`
   and `invalid_column_count` skip that record. Matching titles and years share one row:
   `{"row":1,"lines":[1,2],"title":"Tin Orchard","year":null,"dates":["2009-01-02","2010-03-04"]}`.
   More than 400 distinct dates for one title requires splitting the file (`too_many_dates`).
2. **`match/`** — Send only `row`, `title` and `year` per row. Use `content_type: "all"`.
   Dates stay out of searches. Leave series unticked until the viewer confirms the whole series.
3. **`confirm/`** — Example: `{"kind":"history","items":[{"row":1,"tmdb_id":11,"content_type":"movie","dates":["2010-03-04"]}]}`.
   Return the preview dates unchanged (1–400 per item). Missing, malformed or impossible dates
   reject the group (`invalid_dates`). `added` means one or more new watch events. Each day
   counts once across all sources. With no new day, `already_there` leaves even an unmarked
   title alone. New events mark the title watched and fill an empty watch date with the latest
   new day. Existing dates, events, ratings, reviews and watchlist entries are preserved.
4. **`undo/`** — Send each receipt newest first. Undo removes unchanged imported events and
   restores the previous watched flag and date only if the personal record is unchanged.
   `removed_count` includes restored or removed personal records and deleted events;
   `kept_count` counts edited records left alone. Already absent records count toward neither.

#### Errors

Refusals return `{"error":"<code>"}`. Oversize uploads return HTTP 413 (`file_too_large`);
other validation failures return HTTP 400. Codes include `invalid_request`, `unsupported_kind`,
`file_required`, `invalid_utf8`, `forbidden_character`, `physical_line_limit_exceeded`,
`line_codepoint_limit_exceeded`, `unsupported_structured_input`, `invalid_group`, `invalid_row`,
`invalid_content_type`, `invalid_tmdb_id`, `invalid_receipt` and `receipt_expired`.
CSV errors also include `invalid_header`, `malformed_csv`, `forbidden_char`, `field_limit` and `row_limit`.

### 1. Health Check

#### `GET /api/health/`
- **Purpose**: Verify backend service status and database connectivity.
- **Parameters**: None.
- **Response**: `200 OK`
  - Example: [`docs/examples/api/health_response.json`](examples/api/health_response.json)
  ```json
  {
    "status": "ok",
    "db": "ok"
  }
  ```

#### `GET /api/health_full/`
- **Purpose**: Legacy compatibility alias for `/api/health/`. Performs the identical health and database connectivity check.
- **Parameters**: None.
- **Response**: `200 OK`
  - Example: [`docs/examples/api/health_full_response.json`](examples/api/health_full_response.json)

---

### 2. Movie Search

#### `GET /api/search/`
- **Purpose**: Search TMDb for movies by query string and optional release year.
- **Query Parameters**:
  - `q` or `query` *(required, string)*: The title search query.
  - `year` *(optional, integer)*: Filter results by release year.
- **Response**: `200 OK`
  - Returns up to 10 matching movies.
  - Example: [`docs/examples/api/search_response.json`](examples/api/search_response.json)
  ```json
  {
    "results": [
      {
        "tmdb_id": 27205,
        "title": "Inception",
        "year": 2010
      }
    ]
  }
  ```
- **Error Responses**:
  - `400 Bad Request`: Missing query parameter `q` or `query`. Example: [`docs/examples/api/error_400_response.json`](examples/api/error_400_response.json)
  - `502 Bad Gateway`: Failure talking to TMDb API (e.g. invalid API key or timeout). Example: [`docs/examples/api/error_502_response.json`](examples/api/error_502_response.json)

---

### 3. Movie Availability

#### `GET /api/movie/<tmdb_id>/availability/`
- **Purpose**: Retrieve ranked streaming availability offers for a tracked movie based on user preferences.
- **Path Parameters**:
  - `tmdb_id` *(required, integer)*: The TMDb ID of the movie.
- **Notes on Caching & Quota**:
  - The movie must already be tracked in the local database (e.g., added via watchlist or resolved).
  - Served entirely from local canonical offers (reconciled `Offer` rows) — a read never triggers a live upstream fetch; availability refreshes run separately via cron.
- **Response**: `200 OK`
  - Example: [`docs/examples/api/movie_availability_response.json`](examples/api/movie_availability_response.json)
  ```json
  {
    "movie": {
      "tmdb_id": 27205,
      "title": "Inception",
      "year": 2010
    },
    "cache": {
      "refreshed": false,
      "reason": "local",
      "offers": 2
    },
    "offers": [
      {
        "country": "US",
        "service": "Netflix",
        "offer_type": "subscription",
        "quality": "4k",
        "audio_languages": ["EN"],
        "subtitle_languages": ["EN", "ES"],
        "ranking": {
          "score": 100,
          "reasons": ["matches_candidate_country", "matches_audio_language", "matches_subtitle_language"]
        }
      }
    ]
  }
  ```
- **Error Responses**:
  - `404 Not Found`: Movie is not tracked in the database yet. Example: [`docs/examples/api/error_404_response.json`](examples/api/error_404_response.json)

---

### 4. User Preferences

#### `GET /api/preferences/`
- **Purpose**: Retrieve current language and candidate country preferences for `user_id=1`.
- **Response**: `200 OK`
  - Example: [`docs/examples/api/preferences_get_response.json`](examples/api/preferences_get_response.json)
  ```json
  {
    "audio_languages": ["EN"],
    "subtitle_languages": ["EN", "ES"],
    "candidate_countries": ["us", "gb"]
  }
  ```
  - `title_mode`: `english` (default), `original` or `local`.
  - `title_locale`: the locale used by `local`, such as `it-IT` (default `en-US`). Any other format is a `400` on `PUT`.
- **Shown titles**: `title` in search, home, catalogue, watchlist, watched, report, leaving-soon and detail responses follows this choice. See [Shown title](IDENTITY_SEMANTICS.md#shown-title). Import, export, scraped-match and mapping-review responses keep the stored or source title.
  - Detail responses also carry `original_title` (empty when not fetched) and `stored_title`, the title that `PATCH /api/movie/<tmdb_id>/` edits.
  - Text search in the catalogue and watched lists also matches the stored original, English and translated titles. Unofficial catalogue entries match only on their own source title.
  - Catalogue lists sort by the shown title. The watched list and watched report sort by the stored title.

#### `PUT /api/preferences/`
- **Purpose**: Update language and candidate country preferences for `user_id=1` (supports partial updates).
- **Request Body**: JSON object
  - Example Request Body: [`docs/examples/api/preferences_put_request.json`](examples/api/preferences_put_request.json)
  ```json
  {
    "audio_languages": ["EN", "IT"],
    "subtitle_languages": ["EN"],
    "candidate_countries": ["us", "gb", "it"]
  }
  ```
- **Response**: `200 OK`
  - Example Response: [`docs/examples/api/preferences_put_response.json`](examples/api/preferences_put_response.json)

---

### 5. Watchlist

#### `GET /api/watchlist/`
- **Purpose**: List all watchlist items for `user_id=1`, ordered by addition date descending (`-added_at`).
- **Response**: `200 OK`
  - Example: [`docs/examples/api/watchlist_get_response.json`](examples/api/watchlist_get_response.json)
  ```json
  [
    {
      "id": 1,
      "movie": {
        "id": 101,
        "tmdb_id": 27205,
        "title": "Inception",
        "year": 2010
      },
      "source": "letterboxd_resolved",
      "added_at": "2025-01-15T12:00:00Z"
    }
  ]
  ```

#### `POST /api/watchlist/`
- **Purpose**: Upload a CSV file (`file` field in `multipart/form-data`) to parse and import movies.
- **Request Content Type**: `multipart/form-data`
- **Form Data Fields**:
  - `file` *(required, file)*: A Letterboxd export CSV (`Title`, `Year`, `Letterboxd URI`), a MyAnimeList export, a ZIP of Letterboxd CSVs, **or** a WhereTfDoIWatchIt backup export (`title,year,letterboxd_uri,status`).
- **Behavior**:
  - The format is detected from the CSV header (not the filename): a file with the canonical `title,year,letterboxd_uri,status` header is parsed by the backup importer, anything else by the Letterboxd parser. Both funnel into the same matching/import pipeline.
  - Exact matches automatically create `Movie` and `WatchlistItem` records (returned in `resolved`).
  - Ambiguous matches (e.g. multiple TMDb search candidates) are returned in `ambiguous`.
  - Unmatched rows are returned in `skipped`.
  - Canonical rows apply their `status`: `watchlist` rows create `WatchlistItem`s, `watched` rows set `UserMovieData.is_watched = True`.
  - Titles *entering* the catalogue (new `Movie` or new `WatchlistItem`) — or titles with no canonical availability at all — queue an asynchronous availability refresh (`RefreshRequest`); fresh titles and already-seen stale titles are left to the scheduled sweep, so a large import never floods the refresh budget. The response itself never waits on a provider.
- **Response**: `200 OK`
  - Example: [`docs/examples/api/watchlist_import_response.json`](examples/api/watchlist_import_response.json)
  ```json
  {
    "resolved": [ ... ],
    "ambiguous": [ ... ],
    "skipped": [ ... ]
  }
  ```
- **Error Responses**:
  - `400 Bad Request`: Missing `file` field in upload. Example: [`docs/examples/api/error_400_response.json`](examples/api/error_400_response.json)
  - `400 Bad Request`: Canonical CSV with an invalid `status` value (must be `watchlist` or `watched`). Example: `{"error": "Line 2: invalid status 'banana' — must be 'watchlist' or 'watched'."}`

#### `GET /api/export/watchlist/`
- **Purpose**: Download every movie on the current user's watchlist as a canonical WhereTfDoIWatchIt CSV backup. Every row has `status=watchlist`.
- **Response**: `200 OK`, `Content-Type: text/csv; charset=utf-8`, `Content-Disposition: attachment; filename="wheretfdoiwatchit-watchlist.csv"`.
  ```csv
  title,year,letterboxd_uri,status
  The Matrix,1999,https://letterboxd.com/film/the-matrix/,watchlist
  ```

#### `GET /api/export/watched/`
- **Purpose**: Download only movies explicitly marked watched (`UserMovieData.is_watched == True`) as a canonical CSV backup. Every row has `status=watched`.
- **Response**: `200 OK`, `Content-Type: text/csv; charset=utf-8`, `Content-Disposition: attachment; filename="wheretfdoiwatchit-watched.csv"`.
  ```csv
  title,year,letterboxd_uri,status
  Inception,2010,https://letterboxd.com/film/inception/,watched
  ```

#### `GET /api/export/`
- **Purpose**: Download watchlist **and** watched movies in one combined canonical CSV backup (a movie in both states legitimately appears twice, once per status).
- **Response**: `200 OK`, `Content-Type: text/csv; charset=utf-8`, `Content-Disposition: attachment; filename="wheretfdoiwatchit-export.csv"`.
  ```csv
  title,year,letterboxd_uri,status
  The Matrix,1999,https://letterboxd.com/film/the-matrix/,watchlist
  Inception,2010,https://letterboxd.com/film/inception/,watched
  ```
- **Notes**: All export endpoints return a valid header-only CSV for empty datasets and are restricted to the current user's data. See `docs/LETTERBOXD_IMPORT.md` §7 for the full backup format description.

---

#### Watchlist updates

All three endpoints use the current viewer. Silent finds and dismissed messages are excluded.
Removing a watchlist item leaves its message available.

- **`GET /api/watchlist/updates/?page=1`** returns `unread_count` and `count` across all pages,
  `has_next` and `results` (20 per page, newest `found_at` first, then highest `id`). Pages
  start at 1. Invalid page numbers return 400; pages past the end have empty results.
  Reading leaves messages unchanged and uses stored data without contacting providers or
  scheduling refreshes.
- **`PATCH /api/watchlist/updates/<id>/`** accepts exactly one of `{"read": true}`,
  `{"read": false}` or `{"dismissed": true}`. Returns `entry` and the new `unread_count`.
  Invalid changes return 400. Unknown, hidden and other viewers' message IDs return 404.
- **`POST /api/watchlist/updates/read-all/`** takes no body and returns `{"unread_count": 0}`
  after marking unread messages on all pages read.

Each entry includes `id`, `content_type`, `tmdb_id`, `first_checked_at`, `found_at`, `notify`,
`title`, `poster_path`, `provider_slug`, `provider_name`, `country`, `access_type`, `needs_vpn`,
`read_at`, `dismissed_at`, `is_read` and `watchable_now`. The title, poster path and offer
describe the first sighting. `watchable_now` checks current confirmed offers for the returned
titles with saved viewer settings and no page filters. It can be false even when the message
still names a service. `read_at` and `dismissed_at` are null until the respective action.

---

### 6. Watchlist Resolve

#### `POST /api/watchlist/resolve/`
- **Purpose**: Resolve user-selected movie candidates (from ambiguous Letterboxd matches or manual searches) into database `Movie` and `WatchlistItem` records (`source="letterboxd_resolved"`).
- **Behavior**: each resolved title also queues an asynchronous availability refresh (`RefreshRequest`, watchlist priority). The enqueue is a local insert — repeated resolves collapse into one pending request, fresh titles are skipped, and no provider is contacted while answering the request.
- **Request Body**: JSON object with `selections` list.
  - Example Request Body: [`docs/examples/api/watchlist_resolve_request.json`](examples/api/watchlist_resolve_request.json)
  ```json
  {
    "selections": [
      {
        "original_title": "Dune",
        "year": 1984,
        "tmdb_id": 841
      }
    ]
  }
  ```
- Returns `201 Created` when the request creates at least one watchlist membership, including batches that also reuse existing memberships. Returns `200 OK` when it creates zero memberships, including when every selection reuses an existing membership.
- Both statuses return the same fields. `items` contains the new and reused memberships in selection order, deduplicated by TMDb ID and content type. Quarantined titles are skipped. Reused memberships keep their existing ID and source.
- `resolved_count` is the number of items returned. `created_count` counts newly created watchlist memberships.
- Example response for a mixed batch. [`docs/examples/api/watchlist_resolve_response.json`](examples/api/watchlist_resolve_response.json)
- Example `200 OK` response for an already-listed title.
  ```json
  {
    "resolved_count": 1,
    "created_count": 0,
    "items": [
      {
        "id": 3,
        "movie": {
          "id": 103,
          "tmdb_id": 841,
          "title": "Dune",
          "year": 1984
        },
        "source": "manual",
        "added_at": "2025-01-15T12:05:00Z"
      }
    ]
  }
  ```
- **Error Responses**:
  - `400 Bad Request`: Missing or invalid `selections` field, or elements lack valid integer `tmdb_id`. Example: [`docs/examples/api/error_400_response.json`](examples/api/error_400_response.json)

---

### 7. Watchlist Report

#### `GET /api/watchlist/report/`
- **Purpose**: Return an aggregated availability overview for all watchlist movies belonging to `user_id=1`.
- **Behavior & Performance**:
  - Iterates through watchlist movies reading local canonical offers (reconciled `Offer` rows) — no external API calls.
  - Each `watchability` object carries the title's queue evidence in `refresh_state` (`pending` / `checked` / `failed` / `never_checked`), which only matters when no offers are stored: a queued title reads `status: "checking"` (🔵 Checking availability…), a checked-but-empty one `status: "not_watchable"` with label "Not available" (⚫), a failed attempt "Unknown — last check failed" (⚪), and only a never-fetched title plain "Unknown" (⚪). Known offers always win — a queued re-check never hides a 🟢/🟡/⚫ verdict (the state stays visible on `refresh_state`).
  - Determines all available country codes (uppercase), the best country match, and best streaming service for each movie; supports the same composable filters as the unified catalogue (`q`, `content_type`, `year_min`/`year_max`, `country`, `providers`, `status`, `quality`, `genre`, `actors`, `score_min`) plus pagination (`page`, `page_size`).
- **Response**: `200 OK`
  - Example: [`docs/examples/api/watchlist_report_response.json`](examples/api/watchlist_report_response.json)
  ```json
  {
    "report": [
      {
        "movie": {
          "id": 101,
          "tmdb_id": 27205,
          "title": "Inception",
          "year": 2010
        },
        "available_countries": ["GB", "US"],
        "best_country": "US",
        "best_service": "Netflix",
        "watchability": { "status": "watchable_here", "status_label": "…", "refresh_state": "checked", "best_offer": {} },
        "is_watched": false,
        "user_data": null
      }
    ],
    "pagination": { "count": 2, "page": 1, "page_size": 24, "total_pages": 1, "has_next": false, "has_previous": false },
    "summary": {
      "total_movies": 2,
      "available_movies": 1,
      "unavailable_movies": 1,
      "countries": [{"country": "US", "count": 1}],
      "services": [{"service": "Netflix", "count": 1}]
    }
  }
  ```

---

### 8. Prime Video Popular (Homepage Browse)

#### `GET /api/prime/popular/`
- **Purpose**: Return trending/popular movies from TMDb for the homepage browse grid.
- **Query Parameters**:
  - `limit` *(optional, integer)*: Number of movies to return. Default 24, max 30.
- **Caching**: Results are cached in-memory for 10 minutes to avoid hitting the TMDb API on every page load.
- **Categories**: Derived from TMDb `genre_ids` via a hardcoded lookup table (Action, Comedy, Drama, Sci-Fi, Horror, etc.).
- **Response**: `200 OK`
  - Example: [`docs/examples/api/prime_popular_response.json`](examples/api/prime_popular_response.json)
  ```json
  {
    "results": [
      {
        "tmdb_id": 27205,
        "title": "Inception",
        "year": 2010,
        "poster_path": "/9gk7ARbtY8864fKE6tKjW8aZbZc.jpg",
        "overview": "A thief who steals corporate secrets...",
        "content_type": "movie",
        "categories": ["Action", "Sci-Fi", "Thriller"]
      }
    ],
    "count": 1,
    "cached": false,
    "source": "tmdb_trending"
  }
  ```

---

### 9. Prime Video Movie Offers (Detail Page)

Offer windows use optional, nullable `available_from` and `available_until` fields in UTC ISO 8601. They describe the reconciled source-declared window for the offer's country and any `season_number` or `episode_number` recorded on that offer. The same fields are available on ranked availability and watchability offers. Missing or disputed dates are unknown. A JustWatch `availableTo` alone leaves `available_until` unknown. Confirming a catalogue departure requires separate evidence, including freshness of the date itself.

#### `GET /api/prime/movie/<tmdb_id>/`
- **Purpose**: Return ranked Prime Video (provider=`amazon`) availability offers for a single movie, filtered to `subscription`/`free` offer types only, ranked by strict priority: audio language match (JA > EN) → subtitle language match (EN > JA) → quality (4K > HDR > HD > SD) → country code (alphabetical tiebreak).
- **Path Parameters**:
  - `tmdb_id` *(required, integer)*: The TMDb ID of the movie.
- **Data source**: served entirely from cached availability rows — a detail request never triggers a live upstream fetch. If the title is stale or was never fetched, the read *queues* an asynchronous refresh (`RefreshRequest`, detail-view priority) that the budgeted refresh run drains later; the response still returns the local rows immediately. This applies to `GET /api/prime/movie/<tmdb_id>/`, `GET /api/prime/series/<tmdb_id>/` and `GET /api/movie/<pk>/` alike. The payload reports the queue state for this title: `refresh_pending` (any pending request — the frontend polls until it clears) and `refresh_status` (status of the newest request: `pending` / `done` / `failed`, `null` when never requested). A manual refresh is queued with `POST /api/movie/<tmdb_id>/refresh/` (section 13).
- **Response**: `200 OK`
  - Example: [`docs/examples/api/prime_movie_response.json`](examples/api/prime_movie_response.json)
  ```json
  {
    "movie": { "tmdb_id": 27205, "title": "Inception", "year": 2010 },
    "offers": [
      {
        "country": "JP",
        "service": "amazon",
        "offer_type": "subscription",
        "quality": "4k",
        "audio_languages": ["JA", "EN"],
        "subtitle_languages": ["EN", "JA"],
        "ranking": { "audio_rank": 0, "subtitle_rank": 0, "quality_rank": 0 }
      }
    ]
  }
  ```
- **Error Responses**:
  - `404 Not Found`: Movie not available on Prime Video in any country (or not tracked in DB and live fetch is disabled).
  - Example: [`docs/examples/api/error_prime_not_available.json`](examples/api/error_prime_not_available.json)
  ```json
  {
    "movie": { "tmdb_id": 27205, "title": "Inception", "year": 2010 },
    "offers": [],
    "message": "Not available on Prime Video in any country."
  }
  ```

---

### 10. Prime Video Series Offers (Series Detail Page)

#### `GET /api/prime/series/<tmdb_id>/`
- **Purpose**: Same offer pipeline as `GET /api/prime/movie/<tmdb_id>/`, for a TV series. The row is resolved through the TMDb **TV** details endpoint (never the movie endpoint) and the payload is keyed on `series`.
- **Path Parameters**:
  - `tmdb_id` *(required, integer)*: The TMDb TV ID of the series.
- **Query Parameters**:
  - `current_country` *(optional, ISO 3166-1 alpha-2)*: Active country used for ranking and the "Local vs VPN required" badge. Falls back to the saved preference.
  - `season` *(optional, integer)*: Restrict `offers` to that season's availability. Read from the upstream `seasons[]` payload and stored per row in `Availability.seasons_available`; season numbers are resolved against the TMDb season list, so an unknown season simply has no rows. A non-integer value is ignored (as if omitted); a well-formed but unknown season returns `200` with `offers: []` and the value echoed in `selected_season`. When `season` is set, show-level scraper (BVOD) offers are left out, because scraper rows carry no season information. Without the param the unfiltered result is returned unchanged.
- **Response**: `200 OK`
  ```json
  {
    "series": { "id": 7, "tmdb_id": 1396, "title": "Breaking Bad", "year": 2008, "content_type": "series" },
    "offers": [],
    "seasons": [
      { "season": 1, "name": "Season 1", "episode_count": 7, "poster_path": "/s1.jpg" },
      { "season": 2, "name": "Season 2", "episode_count": 13, "poster_path": "/s2.jpg" }
    ],
    "selected_season": null,
    "is_in_watchlist": false,
    "user_data": null,
    "watch_events": []
  }
  ```
  - `seasons` *(series responses only)*: TMDb season metadata for the selector, ordered by season number; empty when TMDb enrichment never stored it. It is metadata-driven, so a season with no streaming option still appears — selecting it yields `offers: []`.
  - `selected_season` *(series responses only)*: The season the request was filtered to, or `null` when unfiltered.
- **Error Responses**:
  - `404 Not Found`: the id is not tracked and cannot be resolved on TMDb (or the tracked row is a movie, which is never served as a series).
  ```json
  {
    "series": { "tmdb_id": 99999, "title": null, "year": null },
    "offers": [],
    "message": "Series not tracked and could not be resolved via TMDb."
  }
  ```

---

### 11. Watch Destination (Movie or Series)

#### `GET /api/watch/<tmdb_id>/`
- **Purpose**: Resolve the top-ranked watch URL for a movie or series under the user's subscriptions and preferences (same ranking path as the detail endpoints).
- **Resolution**: An existing row is always used as-is and its `content_type` is echoed back. When the id is not tracked yet the movie details endpoint is tried first; if TMDb reports that the id does not exist as a movie, the TV details endpoint is retried, so a series id is not assumed to be a movie.
- **Response**: `200 OK`
  ```json
  {
    "found": true,
    "watch_url": "https://www.primevideo.com/detail/1396",
    "movie": { "tmdb_id": 1396, "title": "Breaking Bad", "year": 2008, "poster_path": "/bb.jpg", "content_type": "series" },
    "offer": { "country": "US", "service": "prime", "offer_type": "subscription" }
  }
  ```
- **Error Responses**:
  - `404 Not Found`: neither a movie nor a series could be resolved for the id.
  ```json
  { "found": false, "movie": { "tmdb_id": 999999, "title": null, "year": null }, "message": "Movie not found" }
  ```

---

### Personal Rating (Movie or Series)

#### `POST /api/rating/<tmdb_id>/`
- **Purpose**: Set or clear the current viewer's rating independently of watched state, watch history, watchlist membership and the TMDb score. No availability refresh is queued. A body `user_id` is ignored.
- **Query Parameters**: `content_type` (`movie` or `series`), required when both share the TMDb ID.
- **Request Body**: `{"rating": 7.5}` to set a score from 1 through 10 (decimals and numeric strings accepted), or `{"rating": null}` to clear.
- **Response**: `200 OK` with `message` and `user_data` (`is_watched`, `rating`, `review`, `updated_at`). Clearing without an existing row returns `user_data: null` and creates nothing.
- **Errors**:
  - `400 Bad Request`: missing or invalid rating, or invalid `content_type`.
  - `404 Not Found`: no visible local title, including search-only detail pages. No provider lookup is performed.
  - `409 Conflict`: ambiguous TMDb ID (supply `content_type`) or unverified title identity (`TITLE_IDENTITY_UNVERIFIED`).

---

### 12. Watchlist Availability Refresh

#### `POST /api/watchlist/refresh/`
- **Purpose**: Run a budgeted live refresh of stale availability for watchlist movies (`user_id=1`). This is the only endpoint that can consume Streaming Availability API quota at request time — all GET reads stay local. The run first drains pending event-driven `RefreshRequest` rows (watchlist adds, imports, refresh-on-view) in priority order, then refreshes the background stale sweep candidates with whatever budget remains.
- **Request Body**: JSON (`budget` optional).
  - `budget` *(optional, integer, default 10, max 90)*: number of live refreshes to perform. Values outside `1..90`, booleans and non-integers are rejected with `400`.
- **Response**: `200 OK`
  ```json
  {
    "attempted": 12,
    "refreshed": 9,
    "skipped_cached": 3,
    "skipped_budget_exhausted": 0,
    "skipped_rate_limited": 0,
    "errors": 0,
    "budget": 10,
    "remaining_budget": 1,
    "rate_limited": false,
    "requests_drained": 2,
    "requests_pending": 1
  }
  ```
  `requests_drained` counts `RefreshRequest` rows settled by this run (`done` or `failed`); `requests_pending` is the backlog left queued for a later run. Both fields are additive — `refreshed`/`skipped_*` also include drained work, and `attempted` still counts only sweep candidates.
- **Error Responses**:
  - `400 Bad Request`: invalid `budget` (non-positive, > 90, non-integer, or boolean).
  - `429 Too Many Requests`: daily API quota exhausted before/at the start of the run; body is the same summary shape with `"rate_limited": true`. Example: [`docs/examples/api/error_429_response.json`](examples/api/error_429_response.json)

---

### 13. Explicit Title Refresh (Manual Button)

#### `POST /api/movie/<tmdb_id>/refresh/`
- **Purpose**: Queue an explicit availability refresh for one tracked title — the backend for the manual "Refresh availability" button on the movie and series detail pages. One endpoint serves both pages: movies and series are the same tracked-title model and share the canonical availability pipeline.
- **Path Parameters**:
  - `tmdb_id` *(required, integer)*: The TMDb ID of the movie or series.
- **Request Body**: none (an empty JSON object is accepted).
- **Behavior**: enqueue-only — the HTTP request never contacts a provider. It creates (or upgrades, deduplicated) a single pending `RefreshRequest` at `EXPLICIT` priority with `if_stale=False` and answers immediately; the existing refresh worker drains it with the same rate limiter, daily budget and `RefreshRun` audit row as every other refresh path. `EXPLICIT` is the one priority that makes the drain perform a new availability check even while the current offers still read as fresh — a manual refresh is never skipped by the freshness short-circuit. Repeated clicks collapse into the same pending request (partial unique constraint); a queued lower-priority request for the title is upgraded to `EXPLICIT`.
- **Response**: `202 Accepted`
  ```json
  {
    "message": "Availability refresh queued",
    "tmdb_id": 27205,
    "content_type": "movie",
    "refresh_pending": true,
    "refresh_status": "pending",
    "priority": 10,
    "request_id": 123
  }
  ```
- **Completion detection**: poll `GET /api/prime/movie/<tmdb_id>/` or `GET /api/prime/series/<tmdb_id>/` (every ~4 s) until `refresh_pending` is `false` (section 9); `refresh_status` then reports the newest request's outcome (`done` or `failed`). Existing offers stay on screen until the worker writes the new canonical ones.
- **Error Responses**:
  - `404 Not Found`: no tracked title with that `tmdb_id`.
  - `500 Internal Server Error`: the enqueue failed — surfaced instead of pretending the refresh was queued.

---

### 14. Watchlist Bulk Explicit Refresh (Refresh All Button)

#### `POST /api/watchlist/refresh-explicit/`
- **Purpose**: Backend for the "Refresh all availability" button on the watchlist page. One enqueue-only request queues a bulk explicit refresh for every distinct watchlisted title — the HTTP request never contacts a provider and never consumes API quota.
- **Request Body**: none (an empty JSON object is accepted).
- **Behavior**: for each distinct watchlisted `movie_id` (`user_id=1`) it calls the same enqueue path as the per-title button (`request_availability_refresh` with `priority=EXPLICIT`, `if_stale=False`, `source=""`): fresh titles are still re-checked (the `EXPLICIT` priority bypasses the freshness short-circuit in the drain), repeated clicks and already-pending titles collapse into the same pending row (partial unique constraint), queued lower-priority requests are upgraded to `EXPLICIT`, and never-fetched titles are bumped. Every request the run touches is stamped with a freshly generated `batch` uuid (re-stamping rows opened by earlier events — last click wins) so the status endpoint can count *this run's* backlog. When any catalogue-capable source (whole-catalogue syncers such as CBC Gem, Prime, BBC iPlayer) reads stale, a single `CatalogueRefreshRequest` marker is queued too and the refresh worker runs those syncs after draining the title queue — they spend no API quota. The existing refresh worker drains the backlog with the same rate limiter, daily budget and `RefreshRun` audit row as every other path — when the daily quota is exhausted the backlog simply drains over the following days.
- **Response**: `202 Accepted`
  ```json
  {
    "queued": 354,
    "total_watchlist": 354,
    "now": 1790943478.142056,
    "batch": "0f6b2a1e-8f6d-4c62-9a41-2f1f6f6c9a11",
    "catalogue_queued": ["cbc_gem", "prime_video"]
  }
  ```
  `queued` is the number of pending `source=""` requests after the enqueue (i.e. the polling target); `total_watchlist` is the number of distinct watchlisted titles; `now` is the server epoch timestamp to pass as `since` to the status endpoint; `batch` is this run's id — pass it as `batch` to the status endpoint; `catalogue_queued` lists the stale catalogue sources queued for a worker-side sync (`[]` when none were stale).
- **Error Responses**:
  - `500 Internal Server Error`: `{"error": "failed to queue availability refresh"}` — only when there are watchlisted titles but not a single request could be queued (surfaced instead of pretending work was queued).

#### `GET /api/watchlist/refresh-status/`
- **Purpose**: Progress counters for the bulk refresh, polled by the watchlist button (every ~5 s) until `pending` reaches 0 or the UI's poll timeout expires. Also reports the shared daily API quota so the UI can say "quota used, resumes tomorrow" instead of implying a failure.
- **Query Parameters**:
  - `since` *(required, epoch seconds — e.g. the `now` value from the enqueue response)*: counts only completions at or after this instant, so each click tracks its own run.
  - `batch` *(optional UUID — e.g. the `batch` value from the enqueue response)*: scopes **every** counter to requests stamped with that run's id — `pending` then means "this button's backlog", never requests queued elsewhere; `refreshed`/`failed` are scoped to the batch without the `since` cutoff. Repeated clicks re-stamp rows, so the newest batch always sees the queue it owns.
- **Response**: `200 OK`
  ```json
  {
    "pending": 334,
    "refreshed": 20,
    "failed": 1,
    "since": 1790943478.0,
    "batch": "0f6b2a1e-8f6d-4c62-9a41-2f1f6f6c9a11",
    "rate_limited": false,
    "quota_remaining": 41,
    "quota_limit": 100,
    "resets_at": 1791004800.0
  }
  ```
  All counters are scoped to watchlisted titles and `source=""` requests: `pending` (still queued), `refreshed` (`done` with `completed_at >= since`, or any `done` stamped with `batch`), `failed` (same rule for `failed`). Quota fields: `rate_limited` (the shared daily quota is exhausted for now), `quota_remaining` / `quota_limit` (calls left today / per UTC day), `resets_at` (epoch of the next UTC midnight).
- **Error Responses**:
  - `400 Bad Request`: missing or non-numeric `since` (`{"error": "since must be an epoch timestamp"}`), or a `batch` that is not a valid UUID (`{"error": "batch must be a UUID"}`).

---

### 15. Unified Catalogue

#### `GET /api/catalog/unified/`
- **Purpose**: One paginated feed merging the official catalogue (tracked `Movie` rows with watchability) and the unofficial scraper catalogue, powering the catalog page.
- **Data source**: fully local — official items come from canonical offers/reconciliation, scraper items from canonical `ProviderContent`/`ContentMapping` rows. The endpoint never calls TMDb, never fetches availability and never runs a scraper; stale rows are served as-is until the scheduled refresh updates them. Legacy `ScrapedContentMapping` rows reach the response only through the ingestion bridge (`availability.services.legacy_ingest`), not by being read.
- **Query Parameters** *(all optional)*:
  - `q` / `query`: case-insensitive substring match on title (and overview on the official half).
  - `year`, `year_min`, `year_max`: exact year or range (digits; non-digits ignored).
  - `country`: ISO country code; matches a scraper row's own country or its provider's country, and offer countries on the official half.
  - `content_type` (`movie`/`series`/`tv`), `genre` (id or name), `actors` (JSON array) / `actor_id` (comma-separated), `status`, `quality`, `watchable`, `score_min`: official-half composable filters.
  - `providers` / `provider`: comma-separated provider slugs. Selecting only scraper providers returns only scraper items; selecting only official providers returns only official items; selecting both (or neither) returns both.
  - `provider_categories`: comma-separated categories — `major`, `bvod`/`free`, `scraper`/`unofficial`, or a raw provider category; expanded to slugs like `providers`.
  - `current_country` / `country`: user's country for watchability ranking (defaults to `US`).
  - `sort_by` / `sort`: `rating_desc`/`rating_high`, `rating_asc`/`rating_low`, `year_desc`/`year_newest`, `year_asc`/`year_oldest`, `title_asc`/`title`, `title_desc`/`-title`.
  - `page` (default 1), `page_size` (default 24, max 100).
- **Matched titles**: entries from enabled official services that are marked available and have a trusted mapping, but no `Movie` row, are listed with `source: "matched"`. Listing them never creates a `Movie`, fetches or queues.
  - Search text (title only), type, year, service, service category and country apply. Country matches only a stored, current, non-rent/buy offer for the same title and service.
  - They are left out when a genre, score, duration, actor, language, quality, access/status/watchable or `watched=watched` filter is active.
  - Without a year or rating they sort last.
  - The movie and series detail endpoints answer such a title with its stored name, year, poster, description and offers. They create nothing and queue no refresh.
- **Deduplication**: a scraper row whose `tmdb_id` already appears in the official half is suppressed (one title, one row). A matched title appears once, from the service that saw it last, and never when any `Movie` row exists for it (a quarantined one keeps it hidden) or a scraper item in the same response shows it.
- **Response**: `200 OK` — pagination envelope (`count`, `page`, `page_size`, `total_pages`, `has_next`, `has_previous`) plus `results[]`:
  ```json
  {
    "count": 2,
    "page": 1,
    "page_size": 24,
    "total_pages": 1,
    "has_next": false,
    "has_previous": false,
    "results": [
      {
        "id": "official_101",
        "tmdb_id": 27205,
        "source": "official",
        "source_indicator": "SVOD",
        "title": "Inception",
        "year": 2010,
        "poster_path": "/9gk7adHYeDvHkCSEqAvQNLV5Uge.jpg",
        "content_type": "movie",
        "provider": { "slug": "netflix", "name": "Netflix", "category": "official" },
        "watchability": {
          "status": "watchable_here",
          "status_label": "Available",
          "status_symbol": "🟢",
          "best_offer": { "country": "US", "service": "netflix", "url": "https://...", "is_current_country": true },
          "watchable_offers": [],
          "excluded_offers": [],
          "explanation": []
        },
        "unofficial_details": null,
        "watch_url": "https://..."
      },
      {
        "id": "scraper_42",
        "tmdb_id": null,
        "source": "scraper",
        "source_indicator": "Scraper",
        "title": "Some Unresolved Show",
        "year": 2024,
        "poster_path": "",
        "content_type": "series",
        "provider": { "slug": "hydrahd", "name": "HydraHD", "category": "scraper" },
        "watchability": null,
        "unofficial_details": {
          "scraped_url": "https://hydrahd.ws/watch/123",
          "confidence_score": 0.0,
          "is_confirmed": false,
          "audio_languages": [],
          "subtitle_languages": []
        },
        "watch_url": "https://hydrahd.ws/watch/123"
      }
    ]
  }
  ```
- **Item semantics**:
  - Official items: `watchability` carries the full evaluation (`status`, `best_offer`, `watchable_offers`, `excluded_offers`, `explanation`); `unofficial_details` is `null`.
  - Scraper items: `watchability` is always `null`; `unofficial_details` carries the scraped URL, TMDb match confidence (`confidence_score`), whether the match was manually confirmed (`is_confirmed`), and any known audio/subtitle languages.
  - Matched items: `id` is `matched_<movie|series>_<tmdb_id>`; `last_seen` (ISO timestamp, only on these items) says when the service last listed the title, which does not confirm it is available now. `poster_path` is the stored poster or `""`; `watchability`, `unofficial_details` and `watch_url` are `null`.
  - For a scraper row resolved to a tracked movie, display fields (`title`, `year`, `poster_path`, `content_type`) come from the canonical `Movie` row — never the scraped strings.
