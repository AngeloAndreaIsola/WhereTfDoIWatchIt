# Canonical identity semantics (#112)

## Identity model

A canonical title is `(tmdb_id, content_type)` — movie and TV TMDb IDs live in
separate namespaces and may collide numerically. Endpoints that accept a bare
`tmdb_id` must disambiguate with `content_type` when both types exist (HTTP 409
otherwise); guessing is forbidden.

## Title fields

| Field | Meaning | Written by |
|---|---|---|
| `Movie.title` | Display title shown to the user. | Creation, manual edit, relink, guarded repair. Verified candidate acceptance can also fill an empty title. |
| `Movie.canonical_title` | Latest trusted TMDb title evidence for review. | Enrichment from TMDb details, verified candidate acceptance, relink, guarded repair. |
| `Movie.title_is_override` | `True` records an explicit display choice. `False` also covers older titles with unknown provenance. | Manual title edit (`PATCH /api/movie/<tmdb_id>/`), explicit relink. |

1. Enrichment and re-resolution preserve every existing display title and the
   override flag. They refresh canonical evidence and other TMDb metadata, so
   opening PK 830 (TMDb 164) can record “Breakfast at Tiffany's” as evidence
   while its display title remains “Natural Born Killers” pending repair.
2. A manual title edit sets the override flag and changes only display fields.
   An explicit relink without an override selects the linked TMDb title and
   clears the flag. A relink to a different typed identity replaces stored
   work metadata with the target details, clearing fields missing from the
   response.
3. Historical corrections use the guarded repair command after review and
   approval. The command refuses a confirmed override.

## Conflict validation

- `link_tmdb` refuses (409) when another row already owns the target
  `(tmdb_id, content_type)` identity — a relink can never clobber or duplicate
  an existing canonical record (protects e.g. the genuine Natural Born Killers
  row, TMDb 241).
- `link_tmdb` refuses (409) a content-type flip on a row carrying availability
  evidence (legacy `Availability` cache or `availability.Offer` rows for the
  current identity) unless `confirm_type_change=true` is supplied.
- Automatic import/reconciliation paths keep their existing guards: typed
  search (#107), exact-title evidence with conflict deferral (#108), identity
  trust policy for sensitive providers (PRs #84/#85), and the conservative
  fill-only-empty enrichment in `safe_enrich_or_create_movie`.

## Audit trail

`MovieIdentityAudit` records `{field: {old, new}}`, provenance, timestamp,
and the original local `movie_pk` for manual edits, relinks, and guarded
repairs. The relink audit records metadata changes and additions or removals
of the override flag in the same transaction as the relink. Deleting a movie
clears the live foreign key and preserves the audit entry and its original
`movie_pk`. Verified candidate acceptance records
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
