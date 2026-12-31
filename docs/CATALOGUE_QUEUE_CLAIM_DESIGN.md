# Catalogue refresh queue: single claim and crash recovery

Issue #290, part 2. Proposed changes against `cf33c96`, revised after R11 (`SWARM_REVIEW.md:9–79`).
**Version 1 addresses P1–P6. P7 card reconciliation is deferred.** See §7 for decisions.

Short paths: `models.py` and `views.py` are in `backend/tracker/`; `refresh_worker.py` and
`cleanup_availability_history.py` in its `management/commands/`; other bare `.py` names in its `services/`.
"Queue tests" is `backend/tracker/tests/test_catalogue_queue_concurrency.py`.

## 1. Problem

One "marker" row holds a list of sources to refresh. The worker reads the list under a lock, releases the
lock, then fetches (`bulk_refresh.py:1579-1610`). The marker stays `pending` throughout, because its only
statuses are pending, done and failed (`models.py:1175-1178`). Nothing records who is running it or which
sources are finished. Part 1 stopped sources being lost; these cases still go wrong:

- **P1. Two workers, false "done".** The marker holds `a` and `b`. Worker 1 finishes `a` and starts `b`.
  Worker 2 takes the same marker, fetches `a` again, finds `b` locked, and settles the marker as done. If
  worker 1's `b` then fails, its settle changes nothing (`bulk_refresh.py:1519-1525`), so the marker says
  done for a failed source. Only the `RefreshRun` row keeps the error.
- **P2. Repeat request absorbed.** The worker has finished `a` and is on `b`. A new request for `a` joins
  the same marker and never causes a new run (known limit, queue tests:408-421).
- **P3. Links do not name a source.** A link holds only marker and refresh (`models.py:1603-1608`). A
  refresh already in the snapshot that also asks for a late source is not linked to the new marker
  (`bulk_refresh.py:1569-1571`). Conversely, someone who asked late only for `a` can be credited with `b`
  (`bulk_refresh.py:1539-1540`).
- **P4. "Locked" counts as done.** If cron is refreshing `a`, the worker gets status `locked`
  (`bulk_refresh.py:1225-1232`). The marker checks only `errors`, which counts failed sources
  (`bulk_refresh.py:1487`, `1606`), so it settles as done even if the cron run later fails. This is
  deliberate today (`bulk_refresh.py:1558-1560`); this design changes it.
- **P5. A crash repeats everything.** A worker that dies on its last source starts again from the first
  (queue tests:460-486). ABC iview alone takes about 30 minutes (`refresh_worker.py:28-30`).
- **P6. A server error after work was queued.** Enqueueing gives up after five lost races
  (`refresh_requests.py:755`, `782-785`), and all three callers let that become a 500 (`views.py:948`,
  `2151`, `2636`). In the two watchlist views the titles are already queued by then (`views.py:2125`,
  `2609`), so the user sees a failure although most of the work will run.
- **P7. The card can stay on "refreshing" after a crash.** A dead worker leaves its `RefreshRun`
  unfinished, and the card treats the newest unfinished run as running (`provider_status.py:157-158`,
  `182-184`).

The per-source advisory lock does stop two workers fetching the *same source at the same moment*
(`bulk_refresh.py:862-878`). It does not stop them repeating work one after the other, and it records nothing.

## 2. Why one row per source

- **A. RUNNING state on the marker.** Add `running`, a claim token and an expiry to the marker. New requests
  go to a separate pending marker.
- **B. One work row per source.** Each row holds one source, its state, its claim and its requesters.
- **C. Copy the title attempt pattern.** Keep the marker and add an attempt table like `TitleRefreshAttempt`:
  a token as key, an expiry, and one active attempt per scope (`models.py:1154-1172`).

| | A. Marker state | B. Row per source | C. Attempt table |
|---|---|---|---|
| P1 two workers | Fixed | Fixed | Double run fixed; marker can still settle early |
| P2 repeat request | Fixed, but can repeat a source that is still running | Fixed | Not fixed; list is still shared |
| P3 link has no source | Not fixed | Fixed | Not fixed |
| P4 locked = done | Needs extra per-source results | Fixed; row stays pending | Needs extra per-source results |
| P5 crash | Repeats the whole marker | Repeats one source | Repeats all, unless finished attempts are also consulted |
| P6 server error | Retry loop stays | Retry loop goes away | Retry loop stays |
| Migration | New columns and constraints on a live table | Two new tables, paused handoff | One new table |
| Code | Smallest at first; needs a merge rule when an expired marker returns to a full pending slot | Largest change; replaces the snapshot and late-source logic | Medium; two records must agree |

