# ADR 0001 — Transport-only availability sources (Phase B)

**Status:** Proposed  
**Author:** architectural dossier (read-only inspection of current implementations)  
**Scope:** #247 architecture ADR — transport-only. #248 is out of scope.  
**Related tickets:** #243, #244, #245, #246

---

## 1. Context / problem statement

The availability domain currently supports two transport families:

1. **First-party collectors** — provider-specific, geographically narrow collectors (e.g. BBC iPlayer → GB, CBC Gem → CA, Tubi → US, Prime Video → US). These are implemented as `AvailabilitySource` subclasses in `backend/availability/sources/`.

2. **Aggregators** — broad coverage sources that report availability across *any* market and *any* provider in one request. The only aggregator currently implemented is **JustWatch** (`backend/availability/sources/justwatch.py`), backed by its unofficial GraphQL endpoint `https://apis.justwatch.com/graphql` (`backend/availability/sources/justwatch_client.py`).

There is **no Notte transport** implemented yet. #247 is a transport-only architecture ADR: it records the existing transports so a Notte intermediary transport can be designed against a stable reference, without changing any code and without making live provider requests.

---

## 2. Existing JustWatch direct transport

### 2.1 File layout

| Path | Role |
|------|------|
| `backend/availability/sources/justwatch.py` | Source adapter (interpretation layer) — `JustWatchSource` |
| `backend/availability/sources/justwatch_client.py` | Transport-only GraphQL client — `JustWatchClient` + wire-format dataclasses + parsers |
| `backend/availability/sources/justwatch_providers.py` | `technicalName` → canonical `tracker.Provider` slug mapping (country-aware `ExternalProviderMapping` seam) |
| `backend/availability/sources/base.py` | `AvailabilitySource` interface + `SourceCapabilities` + `ContentRequest` + `SourceFetchResult` + `SourceFetchError` |

### 2.2 Function identities and versions

**`JustWatchClient`** — `backend/availability/sources/justwatch_client.py:561`

Owns transport only: GraphQL request construction, HTTP round trip (`_requests_post`, line 64), retry classification, bounded backoff. Never interprets an offer/provider/country/language.

Key entry points:
- `offers_for_countries(node_id, countries, ...)` → `offers_for_countries_query(countries)` builds the GraphQL body (line 352); parses via `_parse_offer` (line 903), `_parse_title` (line 924).
- Exceptions: `JustWatchError` (390), `JustWatchTransportError` (394), `JustWatchGraphQLError` (398), `JustWatchResponseError` (423).

**`JustWatchSource`** — `backend/availability/sources/justwatch.py:117`

Adapter implementing `AvailabilitySource`. Title-targeted fetch (`_fetch_title`, line 197): resolves a JustWatch node id by name/year search, then reads offers for a country. Catalogue path exists too (partitioned; see `backend/tracker/services/justwatch_sync.py`).

Provenance vs identity (docs at `justwatch.py:12`–20):
- Source = JustWatch (where the information came from).
- Provider = Prime Video (where the user can watch). JustWatch `technicalName` resolved through `ExternalProviderMapping` seam (`justwatch_providers.py`).

### 2.3 Request lifecycle (JustWatch)

Per `base.py` dependency direction:

```
AvailabilitySource.fetch(ContentRequest) -> SourceFetchResult
    -> AvailabilityRefreshService (SyncRun lifecycle, normalization orchestration)
        -> OfferRepository -> availability.Offer
```

Rules (`base.py:9`–24):
- A source retrieves and parses external data; it never writes `availability.Offer` and never resolves `Provider`/`Country` rows.
- `Source.slug` (provenance) is a different concept from `Offer.provider`.
- Canonical interpretation of offer type/country/language/content type/dates belongs to `availability.services.normalize` — collectors call those helpers instead of reimplementing.

