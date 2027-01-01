# Watchlist notifications: design

**Status:** proposal for issue #147. Nothing here is built.
**Checked against:** the code of 1 January 2027, and the owner's own data (numbers only).

When a title on your watchlist turns up on a service you can use, the app tells you once:
"First seen on Netflix on 31 Dec". The message appears inside the app. There is no e-mail,
no push message and no new outside request.

Paths are relative to `backend/tracker/` unless they say otherwise.

## 1. What counts as a find

A find is a watchlist title whose badge says it is watchable for you, here or by VPN. The
check uses the same function as the watchlist page, `apply_composable_filters`
(`services/filtering.py:76`), with your saved settings and no page filters. So a message and
the badge can never disagree, and no rule is written twice.

That answers most questions at once:

- **Subscription, free and free with ads count.** Rent, buy and services you do not have
  do not.
- **Only confirmed offers count.** Old offers ("needs recheck") and offers that a source only
  reported do not make a title watchable, so they give no message.
- **VPN counts** only if you switched it on. The message then names the country and says that
  a VPN is needed.
- **Films and series stay apart**, because the key is the TMDb number plus the type.
- **A new season gives no message.** The check looks at whole titles.

The wording says when the app saw the title. It never says that the title is new there.

## 2. When a find gives a message

The app remembers each watchlist title in one row. At each check:

| Situation | What happens |
|---|---|
| The title has no row yet | A row is made. If the title is watchable now, that is recorded silently. |
| It has a row without a find, and is now watchable | The find is recorded, with a message if the quiet period is over. Otherwise it stays silent for good. |
| A find was already recorded | Nothing, ever again. |

**Quiet period.** A title you add by hand stays quiet for one day, because you are looking at
it at that moment. A title that came from an import stays quiet for 14 days. The owner approved
this on 1 January 2027. Without an end to that period the feature would be useless here: 190 of
the 195 titles came from one import in October.

`WatchlistItem` already holds what is needed: `added_at`, and `source` (`models.py:782`). Only
`manual` means added by hand. Every other value is treated as an import, including
`letterboxd_resolved` and `personal_import`, and any source added later. If one title has
several watchlist rows, the oldest `added_at` counts, with the source of that row.

**One message per title, ever.** The row belongs to the title, not to the watchlist entry. So
removing a title and adding it again cannot repeat a message.

**No flood.** The first check after the update makes all rows silently. If a later check finds
many titles at once, each gets its own row, but the page groups the messages by day: "12
titles first seen on 31 Dec". The badge counts the titles.

## 3. Where the check runs

The background workers already run a loop (`management/commands/refresh_worker.py:138`). After
a round that settled title requests or catalogue work, the worker runs one check for the whole
watchlist. Nothing is added to the code that saves offers.

This is possible because the check is cheap. For the owner's 195 titles it took 0.5 seconds.
Hooks inside the refresh would save little and would have to respect the order in which rows
are locked (`docs/MAPPING_LOCK_ORDER_DESIGN.md`).

- **Lost check.** If the worker stops before the check, the next round finds the same titles.
  Nothing is lost, because the check compares the stored state and not a change.
- **Two workers at once.** The title worker and the catalogue worker can check at the same
  time. Before writing, a check locks the affected rows in the order of their primary key and
  looks again whether a find was recorded. New rows are inserted with `ignore_conflicts`. So
  one find gives one message.
- **Errors.** A failing check is logged and never stops the worker or changes a refresh.
- **An offer read outside the workers**, such as the manual JustWatch command, is noticed at
  the next worker round that did some work. That delay is acceptable.
- **No locks on films or offers.** The check only reads those tables. A title can therefore
  change in between; the next check uses the new state.

## 4. What is stored

One new table, `WatchlistFind`, and one migration that creates it empty.

| Field | Meaning |
|---|---|
| `user_id`, `content_type`, `tmdb_id` | The title. Together unique. |
| `first_checked_at` | When the row was made. |
| `found_at` | When it was first seen watchable, or empty. |
| `notify` | Whether this find gives a message. |
| `title`, `poster_path` | As shown at that moment, so that the message stays readable. |
| `provider_slug`, `provider_name`, `country`, `access_type`, `needs_vpn` | Where it was found. |
| `read_at`, `dismissed_at` | Empty until you act. |

