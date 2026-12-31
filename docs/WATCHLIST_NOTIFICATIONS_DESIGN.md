# When a watchlist title becomes watchable (#147)

## 1. What deserves a notification?

Send one entry when a title the owner still wants goes from **confirmed out** to
**verified in** across all the owner's reachable services and countries combined.
Say “We found this included on … at …”. We know when we saw it, not its release date.
The rules below are proposed for `5d7aaa1`. All backend paths are relative to `backend/`.

Use `(user_id, content_type, tmdb_id)`. Collapse duplicate watchlist sources, exclude
quarantined titles and check membership again when saving (`tracker/views.py:1464–1476`,
`tracker/models.py:782–791`). A movie and series can share a number. Only consider
whole-title observations with no season or episode. A new season alone stays silent;
series and season offers are separate (`availability/sources/streaming_availability.py:63–78`).

**Verified in.** At one time `now`, use `get_title_offer_evidence`, `build_user_access`
and `evaluate_watchability` as in `tracker/services/filtering.py:304–318,354–376`.
Use the owner's saved settings, without page filters. Require an accessible current
offer and the matching `watchable_here` or `watchable_vpn` verdict. Respect package,
language and territorial rules. Included subscriptions, owned add-ons, free and ad-supported
offers can qualify. Rent, buy and unknown access never qualify. Prefer local to VPN;
accept VPN alone only when enabled and reachable under the candidate-country rule.
Label it “VPN required” (`tracker/services/access.py:816–835,865–869`,
`tracker/models.py:751–761`, `frontend/app/watchlist/page.tsx:619–631`).

Match the winning offer's lineage back to a single observation from **this** clean refresh
by identity, source, variant where present and successful run ID. Require `available_now`,
`VERIFIED`, no mapping doubt, and a fresh `last_seen` within the source's declared window.
Skip ambiguous matches. Never borrow another source's timestamp or infer success from
`currently_available`. See `availability/domain/reconciliation.py:90–116,132–149`,
`availability/freshness.py:3–15,162`, `tracker/services/availability_reads.py:131–155,218–225`.
Even a successful targeted aggregator check can be only `SOURCE_REPORTED`
(`availability/services/reconciliation.py:338–354`). It cannot trigger an entry.

**Confirmed out** means every previously usable route we tracked has positively ended.
It makes no claim about services we have never observed. Remember the identities of
all accessible offers, including alternatives. Require a nonempty set. For each, require
either a recorded, unambiguous end time now passed on a previously verified offer
(all renditions ended), or its stored deactivation by a fresh successful authoritative
full run covering that source, provider and country. Check the original rows, including
inactive ones; deactivation sets `sync_run` but preserves the old `last_seen`
(`availability/persistence/repositories.py:484–505,532–542`). Use run completion for
the latter's freshness. Missing rows, disputed mappings and uncertain windows cannot
prove departure. Never infer it from a zero count, a failed request, a missing page,
a purchase-only result or a change of subscription. An empty title response can even
mean no match (`availability/sources/watchmode.py:283–298`).

Require no accessible offer and no unresolved potentially accessible positive anywhere
in scope, including stale, reported or unknown evidence. Check raw observations too:
the badge adapter skips inactive offers (`tracker/services/availability_reads.py:135–145`).
When uncertain, wait. A stale offer becoming fresh again stays in the same period.
A second service or a local option after VPN adds a route, never a second entry.
Once out is recorded, a later clean observation can start another period, even for
the same provider. A departure and return between checks can be missed.

**First discovery.** A first subscription match would be useful after a manual add.
But it could have been there for years, and an import could fill the inbox. Under
#147's confirmed-change rule, record the first positive silently, even after repeated
unknown results. The watchlist badge already shows the find. This also means a title
with no previous positive and only empty searches may never alert. Prefer that cost
to treating incomplete coverage as proof of absence.

## 2. Remember the transition and publish it safely