The title pattern also uses a fixed one-hour expiry (`title_availability_cache.py:357`), and no renewal was
found in that file. That suits one bounded lookup, not a full catalogue.

**Decision: B.** The unit that runs, fails, gets locked and gets requested is a source.
A and C still need per-source results for P3–P5. B lets each source settle independently.
Old and new workers must never run together (§4).

## 3. Version 1: one work item per catalogue source

### 3.1 Models and constraints

```python
class CatalogueSourceWork(Model):
    source = CharField(max_length=50)
    status = CharField(max_length=12)  # pending, running, done, failed
    requested_at = DateTimeField(default=timezone.now)
    started_at = DateTimeField(null=True)
    completed_at = DateTimeField(null=True)
    attempts = PositiveSmallIntegerField(default=0)
    claim_token = UUIDField(null=True)
    lease_expires_at = DateTimeField(null=True)
    last_error = TextField(blank=True, default="")
    # UniqueConstraint(source) WHERE status IN ('pending','running'):
    #   uniq_catalogue_work_active_source
    # CheckConstraint: (running AND token AND lease both present)
    #   OR (not running AND token AND lease both null):
    #   catalogue_work_claim_matches_status
    # Check attempts >= 0; done/failed require completion;
    # pending/running require completion NULL.

class CatalogueWorkRequester(Model):
    work = FK(CatalogueSourceWork, CASCADE)
    availability_refresh = FK(AvailabilityRefresh, CASCADE)
    # UniqueConstraint(work, availability_refresh)
```

Work is shared per source. Requester links record intent across crashes; they cannot prove
an attempt succeeded. Keep terminal rows and legacy markers/links. Reserve `moved` for the
paused handoff (§4). The runner carries its audit ID to settlement (§3.4).

### 3.2 States

| From | To | Actor / reason |
|---|---|---|
| none | PENDING | Producer inserts |
| PENDING or RUNNING | unchanged | Producer joins, preserving order/claim |
| PENDING | RUNNING | Worker holds source guard, commits new token, DB-time lease, attempts+1 |
| RUNNING | RUNNING | Matching-token heartbeat renews |
| RUNNING | DONE | Matching-token owner, explicit successful matching source result |
| RUNNING | FAILED | Matching-token owner, ordinary failure or malformed/disabled result |
| RUNNING | PENDING | Matching-token owner, explicit `locked`; refund one attempt, clear token, lease, start and completion; preserve request time and links |
| expired RUNNING | RUNNING | Free guard, safe retry, attempts below three; increment attempts, replace token, start and lease |
| expired RUNNING | FAILED | Free guard, exhausted claims or no safe recovery proof; explicit uncertainty |
| terminal | none | New request creates fresh work, never resurrects terminal row |

DONE/FAILED clear token and lease, set completion. DONE has no error; FAILED has a reason.
Handoff retirement is a privileged paused transition (§4), not worker behavior. No ordinary
failure retry. For crash recovery, `safe_recovery` requires a source whose entire operation
can safely repeat after partial writes. Treat unknown or potentially billable replay as unsafe:
fail with reconciliation required. Keep metered paths off. A committed claim counts even if
the worker dies before fetch; only an explicit no-fetch `locked` returns that attempt.

### 3.3 Lock order and physical session

Reject worker entry inside `atomic` or with autocommit off. Use one guard object per candidate.
It pins the physical PostgreSQL session, tries the advisory lock without waiting and spans
claim commit, fetch, settlement and every exit (including `continue`, exceptions and interrupts).
Pass the held guard through `_refresh_one_source` and JustWatch so neither takes a nested lock.
Standalone cron/operator calls still acquire their own guard. Current lock sites:
`bulk_refresh.py:862–885,1225–1244,1417–1420` and `justwatch_sync.py:374–397`.

A busy lock is a clean miss. On every successful take check the matching unlock boolean;
rollback alone cannot release a session lock. On ambiguous acquisition, false/throwing unlock
or session replacement, preserve the original error, flag the guard unusable and close/discard
the affected connections outside atomic immediately, even on failed entry. Never send unlock
to a replacement session. Abort this tick; leave unsettled claims for recovery. Check session
identity and ownership before each fetch/partition and settlement. In-flight writes may escape.

