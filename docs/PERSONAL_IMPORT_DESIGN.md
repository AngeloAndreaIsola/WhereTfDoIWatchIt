# Importing your own lists and viewing history: design

**Status:** proposal for issues #157 and #159. Nothing here is built.
**Checked against:** master `5d7aaa1`.

You paste a list of titles, or choose a file you downloaded yourself. The app shows what
it understood, you correct it, and only then does it add anything. The app never signs in
to another service and never opens a private page.

This was written without web access. Statements marked **[to verify]** are collected in
section 6. File paths without a folder are in `backend/tracker/`.

## 1. What exists today

Two parsers exist. Both take bytes, return a result in memory, and look nothing up.

| | Viewing history | List of titles |
|---|---|---|
| Function | `services/viewing_activity_preview.py:148` | `services/watch_intention_preview.py:94` |
| Accepts | UTF-8 CSV with exactly the columns `Title,Date` (`:181`) | UTF-8 text, one title per line (`:123`) |
| Returns | Row number, title, date as written, and the date if it is `YYYY-MM-DD` (`:21`) | Line number, the raw line and the trimmed line (`:15`) |
| Limits | 5 MiB, 25,000 rows, 4,096 characters per field (`:14-16`) | 256 KiB, 2,000 lines, 512 characters per line (`:9-11`) |
| Refuses the whole input | Wrong header, broken quoting, bad encoding, over a limit (`:157-189`) | HTML or JSON-like start, control characters, bad encoding, over a limit (`:96-118`) |
| Refuses one line | Wrong column count, blank title or date, impossible ISO date (`:191-204`) | A line that is only a web address (`:128-130`); blank lines are skipped |

A date in another style is kept as text and reported as `date_unresolved`
(`services/viewing_activity_preview.py:209-215`). Neither parser reads a year or decides
between film and series. The history parser says it does not establish compatibility with
any real provider export (`:3-4`), and its test refuses the format name `netflix`
(`tests/test_viewing_activity_preview.py:61`).

**Neither parser is connected to anything.** A search of the repository finds only their
definitions and their own two test files.

What is connected:

- **File upload.** `POST /api/watchlist/` (`views.py:1464`) reads Letterboxd, MyAnimeList
  and backup files and imports them at once, without a preview.
- **Letterboxd and Google addresses.** `views.py:4260` and `views.py:4173`.
- **Review of unclear matches.** `frontend/app/watchlist/ambiguous/page.tsx` runs after an
  import and saves through `/api/watchlist/resolve/` (`views.py:1526`), to the watchlist
  only. Unclear items wait in the browser's session storage
  (`frontend/lib/ambiguousReview.ts:15-18`).

The shared import function, `import_rows` (`services/letterboxd.py:681`), is not suitable
here. It writes as it matches, replaces an existing rating or review when the file has one
(`:866-872`), writes the title to the log when a search fails (`:754`), and can accept a
single search result whose title is not an exact match (`:781`, `:1003-1005`).

## 2. One flow for every input

A new "Paste a list or add a file" card goes on the existing `/watchlist/import` page.

1. **Provide.** You give either a list of titles you want to watch (pasted or a text file)
   or a history of what you watched (a CSV file with dates). For a list, you also say
   whether it holds films, series or both. A list goes only to the watchlist, and a history
   only to watched.
2. **Preview.** The app lists the titles it read, how many repeats it joined together, and
   which lines it could not use and why. Nothing has been looked up yet.
3. **Look up.** You press "Find these titles". Each line becomes *Found*, *Choose one* or
   *Not found*. A title already on your watchlist or already watched says so.
4. **Correct.** You can pick another candidate, edit the title or year and search again,
   or untick a line. Lines that need a choice start unticked.
5. **Confirm.** The button states the result, for example "Add 34 titles to watchlist".
6. **Result.** You see what was added, what was already there and what failed, with an
   "Undo this import" button.

**Stored before confirmation:** no title, date, file or match. The rows live only in the
open page, so reloading loses them. The one thing saved is a daily count of TMDb requests,
which contains no titles.

**Stored after confirmation:** the entries in section 4, plus the normal title record
(name, year, poster) for titles the app did not know. The browser tab keeps a signed undo
receipt containing record numbers, not titles.

## 3. Matching a line to a title

The title is compared after ignoring capitals, accents, apostrophe style and extra spaces.
This reuses `_normalize_title` and `_exact_title_decision`
(`services/letterboxd.py:945`, `:968`). A year is read only from the end of a line, in
round brackets: `Example Film (1999)`. If every line starts with a list number such as
`1.` or `1)`, that number is removed. The original line stays visible.

| Result | When |
|---|---|
| **Found**, ticked | Exactly one result has both the same title and the given year. With no year given, exactly one result has the same title |
| **Choose one**, unticked | Several results have the same title; a film and a series share it; the year differs or is missing on TMDb; or only similar titles were found |
| **Not found**, skipped | No results; the line is only a web address; the title is blank or longer than 200 characters; or a history line has no usable date |

