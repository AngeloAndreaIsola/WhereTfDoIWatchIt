# One lock order for everything that writes mappings

This is the design for finding M1 of issue #288. It describes master at `11b5a9f`. It contains no code change.

**The problem.** Several parts of the application change the same rows in a different sequence. When two of
them meet, each can hold what the other needs. PostgreSQL then cancels one of them (a deadlock, SQLSTATE 40P01).

**The proposal in short.**

- Everyone locks in this order: legacy scraped row, movie, provider content, candidate, mapping, offer.
- Provider deletion stops competing. It runs alone, or answers "try again".
- Candidate acceptance, legacy confirmation and incremental reconciliation take an existing movie before the
  provider content.
- A mapping is locked before it is read for a decision, so an automatic refresh cannot overwrite a manual choice.
- Two refreshes that touch the same rows may still deadlock. One of them then rolls back completely and its work
  is done again by a later run. An automatic retry is not worth building now (section 4, step 4).
- No migration, model change or new dependency is needed.

This is a personal application with one user and one deployment. The backend and the workers are stopped and started
together, so old and new code never run side by side. The design therefore prefers small changes and names the rare
cases it leaves open (section 6).

**How far to trust this.** The deadlocks below come from reading the code and from PostgreSQL's locking rules.
Nothing was run for this document. The tests in section 7 must reproduce each one before its fix is accepted.
Issue #288 reports that six deadlocks were reproduced on an older master.

## 1. Who writes these rows

Paths are relative to `backend/`. The files named most often are shortened:

| Short name | File |
| --- | --- |
| refresh | `availability/services/refresh.py` |
| repositories | `availability/persistence/repositories.py` |
| acceptance | `availability/services/candidate_acceptance.py` |
| confirm | `tracker/services/legacy_manual_review.py` |
| ingest | `availability/services/legacy_ingest.py` |
| reconcile | `tracker/services/catalogue_reconciliation.py` |
| views | `tracker/views.py` |

The *writer barrier* is a PostgreSQL advisory lock. Ordinary writers take it in **shared** mode, so they do not
exclude each other. Maintenance takes it in **exclusive** mode. A refused request fails at once and never waits
(`availability/services/write_barrier.py:170-201`, `204-240`).

### Writers that touch provider contents, candidates or mappings

"Order" lists what the writer locks, first to last. "Price" always follows offer and evidence.

| Writer | Transaction | Barrier | Order |
| --- | --- | --- | --- |
| Title refresh, `refresh.py:818-859` | One, plus savepoints at 844, 874, 969 | shared | movie (827), refresh claim (837-840), contents, mappings, offers and evidence |
| Catalogue refresh, `refresh.py:814-816` | Two separate ones: 874 and 969 | shared | first: contents, mappings, withdrawn offers; second: offers and evidence |
| Candidate acceptance, `acceptance:316-479` | One | shared | content (321), candidate (334), mapping (348 or 446), **movie** (465), candidate save (475) |
| Candidate rejection, `acceptance:563-598` | One | shared | content (567), candidate (575), mapping (582) |
| Legacy confirmation, `confirm:218-306` | One | shared | scraped row (219), content (234), mapping (238), candidate (245), **movie** if missing (277), mapping if missing (292) |
| Legacy ingest, `ingest:206-283` | One | shared | scraped row (209), content, mapping (101-105, 265) |
| Scraped item save, `tracker/services/scraped_mapping.py:54-98` | The save at 96 commits alone, then ingest runs | shared | scraped row, then as ingest |
| Deletion mirror, `ingest:300-313` | One, or the caller's | shared | scraped row (already deleted), **mapping, content** |
| Provider deletion, `views:1251-1258` | One | shared | **mappings, contents**, offers, sync runs, cursors, cascaded rows, provider |
| Offer recovery, `availability/services/offer_recovery.py:721-815` | One | shared | content (725), mapping (748), offers and evidence |
| Catalogue reconciliation, `reconcile:420-497` | One, or the caller's | **none** | discovery record (423), content only if new (440), mapping insert (484) |
| Incremental reconciliation, `tracker/services/incremental_catalogue_reconciliation.py:133-179` | One | **none** | run, discovery record **and its provider** (137), mapping, linked content, proof, **movie** (`tracker/services/canonical_association_validation.py:23-52`), movie if new (`tracker/services/canonical_verification.py:124`), then as the row above |
| Candidate discovery, `availability/services/candidate_scoring.py:195-275` | None of its own | **none** | candidate |
| Watchmode repair, `availability/services/watchmode_identity_repair.py:784-830` | One | **none**; asks the operator to pause workers (767-782) | contents, offers, contents, mappings, offers, evidence, prices |
| Mapping remediation, `availability/services/mapping_remediation.py:1183-1205` | One | exclusive | mapping, then its other rows |
| BBC correction, `availability/management/commands/rehearse_bbc_office_correction.py:44-65` | One | exclusive | mapping |
| Django admin for contents, offers and mappings, `availability/admin.py:45-91` | Django's own | **none** | the edited row; for a content deletion see below |