JustWatch-specific flow (`refresh.py` write path):
```
refresh content (title-targeted)
    -> AvailabilitySource.fetch(ContentRequest)  (via source_registry)
    -> provider/country/content-type resolution (unsupported values skipped)
    -> SyncRun lifecycle
    -> OfferRepository.upsert()
    -> optional cursor persistence / deactivate_unseen()
```

Catalogue path (`refresh_justwatch_catalogue.py`, walk partitions explicitly; `justwatch_sync.py` partition coordinator):

```
process_catalogue_refresh
    -> JustWatchSource.fetch(None) per partition (country x provider x content_type x year_window)
    -> SyncCursor per partition (unique on provider/country/content_type/year)
    -> SyncRun per partition
```

---

## 3. Existing Notte intermediary transport

**Not implemented.** No `NotteSource`, `notte_client.py`, or Notte reference exists anywhere in the repo. The only Notte mention is a false positive (`backend/availability/tests/test_justwatch_country_propagation.py:263` — class name `SourceHasCountryButPayloadDoesNotTests`).

This ADR does not create a Notte implementation (#247 is read-only except this ADR file). It records the transport contract a Notte intermediary transport would have to satisfy against the `AvailabilitySource` interface (`base.py:285` `fetch` signature):

```
fetch(provider=None, country=None, cursor=None) -> SourceFetchResult
```

A Notte transport would be registered in `source_registry` (`registry.py:33`–52) keyed by a DB `Source.slug`, and would go through the same `AvailabilityRefreshService` / `OfferRepository.upsert()` write path as JustWatch.

---

## 4. Current request lifecycle (domain-wide)

### 4.1 Title-targeted (refresh content)

```
user/system event
    -> request_availability_refresh(...)   # local INSERT, idempotent
        -> tracker.RefreshRequest (pending, prioritized, deduplicated)
    -> drain_refresh_requests(...)          # process_watchlist_refresh
        -> AvailabilityRefreshService       # budgeted, rate-limited
            -> AvailabilitySource.fetch(ContentRequest)
            -> SyncRun lifecycle
            -> OfferRepository.upsert()
            -> local PostgreSQL read path
```

Key contracts (`refresh_requests.py:13`–22):
- Requesting a refresh never performs network I/O — local DB insert inside the originating transaction.
- Idempotent: at most one pending request per (movie, source scope) via partial unique constraint.
- Source is a *policy* fact, distinct from capability and resolution facts (`source_policy.py:94`–270).

### 4.2 Catalogue (catalogue-driven)

```
refresh_availability cron
    -> refresh_provider_catalogue.py / refresh_justwatch_catalogue.py
        -> source_registry.get(slug)  (supports_catalogue_sync capability)
        -> AvailabilitySource.fetch(None)  (one fetch may walk many upstream pages)
        -> provider-native persistence: ProviderContent rows keyed on provider identity
        -> ContentMapping + local title/year matching
        -> same OfferRepository.upsert() path
```

Exit codes (`refresh_provider_catalogue.py:12`–16): 0 success / 1 complete failure / 2 partial failure.

---

## 5. Permission and receipt schemas

### 5.1 Permissions / quota guards

**`tracker/services/rate_limit.py`** — per-source daily (`ApiCallCounter`) and monthly (`ApiCallLedger`, one count per source per UTC day) rate limits. Metered sources: Streaming Availability + Watchmode only (declared in `SOURCE_DAILY_LIMITS` / `SOURCE_MONTHLY_LIMITS`; catalogue-driven and untargeted web sources are unmetered).

- `rate_limiter_for(WATCHMODE_SLUG).acquire()` — `rate_limit.py:585` — reserve one outbound attempt immediately before the HTTP call; spent budget raises `RateLimitExceeded` before the call.

**`tracker/services/source_policy.py`** — source roles and scheduling decision ("Which sources are allowed to run for this title?").

Roles (`source_policy.py:94` `AvailabilityRole`):
- Metered vs unmetered derivation via `is_policy_metered(slug)` (line 211).
- `allowed_sources_for_title(...)` (line 267), `decide_sources_for_title(...)` (line 314).

Blocked state: `tracker.RefreshRequest` has a `blocked` migration (`0037_refresh_request_blocked.py`).

### 5.2 Receipts / audit

- `SyncRun` — per-partition run rows with accurate status (`refresh.py`).
- `RefreshRequest` — pending/prioritized/deduplicated refresh requests (`refresh_requests.py`).
- `AvailabilityRefresh` / `AvailabilityRefreshSource` — `0036_availabilityrefresh_availabilityrefreshsource.py`.

No HTTP receipt/signature schema exists for provider calls; receipts are DB rows only.

---

## 6. Existing validators and provisioning commands

### 6.1 Validators

**`tracker/serializers.py`**:
- `validate_language_codes(codes)` — line 283.
- `validate_audio_languages` / `validate_subtitle_languages` / `validate_candidate_countries` / `validate_current_country` / `validate_language_rule` / `validate_country` / `validate_provider` — lines 322–406.

### 6.2 Provisioning commands

| Command | Purpose | Idempotent? |
|---------|---------|-------------|
| `tracker/management/commands/sync_providers.py` | Reconcile `tracker.Provider` rows + JustWatch external mappings from JustWatch `GetProviders`. Newly discovered providers created DISABLED; never touches `Subscription`. | Yes |
| `tracker/management/commands/reseed_providers.py` | One-shot re-seed of all providers from migrations/commands (MAJOR_PROVIDERS, FREE_PROVIDERS, etc.). | Yes (get_or_create) |
| `tracker/management/commands/refresh_provider_catalogue.py` | Full-catalogue refresh for catalogue-capable sources. | Per-source lock; failure-isolated |
| `tracker/management/commands/refresh_justwatch_catalogue.py` | Walk JustWatch catalogue partitions explicitly (country x provider x content_type x year). | Yes, resume from SyncCursor |
| `tracker/management/commands/refresh_availability.py` | Title-targeted availability refresh (budgeted). | — |
| `tracker/management/commands/refresh_worker.py` | Worker entry point. | — |

---

## 7. Decision (transport-only)

No code change is made by this ADR. It establishes the reference against which a Notte intermediary transport (#248) will be designed:

1. Every transport implements `AvailabilitySource` (`base.py`) and returns `SourceFetchResult` (persistence-free values only).
2. Transports are registered in `source_registry` by DB `Source.slug`; no dynamic imports from DB config.
3. Interpretation of offer/country/language lives in `availability.services.normalize`, not in the transport.
4. The write path is always `AvailabilityRefreshService -> OfferRepository.upsert()`; transports never write ORM rows.
5. Metered transports (if Notte is metered) declare quota in `SOURCE_DAILY_LIMITS`/`SOURCE_MONTHLY_LIMITS` and go through `rate_limit.py` guards before any HTTP call.

---

## 8. References

- `backend/availability/sources/base.py:165` — `SourceCapabilities`
- `backend/availability/sources/base.py:285` — `fetch` interface
- `backend/availability/sources/justwatch.py:117` — `JustWatchSource`
- `backend/availability/sources/justwatch_client.py:561` — `JustWatchClient`
- `backend/availability/sources/justwatch_client.py:64` — `_requests_post`
- `backend/availability/sources/justwatch_client.py:352` — `offers_for_countries_query`
- `backend/availability/sources/justwatch_providers.py` — package → provider slug mapping
- `backend/availability/sources/registry.py` — `source_registry`
- `backend/availability/services/refresh.py` — write-side orchestration
- `backend/tracker/services/refresh_requests.py` — event-driven refresh requests
- `backend/tracker/services/source_policy.py:94` — `AvailabilityRole`
- `backend/tracker/services/rate_limit.py` — per-source quota guards
- `backend/tracker/management/commands/sync_providers.py` — provider sync
- `backend/tracker/management/commands/refresh_justwatch_catalogue.py` — JustWatch catalogue walker