The existing function accepts a same-title result whose year is missing even when you gave
one (`services/letterboxd.py:998-1000`). The new code must turn that case into *Choose one*.

"Found" is strong evidence, not proof: only TMDb's first page of results is read. That is
why the poster, year and type are shown and nothing is written until you confirm.

**Films and series never mix.** TMDb numbers them separately, so the same number can mean
a film and a series (`views.py:3418`). Every candidate, request and saved choice carries
both `tmdb_id` and `content_type`. A missing type is an error, never assumed to be film.

### TMDb requests

Searching one type costs one request, and searching both costs two
(`services/tmdb.py:116-134`). Confirming a title the app does not know costs one more, for
its details. A known title costs none at that step.

| Example | Find | Confirm, at most | Total |
|---|---|---|---|
| 50 films | 50 | 50 | 100 |
| 50 titles, films and series | 100 | 50 | 150 |
| 200 different titles, both types | 400 | 200 | 600 |

These are calculations, not measurements. Repeats in a file are searched once. The size of
a real viewing history is not known here.

**Caching.** The open page keeps its answers, so correcting one line searches only that
line. There is no server cache. The existing `TmdbSearchCache`
(`backend/availability/models.py:844`) saves the search text in the database, which would
store your titles before you confirm. A second run therefore repeats its searches.

**Limit.** At most 200 different titles are looked up per press of the button, ten at a
time. The import also has its own ceiling of 2,000 TMDb requests a day, using the existing
`RateLimiter` (`services/rate_limit.py:312`) under the name `tmdb_personal_import`. These
numbers are our own caution. TMDb's real limit is **[to verify V8]**.

**When the limit is reached,** finished lines stay usable and can be imported. The others
say "Not looked up yet", and a button copies them so you can paste them another day. The
same happens if TMDb itself refuses. Nothing retries by itself.

## 4. What confirming writes

Each title is saved completely or not at all. If one fails, the others still go in.

| | List of titles | Viewing history |
|---|---|---|
| Watchlist | Added if missing, with source `personal_import` | Not touched, even if the title is on it |
| Watched | Not touched | Marked watched, with one watch event per new date |
| Watch date | None | The date in the file, never today's date as a substitute |
| Rating and review | Never written | Never written; new events have no rating |

**What is already there wins.** An existing watchlist entry keeps its source and date
added (`services/membership.py:35-41`). An existing rating, review, Letterboxd address or
watch date is never replaced. An empty watch date is filled with the latest new date.

**The same file twice changes nothing.** A date is skipped if that title already has a
watch event on that day from any source. If a file brings no new date for a title, nothing
about that title changes. So a title you later unmarked as watched stays unmarked.
Watching something twice on one day counts once.

The existing "mark as watched" endpoint must not be reused for this. It uses today when no
date is given (`views.py:3971`) and replaces the rating on an event with the same date
(`views.py:4051-4061`).

**Availability checks.** A newly added title joins the existing refresh queue. Confirming
never contacts a streaming source, but a large import does give the daily refresh more work.

### Undo

"Undo this import" removes only what that import added:

- a watchlist entry, if it is still the same record;
- a watch event, if it still has no rating or review;
- the watched mark and date, if that title's personal record has not changed since.

Anything you changed afterwards stays, and the page says how many entries were left alone.
Title records and queued checks also stay; they are not personal entries.

The undo receipt is signed by the server so it cannot be altered. It lasts seven days, but
only in the same browser tab. Closing the tab loses it, and entries must then be removed
one by one. Undo that survives closing the tab would need a new table and a migration.

## 5. Privacy

- **Size.** A list may be 256 KiB and a history file 2 MiB. The browser checks first and
  the server checks the declared request length before touching the upload, then the real
  size. The history parser allows 5 MiB, but Django writes larger uploads to a temporary
  file, by default above 2.5 MB (confirm in the Django 5.2 documentation when building).
- **No copy.** The file is read in memory and dropped when the preview is returned. Its name
  is not used. Zip files are refused.
- **Logs.** Only the error type and counts are logged, never a title, a request body or the
  text of a TMDb error. That text can contain the full address, with the title and the key.
- **Error messages** give a line number and a reason, never the title. The page shows your
  own lines beside them.
- **TMDb sees the titles** you look up, as it does for normal search. Dates are never sent.
- **Tests** use only invented titles and dates. No real export is added to the repository.

## 6. Which input comes first

**Connect the plain list first.** Its format is ours, so nothing about another company
needs checking. It covers articles, rankings and titles you note down from saved videos.
It writes only to the watchlist, where a mistake is easy to see and remove.

The dated history comes second, in our own `Title,Date` format. Files made by a provider
come last, because no real sample has been checked. A link to an article or a reel is not
opened; you copy the titles yourself.