### Writers that touch only movies, watch data, providers or evidence

None of these goes on to lock a content or mapping, so they can make others wait but cannot close a circle
through those tables.

| Writer | What it locks |
| --- | --- |
| Mark watched, `views:3892-3945` | movie first, then personal rows |
| Watchlist and other watch writes, `views:3416-3451`, `3521-3546`, `4000-4008`, `4035`; `tracker/services/membership.py:19-41`; `tracker/views_rating.py:34-37` | movie and personal rows |
| Movie creation, `views:1526-1539`; `tracker/services/letterboxd.py:834`; `tracker/services/google_interests.py:594` | movie |
| Title refresh bookkeeping, `tracker/services/title_availability_cache.py:221`, `386`, `457` | movie, then attempts and checks |
| Identity revisions, `tracker/services/identity_revisions.py:56-116` and the trigger in `tracker/migrations/0066_movie_identity_revision.py:24-26` | movie, then revision |
| Subscription changes, `views:856`, `1379`; `tracker/services/entitlement_selections.py:152` | **provider**, then subscription or selection |
| Evidence purge, `tracker/management/commands/purge_orphan_offer_evidence.py:89-121` | evidence |

### Locks that do not appear in the code

- **Foreign keys.** Inserting a row that points to a parent takes a light lock (`FOR KEY SHARE`) on the parent.
  Django creates these constraints as deferred, so the lock is normally taken **at commit**, after everything else.
  It conflicts with `FOR UPDATE` and with deletion. Legacy confirmation therefore needs the movie at commit even
  when the movie already exists, because it changes the scraped row's movie (`confirm:301-302`).
- **Unique keys.** An insert waits for any uncommitted insert of the same key. The keys that matter are one mapping
  per provider and native id (`availability/models.py:760-763`), one content per identity (429), and one movie per
  TMDb id and type (`tracker/models.py:68`).
- **Deletions.** Django handles the dependent rows before the row itself. Deleting a content first deletes its
  candidates and audits (`availability/models.py:896-898`, `994-996`) and clears the link on its mappings (745-748).
  So a content deletion locks candidate and mapping **before** content, whatever the calling code looks like.
- **Mappings and movies.** A mapping holds only the TMDb number (744), so writing one never locks a movie.

**Not verified:** the constraints in the live database, SQL sent by hand, and whether title and catalogue
refreshes of the same source really overlap in production. No isolation level or lock timeout is set in
`config/settings*.py`, so PostgreSQL's defaults (READ COMMITTED, no timeout) are assumed.

## 2. Which pairs can deadlock

Issue #288 says that six forced scenarios deadlocked, spread over three pairs: refresh with acceptance, provider
deletion with acceptance, and provider deletion with refresh. It does not list the six one by one. **All three
pairs still exist on this master.** PR #309 fixed how a lost mapping insert is handled, not the lock order.