Comparing before and after inside the offer transaction would roll back neatly, but
the “before” picture may already be stale. Worse, title publication holds a Movie lock
through the writes, while catalogue discovery, mapping and explicit withdrawals can
commit before the offer transaction. Runs start separately; offers, prices, success
and authoritative deactivation commit together. The catalogue checkpoint follows and
can fail independently (`availability/services/refresh.py:462–482,841–885,897–914,977–997,1019–1049,1075–1082`).
Taking Movie locks from a catalogue offer writer would reverse the order in
`docs/MAPPING_LOCK_ORDER_DESIGN.md:8–16`.

A stored “last told” flag per title and country survives restarts but would make a
second country look new. It also loses the distinction between never checked, silently
seen and genuinely gone. A separate check after commit sees published data and avoids
those locks, but alone cannot remember yesterday or prevent duplicate alerts.

**Recommendation:** run that separate check with one small, durable record per title.
Use one additive migration with two empty tables, no backfill or new job:

* `WatchlistAvailabilityState` is unique on `(user_id, content_type, tmdb_id)`.
  Store the membership ID and identity revision, a fingerprint of access settings,
  phase (`unknown`, `in`, `out`), the route identities and verified end times in JSON,
  `out_at` and a monotonically increasing `period` starting at zero. Keep the counter
  across resets. Never store whole source payloads.
* `WatchlistNotification` is unique on `(user_id, content_type, tmdb_id, period)`.
  Give it a primary key, title and optional poster path, provider slug and name,
  country, access type, VPN flag, offer identity, source, run ID, `observed_at`,
  `created_at`, nullable `read_at` and `dismissed_at`. Snapshot these values so
  removing a watchlist row or changing a mapping cannot rewrite or cascade away history.
  Index `(user_id, dismissed_at, read_at)`. Both owner columns follow the integer
  convention in `tracker/models.py:747–748,782–786`. Use the membership owner for
  generation and `viewer_id(request)` for reads and actions (`tracker/views.py:1466`).

**What starts a check.** Pass immutable evidence through the existing call, without
changing snapshot semantics. A successful `SyncRun` alone cannot certify completeness
(`availability/models.py:295–320`, `availability/sources/justwatch.py:408–420`).
Add an in-memory `notification_read_complete` flag, false by default. For the existing
single-response Streaming Availability lookup, set it only for a fully parsed title
response with valid structure and no malformed or dropped data, including seasons.
Intentional rent/buy filtering is fine. Check before the parser discards invalid entries
(`tracker/services/streaming_api.py:288–318,321–339,374–391`). This proves the read
finished, never that the provider lists every service. Silent upstream omissions remain
unverified. Do not promote other targeted sources by guessing from HTTP success.

For catalogues require the existing `may_deactivate` gate (authoritative, complete,
non-incremental, capable source; `availability/services/refresh.py:921–929`). This
deliberately excludes page-based collectors even for additions. For either path reject
skips, unresolved rows, errors, incomplete reads and unsuccessful runs. Carry the flag,
fetch start time and successful run IDs on `RefreshResult` (`availability/services/refresh.py:153–166,1090–1106`).
No eligible input means no transition. A source that cannot prove completeness may
contribute to the badge or block a departure, but cannot announce a return.

* For titles, register `transaction.on_commit` after successful owned settlement in
  `record_title_completion`, including its no-cache branch. Publication alone precedes
  settlement (`availability/services/refresh.py:269–285`, `tracker/services/title_availability_cache.py:382–401`).
  Pass the typed title, revision and proof. Include clean empty reads for checking
  previously recorded expiry only. Do not hook recovery writes or failed attempts.
* For catalogues register after `_persist_catalogue` returns, before cursor handling.
  Intersect the owner's current watchlist in SQL with offer rows referencing the
  successful run IDs, matching type and ID, including deactivations. Restrict to whole
  titles, deduplicate and iterate in chunks. No per-catalogue-title callbacks, no scan
  of inbox history. Thousands of unrelated additions produce zero candidates and writes.

