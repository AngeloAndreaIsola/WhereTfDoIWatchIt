# Canonical identity semantics (#112)

## Identity model

A canonical title is `(tmdb_id, content_type)` — movie and TV TMDb IDs live in
separate namespaces and may collide numerically. Endpoints that accept a bare
`tmdb_id` must disambiguate with `content_type` when both types exist (HTTP 409
otherwise); guessing is forbidden.

## Shared provider IDs (#288 M2)

One `(provider, provider_content_id)` resolves to one typed TMDb target. Several
catalogue slots (type, season, episode) can share it. `ContentMapping.content`
keeps the first linked slot for that target. A missing link can be backfilled.
A winning replacement target takes its own evidence slot. Reconfirmation,
confidence upgrades for the same target and ignored refreshes preserve the
link: reconciliation checks the linked season and episode, and offer recovery
checks the exact row. Last-writer ownership would change those checks even
when a refresh loses on confidence.

Each review belongs to the submitted slot. Confirming the same target on a
second slot accepts its candidate and audits that slot, verified type and ID,
and resulting mapping revision. The response identifies the shared mapping
and reviewed candidate. Repeating an audited acceptance at the current
revision adds no audit. A stale revision or conflicting target returns 409
without changing either decision. Rejection affects only the reviewed
candidate; accepted candidates and matches to a manual mapping require
explicit correction.

## Title fields