| | Pair | First writer holds, then wants | Second writer holds, then wants |
| --- | --- | --- | --- |
| D1 | Title refresh and acceptance | movie 7, then content 1 | content 1 and its mapping, then movie 7 |
| D2 | Provider deletion and acceptance | mapping 1, then content 1 | content 1, then mapping 1 |
| D3 | Provider deletion and a refresh that writes the same mapping | mapping 1, then content 1 | content 1, then mapping 1 |
| D4 | Provider deletion and rejection, confirmation, recovery or ingest | mapping 1, then content 1 | content 1, then mapping 1 |
| D5 | Deletion mirror and acceptance or rejection of the same legacy title | mapping 1, then content 1 | content 1, then mapping 1 |
| D6 | Content deleted in Django admin and acceptance or rejection | candidate or mapping, then content 1 | content 1, then candidate or mapping |
| D7 | Two refreshes from different sources | content 1, then content 2 | content 2, then content 1 |
| D8 | Two refreshes from different sources, offers | offer 1, then offer 2 | offer 2, then offer 1 |
| D9 | Provider deletion and a subscription change | subscription, then provider | provider, then subscription |
| D10 | Title refresh and incremental reconciliation | movie 7, then content 1 or mapping 1 | existing mapping 1 and its content 1, then movie 7 |
| D11 | Candidate discovery and legacy confirmation | new candidate, then content 1 at commit | content 1, then the same new candidate |
| D12 | Incremental reconciliation and rejection | mapping 1, then linked content 1 | content 1, then mapping 1 |

Notes on the less obvious ones:

- **D1** needs a movie that already exists and that acceptance wants to fill in or rename
  (`acceptance:113-157`). If nothing needs updating, acceptance does not lock the movie.
- **D2 to D4** need a provider that may be deleted (major providers are refused, `views:1239-1240`) and a mapping
  that both writers touch. A refresh that only writes offers is not affected. Confirmation also needs a provider
  that allows manual review (`tracker/services/manual_review_policy.py:22-30`).
- **D5 and D6** need dependent rows that already exist. In D6 the content itself is locked last, after its candidates
  and the mappings whose link is cleared.
- **D7** is possible because a content row is shared between sources: `source` is overwritten on update
  (`repositories:942-960`). Refresh writes rows in the order the source sent them (`refresh.py:561-596`).
- **D8** remains possible even if each refresh writes its offers in sorted order. An authoritative refresh first
  writes the offers it saw and then switches off the ones it did not see (`refresh.py:1017-1020`,
  `repositories:503-535`). That second group can include offers that sort earlier. Evidence is a second cause: an
  upsert writes the offer first, while a withdrawal writes the evidence first (`repositories:460-472`).
- **D9** is not in issue #288. `views:856-866` and `1379-1381` lock the provider and then delete the
  subscription; deleting a provider removes its subscriptions first (`tracker/models.py:699-705`).
- **D10** needs a source that reports the same unofficial provider and native id. Whether one does is unverified.
  A movie that reconciliation has just inserted itself is not a problem, because nobody else can hold it yet.
  Reconciliation also locks the provider row without needing to. That makes a title refresh wait at commit, when
  PostgreSQL checks the provider of its new rows.
- **D11** needs discovery to run on an available, unmapped legacy title that has fresh evidence and no candidate yet
  (`availability/management/commands/discover_provider_candidates.py:113-121`). Whether that happens is unverified.
- **D12** needs a manual mapping for the rejected title (`acceptance:582-586`).

Pairs that look risky but are not:

- **Title refresh and legacy confirmation.** Confirmation works only on contents named `legacy-<id>`
  (`confirm:31-35`). I found no source that produces such names, so the two meet only at the movie.
- **Catalogue refresh and acceptance.** Catalogue refresh never locks a movie, and both lock content before mapping.
- **Two title refreshes of one movie.** The movie lock makes them take turns.

The comment at `views:1244-1246` says provider deletion can never race a refresh. That is wrong, because both hold
the barrier in shared mode.

## 3. The order everyone should follow

1. Writer barrier, before the transaction opens
2. Discovery record or legacy scraped row
3. Movie
4. Provider contents
5. Candidate
6. Mappings
7. Offers, evidence and prices

A writer may skip steps but must not go back to an earlier one. Provider deletion is the exception: it runs alone.

**Why this is the cheapest order to reach.** Title refresh, both refresh phases, rejection, ingest and recovery
already follow it. The only real choice is whether the movie comes before or after the content:

- **Movie first** means one extra locking read in acceptance and in legacy confirmation, and a few in incremental
  reconciliation.