Worker: guard then one work row; release row locks before network I/O. Producer: no guard;
upsert one sorted distinct union of sources per enclosing transaction, then link in stable
(source, requester ID) order. Only paused handoff takes the legacy marker lock first.

### 3.4 Enqueue, claim, execute, settle (pseudocode)

```python
def enqueue(sources, refresh=None):
    with atomic():
        rows = [upsert_return_id_status(source) for source in sorted(set(sources))]
        for row in rows:  # after all sorted work locks
            if refresh:
                link_idempotently(row.id, refresh)
    return [source_id_state(row) for row in rows]  # pending or running only
```

Use parameter-bound PG16 INSERT with actual migration table name and all required raw columns
(including attempts=0, last_error=''; Python defaults aren't SQL defaults). Conflict target:
`ON CONFLICT (source) WHERE status IN ('pending','running') DO UPDATE SET source=EXCLUDED.source RETURNING id,status`.
Validate generated partial index, literal predicate and real SQL on PG16. Never classify an
insert by equal timestamps. No five-attempt enqueue loop (P6). True DB failure rolls back every
row/link in this operation; the three callers must describe any separate title admission
truthfully, not imply cross-lane atomicity when absent (views.py:948,2151,2636; titles already
queued at 2125,2609).

```python
def tick():
    summary = []
    for candidate in pending_or_expired_in_order():  # requested_at, source; once/source/tick
        with lexical_source_guard(candidate.source) as guard:
            if not guard.acquired:
                continue  # outer lock miss changes nothing
            with atomic():
                work = lock_by_id_then_recheck_source_state_and_db_time(candidate)
                if not work:
                    continue
                if expired(work) and (work.attempts >= 3 or not safe_recovery(work)):
                    finish_failed(work, accurate_uncertainty_reason())
                    on_commit(lambda: report_failure(summary, work))
                    continue
                token = claim(work, db_now(), lease_minutes=5)
                requesters = snapshot_requester_objects(work)
            # If claim commit reply lost, guarded reread by id/token; unknown -> no fetch.
            with bounded_heartbeat(work.id, token) as heartbeat:
                result = run_and_normalize(work, guard, token, requesters, heartbeat)
            # §3.6: discard on loss; only a known outcome can proceed to settle.
            settle_and_report(work.id, token, result, guard, summary)
    return summary
```

The lexical guard encloses every exit; the sketch assumes commit errors and interrupts unwind
it. A routine per-source failure on a usable session must not stop later sources; invalidate
bad sessions before reuse. Do not report an exhausted/recovered outcome as committed until commit
confirmed. The existing worker prints truthy summaries (refresh_worker.py:205–209).

Pass the claim's requester objects to `process_catalogue_refresh` (`refresh_attribution.py:39–70`).
For queued calls defer all `RefreshRun` requester links until settlement (current eager links:
`bulk_refresh.py:1235–1241,1299–1312`). Capture the exact audit ID on creation and preserve it
through exceptions, even with no initial requester. Only `SyncRun` partition links use the
start snapshot in v1 (`justwatch_sync.py:544`). Never infer the audit from the latest run.

Require exactly one result matching the source. Explicit `succeeded` alone means DONE.
Explicit no-fetch `locked` means PENDING refund; malformed/empty/multiple/wrong-source/disabled,
ordinary runner exception or failure means FAILED with reason. Inner JustWatch contention
currently becomes empty success before audit save (justwatch_sync.py:374–387;
bulk_refresh.py:1155–1159,1378–1391); propagate contention before successful audit, close any open
audit with non-success reason. Never refund if fetch/write was attempted or uncertain.
Preserve current explicit-slug policy (bulk_refresh.py:937–954); no new bypass.

```python
def settle_and_report(id, token, result, guard, summary):
    with atomic():
        guard.require_original_session()
        row = running(id, token).select_for_update().first()
        if not row:
            return record_lost_ownership(summary)  # no links or status write
        if result.audit_id:
            link_idempotently_to_all(result.audit_id, reread_requesters(row))
        if result.explicit_no_fetch_locked:
            refund_once_and_reset_pending(row)
        elif result.explicit_matching_succeeded:
            finish_done(row)
        else:
            finish_failed(row, result.reason)
    report_confirmed_commit(summary, row)
```

Link failure rolls back the entire transition, including a refund. Token matches permit a known
settlement even if expired but not taken over; uncertain physical session requires recheck,
no new fetch. Unknown commit reply: reread exact row/token/outcome before any further mutation;
never unconditional retry or claim success. Interrupt unwinds without success. Summary separates
confirmed settled/refunded/exhausted results from lost ownership or unknown commit.

### 3.5 Crash and recovery table

| Boundary | Durable outcome |
|---|---|
| Before claim | Pending join; one source run |
| While running | Join same run, even if fetch began before click |
| Enqueue vs settle | Row lock orders: request first included, settle first creates pending |
| After source completes while others run | New row; not swallowed |
| Enqueue commit lost response | No rows/links before commit; retry joins only while original row remains active, otherwise creates new work. No request-level exactly-once; never automatically retry ambiguous real spend. |
| Scan or try-lock | Busy cron/peer or stale candidate: skip unchanged. Recheck exact ID and eligibility after locking. |
| Death during claim | Before commit prior state; after commit claim counts, even before fetch. |
| Renewal vs recovery | Held guard blocks takeover. With free guard, renewal first extends lease; recovery first on expiry rotates token or fails third claim. Old renew/settle writes nothing. |
| Crash after collector write or audit save before settle | Only this source may repeat (§3.2); earlier completed sources stay terminal. Audit alone cannot settle work. |
| Error or contention | Ordinary failure is terminal on commit. Only committed `locked` refund restores pending; next tick can retry. |
| Settlement commit before unlock | Terminal cannot be reclaimed; new pending waits for guard |
| Lost commit reply | Guarded reread or explicit unknown, not success or blind retry |
| Handoff interrupted | Stay paused; verify which queue owns the requests before restarting (§4). |

Eligibility is after last renewal plus lease AND session lock release AND next worker scan;
there is no guaranteed wall-clock recovery. Exhaustion message: "claim limit reached without
confirmed settlement"; unresolved attempt: "unconfirmed attempt; reconciliation required".
A healthy lease does not exclude cron if the main lock session dropped. Existing writes already
in flight may overlap a successor; no exactly-once claim.

### 3.6 Heartbeat

1. After claim commit start one thread with immutable ID/token and stop, ready and failure
   events. Wait at most 10 seconds for readiness before fetch. Open a separate Django connection
   inside the thread; bound connect, lock and statement waits and close it in `finally`.
2. Loop on `stop.wait(30)`. Renew to database time plus five minutes only for that RUNNING
   ID/token. Publish last successful renewal. Zero updates signals lost ownership; exceptions
   or unexpected thread exit signal uncertainty. Signal the owner immediately and exit.
3. Check signals before every new fetch/partition and after shutdown. On loss discard results;
   on uncertainty stop new calls. Only settle an already known result after rechecking the
   original session and token. Otherwise leave the claim to expire.
4. On every exit, including startup failure, set stop, start no further renewal and join any
   started thread for at most 10 seconds before settling. If still alive, skip settlement,
   alert and terminate the worker process after guard cleanup; never reuse it with a live thread.
5. Monitor RUNNING age externally (proposed threshold: 120 minutes). For a stuck owner, stop
   the worker, verify both sessions are gone, then restart scanning under §3.5. A heartbeat
   alone cannot detect a hung fetch.

### 3.7 Version 1 API and cards

Provider POST keeps HTTP 202 and its booleans. Replace `marker_id` with `work_id` (the
`CatalogueSourceWork` PK) and `status` (`pending` or `running`); update consumers together.
Keep watchlist `refresh_id` and title response semantics (`views.py:948–958,2150–2160,2634–2643`).
Stage D must check active work (`backend/availability/services/issue97_stage_d_runner.py:97`).

Replace the pending-marker lookup (`provider_status.py:141–149`) with active work. Read queue
and audit state in one snapshot. Show latest queue failure even before audit creation and
retain last success separately. Only DONE advances queue success. A later confirmed success
clears the displayed error; preserve history. Keep independent cron activity visible. Global
collector health cannot establish requester success (`availability_report.py:1311–1419`).
**P7 remains open:** an abandoned audit may still show refreshing. Never suppress it by guessing
ownership from timestamps. Full audit provenance and reconciliation belong to a later version.

## 4. Version 1 rollout: paused cutover only

Rehearse backup/restore, generated DDL, old-image `migrate --check` and FK behavior first.
Pause all producers, drain in-flight requests and stop all consumers including cron, operators
and one-offs. Verify exits and session closure; abort if uncertain. Only then apply the two
tables and legacy `moved` status. Keep both versions stopped throughout the transfer.

One transaction locks legacy pending marker, upserts sorted distinct slugs, adds requester
cross-product (approximate because old links lack source), retains original links; verify every
source/requester membership/count before marking moved. Rollback before commit leaves old state.
Switch readers/writers together, verify no pending marker; synthetic card lifecycle before resume.
If an old writer was blocked on the marker, recheck after it exits and stay paused if it wrote
new work. Resolve every remaining marker before resume. No mixed workers or per-tick bridge.

Rollback: pause producers, preferably drain safe work to zero active rows, stop/verify owners;
otherwise one transaction merges ALL active slugs/requester unions into locked legacy marker,
retaining existing links, marks transferred work FAILED with reason `handed back to legacy`,
completion set and ownership cleared. Verify membership and zero active rows before commit.
Keep handoff records out of operational failure reports. Preserve exact links/audits and uncertainty;
if uncertain work cannot be transferred without replay/spend risk, stop for owner review (never
silently make runnable). Keep tables, no reverse/drop. Rehearse old-image checks and round trip
without replay; never rely on stale source selection or overwrite newer writes via restore.

## 5. Version 1 acceptance tests (proposed, unverified)

Use disposable PG16, `TransactionTestCase`, fake transport and real threads that open and close
their own connections. Bound every event, barrier and join; never order with sleeps. Reuse
queue tests:34–92 and extend `tests/test_catalogue_source_preamble.py:403–452,512–573`.

| Case | Required assertions |
|---|---|
| P1 | Race two workers on one scan. Only one claims and fetches; peer cannot settle its work. A second source can fail independently. |
| P2 | Race enqueue and settle in both orders. Join the live attempt or create fresh work after settlement even while another source runs. |
| P3 | Verify exact source membership. Add first requester after audit opens; failed run links that audit once. Link failure rolls back links and settlement. |
| P4 | Busy outer lock costs nothing. Force inner JustWatch contention after audit opens: no successful audit, refund exactly once, retry next tick. |
| Results | Empty, multiple, malformed, wrong-source and disabled results fail. Preamble exception after prior success fails visibly; later sources still run. |
| P5 | Crash before/after claim commit, after committed collector write before settle, then after settle before unlock. Check §3.5, including retries of only the interrupted source. |
| P6 | Freeze time for insert, pending join and running join. Reverse overlapping multi-source input while claim and settle race. Fail final link: no partial enqueue. |
| SQL | Inspect generated partial index, execute actual upsert and reject duplicate active rows and half-cleared claims. Check both API responses in §3.7. |
| Guard | Reject ambient atomic. Assert one take/release through nested calls. Keep a peer probing across false/throwing unlock, failed claim commit, interrupt and failed settle: immediate reacquisition before tick cleanup. |
| Session | Replace connection mid-run: no replacement unlock, new fetch or stale success. Lose commit reply: reread or report unknown. |
| Heartbeat | Block renewal; separately kill heartbeat alone, then lose main session. Check failure signal, bounded shutdown, no orphan connection, takeover and rejection of stale links and success summaries. |
| Exhaustion | Race renewal with expired third claim in both lock orders. Renewal wins or work fails once; no fourth claim. |
| Cards | Race reads with settlement. Keep previous success separate from pre-audit failure; show later live cron and clear current error on later success. |
| Move | Block old enqueue behind move, test rollback and commit, and refuse resume with pending legacy work or mixed workers. |
| Round trip | Roll back then forward with an explicitly requested fresh source and existing legacy links. Verify all memberships, no dropped links or replay. |


## 6. Later work

- P7: identify queue-originated audits across all attempts before suppressing abandoned runs.
  Add a history index only if needed. Leave independent cron audits visible (§3.7).
- Membership, entitlement changes and metering stay outside this queue change. Keep existing
  explicit-source rules (§3.4) and metered paths off (§3.2).
- Consider retiring legacy tables only after the rollback window closes (§4).

## 7. Decided

- Both new tables are approved.
- Refresh while running joins the current run for that source.
- Maximum three attempts per work item.
- Five-minute lease.

**Open for later:** how to identify abandoned audits across attempts for P7 (§6).