**One transaction per candidate.** Run outside the refresh locks. Take Movie first
using `locked_watchlist_memberships` (`tracker/services/membership.py:19–23`), then
lock the owner's matching membership rows in primary-key order. Reject a missing,
quarantined, relinked or newly added title (membership or revision newer than fetch
start). Lock or create the state under that Movie lock. Read availability without
locking or modifying provider content, candidates, mappings or offers. No callback
holds two Movie locks. Keep provider deletion's existing barrier policy intact
(`docs/MAPPING_LOCK_ORDER_DESIGN.md:10–16`, `availability/services/refresh.py:841–850`).

1. Recompute from the database after locking. Use `build_preference` and fingerprint
   the effective countries, VPN, language rules, subscription modes and package choices
   (`tracker/services/preferences.py:96–115`, `tracker/services/access.py:298–330`).
   Recheck those inputs and offer identities, windows and run IDs before writing.
   Skip inconsistent reads. A later commit can still change today's verdict.
2. Installation and first startup do nothing, even on a populated database. There is
   no replay. On the first eligible check per title, or after membership, revision or
   settings change, silently baseline as `in` with verified routes, `out` with proven
   departures, otherwise `unknown`. To seed `out`, require a stored successful full
   deactivation of a previously seen route that would qualify under today's settings.
   Re-evaluate the historical provider, territory, access and language fields for that
   test only. Apply all section 1 exclusions, set `out_at` to the check time and
   retain the departure proof. If those fields cannot establish eligibility, stay
   `unknown`. A first clean check that itself deactivates the last route can seed
   `out` this way. An empty result with no such history cannot.
   This first check writes only private state. Never create an inbox row from it.
3. While `in`, merge verified routes and retain earlier ones until their ends are
   proven. Only confirmed loss of the last route sets `out` and `out_at = now`.
   Uncertainty leaves the phase unchanged. From `unknown`, enter `in` silently.
4. From `out`, require a clean winner whose fetch started and observation occurred
   after `out_at`. Require that the new offer was absent at departure or had a proven
   end then. If the current winner comes from another run, silently baseline again.
   Otherwise increment `period`, insert the snapshot and set `in` together. An older
   callback cannot claim a newer run. Reading or dismissing never changes this state.

For example, the first check sees an included movie and stores its verified end time.
A clean check after that date sees the closed window and no other route. It records
`out`. Tomorrow's clean response includes the movie again, so the inbox gets one
entry. If tomorrow's check is the first since expiry and overwrites that end time,
skip the alert. Without an intervening confirmed loss we cannot rule out an extension.

Two checks racing for the same title serialize on Movie. The second sees `in`;
the unique key also guards the insert. A rollback saves neither change. Log callback
errors and continue without failing publication or cursor advancement. A crash after
publication can lose the check. The next eligible refresh recomputes from stored facts;
a short change may be lost. There is no durable delivery promise or new schedule.

## 3. Inbox, delivery plan and owner decisions

Put an “Updates (3)” button beside the watchlist heading. Open a small list there.
Follow the existing `/api/watchlist/` route family (`tracker/urls.py:45–48`,
`frontend/app/watchlist/page.tsx:329`). Refresh the count on page load, opening
the list and after actions. Opening does not mark anything read. No polling.

* `GET /api/watchlist/notifications/?before=<id>` returns `unread_count`, `results`
  and `next_before`. Return 20 undismissed entries in descending ID order. Count all
  undismissed unread entries, independent of page. Return snapshot fields, ID, read
  status, typed link and `current_status`. Omit internal owner and evidence keys.
* `PATCH /api/watchlist/notifications/<id>/` accepts exactly one of `{"read":true}`,
  `{"read":false}` or `{"dismiss":true}`. Set timestamps only on change. Dismissal
  hides the row permanently; retries succeed. Return the new count and item state.
  Reject invalid payloads with 400 and missing or other-owner IDs with 404. Scope
  every query by the server's viewer. Never accept an owner from the browser.