- **Movie last** means title refresh must give up the movie lock it holds from its first check to its last write.
  That lock guarantees that the movie's identity does not change while its offers are being saved
  (`refresh.py:823-827`). Replacing that guarantee would be a much larger change.

## 4. Build steps

Each step is one pull request, in this order. Each leaves master safe on its own.

| Step | Closes |
| --- | --- |
| 1. Provider deletion runs alone, ordered deletion mirror, no content deletion in admin | D2 to D6, D9 |
| 2a. Movie first in acceptance and legacy confirmation | D1 |
| 2b. Movie and content first in incremental reconciliation | D10, D12 |
| 3. Lock before deciding | stale overwrite, D11 |
| 4. Retry after a deadlock | not built, so D7 and D8 stay open |

**Can stay as they are:** rejection, ingest, recovery, remediation, the BBC correction and every writer that touches
only movies, watch data or subscriptions.

### Step 1: provider deletion runs alone

**`availability/services/write_barrier.py`.** Add a context manager `deletion_barrier(operation)` next to
`writer_barrier`:

- Without advisory locks, just `yield`, as `writer_barrier` does (217-219).
- Call `_try_lock(exclusive=True)`. If refused, raise `MaintenanceInProgress` with the words "write barrier" in the
  message, which an existing test checks.
- Set `_barrier_state.depth = 1`. The nested deletion mirror then reuses this acquisition. In `finally`, set it back
  to 0 and call `_unlock(exclusive=True)`, with the same error logging as `writer_barrier`.
- Do not call `other_advisory_locks`. The owner decided that deletion is refused only while something is actually
  being saved, not while a worker merely holds another lock. `acquire_maintenance_barrier` keeps its stricter check.

**`tracker/views.py`, `provider_delete`.** Replace `writer_barrier` with `deletion_barrier`. Make
`Provider.objects.select_for_update().filter(pk=provider.pk).first()` the first statement in the transaction, answer
404 if it is gone, and check `is_major` again. Correct the comment at 1242-1249. The other deletes stay as they are.

- *Locks after the change:* exclusive barrier, provider, mappings, contents, offers, sync runs, cursors, cascaded rows.
- *Why the provider comes first:* subscription changes take no barrier, but they lock the provider first too (D9).

**`availability/services/legacy_ingest.py`, `_delete_scraped_mapping_locked`.** First lock the matching contents with
`select_for_update().order_by("pk")` and read them into a list. Then delete mapping and content as today.

- *Locks after the change:* scraped row, contents, mapping, candidates.

**`availability/admin.py`, `ProviderContentAdmin`.** Add `has_delete_permission` returning `False`, as
`tracker/admin.py:109-110` does. This also removes bulk deletion. The owner has decided this.

**Reconciliation must take the shared barrier**, or deletion could still meet it. Each run row and discovery record
belongs to a provider and is deleted with it.

- `tracker/services/incremental_catalogue_reconciliation.py`, `_commit_record`: wrap the transaction in
  `writer_barrier("incremental reconciliation")`. A refusal can come from three places (295, 301, 323). Do not add it
  to the error list at 302, because that handler calls `_commit_record` again. Add one
  `except MaintenanceInProgress` before `except BaseException` at 334. It sets the report to `PARTIAL`, stores the
  error name in `last_error` and returns the report. The `finally` block already releases the lease, and the
  checkpoint has not moved, so the next run continues with the same record.
- `tracker/services/catalogue_reconciliation.py:367`: wrap the call to `_apply_classification` in `writer_barrier`,
  inside the existing `try`. A refused record is reported as `APPLY_FAILED`, and the operator runs the command again.

**A refusal must not look like a crash.** Answer 503 for `MaintenanceInProgress` before the general handlers in
`candidate_accept` and `candidate_reject` (`availability/candidate_admin_views.py:497`, `546`) and beside
`ManualReviewBlocked` in `scraper_confirm_match` (`views:1364`). The body asks the user to try again.

**What must stay the same:** a refresh that is refused is recorded as failed, as during maintenance today
(`tracker/services/bulk_refresh.py:1364-1381`, `tracker/services/refresh_requests.py:1267-1281`). A title refresh may
already have used an API request. That is acceptable, because deletions are rare and short.