| To verify | Claim or question |
|---|---|
| V1 | Netflix lets you download your viewing history as a file |
| V2 | That file has only a title and a date, and its date order depends on the account |
| V3 | Netflix writes series, season and episode into one title, and how it separates them |
| V4 | Whether a Netflix entry means finished or only started |
| V5 | Whether Netflix offers a file of "My List" |
| V6 | Whether Prime Video offers a file of its history or watchlist, and in what format |
| V7 | Whether an Instagram data export lists saved posts, and whether it has captions or only links |
| V8 | TMDb's current request limit and its rules for storing search results |

## 7. Build plan

Three PRs. **None needs a migration or a new dependency.** `personal_import` is 15
characters and the source field allows 20 (`models.py:785`). All endpoints are `POST`,
use `viewer_id`, and return `{"error": code}` on refusal: 400 for bad input, 413 for size.

### PR 1: a list of titles into the watchlist, with undo

**Files.** New: `services/personal_import.py`, `views_personal_import.py`,
`tests/test_personal_import.py`, `frontend/components/watchlist/PersonalImport.tsx`,
`frontend/__tests__/personal-import.test.tsx`. Changed: `urls.py`,
`frontend/components/watchlist/ImportSection.tsx`, `frontend/lib/api.ts`, `docs/API.md`.

| Endpoint under `/api/importers/personal/` | Receives | Returns |
|---|---|---|
| `preview/` | Multipart `file` and `kind=list`; pasted text is sent as a file too | `rows` (`row`, `lines`, `title`, `year`), `rejected` (`line`, `reason`), `duplicate_count` |
| `match/` | `content_type` (`movie`, `series`, `all`) and up to 10 `rows` (`row`, `title`, `year`) | `results` (`row`, `status`, `reason`, `candidates`), `limit_reached` |
| `confirm/` | `kind` and up to 10 `items` (`row`, `tmdb_id`, `content_type`) | `results` (`row`, `status`), `undo_receipt` |
| `undo/` | `undo_receipt` | `removed_count`, `kept_count` |

- Match `status` is `found`, `choose`, `not_found` or `not_looked_up`. A candidate has the
  fields of `_candidate_dict` (`services/letterboxd.py:1021`) plus `in_watchlist` and
  `is_watched`. At most five are sent.
- Confirm `status` is `added`, `already_there`, `failed` or `limit_reached`.
- The page sends groups of ten one after another and keeps one receipt per group in session
  storage. Undo sends each receipt; repeating it is harmless.
- Reserve one `RateLimiter` call before every TMDb request. Call `search` once per type.
- For a known title use `capture_publication_snapshot`; for a new one use
  `resolve_movie_for_association`, which always fetches details (`services/enrichment.py:423`).
  Then lock with `lock_publication_row` and write in one transaction. Queue the check as
  `add_to_watchlist` does (`views.py:3754`).
- Sign receipts with Django's `signing`, including the viewer and a seven-day age limit.
  A receipt holds the created record numbers. For PR 2 it also holds each personal record's
  previous watched mark and date, and its `updated_at` after the import. Undo the newest
  receipt first, so that two rows for the same title unwind correctly.

Backend tests: `test_preview_writes_nothing`, `test_year_and_list_number_are_read`,
`test_missing_result_year_needs_choice`, `test_film_and_series_never_mix`,
`test_limit_leaves_rows_not_looked_up`, `test_second_import_changes_nothing`,
`test_existing_entry_is_kept`, `test_undo_removes_only_this_import`,
`test_altered_receipt_is_refused`, `test_large_file_is_refused`, `test_titles_never_logged`.
Page tests: `imports only ticked titles`, `requires a choice for unclear titles`,
`offers undo after import`.

### PR 2: a dated history into watched

Same files. `preview/` accepts `kind=history`; its rows add `dates`. Rows with the same
title are joined. `confirm/` items add `dates`, at most 400 each. The history always
searches films and series. The page shows the dates and names the expected columns.

Tests: `test_history_keeps_file_dates`, `test_unclear_date_is_not_imported`,
`test_existing_rating_and_date_are_kept`, `test_same_day_is_not_added_twice`,
`test_unmarked_title_stays_unmarked`, `test_undo_keeps_later_rating`,
and on the page `shows dates before import`.

### PR 3: one provider's file, only after a real sample is checked

Add one reader to `services/personal_import.py` that turns the file into PR 2's rows, plus
one `kind` and one choice on the page. Tests use an invented file with the checked layout:
`test_provider_layout_is_read`, `test_changed_layout_is_refused`. If V1 to V4 cannot be
answered, this PR is not built and PR 2 remains useful alone.

## 8. Decisions for the owner

1. **Is undo in the same tab enough?** Recommended: yes. Lasting undo needs a migration.
2. **Should one watched episode mark a whole series as watched?** Recommended: no. Leave
   series lines unticked in PR 2; ticking one marks the series.
3. **Should watched titles leave the watchlist?** Recommended: no, not automatically.
4. **Can you supply the layout of one export, with invented titles?** Recommended: Netflix
   first. Without it, stop after PR 2.