| Field | Meaning | Written by |
|---|---|---|
| `Movie.title` | Stored title. Shown when it is an override or no better variant is stored; see [Shown title](#shown-title). | Creation, manual edit, relink, guarded repair. Verified candidate acceptance can also fill an empty title. |
| `Movie.canonical_title` | Latest trusted TMDb title evidence for review. | Enrichment from TMDb details, verified candidate acceptance, relink, guarded repair. |
| `Movie.title_is_override` | `True` records an explicit display choice. `False` also covers older titles with unknown provenance. | Manual title edit (`PATCH /api/movie/<tmdb_id>/`), explicit relink. |
| `Movie.original_title`, `original_language`, `english_title`, `translated_titles` | Title variants from one TMDb answer, for display only. | Enrichment from TMDb details, `backfill_display_titles`. Cleared when an identity revision is retired. |
| `Movie.titles_fetched_at` | When the variants were last stored; null means never fetched. | Same as the variants. |

1. Enrichment and re-resolution preserve every existing display title and the
   override flag. They refresh canonical evidence and other TMDb metadata, so
   opening PK 830 (TMDb 164) can record “Breakfast at Tiffany's” as evidence
   while its display title remains “Natural Born Killers” pending repair.
2. A manual title edit sets the override flag and changes only display fields.
   A link reads its `title` field as follows:

   | `title` sent | Meaning | Title or flag changed during the fetch |
   |---|---|---|
   | omitted | Reset to the TMDb title and clear the flag (legacy form). | The newer edit is kept; other metadata publishes. |
   | `null` or blank | Explicit reset to the TMDb title. | 409 with `retryable: true`; nothing from the link is written. |
   | non-blank string | Override with the trimmed text and set the flag. | 409 with `retryable: true`; nothing from the link is written. |

   Any other type, or text longer than the column, is a 400 before the fetch.
   A reset is refused (502) when TMDb returns no usable title. A changed
   identity revision is a 409. The `link` audit records the persisted before
   and after value of every field that changed.

   The link detects a newer title edit by comparing values. A title or flag
   that is edited and then restored during the fetch, within one identity
   revision, counts as unchanged. This is accepted: there is no metadata
   version marker. An identity that changes and changes back is always
   rejected, because it has a new revision.
3. Historical corrections use the guarded repair command after review and
   approval. See [Guarded repair](#guarded-repair).

Link and manual edit audits record the override flag under the
`title_override` key, only when the stored flag changes. The model field and
API responses call it `title_is_override`. Existing audit rows keep their keys.

### Shown title

Each viewer chooses English (default), original or local titles. The API picks
the shown title in `tracker/services/display_titles.py`:

1. A manual override (`title_is_override`) always wins.
2. A title whose variants were never fetched shows `Movie.title`.
3. Otherwise the first non-empty title is used:

   | Choice | Order |
   |---|---|
   | English | English, `Movie.title` |
   | Original | original, English, `Movie.title` |
   | Local | exact locale, the same language in another region (by locale code), the original if it is in that language, English, `Movie.title` |

   For a local choice of English, the English title comes directly after the
   exact locale.

TMDb sends an empty translated title for "not given"; those are not stored.

The shown title is never evidence. Matching, identity, `canonical_title`,
audits, exports, imports, admin and candidate review do not use it, and the
edit dialog edits `Movie.title`.

## Manual edits

`PATCH /api/movie/<tmdb_id>/` changes `title`, `poster_path` and
`tmdb_rating` (the title's TMDb rating, not a personal rating). A field that is
omitted or `null` is left alone.

- A title must be non-blank text and a poster path must be text, both within
  the column length. A blank poster path clears the poster. A rating must be a
  number, or numeric text, from 0 to 10. Invalid input or a non-object body is a
  400.
- The request fixes the movie and its identity revision before taking the row
  lock. If either changes first, it is a 409 and nothing is written; the edit
  never moves to another identity. Unlinked titles have no revision, so they
  are also a 409.
- Changes are computed from the locked row, and only changed fields are saved,
  so concurrent edits to other fields survive. The edit and its audit commit
  together.

## First identity revision

Publication and manual edits give a title its first identity revision only if,
under the row lock, it is still visible with the identity first observed and
has no known revision. A first revision created concurrently is shared. A
retired known revision is refused. An unknown bucket does not block a new
captured revision; the bucket and the requests and checks attributed to it are
left unchanged.

## Guarded repair

`repair_canonical_title` corrects one row's `title` and `canonical_title`. It
refuses a confirmed override.

**Dry run** (default) is read-only, calls no provider and creates no revision.
It also works for a title with no revision and on any configured alias given by
`--database`; an unknown alias fails. A dry run does not show that `--apply`
will be accepted.

**Apply** (`--apply`):

- Runs only on the default database alias. Any other alias is refused before
  any query or provider call.
- Needs an active revision matching the row's typed identity before the TMDb
  check. An unversioned title is refused: no provider call, change, audit or
  revision. So is a deleted, quarantined or retired one.
- Holds no lock during the TMDb check. Afterwards one transaction locks the
  Movie row and then the revision, requires the same revision and typed pair,
  and writes the title and audit together. An override, or a changed title or
  year, is refused. A relink that returns to the same pair has a new revision,
  so it is refused too.
- Never creates a revision.

An unversioned title needs its revision captured or backfilled, as a separately
reviewed step, before apply. The command does not do this.

The fence relies on revisions. PostgreSQL rejects a change of typed identity
while a revision is active. SQLite does not, so there a direct identity write
that bypasses revisions and restores the pair is not detected.

## Watchlist add ownership

`POST /api/watchlist/add/` runs in two phases.

1. **Metadata.** The title is resolved and published. Resolution returns an
   ownership receipt: local PK, typed pair and revision PK. For an existing row
   it is the ownership captured before the TMDb fetch. For a new row it is the
   one the row was created with. A matching row that appears during the fetch is
   owned as found under its row lock, and the fetched metadata is discarded.
2. **Association.** One transaction locks the row, checks it still has the
   receipt's ownership, then writes the membership, the personal row and the
   refresh request. The request is tied to the receipt's revision. The newer
   ownership is never captured in place of the receipt.

Metadata from the first phase, including a new title, stays if the second phase
fails. Membership rules are unchanged (#106): an existing membership returns
200 with its original source and gets no personal row or refresh request; a new
one returns 201. A new membership may queue nothing, because freshness and
source policy still apply and enqueueing is best effort.

| Response | Meaning |
|---|---|
| 409 `STALE_TITLE_IDENTITY`, `retryable: true` | Ownership changed during the request, including a delete, or a quarantine after resolution. Nothing was associated. |
| 409 `TITLE_IDENTITY_UNVERIFIED`, `retryable: false` | The row's ownership cannot be verified, for example all its revisions are retired. |
| 404 | The title was quarantined before or during resolution. |
| 502 `PROVIDER_IDENTITY_MISMATCH`, `retryable: false` | TMDb answered for another ID or media type. No title was created and nothing was associated. |
| 502 | TMDb failed, or a write failed. Nothing was associated. |

Manual `PATCH` uses the same two 409 codes, with the same `retryable` values.
`GET /api/watch/<tmdb_id>/` resolves for reading only; it tries the TV endpoint
only after an HTTP 404 from the movie endpoint. A mismatched answer from either
endpoint is 502 `PROVIDER_IDENTITY_MISMATCH`, with no fallback.

## Mark watched ownership

`POST /api/watched/<tmdb_id>/` calls no external provider.

1. For a tracked title, the request fixes the local PK, typed pair and revision
   PK before the write transaction.
2. That transaction locks the Movie row first, checks the ownership, then writes
   the personal row and the watch event. Watchlist add takes the same order;
   writing personal state before the Movie lock deadlocks against it.
3. A title known only from recent search is created, or found if it appeared
   meanwhile, under its row lock. Its ownership is established before any
   dependent write, and a refusal rolls the whole request back.
4. After the commit, a second transaction locks the Movie row again, checks the
   same PK, typed pair and revision, and queues the refresh request best effort
   while holding the lock. A deleted, quarantined, relinked or retired title is
   skipped without creating a revision. A skipped or failed enqueue does not
   change the watch, which still succeeds.

A missing or quarantined title is 404. Ownership that changes after the capture,
including a delete or quarantine, is 409 `STALE_TITLE_IDENTITY`, `retryable:
true`. Ownership that cannot be verified is 409 `TITLE_IDENTITY_UNVERIFIED`,
`retryable: false`. Neither writes personal state or history.

Unmarking and removing from the watchlist do not check ownership.

## Poster hydration

`POST /api/movie/<tmdb_id>/poster/` on a tracked title:

- A stored poster that differs from the path the client saw is returned as it
  is. This read does no lookup or write and needs no revision.
- Otherwise the title must be visible and have an active revision matching its
  typed identity before the cache or TMDb is consulted. An unversioned,
  retired or quarantined title is 404. No revision is created, so a title
  without one gets no poster until another step captures or backfills it.
- The request keeps that local PK, typed pair, revision PK and year. No row
  lock is held during the lookup.
- Before a found poster is stored or returned, one transaction locks the Movie
  row and requires the same ownership and year. A delete, quarantine,
  retirement, relink (including A → B → A) or year change is 404 with no write.
  A title that was tracked is never then handled as an untracked one.
- Under the lock only an empty stored poster is filled. A newer or custom
  poster is kept and returned.

Cache entries, request budget and 429 backoff are keyed by typed TMDb
identity and are not undone by a refusal. Untracked mapped titles and scraper
cards are unchanged.

## Metadata backfill accounting

`manage.py backfill_movie_metadata` gives each processed row one outcome, so a
completed run has
`processed = updated + unchanged + stale_skipped + failed`.

- `updated` / `unchanged`: published into the captured ownership, with or
  without a field change.
- `stale_skipped`: ownership changed after capture, including A → B → A.
  Nothing is written, and it is not counted as a provider failure.
- `failed`: the fetch raised, the result was not verified, or no receipt could
  be captured. With no receipt there is no fetch. A capture refusal does not say
  why, so a row relinked before its capture is also `failed`.

`stale=` is the legacy name of `stale_skipped`, not a further count. An
unexpected error outside the fetch aborts the run without a summary.
`--dry-run` calls nothing and prints no summary.

## Link responses

`POST /api/movie/<pk>/link-tmdb/` only refreshes the identity a row already has.

| Response | Meaning |
|---|---|
| 409 `TARGET_IDENTITY_CONFLICT`, `retryable: false` | Another row already owns the requested identity. |
| 409 `IDENTITY_RELINK_DISABLED`, `retryable: false` | The request asks for another ID or media type. |
| 409 `TITLE_EDIT_CONFLICT`, `retryable: true` | An explicit title choice lost to a newer title edit. |
| 409 `STALE_TITLE_IDENTITY`, `retryable: true` | Ownership changed during the request. |
| 409 `TITLE_IDENTITY_UNVERIFIED`, `retryable: false` | The row's ownership cannot be verified. |
| 502 `PROVIDER_IDENTITY_MISMATCH`, `retryable: false` | TMDb answered for another ID or media type. |
| 404 | The row is missing or quarantined when the request starts. |

A refused link writes no metadata and no audit.

## Django admin (temporary)

`MovieAdmin` is view-only: no add, change, delete, bulk action or link tool.
Its forms carry no ownership revision and take no publication lock. Restore a
write only when that path:

- carries the revision the operator saw and checks it under the row lock;
- verifies a new or changed typed identity with TMDb before writing it, without
  holding a lock across the request;
- records a `MovieIdentityAudit` entry in the same transaction;
- for delete and bulk actions, applies the same check to every row and writes
  nothing if one fails;
- has PostgreSQL tests for stale forms, A → B → A, quarantine and delete.

## Conflict validation

- `link_tmdb` refuses (409) when another row already owns the target
  `(tmdb_id, content_type)` identity — a relink can never clobber or duplicate
  an existing canonical record (protects e.g. the genuine Natural Born Killers
  row, TMDb 241).
- `link_tmdb` refuses (409) every change of ID or media type.
  `confirm_type_change` does not lift this.
- Automatic import/reconciliation paths keep their existing guards: typed
  search (#107), exact-title evidence with conflict deferral (#108), identity
  trust policy for sensitive providers (PRs #84/#85), and the conservative
  fill-only-empty enrichment in `safe_enrich_or_create_movie`.

## Audit trail

`MovieIdentityAudit` records `{field: {old, new}}`, provenance, timestamp,
and the original local `movie_pk` for manual edits, relinks, and guarded
repairs. Deleting a movie clears the live foreign key and preserves the audit
entry and its original `movie_pk`. Verified candidate acceptance records
`canonical_title` evidence and keeps its own `CandidateReviewAudit` trail.

## Historical data

Historical display titles remain in place during normal enrichment.
Remediation is a gated, dry-run-first operation with per-record approval
(see the issue #112/#113 remediation plans). Migration `0059` adds the title
fields and audit table. Migration `0060` copies the local PK from each
existing audit's movie relationship and makes that relationship nullable.
Both migrations leave existing display titles and override flags intact.

### Identity revision migration rehearsal (#112, Stage 1)

`0066` adds nullable revision references to requests and title checks. A
movie's current revision is its single non-unknown `identity_revisions` row
with a null `retired_at`. Each revision has its own PK. PostgreSQL enforces
movie ownership, typed check identity and one-way retirement. An A → B → A
transition therefore needs three revision PKs. A display edit preserves the
period. The legacy pending-request and typed-cache uniqueness rules still apply.

`0067` records the typed identity observed at backfill for each positive TMDb
ID with a supported type. An unlinked placeholder has no current revision.
`recorded_at` dates that observation. Older requests lack an enqueue snapshot,
and even a typed legacy cache cannot distinguish two visits to the same pair.
Unattributed requests and checks share one explicit unknown revision per
local movie. Their original fields, including a check's typed snapshot, are
preserved. Ambiguous pending rows retain their status for operator resolution.
A retry fills only missing references. Old writers can still insert null
references after the scan.

The PostgreSQL rehearsal uses synthetic history and compares the existing
readers with a test-only current-revision filter. It also exercises the local
enqueue path in rolled-back transactions. Each scope is a movie, source and
market combination.

| Synthetic fixture measure | Legacy | Stage 1 | Current-revision projection |
|---|---:|---:|---:|
| Default-source market scopes with a recent request | 2 | 2 | 0 |
| Default-source market scopes with permanent-miss evidence | 2 | 2 | 0 |
| JustWatch NL scope fresh from the legacy title check | 1 | 1 | 0 |
| Local stale-enqueue probes accepted across these three scopes | 0 | 0 | 3 |

Five legacy requests and two checks receive unknown attribution, including
one pending request. All four requests in the fixture batch survive, three
terminal and one pending. A separate explicitly attributed control retains
its cooldown, negative evidence and successful-check freshness. The migration
enqueues zero requests. The projection measures local enqueue eligibility;
serving-data counts, provider permission and budget exposure are unmeasured.

Any future rollout requires a maintenance window with identity-changing
relinks disabled and legacy writers drained before backfill. The backfill
holds write-conflicting locks on the four affected tables for its transaction.
Keep the relink gate closed through rollback. On a disposable database the
backfill can be reversed to `0066`, then the schema to `0065`. The reverse
backfill refuses to discard captured revisions, retired periods or evidence
attributed to a known revision. Once those exist, roll back readers with
history retained. Before enabling revision-aware reads, reconcile ambiguous
pending work and measure the eligibility delta on an authorized disposable
copy with representative data.

Stage 2 owns the writer/reader switch, revised uniqueness, durable claims
and fencing of late completions, including background sweeps. Stage 3 owns
the relink transaction and operator-facing resolution response.

## Wrong media type

`repair_content_type --to series --movie-id <id> [<id> ...]` moves rows stored
under the wrong media type, for example a series saved as a film. TMDb numbers
the two separately, so such a row shows the metadata of an unrelated work.

**Preview** (default) asks TMDb and writes nothing. **Apply** needs `--apply`
and `--confirm-target <database>@<host>`. Take a verified backup first.

The stored title must be a TMDb title of that number under the target type, in
any language. Refused are title overrides, rows whose target identity already
exists, and rows with availability, mappings, suggested matches or reviews under
the current type.

The TMDb number, title, watchlist, rating and watch history stay. The identity
revision is retired and replaced, all TMDb metadata is overwritten, and one
`MovieIdentityAudit` row records the old values. Each row is one transaction.