### Step 2a: movie first in acceptance and confirmation

**`availability/services/candidate_acceptance.py`, `accept`.** Make this the first statement of the transaction (316):
`Movie.objects.select_for_update().filter(tmdb_id=verified_tmdb_id, content_type=verified_content_type).first()`.
Ignore the result. If there is no movie yet, nothing is locked and creation stays where it is (465).

- *Locks after the change:* shared barrier, movie if it exists, content, candidate, mapping.
- *What must stay the same:* do not create the movie earlier. The 409 impact plan reports whether the movie exists
  (`availability/services/mapping_correction_impact.py:231-239`), and repeating a saved decision must change nothing
  (`acceptance:399-429`). The quarantine check stays in `safe_enrich_or_create_movie` (108-112), so a conflict or a
  repeat still gets the same answer for a quarantined movie.

**`tracker/services/legacy_manual_review.py`, `confirm_mapping`.** Add the same locking read, with `tmdb_id` and `kind`,
after the stale-observation check (225) and before the linked movie is compared (226-230). Change nothing else: the
cache is still read only when it is read today (256), and the errors keep their order.

- *Locks after the change:* shared barrier, scraped row, movie if it exists, content, mapping, candidate. Mapping comes
  before candidate here. That is harmless, because the other writers of these rows lock the same content first
  (candidate discovery does so after step 3).
- Confirmation has no quarantine rule today. This step does not add one.

### Step 2b: movie and content first in incremental reconciliation

**`tracker/services/incremental_catalogue_reconciliation.py`, `_commit_record`.** Validation locks the mapping first
and the movie last (`tracker/services/canonical_association_validation.py:23-52`). Take the rows in the right order
before calling it. Between 140 and 141, only when `result["status"] == "VERIFIED"`:

1. Read the movie id of this record's proof (`CanonicalBootstrapEvidence`) without a lock. The locked discovery record
   protects it, because `persist_verified` locks that record before writing a proof.
2. Lock that movie and the target movie in one query, ordered by `pk`.
3. Lock the contents with this provider and `_provider_content_id(record)`, ordered by `pk`.

Also use `select_for_update(of=("self",))` at 137 and in `canonical_verification.py:121`, so that the provider is no
longer locked by accident.

- *Locks after the change:* shared barrier, run, discovery record, existing movies, contents, mapping, proof.
- *What must stay the same:* validation, its results and `persist_verified`. The standalone bootstrap path
  (`canonical_verification.py:115-117`) touches no content or mapping, so its order needs no change.

### Step 3: lock before deciding

**`availability/services/refresh.py`, `_attach_tmdb_ids`.** Before the first pass (671), lock every existing mapping
of the batch. Collect the provider and shortened id (`truncate_field(..., PROVIDER_CONTENT_ID_MAX_LENGTH)`) of each
entry in `result.contents`, skipping unsupported providers. For each provider in `pk` order, run one query with
`provider_content_id__in`, `select_for_update()` and `order_by("provider_content_id")`, and read it to the end. Do not
split it into smaller queries, because that would break the common order.

This gives both passes one order without sorting the incoming list. The first entry seen still decides which content a
mapping links to. At 726, add `select_for_update()` and use the shortened id. The long id can never match a stored row.

**`availability/persistence/repositories.py`, `MappingRepository.record`.** Add `@transaction.atomic` and use
`select_for_update()` for the reads at 995 and 1011. The locks last until the caller's transaction ends.

**`availability/services/candidate_scoring.py`, `persist_candidates`.** Add `@transaction.atomic`, lock the content row
first, and return an empty list if it is gone or if its provider and native id now have a mapping. Discovery chose the
title before its slow lookup, so that may have changed. This closes D11. It also stops discovery from overwriting an
acceptance saved between its read (209) and its save (250). It needs no barrier.

- *Locks after the change:* refresh: contents, existing mappings in key order, new mappings, withdrawn offers.
  Discovery: content, candidate.
- *What must stay the same:* the precedence rules in `record` (1015-1036), and exact ids before unresolved ones.

### Step 4: retry after a deadlock, not recommended

D7 and D8 need two refreshes that write the same rows at the same time. PostgreSQL cancels one and nothing is left
half-written:

- A title refresh rolls back its offers and is recorded as failed. It may have used one API request.
- A catalogue refresh rolls back the phase it was in. If that was the second phase, the contents and mappings of the
  first remain, which is valid data. The checkpoint moves only after success (`refresh.py:462-467`), so the next run
  repeats the same part.

A correct retry is not small. It must repeat only the phase that failed, reset counters and failed scopes, and keep
one history entry per run. Build it only if "deadlock detected" appears regularly in the refresh logs.

### Alternatives considered

| Option | Verdict |
| --- | --- |
| **One advisory lock per mapping key** | Not chosen. It does nothing for D1, D7 on contents, D8 or D9 unless more keys are added. A catalogue refresh would need one lock per title, and PostgreSQL has limited shared memory for locks. |
| **Exclusive barrier for rare writers** | Chosen for provider deletion only. A consistent row order is not enough there: a refresh could insert a new content for the provider after the deletion has passed that table, and the final delete would then fail. |
| **Exclusive barrier for acceptance** | Not chosen. Accepting a candidate would be refused whenever any refresh is running. |
| **Retry everywhere** | Not chosen. It hides a wrong order, and each deadlock costs a wait of about one second with PostgreSQL's default `deadlock_timeout`. |
| **Retry for refresh against refresh** | Not now. See step 4. |
| **Sort the incoming refresh rows** | Not chosen. It does not close D8, and a mapping links to the first catalogue entry seen (`repositories:980-981`), so sorting could change that link. |

## 5. Closing the two data problems

**Stale overwrite.** `MappingRepository.record` reads the mapping without a lock (995, and 1011 after a lost insert),
decides, and then saves (1018-1036). If a person confirms a different title in between, the automatic refresh
writes over that decision. With `select_for_update()` on both reads, the refresh waits, sees the manual decision and
leaves it alone through the existing rule at 1015. `record` should open its own `transaction.atomic()`, because a
locked read fails outside a transaction and some callers may not have one.

The refresh also reads the mapping earlier (`refresh.py:726`) and later passes those values back (780-789). If the
mapping is deleted in between, the old values would bring it back. Locking that first read closes the gap.

This protects the mapping, not the offers. A catalogue refresh releases these locks before it saves offers
(`refresh.py:874-888`, `950-974`), so offers may follow the older decision until a later refresh.

**Duplicate movie insert.** Acceptance (106, 166) and confirmation (273, 277) look for the movie and then create it.
Two at once cannot leave two rows, because the database has a unique rule (`tracker/models.py:68`). Instead, the
slower one fails with an `IntegrityError`, and the reviewer sees a server error. Everything it did is rolled back, and
a second try works. This stays open: with one user it needs two decisions for one new movie at the same moment.

This design does not fix finding M2, where two contents share one mapping key.

## 6. What it costs

No timings were measured, so this section says who waits for whom, not for how long.

- **Catalogue refresh.** It already keeps every content it writes locked until its first phase commits. The new part
  is that it also locks mappings it only reads. A reviewer working on one of those titles may wait for that phase
  to finish. Reviewers working on other titles do not wait.
- **Title refresh.** Accepting a candidate for a movie that is being refreshed waits until its offers are saved.
  Today it either waits or deadlocks. The fetch from the outside service happens before the lock, so nobody waits
  for the network.
- **Watch actions.** Marking a movie as watched may wait for an acceptance of the same movie. Acceptance makes no
  network call while it holds locks, so this should be short.
- **Provider deletion.** This is the visible change. It answers 503, as it already does during maintenance
  (`views:1259-1265`), while something is being saved. While a deletion runs, other writers are refused too. A
  refused refresh loses its fetched data until the next run.

**What stays open.** Where two writers collide in these cases, the database cancels one and rolls it back:

- **Two refreshes on the same rows** (D7, D8, and new mappings inserted in a different order). See step 4.
- **A movie created at the wrong moment.** If acceptance finds no movie to lock and another writer creates it before
  acceptance reaches it, D1 or the duplicate insert above is still possible. The reviewer tries again.
- **A mapping linked to a content with another native id.** Reconciliation then still locks that content after the
  mapping. The next run handles the record again.