An index on `user_id`, `notify` and `dismissed_at` serves the list. The details come from
`best_offer` of the verdict (`services/watchability.py:221`). Nothing refers to the offer row
itself, because offers can be removed.

## 5. What you see

A button "Updates (3)" stands next to the watchlist heading. The number counts unread messages.
It opens a list, newest first, grouped by day. Each entry shows the poster, title, service,
country, "VPN needed" where that applies, and how the title stands now: "Watchable now" or "Not
confirmed now". You can mark it read, dismiss it, or open the title. Opening the list does not
mark anything read. "Mark all read" is one button.

| Request | Answer |
|---|---|
| `GET /api/watchlist/updates/?page=1` | `unread_count`, `count`, `has_next` and `results` (20 per page). Each result has the stored fields, `id`, `is_read` and `watchable_now`. |
| `PATCH /api/watchlist/updates/<id>/` | Body `{"read": true}`, `{"read": false}` or `{"dismissed": true}`. Returns the entry and `unread_count`. An unknown id, or one of another viewer, gives 404. |
| `POST /api/watchlist/updates/read-all/` | Returns `unread_count`, which is 0. |

Reading never contacts an outside service and never starts a refresh. `watchable_now` is
calculated for the titles on that page only, with the function of section 1. All queries are
limited to `viewer_id(request)`.

## 6. Gone and back

The owner also wants a message when a title was **confirmed gone** and then returns. That needs
proof that it was gone, and an empty or failed answer is no proof. Few sources can give such
proof, so these messages will be rare. It is left for later, as its own step:

- A title counts as gone only if every offer that made it watchable has ended: its stored end
  date has passed, or a complete read by a source that is allowed to do so switched it off.
- Old, uncertain or partly read data leaves the state as it is.
- It would add the fields `gone_at` and `returned_at` to the same table.

It should be designed in detail only after the first messages have proved useful.

## 7. Build plan

**PR 1, storage and check.** `WatchlistFind` in `models.py` with migration
`0074_watchlist_find.py`. A new `services/watchlist_finds.py` with
`check_watchlist(user_id, *, now=None)`, which returns the number of new messages, and
`check_all_watchlists()`, which runs it for each `user_id` on the watchlist. A call at the end
of a worker round in `management/commands/refresh_worker.py`, only if that round settled
requests or catalogue work. Tests in `tests/test_watchlist_finds.py`:

- `test_first_check_is_silent`
- `test_a_later_find_gives_one_message`
- `test_repeated_checks_change_nothing`
- `test_quiet_period_for_manual_and_imported_titles`
- `test_oldest_watchlist_entry_decides`
- `test_removed_and_added_again_gives_no_second_message`
- `test_old_reported_rent_and_unowned_offers_give_nothing`
- `test_vpn_find_names_the_country`
- `test_film_and_series_with_one_number_stay_apart`
- `test_quarantined_title_gives_nothing`
- `test_two_checks_at_once_give_one_message` (two real connections)
- `test_failed_check_does_not_stop_the_worker`
- `test_idle_round_does_not_check`
- `test_query_count_does_not_grow_with_titles`

**PR 2, the list.** `views_watchlist_updates.py`, routes in `urls.py`, `docs/API.md`,
`frontend/components/watchlist/WatchlistUpdates.tsx` and its place on
`frontend/app/watchlist/page.tsx`. Backend tests: `test_list_shows_only_messages`,
`test_other_viewers_are_not_found`, `test_read_dismiss_and_read_all`,
`test_message_survives_removal_from_watchlist`, `test_reading_never_fetches_or_queues`. Page
tests: `groups messages by day`, `updates the number after reading`,
`says when a title is not confirmed now`, `keeps an entry when an action fails`.

Each PR is safe alone. After PR 1 the app only remembers; messages recorded in the meantime
appear when PR 2 arrives.

## 8. A limit to know

Messages depend on fresh data. On 1 January 2027 none of the 195 titles was confirmed as
watchable, and 112 needed a recheck. Nothing refreshes them automatically. Until the owner
decides on a regular refresh, messages can only follow a refresh that was started by hand. A
regular refresh uses the daily limit of the metered source, so it is a separate decision.