Show the poster if known, title, provider, country, access, VPN requirement and local
observation time. Link to `/movie/<tmdb_id>` or `/tv/<tmdb_id>` as in
`frontend/app/watchlist/page.tsx:644–648`. Offer “Mark read”, “Mark unread” and
“Dismiss”. Keep the entry on action failure and offer retry. Batch current evidence
for this page only. Show “Still available”, “Available elsewhere now”, “No longer
available to you” for confirmed loss, or “Last seen then; needs recheck” for uncertain
or missing evidence. Always retain the original dated wording. Reads never refresh
providers (`tracker/services/availability_reads.py:1–12`) or change viewing history.

**Build in three pull requests.** All names below for new functions and tests are
proposals. Use stored fixtures and fake responses only.

1. **Storage and decision, disconnected.** Add both models to `tracker/models.py`
   and `tracker/migrations/0074_watchlist_notifications.py` after
   `tracker/migrations/0073_display_title_preference.py:4–6`. Add `classify_routes`,
   `confirmed_out`, `current_status` and `check_title` in
   `tracker/services/watchlist_notifications.py`. Use the existing badge services
   and `AvailabilityReconciliationService.reconcile_content`
   (`availability/services/reconciliation.py:142`) for provenance. In
   `tracker/tests/test_watchlist_notifications.py` cover
   `test_existing_database_and_first_find_are_silent`, `test_confirmed_out_then_in`,
   `test_stale_failed_and_reported_cannot_rearm`, `test_second_route_then_last_exit_and_return`,
   `test_rent_buy_and_unowned_addon_excluded`, `test_vpn_and_language_match_badge`,
   `test_movie_series_collision_and_new_season`, `test_settings_relink_and_readd_reset`,
   `test_insert_failure_rolls_back_period` and `test_two_simultaneous_checks_insert_once`.
   Use `TransactionTestCase`, separate thread connections closed in `finally`, a
   barrier before locking, bounded waits and joins, and propagate thread errors.
2. **Read and manage the empty inbox.** Add `notifications` and `notification_detail`
   to `tracker/views.py`, routes to `tracker/urls.py`, and `WatchlistUpdates` to
   `frontend/app/watchlist/page.tsx`. In `tracker/tests/test_notification_api.py` add
   `test_count_excludes_dismissed_across_pages`, `test_owner_isolation_and_idempotent_patch`,
   `test_history_survives_removal_and_loss` and `test_reads_never_fetch`. In
   `frontend/__tests__/watchlist-updates.test.tsx` add `renders typed links and VPN`,
   `updates count after read unread and dismiss` and `keeps entry on failed action`.
3. **Enable generation.** In `tracker/services/streaming_api.py` add the clean-read
   flag to `StreamingResult` and validate in `StreamingAvailabilityClient.get_availability`.
   Pass it through `StreamingAvailabilitySource.fetch` in
   `availability/sources/streaming_availability.py` and `SourceFetchResult` in
   `availability/sources/base.py`. In `availability/services/refresh.py` extend
   `RefreshResult`, capture start in `_fetch_title` and `refresh_catalogue`, carry
   proof through `_persist_locked` and register the catalogue callback as above.
   Register the title callback in `tracker/services/title_availability_cache.py`'s
   `record_title_completion`. Add `after_title_commit` and `after_catalogue_commit`
   to `tracker/services/watchlist_notifications.py`. In
   `tracker/tests/test_notification_refresh.py` add `test_partial_parse_is_silent`,
   `test_title_waits_for_owned_completion`, `test_rollback_and_failed_runs_are_silent`,
   `test_partial_catalogue_cannot_create_or_rearm`, `test_catalogue_replay_after_cursor_failure`,
   `test_thousands_off_list_create_no_state_or_entries`, `test_removed_before_callback`
   and `test_callback_error_does_not_fail_refresh`.

**Decisions for the owner.** Should a first discovery after a manual add count?
Recommend keeping it silent until there is demand for a separate “first found” message.
Should VPN-only finds interrupt you? Recommend yes when VPN is enabled, with the
country visible. Should free services with ads count? Recommend matching the badge.
Finally, is sparse coverage acceptable? Recommend starting with the strict checks
above. Actual alert volume is unverified. If too few providers can prove a clean read,
review their evidence individually before expanding coverage.