- **Operator actions without the barrier.** Candidate discovery, Watchmode repair, the canonical rollout
  (`tracker/services/canonical_rollout.py:146`) and deleting a provider in Django admin (`tracker/admin.py:144-148`)
  can still meet another writer. The operator tries again. Watchmode repair already asks for paused workers.
- **Waiting for the provider row.** Deletion has no lock timeout, so it can wait for a subscription change while it
  holds the barrier. Other writers are refused during that short wait.
- **Cursor writes.** A catalogue refresh saves its checkpoint after releasing the barrier (`refresh.py:462-515`). If
  the provider was deleted in between, that write fails and the refresh is recorded as failed. The JustWatch sync also
  restores checkpoints outside the barrier (`tracker/services/justwatch_sync.py:553-577`).

## 7. Tests

Put new tests in `availability/tests/test_mapping_lock_order.py`. `MappingRaceTestCase`
(`availability/tests/test_mapping_insert_race.py:26`) is a usable base. Run them from the repository root with
`./scripts/test-backend-isolated.sh availability.tests.test_mapping_lock_order -v 2`.

Tests with two writers use `TransactionTestCase`, real threads that close their own connection, events instead of
sleeps, and a timeout on every wait. `tracker/tests/test_manual_edit_concurrency.py:341-362` shows how to wait until
PostgreSQL reports a blocked session. First run each schedule on the old code and record how it fails (40P01, wrong
status or wrong data). Either writer may be the one that is cancelled. After the fix the old waiting point may no
longer be reached, so check the saved result and not the exact waiting point.
**All names below are proposals; none of these tests exists yet.**

| Step | Proposed test | Covers |
| --- | --- | --- |
| 1 | `test_provider_deletion_is_refused_while_a_writer_saves` | D2 to D4; subtests acceptance and refresh |
| 1 | `test_provider_deletion_ignores_unrelated_advisory_locks` | owner decision |
| 1 | `test_provider_deletion_and_subscription_change_both_finish` | D9 |
| 1 | `test_scraped_row_deletion_and_acceptance_both_finish` | D5 |
| 1 | `test_provider_content_cannot_be_deleted_in_admin` | D6 |
| 1 | `test_review_actions_answer_503_while_the_barrier_is_held` | accept, reject, confirm |
| 1 | `test_refused_reconciliation_ends_partial_and_keeps_its_checkpoint` | refusal, lease released |
| 2a | `test_title_refresh_and_acceptance_of_one_movie_both_finish` | D1 |
| 2a | `test_repeat_and_conflict_answers_are_unchanged` | 409 plan and repeat, with and without a movie |
| 2a | `test_confirmation_locks_movie_before_content` | statement order |
| 2b | `test_title_refresh_and_reconciliation_both_finish` | D10 |
| 2b | `test_rejection_and_reconciliation_both_finish` | D12 |
| 3 | `test_manual_decision_survives_a_refresh_that_read_first` | stale overwrite |
| 3 | `test_deleted_mapping_is_not_restored_by_a_refresh` | stale overwrite, second gap |
| 3 | `test_refresh_locks_mappings_in_key_order_and_keeps_first_link` | one order for both passes |
| 3 | `test_candidate_discovery_and_legacy_confirmation_both_finish` | D11 |

Existing tests that must change with the code:

- **Step 1:** `tracker/tests/test_provider_delete_barrier.py:158` and `186` expect `exclusive=False`. They must expect
  `exclusive=True`.
- **Step 2a:** the helper at `availability/tests/test_mapping_insert_race.py:376-390` stops at the first movie
  statement, which will now be the lock. It must stop at the first movie `INSERT` or `UPDATE`. The three tests at
  395-410 then expect `SELECT movie` first.
- **Step 3:** the last two of those tests expect one more `SELECT mapping`, before `UPDATE mapping`.

The other tests in that file, and `tracker/tests/test_reconciliation_parity.py`, must pass unchanged.

## 8. Decisions made by the owner

1. **Provider deletion** is refused only while something is actually being saved. It checks only the writer barrier.
2. **Provider contents** can no longer be deleted in Django admin, one by one or in bulk.

No decision is open. Leaving out step 4 is a recommendation, and it can be built later without changing steps 1 to 3.
